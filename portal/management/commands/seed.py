"""Load the sample data shown in the Figma design. Safe to run more than once."""
from datetime import date, datetime, time
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from portal.models import (AdminProfile, Announcement, ClassOffering, Enrollment,
                           EnrollmentApplication, Faculty, Meeting, Student, Subject, Term)

User = get_user_model()
STUDENT_PASSWORD = "Student@123"
ADMIN_PASSWORD = "Admin@123"

# code, title, instructor, days, start, end, room, building, midterm, final
CLASSES = [
    ("IT221", "Information Management", "Prof. Dennis Reynolds", [0, 2], "08:00", "09:30",
     "IT Computer Lab 2", "Academic Hall", "1.25", "1.25"),
    ("IT222", "Web Development", "Prof. Emily Okonkwo", [0, 2], "10:00", "11:30",
     "IT Computer Lab 1", "Academic Hall", "1.50", "1.45"),
    ("IT223", "Computer Networks", "Prof. Michael Torres", [1, 3], "13:00", "14:30",
     "Lecture Room 304", "CIT Bldg", "1.75", "1.50"),
    ("IT224", "Systems Analysis & Design", "Dr. Emily Okonkwo", [1, 3], "15:00", "16:30",
     "Lecture Room 402", "CIT Bldg", "1.50", "1.50"),
    ("IT225", "Quantitative Methods in IT", "Prof. Sarah Smith", [4], "08:00", "11:00",
     "Lecture Room 102", "CIT Bldg", "2.00", "1.75"),
    ("MATH102", "Discrete Mathematics", "Prof. Alex Dunphy", [4], "13:00", "16:00",
     "Lecture Room 204", "Academic Hall", "1.25", "1.30"),
]

# title, label, category, department, day in May 2026, text
POSTS = [
    ("BSIT Pre-Enrollment Schedule AY 2026-2027", "NEW", "academic", "Office of the Registrar", 15,
     "Pre-enrollment for the first semester of Academic Year 2026-2027 starts on May 20, 2026. "
     "Settle any outstanding balances or library holds before then. Online portals open at 8:00 AM."),
    ("Mandatory Capstone Preparation Assembly", "NOTICE", "academic",
     "BSIT Faculty Department Office", 14,
     "All second-year BSIT students must attend the capstone project briefing and group selection "
     "assembly. Topics include proposal defense rules, testing standards and adviser matching."),
    ("Failano University IT Week 2026", "EVENT", "events",
     "College of Information Technology Council", 13,
     "Join our annual IT Week: Innovation Pitching Finals, Department Hackathon, Programming "
     "League and guest seminars from Southeast Asian tech founders."),
    ("Learning Resource Center & Library Hours Update", "GENERAL", "general",
     "LRC Administration Office", 10,
     "The University Main Library and IT Lab 3 will stay open until 9:00 PM on weekdays starting "
     "next week. Weekend schedules do not change."),
    ("First Semester Capstone Defense Schedules", "NOTICE", "academic",
     "Capstone Review Committee", 8,
     "Timeslots for the capstone proposal defenses are posted. Check your room and arrive 30 "
     "minutes early with a working prototype."),
    ("Academic Scholarship Application Deadline", "URGENT", "academic",
     "University Scholarship Foundation", 5,
     "Applications for AY 2026-2027 athletic and academic scholarships close soon. Submit your "
     "portfolio, certificates and endorsement letters by Friday."),
]


