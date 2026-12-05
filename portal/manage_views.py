"""Admin screens. Only staff accounts can open anything here except the login pages."""
import re
import secrets
import time
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetConfirmView
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from . import services
from .manage_forms import CourseForm, FacultyForm, StudentForm
from .models import (ActivityLog, AdminProfile, Announcement, ClassOffering, Enrollment,
                     Faculty, Student, Subject)

User = get_user_model()
REMEMBER_SECONDS = 14 * 24 * 60 * 60

def admin_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Please log in as an administrator.")
            return redirect("manage_login")
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def find_admin(identifier, by_email=False):
    profile = AdminProfile.objects.filter(admin_id__iexact=identifier).first()
    if profile:
        return profile.user if profile.user.is_staff else None
    query = Q(username__iexact=identifier)
    if by_email:
        query |= Q(email__iexact=identifier)
    return User.objects.filter(query, is_staff=True, is_active=True).first()


# ---------- signing in ----------

CODE_SECONDS = 10 * 60
MAX_TRIES = 5


def finish_login(request, user, remember):
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session.set_expiry(REMEMBER_SECONDS if remember else 0)


def start_two_factor(request, user, remember):
    """Nobody is logged in until the emailed code is typed correctly."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    request.session["pending_login"] = {
        "user": user.pk, "hash": make_password(code), "remember": remember,
        "expires": time.time() + CODE_SECONDS, "tries": 0}
    send_mail("Your admin login code",
              f"Your code is {code}. It expires in 10 minutes.", None, [user.email])


def verify(request):
    pending = request.session.get("pending_login")
    if not pending or time.time() > pending["expires"] or pending["tries"] >= MAX_TRIES:
        request.session.pop("pending_login", None)
        messages.error(request, "Log in again to get a new code.")
        return redirect("manage_login")
    error = None
    if request.method == "POST":
        if check_password(request.POST.get("code", "").strip(), pending["hash"]):
            user = User.objects.filter(pk=pending["user"], is_staff=True, is_active=True).first()
            request.session.pop("pending_login")
            if user:
                finish_login(request, user, pending["remember"])
                request.session["two_factor_ok"] = True
                return redirect("manage_dashboard")
            return redirect("manage_login")
        pending["tries"] += 1
        request.session["pending_login"] = pending
        error = "That code is not correct. Check it and try again."
    return render(request, "portal/manage/verify.html", {"error": error})

def login_view(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("manage_dashboard")
    error, identifier = None, ""
    if request.method == "POST":
        identifier = request.POST.get("identifier", "").strip()
        password = request.POST.get("password", "")
        if not identifier or not password:
            error = "Enter your admin ID or username and your password."
        else:
            found = find_admin(identifier)
            user = authenticate(request, username=found.username if found else identifier,
                                password=password)
            if user and user.is_staff:
                profile = services.admin_profile_for(user)
                remember = bool(request.POST.get("remember"))
                if not profile.allows_ip(request.META.get("REMOTE_ADDR")):
                    error = "This administrator account cannot be used from this network."
                elif profile.two_factor:
                    start_two_factor(request, user, remember)
                    return redirect("manage_verify")
                else:
                    finish_login(request, user, remember)
                    return redirect("manage_dashboard")
            else:
                error = "Those administrator credentials do not match. Check both and try again."
    return render(request, "portal/manage/login.html",
                  {"error": error, "identifier": identifier})


def forgot_password(request):
    error = None
    if request.method == "POST":
        identifier = request.POST.get("identifier", "").strip()
        if not identifier:
            error = "Enter your Admin ID or email address."
        else:
            user = find_admin(identifier, by_email=True)
            if user and user.email:
                link = request.build_absolute_uri(reverse("manage_reset", args=[
                    urlsafe_base64_encode(force_bytes(user.pk)),
                    default_token_generator.make_token(user)]))
                send_mail("Reset your admin password",
                          f"Open this link within 30 minutes:\n\n{link}\n", None, [user.email])
            messages.success(request,
                             "If that administrator exists, a reset link has been emailed.")
            return redirect("manage_forgot")
    return render(request, "portal/manage/forgot.html", {"error": error})


class ResetConfirm(PasswordResetConfirmView):
    template_name = "portal/manage/reset.html"
    success_url = reverse_lazy("manage_login")

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        return user if user and user.is_staff else None

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Password changed. Log in with your new password.")
        return response


def photo(request, kind, pk):
    """Photos are private: admins see all, a student sees only their own."""
    if not request.user.is_authenticated:
        raise PermissionDenied
    if not request.user.is_staff:
        own = getattr(request.user, "student", None)
        if kind != "student" or own is None or own.pk != pk:
            raise PermissionDenied
    model = {"student": Student, "faculty": Faculty, "admin": AdminProfile}.get(kind)
    if model is None:
        raise Http404
    record = get_object_or_404(model, pk=pk)
    if not record.photo:
        raise Http404
    try:
        return FileResponse(record.photo.open("rb"))
    except FileNotFoundError:
        raise Http404


# ---------- dashboard ----------

@admin_required
def dashboard(request):
    term = services.current_term()
    active = Student.objects.filter(enrollment_status="ACTIVE")
    enrolled = active.filter(enrollments__offering__term=term).distinct().count() if term else 0
    total_active = active.count()
    return render(request, "portal/manage/dashboard.html", {
        "section": "dashboard", "term": term,
        "students": Student.objects.count(), "faculty": Faculty.objects.count(),
        "courses": Subject.objects.filter(is_active=True).count(),
        "rate": f"{enrolled * 100 / total_active:.1f}%" if total_active else "N/A",
        "activity": ActivityLog.objects.all()[:3],
        "alerts": Announcement.objects.filter(
            Q(label__in=["URGENT", "NOTICE"]) | Q(priority="HIGH"),
            is_draft=False, published_at__lte=timezone.now())[:2]})


# ---------- lists ----------

def page_of(request, items, size):
    page = Paginator(items, size).get_page(request.GET.get("page"))
    kept = request.GET.copy()
    kept.pop("page", None)
    return {"page": page, "query": kept.urlencode()}


def number(value):
    return int(value) if value and value.isdigit() else None


@admin_required
def students(request):
    search = request.GET.get("q", "").strip()
    year, section = number(request.GET.get("year")), request.GET.get("section", "")
    status = request.GET.get("status", "")
    rows = Student.objects.all()
    if search:
        rows = rows.filter(Q(full_name__icontains=search) | Q(student_id__icontains=search))
    if year:
        rows = rows.filter(year_level=year)
    if section:
        rows = rows.filter(section=section)
    if status:
        rows = rows.filter(enrollment_status=status)
    context = page_of(request, rows, 6)
    term = services.current_term()
    for student in context["page"]:
        student.gwa = services.gwa(services.enrollments_for(student, term)) if term else None
    context.update({
        "section_name": section, "section": "students", "q": search, "year": year,
        "status": status, "statuses": Student.ENROLLMENT,
        "sections": Student.objects.exclude(section="").values_list(
            "section", flat=True).order_by("section").distinct()})
    return render(request, "portal/manage/students.html", context)


@admin_required
def faculty_list(request):
    search = request.GET.get("q", "").strip()
    department, status = request.GET.get("department", ""), request.GET.get("status", "")
    position = request.GET.get("position", "")
    rows = Faculty.objects.prefetch_related("load")
    if search:
        rows = rows.filter(Q(name__icontains=search) | Q(faculty_id__icontains=search))
    if department:
        rows = rows.filter(department=department)
    if status:
        rows = rows.filter(status=status)
    if position:
        rows = rows.filter(position=position)
    context = page_of(request, rows, 8)
    term = services.current_term()
    for person in context["page"]:
        codes = {s.code for s in person.load.all()}
        if term:
            codes |= set(ClassOffering.objects.filter(term=term, instructor=person)
                         .values_list("subject__code", flat=True))
        person.subject_codes = ", ".join(sorted(codes))
    context.update({
        "section": "faculty", "q": search, "department": department, "status": status,
        "position": position, "departments": Faculty.DEPARTMENTS,
        "statuses": Faculty.STATUSES, "positions": Faculty.POSITIONS})
    return render(request, "portal/manage/faculty.html", context)


@admin_required
def courses(request):
    search = request.GET.get("q", "").strip()
    year, semester = number(request.GET.get("year")), number(request.GET.get("semester"))
    needs = request.GET.get("needs", "")
    rows = Subject.objects.prefetch_related("prerequisites")
    if search:
        rows = rows.filter(Q(code__icontains=search) | Q(title__icontains=search))
    if year:
        rows = rows.filter(year_level=year)
    if semester:
        rows = rows.filter(semester=semester)
    if needs == "with":
        rows = rows.filter(prerequisites__isnull=False).distinct()
    elif needs == "none":
        rows = rows.filter(prerequisites__isnull=True)
    context = page_of(request, rows.order_by("code"), 8)
    context.update({"section": "courses", "q": search, "year": year, "semester": semester,
                    "needs": needs})
    return render(request, "portal/manage/courses.html", context)


# ---------- add and edit ----------

def next_student_id():
    numbers = [int(m.group(1)) for value in Student.objects.values_list("student_id", flat=True)
               if (m := re.fullmatch(r"[0-9]{4}-([0-9]+)", value))]
    return f"{timezone.localdate().year}-{max(numbers, default=0) + 1:05d}"


def next_faculty_id():
    numbers = [int(m.group(1)) for value in Faculty.objects.values_list("faculty_id", flat=True)
               if (m := re.fullmatch(r"FAC-[0-9]{4}-([0-9]+)", value))]
    return f"FAC-{timezone.localdate().year}-{max(numbers, default=0) + 1:02d}"


def save_record(request, form, category, label):
    """Save everything or nothing, and note it in the activity log."""
    adding = form.instance._state.adding
    try:
        with transaction.atomic():
            record = form.save()
            verb = "Added" if adding else "Updated"
            ActivityLog.record(request.user, category, f"{verb} {label} {record}")
    except IntegrityError:
        form.add_error(None, "That ID was just taken. Press Save again.")
        return None
    messages.success(request, f"{record} was saved.")
    return record


@admin_required
def student_form(request, pk=None):
    student = get_object_or_404(Student, pk=pk) if pk else Student()
    # A new student starts with the next free number, which the admin may replace.
    initial = {} if pk else {"student_id": next_student_id()}
    form = StudentForm(request.POST or None, request.FILES or None, instance=student,
                       initial=initial)
    code = student.student_id
    if request.method == "POST" and form.is_valid():
        if not pk:
            form.instance.student_id = form.cleaned_data["student_id"]
        with transaction.atomic():
            record = save_record(request, form, "STUDENTS", "student")
            if record and record.user:
                record.user.email = record.email
                record.user.save(update_fields=["email"])
        if record:
            return redirect("manage_students")
    return render(request, "portal/manage/person_form.html", {
        "section": "students", "form": form, "editing": bool(pk), "kind": "Student",
        "code": code, "back": "manage_students", "card": "Personal & Academic Details",
        "photo_note": "Ensure the photo is clear, white background, and taken within the last "
                      "6 months.", "record": Student.objects.get(pk=pk) if pk else None,
        "photo_kind": "student"})


@admin_required
def faculty_form(request, pk=None):
    person = get_object_or_404(Faculty, pk=pk) if pk else Faculty()
    form = FacultyForm(request.POST or None, request.FILES or None, instance=person)
    code = person.faculty_id or next_faculty_id()
    if request.method == "POST" and form.is_valid():
        form.instance.faculty_id = code
        if save_record(request, form, "FACULTY", "faculty member"):
            return redirect("manage_faculty")
    return render(request, "portal/manage/person_form.html", {
        "section": "faculty", "form": form, "editing": bool(pk), "kind": "Faculty",
        "code": code, "back": "manage_faculty", "card": "Instructor Credentials & Assignment",
        "photo_note": "Formal corporate attire photo required for ID issuance and portal "
                      "directory listing.",
        "record": Faculty.objects.get(pk=pk) if pk else None, "photo_kind": "faculty"})


@admin_required
def course_form(request, pk=None):
    subject = get_object_or_404(Subject, pk=pk) if pk else Subject()
    form = CourseForm(request.POST or None, instance=subject)
    if request.method == "POST" and form.is_valid():
        if save_record(request, form, "CURRICULUM", "subject"):
            return redirect("manage_courses")
    # Units already used in grades must not be changed quietly.
    in_use = bool(pk) and Enrollment.objects.filter(offering__subject_id=pk).exists()
    return render(request, "portal/manage/course_form.html", {
        "section": "courses", "form": form, "editing": bool(pk), "in_use": in_use})
