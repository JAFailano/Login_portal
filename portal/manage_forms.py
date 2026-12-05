"""Forms used by the admin screens."""
import re
from datetime import date

from django import forms
from django.contrib.auth import get_user_model

from .models import Faculty, Student, Subject
from .validators import normalize_phone

User = get_user_model()
MAX_PHOTO_BYTES = 5 * 1024 * 1024
SECTIONS = [f"BSIT-{year}{letter}" for year in range(1, 5) for letter in "ABC"]


def date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def hint(text):
    return forms.TextInput(attrs={"placeholder": text})


class PersonFormMixin:
    """Checks shared by the student and faculty forms."""

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if not photo or not hasattr(photo, "content_type"):
            return photo  # nothing new was uploaded
        if photo.size > MAX_PHOTO_BYTES:
            raise forms.ValidationError("The photo is larger than 5MB. Choose a smaller one.")
        start = photo.read(8)
        photo.seek(0)
        is_jpg = start.startswith(b"\xff\xd8\xff")
        is_png = start.startswith(b"\x89PNG\r\n\x1a\n")
        if not (is_jpg or is_png) or not photo.name.lower().endswith((".jpg", ".jpeg", ".png")):
            raise forms.ValidationError("Upload a JPG or PNG picture.")
        return photo

    def clean_date_of_birth(self):
        born = self.cleaned_data.get("date_of_birth")
        if born and not date(1900, 1, 1) <= born < date.today():
            raise forms.ValidationError("Enter a real date of birth in the past.")
        return born

    def clean_contact_number(self):
        value = self.cleaned_data.get("contact_number")
        return normalize_phone(value) if value else value

    def require(self, names):
        for name in names:
            self.fields[name].required = True
        for field in self.fields.values():
            field.error_messages["required"] = "This field is required."


