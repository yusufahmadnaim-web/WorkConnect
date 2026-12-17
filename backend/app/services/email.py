import smtplib
import ssl

from email.message import EmailMessage
from flask import current_app


def send_password_reset_email(recipient, reset_url):
    """
    Send a password reset email using the configured mail provider.

    Supports:
    - disabled: Email delivery is disabled.
    - smtp: Send using an SMTP server.
    """

    mail_mode = current_app.config.get("MAIL_MODE", "disabled")
    if mail_mode == "disabled":
        current_app.logger.warning(
            "Password reset email delivery is disabled."
        )
        return False

    if mail_mode == "console":
        if current_app.config.get("APP_ENV") != "development":
            raise RuntimeError(
                "Console mail mode is only allowed in development."
            )

        current_app.logger.warning(
            "DEVELOPMENT PASSWORD RESET LINK: %s",
            reset_url,
        )
        return True
    if mail_mode != "smtp":
        raise ValueError("Unsupported mail mode.")

    message = EmailMessage()
    message["Subject"] = "Reset your WorkConnect password"
    message["From"] = current_app.config["MAIL_DEFAULT_SENDER"]
    message["To"] = recipient

    message.set_content(
        f"""
Hello,

We received a request to reset your WorkConnect password.

Use the link below to choose a new password:

{reset_url}

This link expires in 15 minutes and can only be used once.

If you did not request this reset, you can ignore this email.

WorkConnect Support
"""
    )

    context = ssl.create_default_context()

    with smtplib.SMTP(
        current_app.config["MAIL_SERVER"],
        current_app.config["MAIL_PORT"],
        timeout=15,
    ) as server:

        server.ehlo()

        if current_app.config["MAIL_USE_TLS"]:
            server.starttls(context=context)
            server.ehlo()

        server.login(
            current_app.config["MAIL_USERNAME"],
            current_app.config["MAIL_PASSWORD"],
        )

        server.send_message(message)

    return True
