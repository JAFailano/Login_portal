import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone


def photo_path(instance, filename):
    """A random name, so an uploaded file name is never trusted."""
    extension = ".png" if filename.lower().endswith(".png") else ".jpg"
    return f"photos/{uuid.uuid4().hex}{extension}"


def attachment_path(instance, filename):
    """A random name that keeps only the (already checked) extension."""
    extension = filename.rsplit(".", 1)[-1].lower()
    if extension not in ("png", "jpg", "jpeg", "pdf", "docx"):
        extension = "bin"
    return f"attachments/{uuid.uuid4().hex}.{extension}"


def validate_grade(value):
    if not (Decimal("1.00") <= value <= Decimal("3.00") or value == Decimal("5.00")):
        raise ValidationError("A grade must be from 1.00 to 3.00 (passed) or 5.00 (failed).")


class Student(models.Model):
    ENROLLMENT = [("ACTIVE", "Active"), ("LOA", "Leave of absence"), ("INACTIVE", "Inactive")]
    THEMES = [("light", "Light Mode"), ("dark", "Dark Mode")]
    LANGUAGES = [("en-ph", "English (Philippines)")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="student")
    student_id = models.CharField(max_length=20, unique=True)
    full_name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    contact_number = models.CharField(max_length=20, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, blank=True,
                              choices=[("Male", "Male"), ("Female", "Female")])
    address = models.CharField(max_length=200, blank=True)
    emergency_name = models.CharField(max_length=100, blank=True)
    emergency_relationship = models.CharField(max_length=40, blank=True)
    emergency_number = models.CharField(max_length=20, blank=True)
    emergency_address = models.CharField(max_length=200, blank=True)

    department = models.CharField(max_length=100, default="College of Information Technology")
    program = models.CharField(max_length=120,
                               default="Bachelor of Science in Information Technology")
    program_code = models.CharField(max_length=10, default="BSIT")
    year_level = models.PositiveSmallIntegerField(default=1,
                                                  choices=[(i, f"Year {i}") for i in range(1, 5)])
    section = models.CharField(max_length=20, blank=True)
    curriculum = models.CharField(max_length=80, default="BSIT Revised Curriculum 2024")
    academic_status = models.CharField(max_length=20, default="Regular",
                                       choices=[("Regular", "Regular"), ("Irregular", "Irregular")])
    enrollment_status = models.CharField(max_length=10, choices=ENROLLMENT, default="ACTIVE")
    required_major_units = models.PositiveSmallIntegerField(default=90)
    photo = models.FileField(upload_to=photo_path, blank=True)
    avatar = models.CharField(max_length=100, blank=True,
                              help_text="Image file inside portal/static/portal/")

    theme = models.CharField(max_length=5, choices=THEMES, default="light")
    language = models.CharField(max_length=5, choices=LANGUAGES, default="en-ph")
    email_notifications = models.BooleanField(default=True)
    sms_notifications = models.BooleanField(default=False)
    announcement_alerts = models.BooleanField(default=True)
    grade_alerts = models.BooleanField(default=True)
    profile_visible = models.BooleanField(default=True)
    adviser_access = models.BooleanField(default=True)
    announcements_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["student_id"]

    def __str__(self):
        return f"{self.student_id} {self.full_name}"

    @property
    def initials(self):
        parts = self.full_name.split()
        return (parts[0][0] + parts[-1][0]).upper() if parts else "?"

    @property
    def year_label(self):
        return {1: "1st Year", 2: "2nd Year", 3: "3rd Year", 4: "4th Year"}[self.year_level]

    @property
    def year_nickname(self):
        return {1: "Freshman", 2: "Sophomore", 3: "Junior", 4: "Senior"}[self.year_level]


