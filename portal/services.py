"""Calculations shared by the pages, kept in one place so screens always agree."""
import math
from decimal import ROUND_HALF_UP, Decimal

from django.core.mail import send_mail

from .models import AdminProfile, Enrollment, Meeting, Student, Term

DEANS_LIST_LIMIT = Decimal("1.75")
COLORS = ["gold", "green", "blue", "orange", "purple", "red"]


def gwa(enrollments):
    """Unit-weighted average of final grades, rounded half up. None if nothing is graded."""
    graded = [e for e in enrollments if e.final is not None]
    units = sum(e.offering.subject.units for e in graded)
    if not units:
        return None
    total = sum(e.final * e.offering.subject.units for e in graded)
    return (total / Decimal(units)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def current_term():
    return Term.objects.filter(is_current=True).first()


def enrollments_for(student, term=None):
    query = Enrollment.objects.filter(student=student).select_related(
        "offering__subject", "offering__instructor", "offering__term"
    ).prefetch_related("offering__meetings")
    if term is not None:
        query = query.filter(offering__term=term)
    return list(query)


def total_units(enrollments):
    return sum(e.offering.subject.units for e in enrollments)


def is_deans_list(enrollments):
    average = gwa(enrollments)
    return (average is not None and average <= DEANS_LIST_LIMIT
            and all(e.remarks == "PASSED" for e in enrollments))


def progress(student):
    passed = {e.offering.subject_id: e.offering.subject.units
              for e in enrollments_for(student) if e.remarks == "PASSED"}
    done = sum(passed.values())
    required = student.required_major_units
    remaining = max(required - done, 0)
    percent = min(round(done * 100 / required), 100) if required else 0
    return {"remaining": remaining, "percent": percent}


def batch_standing(student, term):
    """'Top N%' among students of the same program and year with grades this term."""
    if term is None:
        return None
    rows = Enrollment.objects.filter(
        offering__term=term, student__program_code=student.program_code,
        student__year_level=student.year_level, final__isnull=False,
    ).select_related("offering__subject")
    grouped = {}
    for row in rows:
        grouped.setdefault(row.student_id, []).append(row)
    if student.pk not in grouped or len(grouped) < 2:
        return None
    mine = gwa(grouped[student.pk])
    rank = 1 + sum(1 for items in grouped.values() if gwa(items) < mine)
    return math.ceil(rank * 100 / len(grouped))


def meetings_for(enrollments):
    """Every class meeting, with a colour per subject."""
    result = []
    for index, enrollment in enumerate(enrollments):
        for meeting in enrollment.offering.meetings.all():
            meeting.subject = enrollment.offering.subject
            meeting.color = COLORS[index % len(COLORS)]
            result.append(meeting)
    return sorted(result, key=lambda m: (m.day, m.start))


def timetable(meetings):
    """One row for each distinct start and end time."""
    rows = []
    for start, end in sorted({(m.start, m.end) for m in meetings}):
        cells = [[m for m in meetings if m.day == day and (m.start, m.end) == (start, end)]
                 for day, _ in Meeting.DAYS]
        rows.append({"start": start, "end": end, "cells": cells})
    return rows


def day_summary(offering):
    """'Mon / Wed • 08:00 AM - 09:30 AM' lines for a subject card."""
    groups = {}
    for m in offering.meetings.all():
        groups.setdefault((m.start, m.end, m.room, m.building), []).append(m.get_day_display()[:3])
    return [{"days": " / ".join(days), "start": k[0], "end": k[1], "room": k[2], "building": k[3]}
            for k, days in groups.items()]


def find_student(identifier):
    identifier = (identifier or "").strip()
    if not identifier:
        return None
    registered = Student.objects.filter(user__isnull=False).select_related("user")
    return (registered.filter(student_id__iexact=identifier).first()
            or registered.filter(email__iexact=identifier).first())


def missing_prerequisites(student, subject):
    """Codes of required subjects the student has not passed."""
    passed = {e.offering.subject_id for e in enrollments_for(student) if e.remarks == "PASSED"}
    return [p.code for p in subject.prerequisites.all() if p.pk not in passed]


def admin_profile_for(user):
    """Every staff account gets a profile, even one made with createsuperuser."""
    profile, _ = AdminProfile.objects.get_or_create(user=user, defaults={
        "admin_id": f"ADM-U{user.pk:04d}", "full_name": user.get_full_name() or user.username})
    return profile


def notify_admins(flag, subject, body):
    """Email the administrators who left this alert switched on."""
    for profile in AdminProfile.objects.filter(
            email_alerts=True, user__is_staff=True, user__is_active=True,
            **{flag: True}).select_related("user"):
        if profile.user.email:
            send_mail(subject, body, None, [profile.user.email], fail_silently=True)


def device_name(agent):
    agent = agent or ""
    browser = next((name for key, name in [
        ("Edg/", "Edge"), ("OPR/", "Opera"), ("Chrome/", "Chrome"), ("Firefox/", "Firefox"),
        ("Safari/", "Safari")] if key in agent), "Unknown browser")
    system = next((name for key, name in [
        ("iPhone", "iOS Mobile"), ("iPad", "iPad"), ("Android", "Android Mobile"),
        ("Windows", "Windows Desktop"), ("Macintosh", "Mac Desktop"), ("Linux", "Linux")]
        if key in agent), "Unknown device")
    return f"{browser} / {system}"
