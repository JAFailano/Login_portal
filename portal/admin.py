"""Temporary admin tools until the admin screens from Figma are built."""
from django.contrib import admin
from django.core.mail import send_mail

from .models import (Announcement, ClassOffering, Enrollment, Faculty, Meeting, Student,
                     Subject, Term)


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ["student_id", "full_name", "year_level", "section", "enrollment_status"]
    list_filter = ["year_level", "section", "enrollment_status"]
    search_fields = ["student_id", "full_name"]


@admin.register(Faculty)
class FacultyAdmin(admin.ModelAdmin):
    list_display = ["faculty_id", "name"]


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    list_display = ["__str__", "is_current"]


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ["code", "title", "units"]
    filter_horizontal = ["prerequisites"]


class MeetingInline(admin.TabularInline):
    model = Meeting
    extra = 1


@admin.register(ClassOffering)
class ClassAdmin(admin.ModelAdmin):
    list_display = ["subject", "section", "term", "instructor"]
    list_filter = ["term", "section"]
    inlines = [MeetingInline]


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ["student", "offering", "midterm", "final"]
    list_filter = ["offering__term"]
    search_fields = ["student__student_id", "student__full_name"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        s = obj.student
        if ("final" in form.changed_data and obj.final is not None
                and s.email and s.email_notifications and s.grade_alerts):
            send_mail("A grade was released",
                      f"Your final grade for {obj.offering.subject.code} is available.",
                      None, [s.email])


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ["title", "category", "label", "audience", "is_draft", "published_at"]
    list_filter = ["category", "is_draft"]
