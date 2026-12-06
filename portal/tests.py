import re
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from . import reports, services
from .docs_views import load_prompts
from .models import (AdminProfile, Announcement, ClassOffering, Enrollment, EnrollmentApplication,
                     Faculty, GeneratedReport, LoginRecord, Student, Subject, validate_grade)
from .templatetags.richtext import richtext
from .validators import PortalPasswordValidator, normalize_phone

User = get_user_model()
PRIVATE = ["dashboard", "profile", "profile_edit", "records", "subjects", "schedule", "settings"]


@override_settings(DEBUG=True)
class PortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed", stdout=StringIO())

    def john(self):
        return Student.objects.get(student_id="2025-00123")

    def log_in(self):
        self.client.force_login(self.john().user)

    def test_every_student_page_opens(self):
        self.log_in()
        for name in PRIVATE + ["announcements"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_visitors_are_sent_to_login(self):
        for name in PRIVATE + ["announcements"]:
            self.assertRedirects(self.client.get(reverse(name)), reverse("login"))

    def test_guest_sees_only_announcements(self):
        self.client.post(reverse("guest"))
        self.assertEqual(self.client.get(reverse("announcements")).status_code, 200)
        self.assertRedirects(self.client.get(reverse("records")), reverse("login"))

    def test_login_with_student_id(self):
        response = self.client.post(reverse("login"),
                                    {"identifier": "2025-00123", "password": "Student@123"})
        self.assertRedirects(response, reverse("dashboard"))

    def test_wrong_password_stays_on_login(self):
        response = self.client.post(reverse("login"),
                                    {"identifier": "2025-00123", "password": "nope"})
        self.assertContains(response, "do not match")

    def test_gwa_matches_the_grade_sheet(self):
        rows = services.enrollments_for(self.john(), services.current_term())
        self.assertEqual(services.gwa(rows), Decimal("1.46"))
        self.assertEqual(services.gwa(services.enrollments_for(self.john())), Decimal("1.52"))
        self.assertTrue(services.is_deans_list(rows))

    def test_bad_term_filter_does_not_crash(self):
        self.log_in()
        response = self.client.get(reverse("records"), {"year": "abc", "semester": "9"})
        self.assertEqual(response.status_code, 200)

    def test_registration_needs_a_matching_record(self):
        data = {"full_name": "Wrong Name", "student_id": "2026-00045", "email": "jose@x.ph",
                "username": "jose.rizal", "password": "Strong#123", "confirm": "Strong#123",
                "agree": "on"}
        self.client.post(reverse("register"), data)
        self.assertFalse(User.objects.filter(username="jose.rizal").exists())
        data["full_name"] = "Jose Rizal"
        self.assertRedirects(self.client.post(reverse("register"), data), reverse("login"))
        self.assertTrue(Student.objects.get(student_id="2026-00045").user)

    def test_password_reset_with_code(self):
        self.client.post(reverse("reset"), {"identifier": "2025-00123", "action": "send"})
        code = re.search(r"[0-9]{6}", mail.outbox[0].body).group()
        data = {"identifier": "2025-00123", "code": code, "password": "Changed#123",
                "confirm": "Changed#123", "action": "reset"}
        self.assertRedirects(self.client.post(reverse("reset"), data), reverse("login"))
        self.assertTrue(User.objects.get(username="john.delacruz2025").check_password("Changed#123"))
        # A code works only once.
        self.assertContains(self.client.post(reverse("reset"), data), "wrong or expired")

    def test_invalid_profile_edit_changes_nothing(self):
        self.log_in()
        data = {"email": "john.delacruz@failano.edu.ph", "contact_number": "123",
                "address": "New", "emergency_name": "M", "emergency_relationship": "Mother",
                "emergency_number": "09187654321"}
        self.assertContains(self.client.post(reverse("profile_edit"), data), "Nothing was saved")
        self.assertNotEqual(self.john().address, "New")
        data["contact_number"] = "09170000000"
        self.client.post(reverse("profile_edit"), data)
        self.assertEqual(self.john().contact_number, "+63 917 000 0000")

    def test_wrong_current_password_saves_no_settings(self):
        self.log_in()
        self.client.post(reverse("settings"), {
            "theme": "dark", "language": "en-ph", "current_password": "wrong",
            "new_password": "Another#123", "confirm_password": "Another#123"})
        self.assertEqual(self.john().theme, "light")

    def test_validators(self):
        PortalPasswordValidator().validate("Abcdef1!")
        for bad in ["short1!", "alllower1!", "NoNumber!", "NoSpecial1"]:
            with self.assertRaises(ValidationError):
                PortalPasswordValidator().validate(bad)
        self.assertEqual(normalize_phone("09123456789"), "+63 912 345 6789")
        with self.assertRaises(ValidationError):
            validate_grade(Decimal("4.00"))


@override_settings(DEBUG=True)
class AdminTests(TestCase):
    PAGES = ["manage_dashboard", "manage_students", "manage_student_add", "manage_faculty",
             "manage_faculty_add", "manage_courses", "manage_course_add"]

    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed", stdout=StringIO())

    def log_in(self):
        self.client.force_login(User.objects.get(username="admin"))

    def student_data(self, **changes):
        data = {"student_id": "2026-90001",
                "full_name": "Gabriela Silang", "email": "gabriela@failano.edu.ph",
                "year_level": "2", "section": "BSIT-2A", "contact_number": "09171234567",
                "date_of_birth": "2005-03-19", "gender": "Female", "emergency_name": "Ana Silang",
                "emergency_relationship": "Mother", "emergency_number": "09181234567",
                "address": "Vigan, Ilocos Sur", "program": "Bachelor of Science in Information Technology",
                "curriculum": "BSIT Revised Curriculum 2024", "academic_status": "Regular",
                "enrollment_status": "ACTIVE"}
        data.update(changes)
        return data

    def test_every_admin_page_opens(self):
        self.log_in()
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for name, model in [("manage_student_edit", Student), ("manage_faculty_edit", Faculty),
                            ("manage_course_edit", Subject)]:
            url = reverse(name, args=[model.objects.first().pk])
            self.assertEqual(self.client.get(url).status_code, 200, name)

    def test_students_and_visitors_are_kept_out(self):
        for name in self.PAGES:
            self.assertRedirects(self.client.get(reverse(name)), reverse("manage_login"))
        self.client.force_login(Student.objects.get(student_id="2025-00123").user)
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_admin_login_rejects_student_accounts(self):
        response = self.client.post(reverse("manage_login"), {
            "identifier": "john.delacruz2025", "password": "Student@123"})
        self.assertContains(response, "do not match")
        response = self.client.post(reverse("manage_login"), {
            "identifier": "ADM-2025-001", "password": "Admin@123"})
        self.assertRedirects(response, reverse("manage_dashboard"))

    def test_admin_reset_link(self):
        self.client.post(reverse("manage_forgot"), {"identifier": "ADM-2025-001"})
        link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
        page = self.client.get(link, follow=True)
        self.client.post(page.redirect_chain[-1][0], {
            "new_password1": "Changed#123", "new_password2": "Changed#123"})
        self.assertTrue(User.objects.get(username="admin").check_password("Changed#123"))

    def test_adding_a_student_once(self):
        self.log_in()
        before = Student.objects.count()
        self.client.post(reverse("manage_student_add"), self.student_data(contact_number="12"))
        self.assertEqual(Student.objects.count(), before)
        self.client.post(reverse("manage_student_add"), self.student_data())
        self.client.post(reverse("manage_student_add"), self.student_data())  # a retry
        self.assertEqual(Student.objects.count(), before + 1)

    def test_typed_student_id_is_kept_and_cannot_repeat(self):
        self.log_in()
        self.client.post(reverse("manage_student_add"), self.student_data(student_id="2024-12345"))
        self.assertTrue(Student.objects.filter(student_id="2024-12345").exists())
        response = self.client.post(reverse("manage_student_add"),
                                    self.student_data(student_id="2025-00123"))
        self.assertContains(response, "already used")

    def test_photo_must_be_a_picture(self):
        self.log_in()
        fake = SimpleUploadedFile("photo.png", b"not a picture", content_type="image/png")
        response = self.client.post(reverse("manage_student_add"), self.student_data(photo=fake))
        self.assertContains(response, "Upload a JPG or PNG picture")

    def test_prerequisite_loop_is_refused(self):
        self.log_in()
        needed = Subject.objects.get(code="IT121")
        main = Subject.objects.get(code="IT221")
        response = self.client.post(reverse("manage_course_edit", args=[needed.pk]), {
            "code": "IT121", "title": needed.title, "units": 3, "year_level": 1, "semester": 1,
            "prerequisites": [main.pk], "is_active": "on"})
        self.assertContains(response, "form a loop")


@override_settings(DEBUG=True)
class EnrollmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed", stdout=StringIO())

    def log_in(self):
        self.client.force_login(User.objects.get(username="admin"))

    def offering(self, code="IT221"):
        return ClassOffering.objects.get(subject__code=code, section="BSIT-2A")

    def test_pages_open(self):
        self.log_in()
        for url in [reverse("manage_enrollment"), reverse("manage_classes"),
                    reverse("manage_class_add"), reverse("manage_class", args=[self.offering().pk]),
                    reverse("manage_class_edit", args=[self.offering().pk])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_students_cannot_decide_applications(self):
        self.client.force_login(Student.objects.get(student_id="2025-00123").user)
        pk = EnrollmentApplication.objects.first().pk
        response = self.client.post(reverse("manage_decide", args=[pk]), {"action": "approve"})
        self.assertEqual(response.status_code, 403)

    def test_approval_enrolls_once_and_respects_prerequisites(self):
        self.log_in()
        application = EnrollmentApplication.objects.get(student__student_id="2025-00411")
        url = reverse("manage_decide", args=[application.pk])
        self.client.post(url, {"action": "approve"})
        self.client.post(url, {"action": "approve"})  # a retry
        codes = set(Enrollment.objects.filter(student=application.student)
                    .values_list("offering__subject__code", flat=True))
        self.assertEqual(codes, {"IT223", "MATH102"})

    def test_a_bad_grade_saves_nothing(self):
        self.log_in()
        offering = self.offering()
        rows = list(Enrollment.objects.filter(offering=offering).order_by("pk"))
        data = {"action": "grades"}
        for row in rows:
            data[f"midterm_{row.pk}"] = "2.00"
            data[f"final_{row.pk}"] = "2.00"
        data[f"final_{rows[-1].pk}"] = "4.00"
        url = reverse("manage_class", args=[offering.pk])
        self.assertContains(self.client.post(url, data), "No grades were saved")
        rows[0].refresh_from_db()
        self.assertNotEqual(str(rows[0].final), "2.00")
        data[f"final_{rows[-1].pk}"] = "2.00"
        self.client.post(url, data)
        rows[0].refresh_from_db()
        self.assertEqual(str(rows[0].final), "2.00")

    def test_overlapping_meeting_is_refused(self):
        self.log_in()
        offering = self.offering("IT222")
        before = offering.meetings.count()
        response = self.client.post(reverse("manage_class", args=[offering.pk]), {
            "action": "meeting", "day": 0, "start": "08:30", "end": "09:00",
            "room": "Spare Room", "building": ""})
        self.assertContains(response, "already booked")
        self.assertEqual(offering.meetings.count(), before)

    def test_student_applies_once(self):
        student = Student.objects.get(student_id="2026-00045")
        student.user = User.objects.create_user("jose.test", "j@x.ph", "Strong#123")
        student.save()
        self.client.force_login(student.user)
        self.client.post(reverse("apply_enrollment"))
        self.client.post(reverse("apply_enrollment"))
        self.assertEqual(student.applications.count(), 1)

    def test_instructor_of_a_disabled_subject_can_still_change(self):
        self.log_in()
        offering = self.offering()
        offering.subject.is_active = False
        offering.subject.save()
        response = self.client.post(reverse("manage_class_edit", args=[offering.pk]),
                                    {"instructor": offering.instructor_id})
        self.assertRedirects(response, reverse("manage_class", args=[offering.pk]))

    def test_applicants_only_seed_recreates_nothing_else(self):
        offering = self.offering()
        offering.meetings.all().delete()
        call_command("seed", applicants=True, stdout=StringIO())
        self.assertEqual(offering.meetings.count(), 0)


@override_settings(DEBUG=True)
class SystemTests(TestCase):
    PAGES = ["manage_announcements", "manage_post_add", "manage_reports", "manage_settings",
             "manage_profile", "manage_profile_edit"]

    @classmethod
    def setUpTestData(cls):
        with override_settings(DEBUG=True):
            call_command("seed", stdout=StringIO())

    def admin(self):
        return User.objects.get(username="admin")

    def log_in(self):
        self.client.force_login(self.admin())

    def post_data(self, **changes):
        data = {"title": "Test notice", "label": "NOTICE", "priority": "MEDIUM",
                "audiences": ["students"], "body": "Hello", "intent": "publish"}
        data.update(changes)
        return data

    def settings_data(self, **changes):
        data = {"username": "admin", "theme": "light", "language": "en-ph",
                "auto_logout_minutes": 30}
        data.update(changes)
        return data

    def test_pages_open_for_admins_only(self):
        self.client.force_login(Student.objects.get(student_id="2025-00123").user)
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.log_in()
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        pk = Announcement.objects.first().pk
        for name in ["manage_post_edit", "manage_post_delete"]:
            self.assertEqual(self.client.get(reverse(name, args=[pk])).status_code, 200, name)

    def test_drafts_and_scheduled_posts_stay_hidden(self):
        self.log_in()
        self.client.post(reverse("manage_post_add"), self.post_data(title="A draft",
                                                                    intent="draft"))
        self.client.post(reverse("manage_post_add"), self.post_data(
            title="Later", schedule="on", publish_date="2099-01-01", publish_time="09:00"))
        self.client.post(reverse("manage_post_add"), self.post_data(title="Now"))
        shown = set(Announcement.visible().values_list("title", flat=True))
        self.assertIn("Now", shown)
        self.assertNotIn("A draft", shown)
        self.assertNotIn("Later", shown)
        self.assertEqual(Announcement.objects.get(title="Later").status, "SCHEDULED")

    def test_wrong_attachment_type_saves_nothing(self):
        self.log_in()
        fake = SimpleUploadedFile("notes.pdf", b"this is not a pdf")
        response = self.client.post(reverse("manage_post_add"), self.post_data(upload=fake))
        self.assertContains(response, "Upload a real PNG, JPG, PDF or DOCX file")
        self.assertFalse(Announcement.objects.filter(title="Test notice").exists())

    def test_typed_html_is_not_run(self):
        html = richtext("<script>alert(1)</script> **bold**")
        self.assertNotIn("<script>", html)
        self.assertIn("<b>bold</b>", html)

    def test_every_report_generates(self):
        self.log_in()
        for key, _, _ in reports.REPORTS:
            self.client.post(reverse("manage_reports"), {"report": key})
        self.assertEqual(GeneratedReport.objects.count(), len(reports.REPORTS))
        pk = GeneratedReport.objects.first().pk
        response = self.client.get(reverse("manage_report", args=[pk]))
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(reports.safe("=1+1"), "'=1+1")

    def test_username_change_needs_the_password(self):
        self.log_in()
        self.client.post(reverse("manage_settings"), self.settings_data(username="newadmin"))
        self.assertTrue(User.objects.filter(username="admin").exists())

    def test_two_factor_login(self):
        AdminProfile.objects.filter(user=self.admin()).update(two_factor=True)
        response = self.client.post(reverse("manage_login"), {
            "identifier": "admin", "password": "Admin@123"})
        self.assertRedirects(response, reverse("manage_verify"))
        self.assertEqual(self.client.get(reverse("manage_dashboard")).status_code, 302)
        code = re.search(r"[0-9]{6}", mail.outbox[-1].body).group()
        response = self.client.post(reverse("manage_verify"), {"code": code})
        self.assertRedirects(response, reverse("manage_dashboard"))
        self.assertTrue(LoginRecord.objects.filter(user=self.admin()).exists())

    def test_idle_admin_is_logged_out(self):
        self.log_in()
        self.client.get(reverse("manage_dashboard"))
        session = self.client.session
        session["last_seen"] -= 31 * 60
        session.save()
        self.assertRedirects(self.client.get(reverse("manage_dashboard")),
                             reverse("manage_login"))

    def test_ip_restriction_never_blocks_this_computer(self):
        profile = AdminProfile.objects.get(user=self.admin())
        profile.ip_restriction = True
        self.assertTrue(profile.allows_ip("127.0.0.1"))
        self.assertFalse(profile.allows_ip("203.0.113.9"))

    def test_student_page_does_not_log_in_admins(self):
        response = self.client.post(reverse("login"),
                                    {"identifier": "admin", "password": "Admin@123"})
        self.assertRedirects(response, reverse("manage_login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class BootstrapAdminTests(TestCase):
    ENV = {"BOOTSTRAP_ADMIN_USERNAME": "bossadmin", "BOOTSTRAP_ADMIN_ID": "ADM-BOSS-01",
          "BOOTSTRAP_ADMIN_PASSWORD": "Bootstrap#123"}

    def run_command(self):
        out = StringIO()
        call_command("bootstrap_admin", stdout=out)
        return out.getvalue()

    @mock.patch.dict("os.environ", {}, clear=True)
    def test_does_nothing_when_env_vars_are_unset(self):
        before_users, before_profiles = User.objects.count(), AdminProfile.objects.count()
        output = self.run_command()
        self.assertEqual(User.objects.count(), before_users)
        self.assertEqual(AdminProfile.objects.count(), before_profiles)
        self.assertIn("skipping", output)

    @mock.patch.dict("os.environ", ENV)
    def test_first_run_creates_a_working_admin(self):
        self.run_command()
        user = User.objects.get(username="bossadmin")
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("Bootstrap#123"))
        profile = AdminProfile.objects.get(user=user)
        self.assertEqual(profile.admin_id, "ADM-BOSS-01")

    @mock.patch.dict("os.environ", ENV)
    def test_second_run_does_not_duplicate(self):
        self.run_command()
        self.run_command()
        self.assertEqual(User.objects.filter(username="bossadmin").count(), 1)
        self.assertEqual(AdminProfile.objects.filter(admin_id="ADM-BOSS-01").count(), 1)

    @mock.patch.dict("os.environ", ENV)
    def test_rerun_with_a_new_password_updates_login(self):
        self.run_command()
        with mock.patch.dict("os.environ", {"BOOTSTRAP_ADMIN_PASSWORD": "Second#456"}):
            self.run_command()
        user = User.objects.get(username="bossadmin")
        self.assertFalse(user.check_password("Bootstrap#123"))
        self.assertTrue(user.check_password("Second#456"))

    @mock.patch.dict("os.environ", ENV)
    def test_refuses_to_overwrite_a_non_admin_account(self):
        student = User.objects.create_user("bossadmin", password="Whatever#123")
        output = self.run_command()
        self.assertIn("not an admin account", output)
        self.assertFalse(AdminProfile.objects.filter(admin_id="ADM-BOSS-01").exists())
        student.refresh_from_db()
        self.assertFalse(student.is_staff)
        self.assertTrue(student.check_password("Whatever#123"))

    @mock.patch.dict("os.environ", ENV)
    def test_weak_password_is_refused_and_creates_nothing(self):
        before_users, before_profiles = User.objects.count(), AdminProfile.objects.count()
        with mock.patch.dict("os.environ", {"BOOTSTRAP_ADMIN_PASSWORD": "weak"}):
            output = self.run_command()
        self.assertIn("does not meet requirements", output)
        self.assertEqual(User.objects.count(), before_users)
        self.assertEqual(AdminProfile.objects.count(), before_profiles)
        self.assertNotIn("weak", output)

    @mock.patch.dict("os.environ", ENV)
    def test_admin_id_mismatch_on_update_is_refused(self):
        self.run_command()
        with mock.patch.dict("os.environ", {"BOOTSTRAP_ADMIN_ID": "ADM-OTHER-02"}):
            output = self.run_command()
        self.assertIn("admin_id mismatch", output)
        profile = AdminProfile.objects.get(user__username="bossadmin")
        self.assertEqual(profile.admin_id, "ADM-BOSS-01")

    @mock.patch.dict("os.environ", ENV)
    def test_admin_id_already_used_by_another_account_is_refused_on_create(self):
        other = User.objects.create_user("otheradmin", is_staff=True, password="Other#123")
        AdminProfile.objects.create(user=other, admin_id="ADM-BOSS-01", full_name="Other Admin")
        output = self.run_command()
        self.assertIn("already used by a different account", output)
        self.assertFalse(User.objects.filter(username="bossadmin").exists())

    @mock.patch.dict("os.environ", ENV)
    def test_the_password_is_never_printed(self):
        output = self.run_command()
        self.assertNotIn("Bootstrap#123", output)
        User.objects.get(username="bossadmin").delete()
        with mock.patch.dict("os.environ", {"BOOTSTRAP_ADMIN_PASSWORD": "weak"}):
            weak_output = self.run_command()
        self.assertNotIn("weak", weak_output)
        User.objects.create_user("bossadmin", password="Whatever#123")
        refusal_output = self.run_command()
        self.assertNotIn("Bootstrap#123", refusal_output)


class DocumentationTests(TestCase):
    def test_the_four_sections_open_without_login(self):
        for name in ["about", "about_functions", "about_scope", "about_prompts"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_prompts_keep_their_wording(self):
        prompts = load_prompts()
        self.assertEqual([p["number"] for p in prompts],
                         [str(n) for n in range(1, len(prompts) + 1)])
        self.assertIn("python and django", prompts[1]["text"])
        self.assertIn("using  python", prompts[1]["text"])  # the double space is kept