class StudentForm(PersonFormMixin, forms.ModelForm):
    section = forms.ChoiceField()

    class Meta:
        model = Student
        fields = ["full_name", "email", "year_level", "section", "contact_number",
                  "date_of_birth", "gender", "emergency_name", "emergency_relationship",
                  "emergency_number", "address", "program", "curriculum", "academic_status",
                  "enrollment_status", "photo"]
        labels = {"full_name": "Full Name", "email": "Email Address", "year_level": "Year Level",
                  "contact_number": "Contact Number", "date_of_birth": "Date of Birth",
                  "emergency_name": "Guardian Name", "emergency_number": "Guardian Contact",
                  "emergency_relationship": "Guardian Relationship",
                  "address": "Complete Address", "academic_status": "Academic Status",
                  "enrollment_status": "Enrollment Status", "photo": "Student Image"}
        widgets = {"full_name": hint("Enter full name"), "email": forms.EmailInput(
                       attrs={"placeholder": "name@failano.edu.ph"}),
                   "contact_number": hint("09XXXXXXXXX"), "date_of_birth": date_input(),
                   "emergency_name": hint("Full Guardian Name"),
                   "emergency_number": hint("09XXXXXXXXX"),
                   "address": hint("Barangay, City, Province"), "photo": forms.FileInput(
                       attrs={"accept": ".jpg,.jpeg,.png"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        sections = sorted(set(SECTIONS) | ({self.instance.section} - {""}))
        self.fields["section"].choices = [("", "Select Section")] + [(s, s) for s in sections]
        self.fields["year_level"].choices = [("", "Select Year Level")] + [
            (i, f"Year {i}") for i in range(1, 5)]
        if not self.instance.pk:
            self.initial["year_level"] = ""
            # The ID can be typed only when adding. It never changes afterwards.
            self.fields["student_id"] = forms.CharField(
                max_length=20, label="Student ID", widget=hint("e.g. 2026-00046"))
            self.order_fields(["student_id"])
            self.require(["student_id"])
        self.require(["email", "contact_number", "date_of_birth", "gender", "emergency_name",
                      "emergency_relationship", "emergency_number", "address"])

    def clean_student_id(self):
        value = self.cleaned_data["student_id"].strip()
        if not re.fullmatch(r"[0-9]{4}-[0-9]{4,6}", value):
            raise forms.ValidationError("Use the year, a dash, then 4 to 6 numbers: 2026-00046.")
        if Student.objects.filter(student_id__iexact=value).exists():
            raise forms.ValidationError("That Student ID is already used. Enter another one.")
        return value

    def clean_emergency_number(self):
        return normalize_phone(self.cleaned_data["emergency_number"])

    def clean_full_name(self):
        return " ".join(self.cleaned_data["full_name"].split())

    def clean_email(self):
        email = self.cleaned_data["email"]
        if Student.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another student already uses that email.")
        return email

    def clean(self):
        data = super().clean()
        name, born = data.get("full_name"), data.get("date_of_birth")
        if name and born and Student.objects.filter(
                full_name__iexact=name, date_of_birth=born).exclude(pk=self.instance.pk).exists():
            self.add_error("full_name", "A student with this name and birth date already exists.")
        return data


class FacultyForm(PersonFormMixin, forms.ModelForm):
    class Meta:
        model = Faculty
        fields = ["name", "email", "position", "department", "contact_number", "date_of_birth",
                  "gender", "status", "load", "address", "photo"]
        labels = {"name": "Full Name", "email": "Email Address", "position": "Position / Rank",
                  "contact_number": "Contact Number", "date_of_birth": "Date of Birth",
                  "load": "Subject Load Allocation", "address": "Home Address",
                  "photo": "Faculty Image"}
        widgets = {"name": hint("e.g. Dr. Jane Doe"), "email": forms.EmailInput(
                       attrs={"placeholder": "jane.doe@failano.edu.ph"}),
                   "contact_number": hint("09XXXXXXXXX"), "date_of_birth": date_input(),
                   "address": hint("House No., Street, Barangay, City, Province"),
                   "load": forms.CheckboxSelectMultiple,
                   "photo": forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["load"].queryset = Subject.objects.filter(is_active=True)
        self.require(["email", "position", "department", "contact_number", "date_of_birth",
                      "gender", "address"])

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_email(self):
        email = self.cleaned_data["email"]
        if Faculty.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another faculty member already uses that email.")
        return email


class CourseForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ["code", "title", "units", "year_level", "semester", "prerequisites", "is_active"]
        labels = {"code": "Course / Subject Code", "title": "Subject Description / Title",
                  "units": "Units (Lecture/Lab Total)", "year_level": "Year Level Alignment",
                  "semester": "Semester Allocation", "prerequisites": "Prerequisite Subjects",
                  "is_active": "Enable Subject"}
        widgets = {"code": hint("e.g. IT312"), "title": hint("e.g. Advanced Database Systems"),
                   "units": forms.NumberInput(attrs={"placeholder": "e.g. 3", "min": 1, "max": 6}),
                   "year_level": forms.Select(choices=[("", "Select Year Level")] + [
                       (i, f"Year {i}") for i in range(1, 5)]),
                   "prerequisites": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["prerequisites"].queryset = Subject.objects.exclude(pk=self.instance.pk)
        if not self.instance.pk:
            self.initial.update(units=None, year_level="", semester="")
        self.fields["semester"].choices = [("", "Select Semester Placement"),
                                           (1, "1st Semester"), (2, "2nd Semester")]
        for field in self.fields.values():
            field.error_messages["required"] = "This field is required."

    def clean_code(self):
        code = re.sub(r"\s+", "", self.cleaned_data["code"]).upper()
        if not re.fullmatch(r"[A-Z]{2,8}[0-9]{2,4}", code):
            raise forms.ValidationError("Use letters then numbers, like IT312.")
        if Subject.objects.filter(code__iexact=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("That subject code already exists.")
        return code

    def clean_units(self):
        units = self.cleaned_data["units"]
        if not 1 <= units <= 6:
            raise forms.ValidationError("Units must be from 1 to 6.")
        return units

    def clean_prerequisites(self):
        chosen = self.cleaned_data["prerequisites"]
        if not self.instance.pk:
            return chosen
        # Follow the chain so two subjects can never require each other.
        waiting, seen = list(chosen), set()
        while waiting:
            subject = waiting.pop()
            if subject.pk == self.instance.pk:
                raise forms.ValidationError("These prerequisites would form a loop.")
            if subject.pk not in seen:
                seen.add(subject.pk)
                waiting.extend(subject.prerequisites.all())
        return chosen
