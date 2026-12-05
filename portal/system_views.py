"""Admin screens: announcements, reports, system settings and the admin profile."""
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import reports, services
from .manage_views import admin_required, page_of
from .models import ActivityLog, AdminProfile, Announcement, GeneratedReport, LoginRecord
from .system_forms import AdminProfileForm, AnnouncementForm, SettingsForm


# ---------- announcements ----------

def by_status(status):
    posts, now = Announcement.objects.all(), timezone.now()
    if status == "published":
        return posts.filter(is_draft=False, published_at__lte=now)
    if status == "drafts":
        return posts.filter(is_draft=True)
    if status == "scheduled":
        return posts.filter(is_draft=False, published_at__gt=now)
    return posts


@admin_required
def announcements(request):
    tab = request.GET.get("status", "")
    if tab not in ("published", "drafts", "scheduled"):
        tab = ""
    context = page_of(request, by_status(tab), 5)
    context.update({"section": "announcements", "tab": tab,
                    "published": by_status("published").count(),
                    "drafts": by_status("drafts").count(),
                    "scheduled": by_status("scheduled").count()})
    return render(request, "portal/manage/announcements.html", context)


@admin_required
def announcement_form(request, pk=None):
    post = get_object_or_404(Announcement, pk=pk) if pk else Announcement()
    old_file = post.attachment.name if post.attachment else ""
    status = post.status if pk else "DRAFT"
    form = AnnouncementForm(request.POST or None, request.FILES or None, instance=post)
    if request.method == "POST" and form.is_valid():
        draft = request.POST.get("intent") != "publish"
        profile = services.admin_profile_for(request.user)
        with transaction.atomic():
            post = form.apply(draft, profile.full_name)
            post.save()
            verb = {"DRAFT": "Saved draft", "SCHEDULED": "Scheduled announcement",
                    "PUBLISHED": "Published announcement"}[post.status]
            ActivityLog.record(request.user, "ANNOUNCEMENT", f"{verb}: '{post.title}'")
            if old_file and old_file != post.attachment.name:
                storage = post.attachment.storage
                transaction.on_commit(lambda: storage.delete(old_file))
        messages.success(request, f"{verb}: {post.title}")
        return redirect("manage_announcements")
    current = Announcement.objects.filter(pk=pk).first() if pk else None
    return render(request, "portal/manage/announcement_form.html", {
        "section": "announcements", "form": form, "editing": bool(pk), "post_status": status,
        "current": current})


@admin_required
def announcement_delete(request, pk):
    post = get_object_or_404(Announcement, pk=pk)
    if request.method == "POST":
        name = post.attachment.name if post.attachment else ""
        storage = post.attachment.storage
        with transaction.atomic():
            ActivityLog.record(request.user, "ANNOUNCEMENT",
                               f"Deleted announcement: '{post.title}'")
            post.delete()
            if name:
                transaction.on_commit(lambda: storage.delete(name))
        messages.success(request, "Announcement deleted.")
        return redirect("manage_announcements")
    return render(request, "portal/manage/announcement_delete.html",
                  {"section": "announcements", "post": post})


def attachment(request, pk):
    """A file can be downloaded only by someone who is allowed to read its announcement."""
    user = request.user
    if user.is_authenticated and user.is_staff:
        allowed = Announcement.objects.all()
    elif user.is_authenticated and getattr(user, "student", None):
        allowed = Announcement.visible()
    elif request.session.get("guest"):
        allowed = Announcement.visible(guest=True)
    else:
        raise PermissionDenied
    post = get_object_or_404(allowed, pk=pk)
    if not post.attachment:
        raise Http404
    try:
        return FileResponse(post.attachment.open("rb"), as_attachment=True,
                            filename=post.attachment_name or "attachment")
    except FileNotFoundError:
        raise Http404


# ---------- reports ----------

@admin_required
def reports_page(request):
    term = services.current_term()
    if request.method == "POST":
        chosen = next((r for r in reports.REPORTS if r[0] == request.POST.get("report")), None)
        if chosen is None or term is None:
            messages.error(request, "Set a current term under Classes & Grades first."
                           if term is None else "Choose a report.")
        else:
            _, title, build = chosen
            name = f"{title} AY {term.year_label} Sem {term.semester}.csv"
            with transaction.atomic():
                GeneratedReport.objects.create(name=name, content=build(term),
                                               created_by=request.user)
                ActivityLog.record(request.user, "REPORT", f"Generated {name}")
            messages.success(request, f"{name} is ready. Press Download.")
        return redirect("manage_reports")
    return render(request, "portal/manage/reports.html", {
        "section": "reports", "term": term, "metrics": reports.metrics(term),
        "kinds": [(key, title) for key, title, _ in reports.REPORTS],
        "recent": GeneratedReport.objects.select_related("created_by__admin_profile")[:5]})


@admin_required
def report_download(request, pk):
    report = get_object_or_404(GeneratedReport, pk=pk)
    # The byte order mark lets Excel read accented names correctly.
    response = HttpResponse("﻿" + report.content, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{report.name}"'
    return response


# ---------- settings and profile ----------

@admin_required
def settings_page(request):
    services.admin_profile_for(request.user)
    # A separate copy, so a rejected form never changes what the page header shows.
    record = AdminProfile.objects.get(user=request.user)
    form = SettingsForm(request.user, request.META.get("REMOTE_ADDR"), request.POST or None,
                        instance=record)
    if request.method == "POST":
        before = {name: getattr(record, name) for name in ["two_factor", "ip_restriction"]}
        username = request.user.username
        if form.is_valid():
            with transaction.atomic():
                form.save()
                request.user.username = form.cleaned_data["username"]
                if form.cleaned_data["new_password"]:
                    request.user.set_password(form.cleaned_data["new_password"])
                request.user.save()
                notes = [f"{label} {'enabled' if getattr(record, name) else 'disabled'}"
                         for name, label in [("two_factor", "Two-Factor Authentication"),
                                             ("ip_restriction", "IP Restriction")]
                         if before[name] != getattr(record, name)]
                if form.cleaned_data["new_password"]:
                    notes.append("password changed")
                if username != request.user.username:
                    notes.append("username changed")
                ActivityLog.record(request.user, "SETTINGS", "Modified System Settings"
                                   + (": " + ", ".join(notes) if notes else ""))
            update_session_auth_hash(request, request.user)
            request.session["two_factor_ok"] = True  # this session is already trusted
            messages.success(request, "Settings saved.")
            return redirect("manage_settings")
    return render(request, "portal/manage/settings.html", {"section": "settings", "form": form})


@admin_required
def profile(request):
    record = services.admin_profile_for(request.user)
    return render(request, "portal/manage/profile.html", {
        "section": "settings", "record": record,
        "role": "Super Administrator" if request.user.is_superuser else "Administrator",
        "authorization": ("Full Department Privileges" if request.user.is_superuser
                          else "Portal management"),
        "logins": LoginRecord.objects.filter(user=request.user)[:3],
        "actions": ActivityLog.objects.filter(actor=request.user)[:4]})


@admin_required
def profile_edit(request):
    services.admin_profile_for(request.user)
    record = AdminProfile.objects.select_related("user").get(user=request.user)
    form = AdminProfileForm(request.POST or None, request.FILES or None, instance=record)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            record.user.email = form.cleaned_data["email"]
            record.user.save(update_fields=["email"])
            ActivityLog.record(request.user, "PROFILE", "Updated the admin profile")
        messages.success(request, "Your profile was saved.")
        return redirect("manage_profile")
    return render(request, "portal/manage/profile_edit.html",
                  {"section": "settings", "form": form})
