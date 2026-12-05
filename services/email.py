import logging
from email.message import EmailMessage
from urllib.parse import urlencode

import aiosmtplib
from core.config import settings
from core.exceptions import EmailDeliveryError

logger = logging.getLogger(__name__) #  is a special Python variable that holds the module’s name.


class EmailService:
    """
    Service responsible for sending application emails.
    """

    async def send_password_reset_email(
        self,
        *,
        recipient_email: str,
        reset_token: str,
    ) -> None:
        """
        Send a password-reset email containing a secure
        password-reset URL.

        The reset token must never be logged.
        """
        
        query_string = urlencode(
            {
                "token": reset_token,
            }
        )


        reset_url = (
            f"{settings.frontend_base_url.rstrip('/')}"
            f"/reset-password?{query_string}"
        )


        message = EmailMessage()

        message["From"] = (
            f"{settings.smtp_from_name} "
            f"<{settings.smtp_from_email}>"
        )

        message["To"] = recipient_email

        message["Subject"] = "Password Reset Request"

        message.set_content(
            f"""
            A password reset request was received for your account.

            Use the following link to reset your password:

            {reset_url}

            This link will expire in
            {settings.password_reset_token_expire_minutes} minutes.

            If you did not request a password reset, you can safely ignore this email.
            """.strip()
        )

        try:
            await aiosmtplib.send(
                message,
                hostname=settings.smtp_host,
                port=settings.smtp_port,
                username=settings.smtp_username,
                password=(
                    settings.smtp_password
                    .get_secret_value()
                ),
                start_tls=settings.smtp_use_tls,
            )
            
        except (
            aiosmtplib.SMTPException, # any SMTP‑related failure (e.g., server refused connection, authentication failed).
            OSError, # lower‑level network or system errors (e.g., DNS resolution failure, socket error).
        ) as exc:
            # Do NOT log:
            # - reset token
            # - reset URL
            # - SMTP password
            
            logger.error(
                "Password reset email delivery failed for user email %s: %s",
                recipient_email,
                type(exc).__name__,
            )

            raise EmailDeliveryError(
                "Unable to deliver password reset email."
            ) from None