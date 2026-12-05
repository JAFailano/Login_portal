from .models import Announcement, EnrollmentApplication, Term


def portal(request):
    """Values every page needs: the logged-in student, guest flag and bell count."""
    user = getattr(request, "user", None)
    student = getattr(user, "student", None) if user and user.is_authenticated else None
    unread = 0
    if student and student.announcement_alerts:
        posts = Announcement.visible()
        if student.announcements_seen_at:
            posts = posts.filter(published_at__gt=student.announcements_seen_at)
        unread = posts.count()
    guest = bool(not student and hasattr(request, "session") and request.session.get("guest"))
    admin_profile = (getattr(user, "admin_profile", None)
                     if user and user.is_authenticated and user.is_staff else None)
    pending = 0
    if admin_profile and admin_profile.enrollment_alerts:
        term = Term.objects.filter(is_current=True).first()
        if term:
            pending = EnrollmentApplication.objects.filter(
                term=term, status__in=EnrollmentApplication.OPEN).count()
    return {"student": student, "is_guest": guest, "unread": unread,
            "admin_profile": admin_profile, "admin_pending": pending}
