from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from . import services
from .models import LoginRecord


@receiver(user_logged_in)
def record_admin_login(sender, request, user, **kwargs):
    if user.is_staff and request is not None:
        LoginRecord.objects.create(
            user=user, ip=request.META.get("REMOTE_ADDR") or None,
            device=services.device_name(request.META.get("HTTP_USER_AGENT")))