class Command(BaseCommand):
    help = "Load sample data and test accounts (development only)."

    def add_arguments(self, parser):
        parser.add_argument("--profile", action="store_true",
                            help="Fill in only the blank sample admin profile details.")
        parser.add_argument("--applicants", action="store_true",
                            help="Add only the sample enrollment applicants.")

    def add_profile_details(self):
        """Fill only the profile boxes that are still blank."""
        profile = AdminProfile.objects.filter(admin_id="ADM-2025-001").first()
        if not profile:
            return
        for name, value in [("contact_number", "+63 917 123 4567"),
                            ("designation", "Department Head / Portal Chief"),
                            ("date_appointed", date(2020, 6, 15))]:
            if not getattr(profile, name):
                setattr(profile, name, value)
        profile.save()

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Sample accounts are only created when DEBUG is on.")
        if options["profile"]:
            self.add_profile_details()
            self.stdout.write(self.style.SUCCESS("Admin profile ready."))
            return
        if options["applicants"]:
            self.sample_applicants()
            self.stdout.write(self.style.SUCCESS("Sample applicants ready."))
            return

        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@failano.edu.ph", ADMIN_PASSWORD)

        john = self.student(
            "2025-00123", "John Dela Cruz", "john.delacruz2025", "john.delacruz@failano.edu.ph",
            contact_number="+63 912 345 6789", date_of_birth=date(2005, 10, 12), gender="Male",
            address="456 Innovation Blvd, Barangay Tech, Pasig City, Philippines",
            emergency_name="Maria Dela Cruz", emergency_relationship="Mother",
            emergency_number="+63 918 765 4321",
            emergency_address="Same as student's permanent address", avatar="avatar-john.png",
            announcements_seen_at=self.when(2026, 5, 12))
        maria = self.student("2025-00155", "Maria Clara Santos", "maria.santos2025",
                             "maria.santos.student@failano.edu.ph", gender="Female")
        # Unregistered record, for testing the Create Account screen.
        Student.objects.get_or_create(student_id="2026-00045", defaults={
            "full_name": "Jose Rizal", "year_level": 2, "section": "BSIT-2A"})

        current = self.term(2025, 2, True)
        earlier = [self.term(2025, 1, False), self.term(2024, 2, False)]

        for number, row in enumerate(CLASSES, start=1):
            code, title, teacher, days, start, end, room, building, mid, final = row
            faculty, _ = Faculty.objects.get_or_create(
                name=teacher, defaults={"faculty_id": f"FAC-{number:03d}"})
            subject, _ = Subject.objects.get_or_create(
                code=code, defaults={"title": title, "year_level": 2, "semester": 2})
            offering, created = ClassOffering.objects.get_or_create(
                term=current, subject=subject, section="BSIT-2A",
                defaults={"instructor": faculty})
            if not created:
                continue
            for day in days:
                Meeting.objects.get_or_create(
                    offering=offering, day=day, start=time.fromisoformat(start),
                    defaults={"end": time.fromisoformat(end), "room": room, "building": building})
            self.enroll(john, offering, mid, final)
            self.enroll(maria, offering, "1.75", "1.75")

        past_grades = ["1.50", "1.75", "1.50", "1.50", "1.75", "1.30"]
        for term_number, term in enumerate(earlier, start=1):
            for number, grade in enumerate(past_grades, start=1):
                subject, _ = Subject.objects.get_or_create(
                    code=f"GE{term_number}0{number}",
                    defaults={"title": f"Sample Course {term_number}-{number}"})
                offering, created = ClassOffering.objects.get_or_create(
                    term=term, subject=subject, section="BSIT-2A",
                    defaults={"instructor": Faculty.objects.first()})
                if created:
                    self.enroll(john, offering, grade, grade)

        for title, label, category, department, day, body in POSTS:
            Announcement.objects.get_or_create(title=title, defaults={
                "label": label, "category": category, "department": department, "body": body,
                "published_at": self.when(2026, 5, day)})
        for number in range(1, 19):
            Announcement.objects.get_or_create(title=f"Sample archived notice {number}", defaults={
                "label": "GENERAL", "category": "general", "department": "BSIT Department",
                "body": "Sample text used to demonstrate paging.",
                "published_at": self.when(2026, 4, number)})

        self.admin_data()
        self.sample_applicants()
        self.add_profile_details()

        self.stdout.write(self.style.SUCCESS(
            f"Sample data ready.\n  Students: john.delacruz2025 / maria.santos2025, "
            f"password {STUDENT_PASSWORD}\n  Admin: admin, password {ADMIN_PASSWORD}\n"
            "  Registration test: Jose Rizal, ID 2026-00045"))

    def admin_data(self):
        """Extra records shown on the admin screens."""
        admin = User.objects.get(username="admin")
        if not AdminProfile.objects.filter(user=admin).exists():
            AdminProfile.objects.create(user=admin, admin_id="ADM-2025-001",
                                        full_name="Dr. Maria Santos")
        for student_id, name, year, section, status in [
                ("2024-00204", "Juan Ponce Enrile", 3, "BSIT-3B", "LOA"),
                ("2025-00312", "Leonor Rivera", 2, "BSIT-2B", "ACTIVE"),
                ("2023-00102", "Andres Bonifacio", 4, "BSIT-4A", "INACTIVE")]:
            Student.objects.get_or_create(student_id=student_id, defaults={
                "full_name": name, "year_level": year, "section": section,
                "enrollment_status": status})
        for name, faculty_id, position, status in [
                ("Prof. Dennis Reynolds", "FAC-2021-02", "Assoc. Professor", "ACTIVE"),
                ("Prof. Emily Okonkwo", "FAC-2018-09", "Instructor II", "ACTIVE"),
                ("Prof. Michael Torres", "FAC-2020-11", "Asst. Professor", "ACTIVE"),
                ("Prof. Sarah Smith", "FAC-2015-01", "Professor", "ACTIVE"),
                ("Prof. Alex Dunphy", "FAC-2022-04", "Instructor I", "LEAVE")]:
            Faculty.objects.filter(name=name, position="").update(
                faculty_id=faculty_id, position=position, status=status,
                department="Information Technology")
        for code, needed, title in [
                ("IT221", "IT121", "Information Management I"),
                ("IT222", "IT122", "Basic Web Development"),
                ("IT224", "IT211", "Object Oriented Programming"),
                ("IT225", "MATH101", "College Algebra")]:
            required, _ = Subject.objects.get_or_create(code=needed, defaults={"title": title})
            subject = Subject.objects.get(code=code)
            if not subject.prerequisites.exists():
                subject.prerequisites.add(required)

    def sample_applicants(self):
        term = Term.objects.filter(is_current=True).first()
        for student_id, name, status in [("2025-00411", "Gregorio Del Pilar", "PENDING"),
                                         ("2025-00435", "Melchora Aquino", "PENDING"),
                                         ("2025-00402", "Gabriela Silang", "REVIEW")]:
            student, _ = Student.objects.get_or_create(student_id=student_id, defaults={
                "full_name": name, "year_level": 2, "section": "BSIT-2A"})
            if term and not student.applications.exists() and not student.enrollments.exists():
                EnrollmentApplication.objects.create(student=student, term=term, status=status)

    def when(self, year, month, day):
        return timezone.make_aware(datetime(year, month, day, 9, 0))

    def term(self, year, semester, is_current):
        term, _ = Term.objects.get_or_create(start_year=year, semester=semester,
                                             defaults={"is_current": is_current})
        return term

    def student(self, student_id, name, username, email, **extra):
        student, _ = Student.objects.get_or_create(student_id=student_id, defaults={
            "full_name": name, "email": email, "year_level": 2, "section": "BSIT-2A", **extra})
        if not student.user:
            user = User.objects.filter(username=username).first() or User.objects.create_user(
                username, email, STUDENT_PASSWORD)
            student.user = user
            student.save(update_fields=["user"])
        return student

    def enroll(self, student, offering, midterm, final):
        Enrollment.objects.get_or_create(student=student, offering=offering, defaults={
            "midterm": Decimal(midterm), "final": Decimal(final)})