class Faculty(models.Model):
    POSITIONS = [(x, x) for x in ["Instructor I", "Instructor II", "Asst. Professor",
                                  "Assoc. Professor", "Professor"]]
    DEPARTMENTS = [(x, x) for x in ["Information Technology", "Computer Science",
                                    "Mathematics", "General Education"]]
    STATUSES = [("ACTIVE", "Active"), ("LEAVE", "On leave"), ("INACTIVE", "Inactive")]

    faculty_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    position = models.CharField(max_length=30, blank=True, choices=POSITIONS)
    department = models.CharField(max_length=40, blank=True, choices=DEPARTMENTS)
    contact_number = models.CharField(max_length=20, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, blank=True,
                              choices=[("Male", "Male"), ("Female", "Female")])
    address = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="ACTIVE")
    photo = models.FileField(upload_to=photo_path, blank=True)
    load = models.ManyToManyField("Subject", blank=True, related_name="loaded_faculty")

    class Meta:
        verbose_name_plural = "faculty"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Term(models.Model):
    SEMESTERS = [(1, "1st Semester"), (2, "2nd Semester")]

    start_year = models.PositiveSmallIntegerField()
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS)
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_year", "-semester"]
        constraints = [models.UniqueConstraint(fields=["start_year", "semester"], name="unique_term")]

    def __str__(self):
        return f"{self.get_semester_display()} AY {self.year_label}"

    @property
    def year_label(self):
        return f"{self.start_year}-{self.start_year + 1}"

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.is_current:
            Term.objects.exclude(pk=self.pk).update(is_current=False)
        super().save(*args, **kwargs)


class Subject(models.Model):
    code = models.CharField(max_length=12, unique=True)
    title = models.CharField(max_length=100)
    units = models.PositiveSmallIntegerField(default=3)
    year_level = models.PositiveSmallIntegerField(default=1)
    semester = models.PositiveSmallIntegerField(default=1, choices=Term.SEMESTERS)
    prerequisites = models.ManyToManyField("self", symmetrical=False, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.title}"


class ClassOffering(models.Model):
    term = models.ForeignKey(Term, on_delete=models.PROTECT)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    section = models.CharField(max_length=20)
    instructor = models.ForeignKey(Faculty, on_delete=models.PROTECT)

    class Meta:
        verbose_name = "class"
        verbose_name_plural = "classes"
        ordering = ["subject__code"]
        constraints = [models.UniqueConstraint(fields=["term", "subject", "section"],
                                               name="unique_class")]

    def __str__(self):
        return f"{self.subject.code} {self.section} ({self.term})"


class Meeting(models.Model):
    DAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"),
            (4, "Friday"), (5, "Saturday")]

    offering = models.ForeignKey(ClassOffering, on_delete=models.CASCADE, related_name="meetings")
    day = models.PositiveSmallIntegerField(choices=DAYS)
    start = models.TimeField()
    end = models.TimeField()
    room = models.CharField(max_length=60)
    building = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["day", "start"]

    def __str__(self):
        return f"{self.get_day_display()} {self.start:%H:%M}-{self.end:%H:%M}"

    def clean(self):
        if self.start is None or self.end is None or self.day is None:
            return
        if self.end <= self.start:
            raise ValidationError("The class must end after it starts.")
        offering = getattr(self, "offering", None)
        if offering is None or not offering.term_id or not offering.section:
            return
        same_time = Meeting.objects.filter(
            offering__term_id=offering.term_id, day=self.day,
            start__lt=self.end, end__gt=self.start,
        ).exclude(pk=self.pk).select_related("offering__subject")
        checks = [("This section", same_time.filter(offering__section=offering.section))]
        if offering.instructor_id:
            checks.append(("This instructor",
                           same_time.filter(offering__instructor_id=offering.instructor_id)))
        if self.room:
            checks.append(("This room", same_time.filter(
                room__iexact=self.room, building__iexact=self.building)))
        for who, found in checks:
            other = found.first()
            if other:
                raise ValidationError(
                    f"{who} is already booked then: {other.offering.subject.code}, {other}.")


class Enrollment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="enrollments")
    offering = models.ForeignKey(ClassOffering, on_delete=models.PROTECT)
    midterm = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True,
                                  validators=[validate_grade])
    final = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True,
                                validators=[validate_grade])

    class Meta:
        ordering = ["offering__subject__code"]
        constraints = [models.UniqueConstraint(fields=["student", "offering"],
                                               name="unique_enrollment")]

    def __str__(self):
        return f"{self.student.student_id} - {self.offering}"

    @property
    def remarks(self):
        if self.final is None:
            return "ONGOING"
        return "PASSED" if self.final <= Decimal("3.00") else "FAILED"


