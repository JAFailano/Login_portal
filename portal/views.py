import secrets
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .forms import (LoginForm, ProfileForm, RegisterForm, ResetForm, SendCodeForm,
                    SettingsForm)
from .models import (ActivityLog, Announcement, EnrollmentApplication, Meeting, ResetCode,
                     Student, Term)

User = get_user_model()
REMEMBER_SECONDS = 14 * 24 * 60 * 60


def student_required(view):
    """Only a logged-in student reaches the page, and only their own record is used."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Please log in to open that page.")
            return redirect("login")
        student = getattr(request.user, "student", None)
        if student is None:
            if request.user.is_staff:
                return redirect("manage_dashboard")
            raise PermissionDenied
        return view(request, student, *args, **kwargs)
    return wrapper


def home_for(user):
    return "manage_dashboard" if user.is_staff else "dashboard"


def login_view(request):
    if request.user.is_authenticated:
        if getattr(request.user, "student", None) or request.user.is_staff:
            return redirect(home_for(request.user))
        logout(request)
    form = LoginForm(request, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.user
        if user.is_staff:
            # Admins use their own page, where the extra security checks are.
            messages.error(request, "Administrators log in on this page.")
            return redirect("manage_login")
        if getattr(user, "student", None) is None:
            form.add_error(None, "This account has no student record. Ask the registrar.")
        else:
            login(request, user)
            request.session.set_expiry(REMEMBER_SECONDS if form.cleaned_data["remember"] else 0)
            return redirect(home_for(user))
    return render(request, "portal/login.html", {"form": form})


@require_POST
def guest_view(request):
    logout(request)
    request.session["guest"] = True
    request.session.set_expiry(0)
    return redirect("announcements")


def register_view(request):
    if request.user.is_authenticated:
        return redirect(home_for(request.user))
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                student = Student.objects.select_for_update().get(pk=form.student.pk)
                if student.user_id:
                    raise IntegrityError("already registered")
                user = User.objects.create_user(data["username"], data["email"], data["password"])
                student.user = user
                student.email = data["email"]
                student.save(update_fields=["user", "email"])
                ActivityLog.record(user, "REGISTRATION",
                                   f"{student.full_name} registered a student account")
        except IntegrityError:
            form.add_error(None, "This account was already created. Try logging in.")
        else:
            messages.success(request, "Account created. You can now log in.")
            return redirect("login")
    return render(request, "portal/register.html", {"form": form})


def send_reset_code(student):
    code = f"{secrets.randbelow(1_000_000):06d}"
    ResetCode.objects.filter(user=student.user, used=False).update(used=True)
    ResetCode.objects.create(user=student.user, code_hash=make_password(code))
    send_mail("Your password reset code",
              f"Your code is {code}. It works once and expires in "
              f"{ResetCode.LIFETIME_MINUTES} minutes.", None, [student.email])


def reset_view(request):
    form = ResetForm()
    if request.method == "POST" and request.POST.get("action") == "send":
        send_form = SendCodeForm(request.POST)
        if send_form.is_valid():
            student = services.find_student(send_form.cleaned_data["identifier"])
            if student and student.email:
                send_reset_code(student)
            # Same message either way, so nobody can probe which accounts exist.
            messages.success(request, "If that account exists, a code has been sent to its email.")
        form = ResetForm(initial={"identifier": request.POST.get("identifier", "")})
        form.send_errors = send_form.errors.get("identifier")
    elif request.method == "POST":
        form = ResetForm(request.POST)
        if form.is_valid():
            student = services.find_student(form.cleaned_data["identifier"])
            entry = student and ResetCode.objects.filter(
                user=student.user).order_by("-created_at", "-pk").first()
            matched = False
            if entry and entry.is_usable:
                matched = check_password(form.cleaned_data["code"], entry.code_hash)
                entry.attempts += 1
                entry.used = matched
                entry.save(update_fields=["attempts", "used"])
            if matched:
                student.user.set_password(form.cleaned_data["password"])
                student.user.save(update_fields=["password"])
                messages.success(request, "Password changed. Log in with your new password.")
                return redirect("login")
            form.add_error("code", "That code is wrong or expired. Press Send code for a new one.")
    return render(request, "portal/reset.html", {"form": form})


@require_POST
def logout_view(request):
    target = "manage_login" if request.user.is_staff else "login"
    logout(request)
    messages.success(request, "You have logged out.")
    return redirect(target)


@student_required
def dashboard(request, student):
    term = services.current_term()
    enrollments = services.enrollments_for(student, term) if term else []
    now = timezone.localtime()
    today = [m for m in services.meetings_for(enrollments) if m.day == now.weekday()]
    for meeting in today:
        meeting.ongoing = meeting.start <= now.time() < meeting.end
    return render(request, "portal/dashboard.html", {
        "active": "dashboard", "term": term, "today": now, "classes": today,
        "units": services.total_units(enrollments), "subject_count": len(enrollments),
        "gwa": services.gwa(enrollments), "latest": Announcement.visible()[:3],
    })


@student_required
def profile(request, student):
    return render(request, "portal/profile.html", {
        "active": "profile", "progress": services.progress(student)})


@student_required
def profile_edit(request, student):
    # A separate copy, so a rejected form never changes what the page header shows.
    record = Student.objects.get(pk=student.pk)
    form = ProfileForm(request.POST or None, instance=record)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            request.user.email = record.email
            request.user.save(update_fields=["email"])
        messages.success(request, "Your profile was saved.")
        return redirect("profile")
    return render(request, "portal/profile_edit.html", {"active": "profile", "form": form})


@student_required
def records(request, student):
    everything = services.enrollments_for(student)
    terms = {e.offering.term for e in everything}
    current = services.current_term()
    if current:
        terms.add(current)
    terms = sorted(terms, key=lambda t: (t.start_year, t.semester), reverse=True)
    default = current or (terms[0] if terms else None)
    try:
        year = int(request.GET.get("year", default.start_year if default else 0))
        semester = int(request.GET.get("semester", default.semester if default else 0))
    except ValueError:
        year, semester = (default.start_year, default.semester) if default else (0, 0)
    selected = [e for e in everything
                if e.offering.term.start_year == year and e.offering.term.semester == semester]
    graded_terms = {e.offering.term_id for e in everything if e.final is not None}
    chosen_term = Term.objects.filter(start_year=year, semester=semester).first()
    return render(request, "portal/records.html", {
        "active": "records", "rows": selected, "year": year, "semester": semester,
        "years": sorted({t.start_year for t in terms}, reverse=True),
        "semesters": Term.SEMESTERS, "gwa": services.gwa(selected),
        "cumulative": services.gwa(everything), "term_count": len(graded_terms),
        "deans_list": services.is_deans_list(selected),
        "standing": services.batch_standing(student, chosen_term),
    })


@student_required
def subjects(request, student):
    term = services.current_term()
    enrollments = services.enrollments_for(student, term) if term else []
    for enrollment in enrollments:
        enrollment.times = services.day_summary(enrollment.offering)
    application = student.applications.filter(term=term).first() if term else None
    can_apply = bool(term and not enrollments and student.section
                     and student.enrollment_status == "ACTIVE"
                     and (application is None or application.status == "REJECTED"))
    return render(request, "portal/subjects.html", {
        "application": application, "can_apply": can_apply,
        "active": "subjects", "term": term, "rows": enrollments,
        "units": services.total_units(enrollments)})


@require_POST
@student_required
def apply_enrollment(request, student):
    term = services.current_term()
    if (term is None or not student.section or student.enrollment_status != "ACTIVE"
            or services.enrollments_for(student, term)):
        messages.error(request, "You cannot apply right now. Please ask the registrar.")
        return redirect("subjects")
    with transaction.atomic():
        application, created = EnrollmentApplication.objects.get_or_create(
            student=student, term=term)
        if not created and application.status == "REJECTED":
            application.status = "PENDING"
            application.decided_at = None
            application.save(update_fields=["status", "decided_at"])
            created = True
        if created:
            ActivityLog.record(request.user, "ENROLLMENT",
                               f"{student.full_name} applied for enrollment")
    if created:
        services.notify_admins("enrollment_alerts", "New enrollment application",
                               f"{student.full_name} applied for {term}.")
    messages.success(request, "Your application is with the registrar.")
    return redirect("subjects")


@student_required
def schedule(request, student):
    term = services.current_term()
    enrollments = services.enrollments_for(student, term) if term else []
    meetings = services.meetings_for(enrollments)
    legend = {m.subject.code: m for m in meetings}
    return render(request, "portal/schedule.html", {
        "active": "schedule", "term": term, "days": [d[1] for d in Meeting.DAYS],
        "rows": services.timetable(meetings), "legend": [legend[k] for k in sorted(legend)],
        "units": services.total_units(enrollments)})


def announcements(request):
    student = getattr(request.user, "student", None) if request.user.is_authenticated else None
    guest = student is None and bool(request.session.get("guest"))
    if student is None and not guest:
        if request.user.is_authenticated and request.user.is_staff:
            return redirect("manage_dashboard")
        messages.error(request, "Please log in to open that page.")
        return redirect("login")
    category = request.GET.get("category", "")
    posts = Announcement.visible(guest=guest)
    if category in dict(Announcement.CATEGORIES):
        posts = posts.filter(category=category)
    else:
        category = ""
    page = Paginator(posts, 6).get_page(request.GET.get("page"))
    response = render(request, "portal/announcements.html", {
        "active": "announcements", "page": page, "category": category,
        "categories": Announcement.CATEGORIES})
    if student:
        student.announcements_seen_at = timezone.now()
        student.save(update_fields=["announcements_seen_at"])
    return response


@student_required
def settings_view(request, student):
    record = Student.objects.get(pk=student.pk)
    form = SettingsForm(request.user, request.POST or None, instance=record)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            if form.cleaned_data["new_password"]:
                request.user.set_password(form.cleaned_data["new_password"])
                request.user.save(update_fields=["password"])
                update_session_auth_hash(request, request.user)
        messages.success(request, "Your preferences were saved.")
        return redirect("settings")
    return render(request, "portal/settings.html", {"active": "settings", "form": form})
