"""Forms for announcements, admin settings and the admin profile."""
import ipaddress
import os
import zipfile
from datetime import date, datetime

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from .forms import NewPasswordMixin
from .manage_forms import PersonFormMixin
from .models import AdminProfile, Announcement

User = get_user_model()
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
AUDIENCE_CHOICES = [("all", "All"), ("students", "Students"), ("faculty", "Faculty"),
                    ("staff", "Staff")]
TAB_FOR_LABEL = {"NEW": "academic", "NOTICE": "academic", "URGENT": "academic",
                 "EVENT": "events", "GENERAL": "general"}


def check_attachment(upload):
    """The file must really be what its name says."""
    if upload.size > MAX_ATTACHMENT_BYTES:
        raise forms.ValidationError("The file is larger than 10MB.")
    extension = os.path.splitext(upload.name)[1].lower()
    start = upload.read(8)
    upload.seek(0)
    good = ((extension == ".png" and start.startswith(b"\x89PNG\r\n\x1a\n"))
            or (extension in (".jpg", ".jpeg") and start.startswith(b"\xff\xd8\xff"))
            or (extension == ".pdf" and start.startswith(b"%PDF-")))
    if extension == ".docx" and start.startswith(b"PK"):
        try:
            with zipfile.ZipFile(upload) as archive:
                good = "word/document.xml" in archive.namelist()
        except zipfile.BadZipFile:
            good = False
        upload.seek(0)
    if not good:
        raise forms.ValidationError("Upload a real PNG, JPG, PDF or DOCX file.")


class AnnouncementForm(forms.ModelForm):
    audiences = forms.MultipleChoiceField(
        choices=AUDIENCE_CHOICES, widget=forms.CheckboxSelectMultiple, label="Target Audience",
        error_messages={"required": "Choose at least one audience."})
    upload = forms.FileField(required=False, label="Attachments", widget=forms.FileInput(
        attrs={"accept": ".png,.jpg,.jpeg,.pdf,.docx"}))
    remove_attachment = forms.BooleanField(required=False, label="Remove the attached file")
    schedule = forms.BooleanField(required=False, label="Schedule for Later")
    publish_date = forms.DateField(required=False, label="Publish Date",
                                   widget=forms.DateInput(attrs={"type": "date"}))
    publish_time = forms.TimeField(required=False, label="Publish Time",
                                   widget=forms.TimeInput(attrs={"type": "time"}))

    class Meta:
        model = Announcement
        fields = ["title", "label", "priority", "body"]
        labels = {"title": "Announcement Title", "label": "Category",
                  "priority": "Priority Level", "body": "Content / Body"}
        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "e.g. Midterm Exam Schedule & Room Assignments"}),
            "priority": forms.RadioSelect,
            "body": forms.Textarea(attrs={"rows": 8, "placeholder":
                    "Write your announcement content here. Include important details such as "
                    "dates, instructions, and target guidelines..."})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["label"].choices = [(x, x.title()) for x, _ in Announcement.LABELS]
        self.fields["priority"].choices = Announcement.PRIORITIES
        for name, field in self.fields.items():
            if name != "audiences":
                field.error_messages["required"] = "This field is required."
        post = self.instance
        if post.pk:
            chosen = {"all": ["all"], "students": ["students"]}.get(post.audience, [])
            if post.audience != "all":
                if post.for_faculty or (post.audience == "faculty" and not post.for_staff):
                    chosen.append("faculty")
                if post.for_staff:
                    chosen.append("staff")
            self.initial["audiences"] = chosen
            if post.published_at > timezone.now():
                local = timezone.localtime(post.published_at)
                self.initial.update(schedule=True, publish_date=local.date().isoformat(),
                                    publish_time=local.strftime("%H:%M"))
        else:
            self.initial.update(label="NOTICE", audiences=["students"])

    def clean_upload(self):
        upload = self.cleaned_data.get("upload")
        if upload:
            check_attachment(upload)
        return upload

    def clean(self):
        data = super().clean()
        self.publish_at = None
        if data.get("schedule"):
            day, at = data.get("publish_date"), data.get("publish_time")
            if not day or at is None:
                self.add_error("publish_date", "Enter both the publish date and time.")
            else:
                moment = timezone.make_aware(datetime.combine(day, at))
                if moment <= timezone.now():
                    self.add_error("publish_date", "Choose a date and time in the future.")
                else:
                    self.publish_at = moment
        return data

    def apply(self, draft, author):
        """Copy the checked values onto the announcement (not yet saved)."""
        post, data = self.instance, self.cleaned_data
        was_published = bool(post.pk) and Announcement.objects.filter(
            pk=post.pk, is_draft=False, published_at__lte=timezone.now()).exists()
        chosen = set(data["audiences"])
        post.audience = ("all" if "all" in chosen
                         else "students" if "students" in chosen else "faculty")
        post.for_faculty = bool(chosen & {"all", "faculty"})
        post.for_staff = bool(chosen & {"all", "staff"})
        post.category = TAB_FOR_LABEL[post.label]
        post.is_draft = draft
        if self.publish_at:
            post.published_at = self.publish_at
        elif not was_published:
            post.published_at = timezone.now()
        if not post.department:
            post.department = author
        if data.get("upload"):
            post.attachment = data["upload"]
            post.attachment_name = os.path.basename(data["upload"].name)[-120:]
        elif data.get("remove_attachment"):
            post.attachment = ""
            post.attachment_name = ""
        return post


