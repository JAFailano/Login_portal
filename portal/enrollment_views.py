"""Admin screens for enrollment applications, classes, schedules and grades."""
from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .manage_forms import SECTIONS
from .manage_views import admin_required, page_of
from .models import (ActivityLog, ClassOffering, Enrollment, EnrollmentApplication, Faculty,
                     Meeting, Student, Subject, Term, validate_grade)


# ---------- enrollment applications ----------

@admin_required
def applications(request):
    term = services.current_term()
    mine = EnrollmentApplication.objects.filter(term=term).select_related("student")
    tab = request.GET.get("status", "")
    rows = mine
    if tab == "PENDING":
        rows = mine.filter(status__in=EnrollmentApplication.OPEN)
    elif tab in ("APPROVED", "REJECTED"):
        rows = mine.filter(status=tab)
    active = Student.objects.filter(enrollment_status="ACTIVE")
    total = active.count()
    enrolled = active.filter(enrollments__offering__term=term).distinct().count() if term else 0
    context = page_of(request, rows, 8)
    context.update({
        "section": "enrollment", "term": term, "tab": tab, "enrolled": enrolled,
        "pending": mine.filter(status__in=EnrollmentApplication.OPEN).count(),
        "approved_today": mine.filter(status="APPROVED",
                                      decided_at__date=timezone.localdate()).count(),
        "rate": f"{enrolled * 100 / total:.1f}%" if total else "N/A"})
    return render(request, "portal/manage/enrollment.html", context)


@require_POST
@admin_required
def decide(request, pk):
    action = request.POST.get("action")
    with transaction.atomic():
        application = get_object_or_404(
            EnrollmentApplication.objects.select_for_update(), pk=pk)
        student = application.student
        if application.status not in EnrollmentApplication.OPEN:
            messages.error(request, "That application was already decided.")
        elif action == "review":
            application.status = "REVIEW"
            application.save(update_fields=["status"])
        elif action == "reject":
            finish(request, application, "REJECTED", "Rejected")
            messages.success(request, f"{student.full_name}'s application was rejected.")
        elif action == "approve":
            approve(request, application)
    return redirect("manage_enrollment")


def finish(request, application, status, verb):
    application.status = status
    application.decided_at = timezone.now()
    application.save(update_fields=["status", "decided_at"])
    ActivityLog.record(request.user, "ENROLLMENT",
                       f"{verb} enrollment for {application.student}")


def approve(request, application):
    student = application.student
    classes = ClassOffering.objects.filter(
        term=application.term, section=student.section).select_related("subject")
    if student.enrollment_status != "ACTIVE":
        messages.error(request, "This student is not active. Update the student record first.")
        return
    if not classes:
        messages.error(request, f"No classes exist for section {student.section} this term. "
                                "Add them under Classes & Grades, then approve.")
        return
    taken = set(Enrollment.objects.filter(student=student, offering__term=application.term)
                .values_list("offering__subject_id", flat=True))
    allowed, blocked = [], []
    for offering in classes:
        if offering.subject_id in taken:
            continue
        missing = services.missing_prerequisites(student, offering.subject)
        if missing:
            blocked.append(f"{offering.subject.code} (needs {', '.join(missing)})")
        else:
            allowed.append(offering)
    if not allowed and not taken:
        messages.error(request, "Nothing was approved. Unmet prerequisites: "
                                + "; ".join(blocked))
        return
    for offering in allowed:
        Enrollment.objects.get_or_create(student=student, offering=offering)
    finish(request, application, "APPROVED", "Approved")
    messages.success(request, f"{student.full_name} is enrolled in {len(allowed)} subject(s).")
    if blocked:
        messages.error(request, "Not added because of prerequisites: " + "; ".join(blocked))


# ---------- terms, classes and schedules ----------

