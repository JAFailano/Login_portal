"""Applies the admin's Security & Access settings to every request they make."""
import time

from django.contrib import messages
from django.contrib.auth import logout


class AdminSecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        profile = getattr(user, "admin_profile", None) if user.is_staff else None
        if profile:
            now = int(time.time())
            last = request.session.get("last_seen", now)
            reason = None
            if now - last > profile.auto_logout_minutes * 60:
                reason = "You were logged out after being inactive. Please log in again."
            elif not profile.allows_ip(request.META.get("REMOTE_ADDR")):
                reason = "This administrator account cannot be used from this network."
            elif profile.two_factor and not request.session.get("two_factor_ok"):
                reason = "Log in on this page to receive your verification code."
            if reason:
                logout(request)
                messages.error(request, reason)
            else:
                request.session["last_seen"] = now
        return self.get_response(request)
