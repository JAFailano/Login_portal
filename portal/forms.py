from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import Student
from .validators import normalize_phone

User = get_user_model()


def required(label):
    return {"required": f"Enter your {label}."}


class LoginForm(forms.Form):
    identifier = forms.CharField(max_length=150, error_messages=required("student ID or username"))
    password = forms.CharField(strip=False, error_messages=required("password"))
    remember = forms.BooleanField(required=False)

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user = None
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        identifier, password = data.get("identifier"), data.get("password")
        if identifier and password:
            student = Student.objects.filter(student_id__iexact=identifier,
                                             user__isnull=False).first()
            username = student.user.username if student else identifier
            self.user = authenticate(self.request, username=username, password=password)
            if self.user is None:
                raise forms.ValidationError(
                    "That ID or username and password do not match. Check both and try again, "
                    "or use Forgot Password.")
        return data


class NewPasswordMixin:
    def check_new_password(self, data, field, confirm):
        password = data.get(field)
        if not password:
            return
        try:
            validate_password(password)
        except forms.ValidationError as error:
            self.add_error(field, error)
        if data.get(confirm) != password:
            self.add_error(confirm, "The two passwords do not match. Type the same one twice.")


class RegisterForm(NewPasswordMixin, forms.Form):
    full_name = forms.CharField(max_length=100, error_messages=required("full name"))
    student_id = forms.CharField(max_length=20, error_messages=required("student ID"))
    email = forms.EmailField(error_messages={"required": "Enter your email address.",
                                             "invalid": "Enter an email like name@school.edu.ph."})
    username = forms.RegexField(
        regex=r"^[A-Za-z0-9._-]{4,30}$", error_messages={
            "required": "Choose a username.",
            "invalid": "Use 4 to 30 letters, numbers, dots, dashes or underscores."})
    password = forms.CharField(strip=False, error_messages={"required": "Create a password."})
    confirm = forms.CharField(strip=False, error_messages={"required": "Confirm your password."})
    agree = forms.BooleanField(error_messages={
        "required": "Tick the box to accept the Terms and Privacy Policy."})

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That username is taken. Choose another one.")
        return username

    def clean(self):
        data = super().clean()
        self.check_new_password(data, "password", "confirm")
        self.student = None
        student_id, name = data.get("student_id"), data.get("full_name")
        if student_id and name:
            student = Student.objects.filter(student_id__iexact=student_id.strip()).first()
            same_name = student and " ".join(name.split()).lower() == student.full_name.lower()
            if not same_name or student.user_id:
                self.add_error("student_id", "We could not match this student ID and name to an "
                               "unregistered record. Check both, or ask the registrar.")
            else:
                self.student = student
        email = data.get("email")
        if email and Student.objects.filter(email__iexact=email, user__isnull=False).exists():
            self.add_error("email", "That email is already used. Use another or log in.")
        return data


class SendCodeForm(forms.Form):
    identifier = forms.CharField(error_messages=required("email or student ID"))


class ResetForm(NewPasswordMixin, forms.Form):
    identifier = forms.CharField(error_messages=required("email or student ID"))
    code = forms.RegexField(regex=r"^[0-9]{6}$", error_messages={
        "required": "Enter the authentication code.", "invalid": "The code has 6 digits."})
    password = forms.CharField(strip=False, error_messages={"required": "Enter a new password."})
    confirm = forms.CharField(strip=False, error_messages={"required": "Confirm the password."})

    def clean(self):
        data = super().clean()
        self.check_new_password(data, "password", "confirm")
        return data


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ["email", "contact_number", "address", "emergency_name",
                  "emergency_relationship", "emergency_number", "emergency_address"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.required = name != "emergency_address"
            field.error_messages["required"] = "This field cannot be blank."

    def clean_email(self):
        email = self.cleaned_data["email"]
        others = Student.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if others.exists():
            raise forms.ValidationError("Another student uses that email. Enter a different one.")
        return email

    def clean_contact_number(self):
        return normalize_phone(self.cleaned_data["contact_number"])

    def clean_emergency_number(self):
        return normalize_phone(self.cleaned_data["emergency_number"])


class SettingsForm(NewPasswordMixin, forms.ModelForm):
    current_password = forms.CharField(required=False, strip=False)
    new_password = forms.CharField(required=False, strip=False)
    confirm_password = forms.CharField(required=False, strip=False)

    class Meta:
        model = Student
        fields = ["theme", "language", "email_notifications", "sms_notifications",
                  "announcement_alerts", "grade_alerts", "profile_visible", "adviser_access"]

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        current, new = data.get("current_password"), data.get("new_password")
        if current or new or data.get("confirm_password"):
            if not current or not self.user.check_password(current):
                self.add_error("current_password", "Enter your current password correctly.")
            if not new:
                self.add_error("new_password", "Enter a new password, or clear all three boxes.")
            else:
                self.check_new_password(data, "new_password", "confirm_password")
        return data