class ClassForm(forms.ModelForm):
    section = forms.ChoiceField(choices=[("", "Select Section")] + [(s, s) for s in SECTIONS])

    class Meta:
        model = ClassOffering
        fields = ["term", "subject", "section", "instructor"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(is_active=True)
        self.fields["instructor"].queryset = Faculty.objects.filter(status="ACTIVE")
        if self.instance.pk:
            # Students already depend on these three, so only the instructor may change.
            for name in ["term", "subject", "section"]:
                self.fields[name].disabled = True
            self.fields["subject"].queryset = Subject.objects.filter(pk=self.instance.subject_id)
            current = self.instance.instructor_id
            self.fields["instructor"].queryset = (
                Faculty.objects.filter(status="ACTIVE") | Faculty.objects.filter(pk=current))
            self.fields["section"].choices = [(self.instance.section,) * 2]

    def clean(self):
        data = super().clean()
        teacher = data.get("instructor")
        if self.instance.pk and teacher:
            for meeting in self.instance.meetings.all():
                if Meeting.objects.filter(
                        offering__term=self.instance.term, offering__instructor=teacher,
                        day=meeting.day, start__lt=meeting.end, end__gt=meeting.start
                ).exclude(offering=self.instance).exists():
                    self.add_error("instructor", f"{teacher} is busy on {meeting}.")
                    break
        return data


class MeetingForm(forms.ModelForm):
    class Meta:
        model = Meeting
        fields = ["day", "start", "end", "room", "building"]
        widgets = {"start": forms.TimeInput(attrs={"type": "time"}),
                   "end": forms.TimeInput(attrs={"type": "time"}),
                   "room": forms.TextInput(attrs={"placeholder": "e.g. IT Computer Lab 1"}),
                   "building": forms.TextInput(attrs={"placeholder": "e.g. Academic Hall"})}


class TermForm(forms.Form):
    start_year = forms.IntegerField(min_value=2000, max_value=2100, label="School year starts")
    semester = forms.TypedChoiceField(choices=Term.SEMESTERS, coerce=int)


@admin_required
def classes(request):
    terms = Term.objects.all()
    chosen = request.GET.get("term", "")
    term = terms.filter(pk=chosen).first() if chosen.isdecimal() else services.current_term()
    rows = ClassOffering.objects.filter(term=term).select_related(
        "subject", "instructor").prefetch_related("meetings").order_by("section", "subject__code")
    for offering in rows:
        offering.count = Enrollment.objects.filter(offering=offering).count()
    return render(request, "portal/manage/classes.html", {
        "section": "classes", "terms": terms, "term": term, "rows": rows,
        "term_form": TermForm(initial={"start_year": timezone.localdate().year})})


@require_POST
@admin_required
def term_save(request):
    """Create a term if needed and make it the current one."""
    form = TermForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a school year from 2000 to 2100 and pick a semester.")
        return redirect("manage_classes")
    with transaction.atomic():
        term, _ = Term.objects.get_or_create(**form.cleaned_data)
        term.is_current = True
        term.save()
        ActivityLog.record(request.user, "TERM", f"Set current term to {term}")
    messages.success(request, f"{term} is now the current term.")
    return redirect("manage_classes")


@admin_required
def class_form(request, pk=None):
    offering = get_object_or_404(ClassOffering, pk=pk) if pk else ClassOffering()
    form = ClassForm(request.POST or None, instance=offering,
                     initial={} if pk else {"term": services.current_term()})
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                offering = form.save()
                ActivityLog.record(request.user, "CLASSES", f"Saved class {offering}")
        except IntegrityError:
            form.add_error(None, "That class already exists.")
        else:
            messages.success(request, "Class saved. Add its meeting times below.")
            return redirect("manage_class", offering.pk)
    return render(request, "portal/manage/class_form.html", {
        "section": "classes", "form": form, "editing": bool(pk)})


# ---------- one class: schedule, students and grades ----------

def read_grade(text):
    text = text.strip()
    if not text:
        return None
    try:
        value = Decimal(text)
        if not value.is_finite() or value != value.quantize(Decimal("0.01")):
            raise InvalidOperation
    except InvalidOperation:
        raise ValidationError("Use a number such as 1.25.")
    validate_grade(value)
    return value.quantize(Decimal("0.01"))


def save_grades(request, offering, rows):
    """All rows are saved together, or none of them."""
    changed, invalid = [], False
    for row in rows:
        row.midterm_text = request.POST.get(f"midterm_{row.pk}", "")
        row.final_text = request.POST.get(f"final_{row.pk}", "")
        try:
            midterm, final = read_grade(row.midterm_text), read_grade(row.final_text)
        except ValidationError as error:
            row.error = " ".join(error.messages)
            invalid = True
            continue
        if (midterm, final) != (row.midterm, row.final):
            released = final is not None and final != row.final
            row.new = (midterm, final, released)
            changed.append(row)
    if invalid:
        messages.error(request, "No grades were saved. Fix the rows marked below.")
        return False
    with transaction.atomic():
        for row in changed:
            row.midterm, row.final, _ = row.new
            row.save(update_fields=["midterm", "final"])
        if changed:
            ActivityLog.record(request.user, "GRADES",
                               f"Updated {len(changed)} grade(s) for {offering}")
    for row in changed:
        s = row.student
        if row.new[2] and s.email and s.email_notifications and s.grade_alerts:
            send_mail("A grade was released",
                      f"Your final grade for {offering.subject.code} is available.",
                      None, [s.email], fail_silently=True)
    finals = sum(1 for row in changed if row.new[2])
    if finals:
        services.notify_admins("grade_alerts", "Final grades submitted",
                               f"{finals} final grade(s) were saved for {offering}.")
    messages.success(request, f"Saved {len(changed)} change(s).")
    return True


@admin_required
def class_detail(request, pk):
    offering = get_object_or_404(
        ClassOffering.objects.select_related("subject", "instructor", "term"), pk=pk)
    rows = list(Enrollment.objects.filter(offering=offering).select_related("student")
                .order_by("student__full_name"))
    for row in rows:
        row.midterm_text = "" if row.midterm is None else str(row.midterm)
        row.final_text = "" if row.final is None else str(row.final)
    meeting_form = MeetingForm(instance=Meeting(offering=offering))
    action = request.POST.get("action") if request.method == "POST" else None

    if action == "grades":
        if save_grades(request, offering, rows):
            return redirect("manage_class", pk)
    elif action == "meeting":
        meeting_form = MeetingForm(request.POST, instance=Meeting(offering=offering))
        if meeting_form.is_valid():
            meeting_form.save()
            ActivityLog.record(request.user, "SCHEDULE", f"Added a meeting to {offering}")
            messages.success(request, "Meeting added.")
            return redirect("manage_class", pk)
    elif action == "remove_meeting":
        chosen = request.POST.get("meeting", "")
        if chosen.isdecimal():
            Meeting.objects.filter(pk=chosen, offering=offering).delete()
            messages.success(request, "Meeting removed.")
        return redirect("manage_class", pk)
    elif action == "add_student":
        add_student(request, offering)
        return redirect("manage_class", pk)
    elif action == "remove_student":
        chosen = request.POST.get("enrollment", "")
        row = next((r for r in rows if str(r.pk) == chosen), None)
        if row and (row.midterm is not None or row.final is not None):
            messages.error(request, "This student has grades, so cannot be removed.")
        elif row:
            ActivityLog.record(request.user, "ENROLLMENT",
                               f"Removed {row.student} from {offering}")
            row.delete()
            messages.success(request, "Student removed from the class.")
        return redirect("manage_class", pk)
    elif action == "delete_class":
        if rows:
            messages.error(request, "Students are enrolled, so the class cannot be deleted.")
            return redirect("manage_class", pk)
        ActivityLog.record(request.user, "CLASSES", f"Deleted class {offering}")
        offering.delete()
        messages.success(request, "Class deleted.")
        return redirect("manage_classes")

    others = Student.objects.filter(enrollment_status="ACTIVE").exclude(
        enrollments__offering=offering)
    return render(request, "portal/manage/class_detail.html", {
        "section": "classes", "offering": offering, "rows": rows,
        "meetings": offering.meetings.all(), "meeting_form": meeting_form, "others": others})


def add_student(request, offering):
    chosen = request.POST.get("student", "")
    student = Student.objects.filter(
        pk=chosen, enrollment_status="ACTIVE").first() if chosen.isdecimal() else None
    if not student:
        messages.error(request, "Choose a student to add.")
        return
    missing = services.missing_prerequisites(student, offering.subject)
    if missing and not request.POST.get("override"):
        messages.error(request, f"{student.full_name} has not passed {', '.join(missing)}. "
                                "Tick the override box to add anyway.")
        return
    if Enrollment.objects.filter(student=student, offering__term=offering.term,
                                 offering__subject=offering.subject).exists():
        messages.error(request, "This student already takes that subject this term.")
        return
    mine = Meeting.objects.filter(offering__enrollment__student=student,
                                  offering__term=offering.term)
    for meeting in offering.meetings.all():
        if mine.filter(day=meeting.day, start__lt=meeting.end, end__gt=meeting.start).exists():
            messages.error(request, f"Schedule clash on {meeting}. The student was not added.")
            return
    _, created = Enrollment.objects.get_or_create(student=student, offering=offering)
    if created:
        ActivityLog.record(request.user, "ENROLLMENT", f"Added {student} to {offering}")
    messages.success(request, f"{student.full_name} was added.")
