from django.apps import AppConfig


class PortalConfig(AppConfig):
    name = "portal"
    verbose_name = "Student Portal"

    def ready(self):
        from . import signals  # noqa: F401  (records admin logins)