class Announcement(models.Model):
    CATEGORIES = [("academic", "Academic"), ("events", "Events"), ("general", "General")]
    LABELS = [(x, x) for x in ["NEW", "NOTICE", "EVENT", "GENERAL", "URGENT"]]
    AUDIENCES = [("students", "Students only"), ("all", "Everyone, including guests"),
                 ("faculty", "Faculty and staff only")]
    PRIORITIES = [("HIGH", "High"), ("MEDIUM", "Medium"), ("LOW", "Low")]

    title = models.CharField(max_length=150)
    body = models.TextField()
    category = models.CharField(max_length=10, choices=CATEGORIES)
    label = models.CharField(max_length=8, choices=LABELS, default="NOTICE")
    department = models.CharField(max_length=100)
    audience = models.CharField(max_length=10, choices=AUDIENCES, default="all")
    is_draft = models.BooleanField(default=False)
    priority = models.CharField(max_length=6, choices=PRIORITIES, default="MEDIUM")
    for_faculty = models.BooleanField(default=False)
    for_staff = models.BooleanField(default=False)
    attachment = models.FileField(upload_to=attachment_path, blank=True)
    attachment_name = models.CharField(max_length=120, blank=True)
    published_at = models.DateTimeField(default=timezone.now,
                                        help_text="A future date schedules the post.")

    class Meta:
        ordering = ["-published_at", "-pk"]

    def __str__(self):
        return self.title

    @property
    def status(self):
        if self.is_draft:
            return "DRAFT"
        return "SCHEDULED" if self.published_at > timezone.now() else "PUBLISHED"

    @classmethod
    def visible(cls, guest=False):
        audiences = ["all"] if guest else ["all", "students"]
        return cls.objects.filter(is_draft=False, published_at__lte=timezone.now(),
                                  audience__in=audiences)


class ResetCode(models.Model):
    LIFETIME_MINUTES = 10
    MAX_ATTEMPTS = 5

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    code_hash = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    used = models.BooleanField(default=False)

    @property
    def is_usable(self):
        age = timezone.now() - self.created_at
        return (not self.used and self.attempts < self.MAX_ATTEMPTS
                and age.total_seconds() <= self.LIFETIME_MINUTES * 60)


class AdminProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="admin_profile")
    admin_id = models.CharField(max_length=20, unique=True)
    full_name = models.CharField(max_length=100)
    contact_number = models.CharField(max_length=20, blank=True)
    department = models.CharField(max_length=100, default="College of Information Technology")
    designation = models.CharField(max_length=100, blank=True)
    date_appointed = models.DateField(null=True, blank=True)
    photo = models.FileField(upload_to=photo_path, blank=True)

    theme = models.CharField(max_length=5, choices=Student.THEMES, default="light")
    language = models.CharField(max_length=5, choices=Student.LANGUAGES, default="en-ph")
    email_alerts = models.BooleanField(default=True)
    sms_alerts = models.BooleanField(default=False)
    enrollment_alerts = models.BooleanField(default=True)
    grade_alerts = models.BooleanField(default=True)
    two_factor = models.BooleanField(default=False)
    auto_logout_minutes = models.PositiveSmallIntegerField(
        default=30, choices=[(15, "15 Minutes"), (30, "30 Minutes"), (60, "1 Hour"),
                             (240, "4 Hours")])
    ip_restriction = models.BooleanField(default=False)
    allowed_ips = models.TextField(blank=True)

    def __str__(self):
        return self.full_name

    def allows_ip(self, address):
        """This computer is always allowed, so nobody can lock themselves out of it."""
        if not self.ip_restriction:
            return True
        return address in ["127.0.0.1", "::1"] + self.allowed_ips.split()


class ActivityLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                              on_delete=models.SET_NULL)
    category = models.CharField(max_length=20)
    message = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.message

    @classmethod
    def record(cls, actor, category, message):
        return cls.objects.create(actor=actor, category=category, message=message[:200])


class EnrollmentApplication(models.Model):
    STATUSES = [("PENDING", "Pending"), ("REVIEW", "Under review"),
                ("APPROVED", "Approved"), ("REJECTED", "Rejected")]
    OPEN = ["PENDING", "REVIEW"]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="applications")
    term = models.ForeignKey(Term, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=STATUSES, default="PENDING")
    applied_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-applied_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["student", "term"],
                                               name="one_application_per_term")]

    def __str__(self):
        return f"{self.student} - {self.term}"


class LoginRecord(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    ip = models.GenericIPAddressField(null=True, blank=True)
    device = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class GeneratedReport(models.Model):
    """A saved copy, so a download shows the data as it was when generated."""
    name = models.CharField(max_length=120)
    content = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.name
