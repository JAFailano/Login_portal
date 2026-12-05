"""CSV reports and the figures on the Reports screen. All numbers come from the database."""
import csv
from decimal import ROUND_HALF_UP, Decimal
from io import StringIO

from . import services
from .models import (ClassOffering, Enrollment, EnrollmentApplication, Faculty, Student, Term)


def safe(value):
    """Stop a spreadsheet from running a cell that looks like a formula."""
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def to_csv(header, rows):
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([[safe(v) for v in row] for row in rows])
    return out.getvalue()


def graded_by_student(term):
    """Each enrolled student with their classes this term."""
    grouped = {}
    for row in Enrollment.objects.filter(offering__term=term).select_related(
            "student", "offering__subject"):
        grouped.setdefault(row.student, []).append(row)
    return sorted(grouped.items(), key=lambda pair: pair[0].student_id)


def student_roster(term):
    return to_csv(
        ["Student ID", "Full Name", "Email", "Program", "Year", "Section", "Status"],
        [[s.student_id, s.full_name, s.email, s.program_code, s.year_level, s.section,
          s.get_enrollment_status_display()] for s in Student.objects.all()])


def grade_summary(term):
    rows = Enrollment.objects.filter(offering__term=term).select_related(
        "student", "offering__subject").order_by("student__student_id", "offering__subject__code")
    return to_csv(
        ["Student ID", "Full Name", "Code", "Subject", "Units", "Midterm", "Final", "Remarks"],
        [[e.student.student_id, e.student.full_name, e.offering.subject.code,
          e.offering.subject.title, e.offering.subject.units, e.midterm, e.final, e.remarks]
         for e in rows])


def enrollment_statistics(term):
    enrolled = set(Enrollment.objects.filter(offering__term=term)
                   .values_list("student_id", flat=True))
    waiting = set(EnrollmentApplication.objects.filter(
        term=term, status__in=EnrollmentApplication.OPEN).values_list("student_id", flat=True))
    groups = {}
    for s in Student.objects.all():
        row = groups.setdefault((s.year_level, s.section), [0, 0, 0])
        row[0] += 1
        row[1] += s.pk in enrolled
        row[2] += s.pk in waiting
    return to_csv(["Year", "Section", "Students on record", "Enrolled", "Pending applications"],
                  [[year, section, *groups[(year, section)]] for year, section in sorted(groups)])


def faculty_load(term):
    rows = []
    for person in Faculty.objects.all():
        classes = list(ClassOffering.objects.filter(term=term, instructor=person)
                       .select_related("subject"))
        rows.append([
            person.faculty_id, person.name, person.get_status_display(), len(classes),
            ", ".join(f"{c.subject.code} {c.section}" for c in classes),
            sum(c.subject.units for c in classes),
            Enrollment.objects.filter(offering__in=classes).count()])
    return to_csv(["Faculty ID", "Name", "Status", "Classes", "Subjects", "Units", "Students"],
                  rows)


def deans_list(term):
    rows = [[s.student_id, s.full_name, s.section, services.gwa(items)]
            for s, items in graded_by_student(term) if services.is_deans_list(items)]
    rows.sort(key=lambda r: r[3])
    return to_csv(["Student ID", "Full Name", "Section", "GWA"], rows)


def academic_standing(term):
    rows = []
    for s, items in graded_by_student(term):
        failed = [e.offering.subject.code for e in items if e.remarks == "FAILED"]
        average = services.gwa(items)
        if failed:
            standing = "Has failed subjects"
        elif average is None:
            standing = "No grades yet"
        elif services.is_deans_list(items):
            standing = "Dean's List"
        else:
            standing = "Good standing"
        passed = sum(e.offering.subject.units for e in items if e.remarks == "PASSED")
        rows.append([s.student_id, s.full_name, s.section, average, passed,
                     ", ".join(failed), standing])
    return to_csv(["Student ID", "Full Name", "Section", "GWA", "Units passed", "Failed",
                   "Standing"], rows)


REPORTS = [
    ("roster", "Student Roster", student_roster),
    ("grades", "Grade Summary Report", grade_summary),
    ("enrollment", "Enrollment Statistics", enrollment_statistics),
    ("load", "Faculty Load Report", faculty_load),
    ("deans", "Dean's List", deans_list),
    ("standing", "Academic Standing Report", academic_standing),
]


def enrolled_ids(term):
    return set(Enrollment.objects.filter(offering__term=term)
               .values_list("student_id", flat=True))


def metrics(term):
    """None means there is not enough data to work the figure out."""
    result = {"trend": None, "gwa": None, "retention": None, "points": ""}
    if term is None:
        return result
    history = [t for t in Term.objects.all()
               if (t.start_year, t.semester) <= (term.start_year, term.semester)]
    history.reverse()  # oldest first
    counts = [len(enrolled_ids(t)) for t in history][-6:]
    if len(history) > 1:
        before, now = enrolled_ids(history[-2]), enrolled_ids(term)
        if before:
            result["trend"] = f"{(len(now) - len(before)) * 100 / len(before):+.1f}%"
            result["retention"] = f"{len(before & now) * 100 / len(before):.1f}%"
    if len(counts) > 1 and max(counts):
        step = 100 / (len(counts) - 1)
        result["points"] = " ".join(f"{i * step:.0f},{28 - n * 24 / max(counts):.0f}"
                                    for i, n in enumerate(counts))
    averages = [a for a in (services.gwa(items) for _, items in graded_by_student(term)) if a]
    if averages:
        result["gwa"] = (sum(averages) / Decimal(len(averages))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
    return result
