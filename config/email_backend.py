# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""SMTP email backend that resolves its password at send time.

Django builds a fresh backend instance for every send -- ``django.core.mail.
get_connection()`` imports ``settings.EMAIL_BACKEND`` and calls it -- so resolving
the password inside ``__init__`` means a secret rotated in Secret Manager is
picked up by the next send once the resolver's cache TTL has elapsed, without
deploying a new App Engine version.

The password is assigned to ``self.password`` *after* ``super().__init__()``
rather than passed through as an argument. Django's ``EmailBackend`` only reads
``settings.EMAIL_HOST_PASSWORD`` when its ``password`` argument is None, and
``open()`` authenticates with ``self.password``, so overwriting the attribute
afterwards works regardless of how the backend was constructed. It also means an
empty or unavailable secret leaves the inherited value untouched, which keeps the
existing ``MAILGUN_SMTP_PASSWORD`` behaviour as the fallback.
"""

from django.core.mail.backends.smtp import EmailBackend as SMTPEmailBackend

from config.secret_manager import get_mailgun_smtp_password


class SecretBackedSMTPBackend(SMTPEmailBackend):
    """SMTP backend whose password comes from Secret Manager when available.

    Used in place of ``django.core.mail.backends.smtp.EmailBackend`` in settings
    that send real mail. Settings using the console backend (local, staging,
    tests) are unaffected.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        resolved_password = get_mailgun_smtp_password()
        if resolved_password:
            self.password = resolved_password
