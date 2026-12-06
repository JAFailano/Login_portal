"""Create or update exactly one admin account from BOOTSTRAP_ADMIN_* env vars. Safe to run
on every build, including on a live production site (DEBUG=0)."""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from django.db import transaction

from portal.models import AdminProfile

User = get_user_model()

# No DEBUG gate here, unlike seed.py: seed.py guards against planting a batch of known,
# public sample accounts and passwords. This creates exactly one account the boss chose
# themselves via env vars they control, so that rationale does not apply.


class Command(BaseCommand):
    help = "Create or update one admin account from BOOTSTRAP_ADMIN_* environment variables."

    def handle(self, *args, **options):
        username = os.environ.get("BOOTSTRAP_ADMIN_USERNAME", "").strip()
        admin_id = os.environ.get("BOOTSTRAP_ADMIN_ID", "").strip()
        password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")

        if not username or not admin_id or not password:
            self.stdout.write(
                "bootstrap_admin: one or more BOOTSTRAP_ADMIN_* env vars not set, skipping.")
            return

        if len(username) > 150:
            self.stdout.write(
                "bootstrap_admin: BOOTSTRAP_ADMIN_USERNAME is too long (max 150 characters); "
                "refusing.")
            return
        if len(admin_id) > 20:
            self.stdout.write(
                "bootstrap_admin: BOOTSTRAP_ADMIN_ID is too long (max 20 characters); refusing.")
            return

        existing = User.objects.filter(username__iexact=username).first()

        if existing is None:
            candidate = User(username=username)
        else:
            candidate = existing

        try:
            validate_password(password, user=candidate)
        except ValidationError as error:
            self.stdout.write(
                "bootstrap_admin: password does not meet requirements: "
                + " ".join(error.messages))
            return

        if existing is not None:
            profile = AdminProfile.objects.filter(user=existing).first()
            if profile is None:
                self.stdout.write(
                    f"bootstrap_admin: username '{username}' already exists and is not an "
                    "admin account; refusing to overwrite.")
                return
            if profile.admin_id.lower() != admin_id.lower():
                self.stdout.write(
                    f"bootstrap_admin: admin_id mismatch for existing user '{username}'; "
                    "refusing to change it.")
                return
            with transaction.atomic():
                existing.set_password(password)
                existing.is_staff = True
                existing.is_active = True
                existing.save()
        else:
            if AdminProfile.objects.filter(admin_id__iexact=admin_id).exclude(
                    user__username__iexact=username).exists():
                self.stdout.write(
                    f"bootstrap_admin: admin_id '{admin_id}' is already used by a different "
                    "account; refusing.")
                return
            with transaction.atomic():
                user = User.objects.create_user(
                    username, is_staff=True, is_active=True, password=password)
                AdminProfile.objects.create(
                    user=user, admin_id=admin_id, full_name="Bootstrap Admin", two_factor=False)

        self.stdout.write(
            f"bootstrap_admin: admin account '{username}' (admin_id {admin_id}) is ready.")