class SettingsForm(NewPasswordMixin, forms.ModelForm):
    username = forms.RegexField(regex=r"^[A-Za-z0-9._-]{4,30}$", error_messages={
        "required": "Enter a username.",
        "invalid": "Use 4 to 30 letters, numbers, dots, dashes or underscores."})
    current_password = forms.CharField(required=False, strip=False)
    new_password = forms.CharField(required=False, strip=False)
    confirm_password = forms.CharField(required=False, strip=False)

    class Meta:
        model = AdminProfile
        fields = ["theme", "language", "email_alerts", "sms_alerts", "enrollment_alerts",
                  "grade_alerts", "two_factor", "auto_logout_minutes", "ip_restriction",
                  "allowed_ips"]
        widgets = {"allowed_ips": forms.Textarea(attrs={
            "rows": 3, "placeholder": "One address per line, e.g. 192.168.1.104"})}

    def __init__(self, user, address, *args, **kwargs):
        self.user, self.address = user, address
        super().__init__(*args, **kwargs)
        self.initial["username"] = user.username

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("That username is taken.")
        return username

    def clean_allowed_ips(self):
        found = self.cleaned_data["allowed_ips"].replace(",", " ").split()
        for value in found:
            try:
                ipaddress.ip_address(value)
            except ValueError:
                raise forms.ValidationError(f"{value} is not an IP address.")
        return "\n".join(found)

    def clean(self):
        data = super().clean()
        current, new = data.get("current_password"), data.get("new_password")
        changing = bool(new or data.get("confirm_password"))
        renaming = data.get("username") not in (None, self.user.username)
        if (current or changing or renaming) and not (
                current and self.user.check_password(current)):
            self.add_error("current_password", "Enter your current password correctly.")
        if changing:
            if not new:
                self.add_error("new_password", "Enter a new password.")
            else:
                self.check_new_password(data, "new_password", "confirm_password")
        if data.get("two_factor") and not self.user.email:
            self.add_error("two_factor", "Add an email address in your profile first.")
        if data.get("ip_restriction") and "allowed_ips" in data:
            allowed = ["127.0.0.1", "::1"] + data["allowed_ips"].split()
            if self.address not in allowed:
                self.add_error("allowed_ips",
                               f"Add your own address ({self.address}) or you would be locked out.")
        return data


class AdminProfileForm(PersonFormMixin, forms.ModelForm):
    email = forms.EmailField(label="Email Address")

    class Meta:
        model = AdminProfile
        fields = ["full_name", "contact_number", "department", "designation", "date_appointed",
                  "photo"]
        labels = {"full_name": "Full Name", "contact_number": "Contact Number",
                  "department": "College Department", "designation": "Official Designation",
                  "date_appointed": "Date Appointed", "photo": "Profile Photo"}
        widgets = {"date_appointed": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "photo": forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["email"] = self.instance.user.email
        self.require(["email", "full_name", "department"])

    def clean_email(self):
        email = self.cleaned_data["email"]
        if User.objects.filter(email__iexact=email, is_staff=True).exclude(
                pk=self.instance.user_id).exists():
            raise forms.ValidationError("Another administrator uses that email.")
        return email

    def clean_date_appointed(self):
        value = self.cleaned_data.get("date_appointed")
        if value and not date(1950, 1, 1) <= value <= date.today():
            raise forms.ValidationError("Enter a date that is not in the future.")
        return value
