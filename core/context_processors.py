from django.conf import settings

from core import backups


def app(request):
    """Values available in every template."""
    user = getattr(request, "user", None)
    theme = user.theme if user is not None and user.is_authenticated else "auto"
    # Only admins hear about backups; nobody else pays for the check
    backup_problem = backups.backup_problem() if user is not None and user.is_staff else None
    return {
        "APP_NAME": settings.APP_NAME,
        "APP_VERSION": settings.VERSION,
        "theme": theme,
        # See core.middleware.DataVersionMiddleware
        "data_version": getattr(request, "data_version", ""),
        "email_enabled": settings.EMAIL_ENABLED,
        "imprint_url": settings.IMPRINT_URL,
        "privacy_url": settings.PRIVACY_URL,
        "backup_problem": backup_problem,
        "backup_help_url": settings.SOURCE_URL + backups.HELP_PATH,
    }
