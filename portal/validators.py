import re

from django.core.exceptions import ValidationError


class PortalPasswordValidator:
    """The four rules shown on the Create Account screen."""

    def validate(self, password, user=None):
        problems = []
        if len(password) < 8:
            problems.append("Use at least 8 characters.")
        if not re.search(r"[A-Z]", password):
            problems.append("Add at least one uppercase letter.")
        if not re.search(r"[0-9]", password):
            problems.append("Add at least one number.")
        if not re.search(r"[!@#$%]", password):
            problems.append("Add at least one of these characters: ! @ # $ %")
        if problems:
            raise ValidationError(problems)

    def get_help_text(self):
        return "At least 8 characters with an uppercase letter, a number and one of !@#$%."


def normalize_phone(value):
    """Accept 09XXXXXXXXX or +63 9XX XXX XXXX and save one format."""
    digits = re.sub(r"[\s\-()]", "", value or "")
    match = re.fullmatch(r"(?:\+63|0)(9[0-9]{9})", digits)
    if not match:
        raise ValidationError("Enter a mobile number like 09123456789 or +63 912 345 6789.")
    n = match.group(1)
    return f"+63 {n[:3]} {n[3:6]} {n[6:]}"
