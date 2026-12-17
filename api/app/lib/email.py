import html
import logging
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any

import boto3
from botocore.exceptions import ClientError
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.common.exceptions import EmailDeliveryException
from app.lib.config import settings

logger = logging.getLogger(__name__)

# The button colour these templates used before organisations had colours.
_DEFAULT_BUTTON_COLOUR = "#3a1078"


def one_line(text: str) -> str:
    """Text as a header can carry it: a line break there would start a new
    header, such as another recipient."""
    printable = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(printable.split())


@dataclass(frozen=True)
class Brand:
    """How an email presents the organisation it is sent for."""

    name: str
    sender_name: str | None = None
    button: str = _DEFAULT_BUTTON_COLOUR
    footer: str | None = None
    support_email: str | None = None
    reply_to: str | None = None
    terms_url: str | None = None
    privacy_url: str | None = None


def _brand() -> Brand:
    """The branding of the organisation in scope.

    Emails sent outside any organisation (sign-in codes and password
    resets, which come before an organisation is chosen) use the product
    name. Falls back to it too when settings cannot be read, so an email is
    never lost to a settings problem.
    """
    try:
        from app.common import tenancy

        if tenancy.organisation_id() is None:
            return Brand(name=settings.APP_NAME)

        from app.modules.settings import cache
        from app.modules.settings.sections import DEFAULT_PRIMARY_COLOUR

        resolved = cache.current()
        primary = resolved.colours.primary
        branding = resolved.branding
        return Brand(
            name=resolved.display_name,
            sender_name=branding.email_sender_name,
            button=(
                _DEFAULT_BUTTON_COLOUR if primary == DEFAULT_PRIMARY_COLOUR else primary
            ),
            footer=branding.email_footer,
            support_email=branding.support_email,
            reply_to=branding.support_email or resolved.organisation_email,
            terms_url=branding.terms_url,
            privacy_url=branding.privacy_url,
        )
    except Exception:
        logger.warning("Email branding fell back to defaults", exc_info=True)
        return Brand(name=settings.APP_NAME)


def _footer_html(brand: Brand) -> str:
    """The organisation's footer: its text, support address and policy links."""
    lines = []
    if brand.footer:
        lines.append(html.escape(brand.footer).replace("\n", "<br>"))
    if brand.support_email:
        address = html.escape(brand.support_email, quote=True)
        lines.append(
            f'Questions? <a href="mailto:{address}" style="color:#6B7280;">{address}</a>'
        )
    links = [
        f'<a href="{html.escape(url, quote=True)}" style="color:#6B7280;">{label}</a>'
        for label, url in (("Terms", brand.terms_url), ("Privacy", brand.privacy_url))
        if url
    ]
    if links:
        lines.append(" &middot; ".join(links))
    lines.append(f"{html.escape(brand.name)} &copy; {datetime.now().year}")
    return "<br>".join(lines)


def _footer_text(brand: Brand) -> str:
    """The plain-text footer: the organisation's text and support address."""
    lines = []
    if brand.footer:
        lines.append(brand.footer)
    if brand.support_email:
        lines.append(f"Questions? {brand.support_email}")
    return ("\n\n" + "\n".join(lines)) if lines else ""


class EmailService:
    """AWS SES email client for sending transactional emails.

    The boto3 SES client is built lazily on first use so importing
    this module never requires AWS configuration; retries and the dev-mode
    skip both live on ``_send`` so every send path benefits.
    """

    def __init__(self) -> None:
        self._client_instance = None
        self._sender = settings.SES_SENDER_EMAIL

    @property
    def _client(self):
        """Lazily construct (and cache) the boto3 SES client."""
        if self._client_instance is None:
            self._client_instance = boto3.client(
                "ses",
                region_name=settings.AWS_REGION,
                aws_access_key_id=settings.AWS_ACCESS_KEY_ID or None,
                aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY or None,
            )
        return self._client_instance

    def _source(self) -> str:
        """The From address, with the organisation's sender name when set."""
        from email.utils import formataddr

        brand = _brand()
        return formataddr((one_line(brand.sender_name or brand.name), self._sender))

    def send_otp(self, recipient: str, otp_code: str) -> dict[str, Any]:
        """Send a 6-digit OTP code to the given email address."""
        subject = f"{_brand().name} — Verification Code"
        body_html = self._build_otp_html(otp_code)
        body_text = (
            f"Your verification code is: {otp_code}\n\nThis code expires in 5 minutes."
        )

        return self._send(
            recipient=recipient,
            subject=subject,
            body_html=body_html,
            body_text=body_text,
        )

    def send_password_reset(self, recipient: str, reset_link: str) -> dict[str, Any]:
        """Send a password-reset link to the given email address."""
        subject = f"{_brand().name} \u2014 Reset your password"
        body_html = self._build_password_reset_html(reset_link)
        body_text = (
            "We received a request to reset your password.\n\n"
            f"Open this link to choose a new password:\n{reset_link}\n\n"
            f"This link expires in {settings.PASSWORD_RESET_EXPIRE_MINUTES} "
            "minutes. If you did not request a password reset, you can safely "
            "ignore this email \u2014 your password will not change."
        )
        return self._send(
            recipient=recipient,
            subject=subject,
            body_html=body_html,
            body_text=body_text,
        )

    def send_invitation(
        self,
        recipient: str,
        invite_link: str,
        organisation_name: str,
        inviter_name: str | None,
        expires_days: int,
    ) -> dict[str, Any]:
        """Invite someone to an organisation: they set a password from the link."""
        who = (
            f"{inviter_name} has invited you"
            if inviter_name
            else "You have been invited"
        )
        subject = f"{who} to {organisation_name}"
        body_text = (
            f"{who} to join {organisation_name}.\n\n"
            f"Open this link to set your password and sign in:\n{invite_link}\n\n"
            f"This link expires in {expires_days} days."
        ) + _footer_text(_brand())
        return self._send(
            recipient=recipient,
            subject=subject,
            body_html=self._build_invitation_html(
                invite_link, organisation_name, who, expires_days
            ),
            body_text=body_text,
        )

    def send_document_email(
        self,
        recipient: str,
        subject: str,
        body_text: str,
        body_html: str | None = None,
        attachments: list[tuple[str, bytes, str]] | None = None,
    ) -> dict[str, Any]:
        """Send a transactional document email (invoice, quote, statement).

        ``attachments`` is a list of ``(filename, content, mime_type)``
        tuples; when present the message is sent as raw MIME so SES can
        carry the files.
        """
        brand = _brand()
        text = body_text + _footer_text(brand)
        body = body_html or (
            '<pre style="font-family:Inter,system-ui,sans-serif;white-space:pre-wrap;">'
            f"{html.escape(body_text)}</pre>"
            '<p style="color:#9CA3AF;font-size:12px;">'
            f"{_footer_html(brand)}</p>"
        )
        return self._send(
            recipient=recipient,
            subject=subject,
            body_html=body,
            body_text=text,
            attachments=attachments,
            reply_to=brand.reply_to,
        )

    def send_added_to_organisation(
        self,
        recipient: str,
        sign_in_link: str,
        organisation_name: str,
        inviter_name: str | None,
    ) -> dict[str, Any]:
        """Tell an existing account it was added to another organisation."""
        who = f"{inviter_name} added you" if inviter_name else "You have been added"
        return self.send_notification(
            recipient=recipient,
            subject=f"{who} to {organisation_name}",
            heading=f"Join {organisation_name}",
            lines=[
                f"{who} to {organisation_name}.",
                "Sign in with your usual email and password to start working there. "
                "You can move between your organisations from the menu at the top.",
            ],
            link=sign_in_link,
            link_label="Sign in",
        )

    def send_notification(
        self,
        recipient: str,
        subject: str,
        heading: str,
        lines: list[str],
        link: str | None = None,
        link_label: str | None = None,
    ) -> dict[str, Any]:
        """A short notice in the organisation's branding, with an optional button."""
        brand = _brand()
        paragraphs = "".join(
            f'<p style="color:#6B7280;margin:0 0 12px;font-size:14px;">'
            f"{html.escape(line)}</p>"
            for line in lines
        )
        button = ""
        if link:
            button = f"""
                <div style="text-align:center;margin:24px 0;">
                    <a href="{html.escape(link, quote=True)}"
                       style="display:inline-block;padding:12px 28px;background:{brand.button};
                              color:#fff;text-decoration:none;border-radius:8px;
                              font-size:15px;font-weight:600;">
                        {html.escape(link_label or "Open")}
                    </a>
                </div>"""
        body_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="margin:0;padding:0;font-family:Inter,system-ui,sans-serif;">
            <div style="max-width:480px;margin:0 auto;padding:32px;">
                <h2 style="color:#1A1A2E;margin-bottom:8px;font-size:24px;">
                    {html.escape(heading)}
                </h2>
                {paragraphs}{button}
                <hr style="border:none;border-top:1px solid #E5E7EB;margin:24px 0;">
                <p style="color:#9CA3AF;font-size:12px;text-align:center;">
                    {_footer_html(brand)}
                </p>
            </div>
        </body>
        </html>
        """
        body_text = "\n\n".join(lines)
        if link:
            body_text += f"\n\n{link_label or 'Open'}: {link}"
        return self._send(
            recipient=recipient,
            subject=subject,
            body_html=body_html,
            body_text=body_text + _footer_text(brand),
        )

    def _send(
        self,
        recipient: str,
        subject: str,
        body_html: str,
        body_text: str,
        attachments: list[tuple[str, bytes, str]] | None = None,
        reply_to: str | None = None,
    ) -> dict[str, Any]:
        """Send an email via AWS SES.

        In development and tests nothing is ever sent, whatever keys are set.
        Transient SES ``ClientError``s are retried; the retry count is read
        from ``settings.SES_MAX_RETRIES`` per call rather than
        being frozen at import time, so configuration changes take effect
        without a process restart.
        """
        retryer = Retrying(
            stop=stop_after_attempt(settings.SES_MAX_RETRIES),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            retry=retry_if_exception_type(ClientError),
            reraise=True,
        )
        return retryer(
            self._send_once,
            recipient,
            one_line(subject),
            body_html,
            body_text,
            attachments,
            reply_to,
        )

    def _send_once(
        self,
        recipient: str,
        subject: str,
        body_html: str,
        body_text: str,
        attachments: list[tuple[str, bytes, str]] | None = None,
        reply_to: str | None = None,
    ) -> dict[str, Any]:
        """Perform a single SES send attempt (wrapped with retries by _send)."""
        if not settings.sends_email:
            logger.warning("Email not sent: only staging and production send")
            return {"MessageId": "dev-mode-skipped", "recipient": recipient}

        replies = [reply_to] if reply_to else []
        try:
            if attachments:
                raw = self._build_raw_message(
                    sender=self._source(),
                    recipient=recipient,
                    subject=subject,
                    body_html=body_html,
                    body_text=body_text,
                    attachments=attachments,
                    reply_to=reply_to,
                )
                response = self._client.send_raw_email(
                    Source=self._source(),
                    Destinations=[recipient],
                    RawMessage={"Data": raw},
                )
            else:
                response = self._client.send_email(
                    Source=self._source(),
                    Destination={"ToAddresses": [recipient]},
                    ReplyToAddresses=replies,
                    Message={
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {
                            "Html": {"Data": body_html, "Charset": "UTF-8"},
                            "Text": {"Data": body_text, "Charset": "UTF-8"},
                        },
                    },
                )

            logger.info(
                "Email sent successfully",
                extra={"message_id": response["MessageId"]},
            )

            return response

        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "Unknown")
            error_message = e.response.get("Error", {}).get("Message", str(e))

            # The provider's message can quote the address, so only its code.
            logger.error("SES email delivery failed", extra={"error_code": error_code})

            raise EmailDeliveryException(
                detail=f"Failed to send email: {error_message}",
                recipient=recipient,
            ) from e

    @staticmethod
    def _build_raw_message(
        sender: str,
        recipient: str,
        subject: str,
        body_html: str,
        body_text: str,
        attachments: list[tuple[str, bytes, str]],
        reply_to: str | None = None,
    ) -> str:
        """Build a multipart/mixed MIME message with attachments for SES.

        Structure: mixed( alternative(text, html), attachment* ) — the
        standard shape so clients render the body and list the files.
        """
        from email.mime.application import MIMEApplication
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText

        msg = MIMEMultipart("mixed")
        msg["Subject"] = one_line(subject)
        msg["From"] = one_line(sender)
        msg["To"] = one_line(recipient)
        if reply_to:
            msg["Reply-To"] = one_line(reply_to)

        alternative = MIMEMultipart("alternative")
        alternative.attach(MIMEText(body_text, "plain", "utf-8"))
        alternative.attach(MIMEText(body_html, "html", "utf-8"))
        msg.attach(alternative)

        for filename, content, mime_type in attachments:
            _, _, subtype = mime_type.partition("/")
            part = MIMEApplication(content, _subtype=subtype or "octet-stream")
            part.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(part)

        return msg.as_string()

    @staticmethod
    def _build_password_reset_html(reset_link: str) -> str:
        """Build the HTML template for password-reset emails."""
        brand = _brand()
        name, button = html.escape(brand.name), brand.button
        footer = _footer_html(brand)
        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="margin:0;padding:0;font-family:Inter,system-ui,sans-serif;">
            <div style="max-width:480px;margin:0 auto;padding:32px;">
                <h2 style="color:#1A1A2E;margin-bottom:8px;font-size:24px;">
                    Reset your password
                </h2>
                <p style="color:#6B7280;margin-bottom:24px;font-size:14px;">
                    We received a request to reset your {name}
                    password. Click the button below to choose a new one.
                </p>
                <div style="text-align:center;margin:24px 0;">
                    <a href="{reset_link}"
                       style="display:inline-block;padding:12px 28px;background:{button};
                              color:#fff;text-decoration:none;border-radius:8px;
                              font-size:15px;font-weight:600;">
                        Reset password
                    </a>
                </div>
                <p style="color:#6B7280;font-size:13px;margin-top:24px;">
                    This link expires in {settings.PASSWORD_RESET_EXPIRE_MINUTES}
                    minutes. If you didn't request this, you can safely ignore
                    this email &mdash; your password will not change.
                </p>
                <hr style="border:none;border-top:1px solid #E5E7EB;margin:24px 0;">
                <p style="color:#9CA3AF;font-size:12px;text-align:center;">
                    {footer}
                </p>
            </div>
        </body>
        </html>
        """

    @staticmethod
    def _build_otp_html(otp_code: str) -> str:
        """Build the HTML template for OTP emails."""
        brand = _brand()
        name = html.escape(brand.name)
        footer = _footer_html(brand)
        digits = "".join(
            f'<span style="display:inline-block;width:40px;height:48px;'
            f"line-height:48px;text-align:center;font-size:24px;font-weight:700;"
            f"border:1px solid #E5E7EB;border-radius:8px;margin:0 4px;"
            f'background:#fff;color:#1A1A2E;">{d}</span>'
            for d in otp_code
        )

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="margin:0;padding:0;font-family:Inter,system-ui,sans-serif;">
            <div style="max-width:480px;margin:0 auto;padding:32px;">
                <h2 style="color:#1A1A2E;margin-bottom:8px;font-size:24px;">
                    Verify it's you
                </h2>
                <p style="color:#6B7280;margin-bottom:24px;font-size:14px;">
                    Use the code below to complete your sign-in to {name}.
                </p>
                <div style="text-align:center;margin:24px 0;">
                    {digits}
                </div>
                <p style="color:#6B7280;font-size:13px;margin-top:24px;">
                    This code expires in 5 minutes. If you didn't request this,
                    please ignore this email.
                </p>
                <hr style="border:none;border-top:1px solid #E5E7EB;margin:24px 0;">
                <p style="color:#9CA3AF;font-size:12px;text-align:center;">
                    {footer}
                </p>
            </div>
        </body>
        </html>
        """

    @staticmethod
    def _build_invitation_html(
        invite_link: str, organisation_name: str, who: str, expires_days: int
    ) -> str:
        """Build the HTML template for invitation emails."""
        brand = _brand()
        button = brand.button
        footer = _footer_html(brand)
        organisation = html.escape(organisation_name)
        who = html.escape(who)
        link = html.escape(invite_link, quote=True)
        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="margin:0;padding:0;font-family:Inter,system-ui,sans-serif;">
            <div style="max-width:480px;margin:0 auto;padding:32px;">
                <h2 style="color:#1A1A2E;margin-bottom:8px;font-size:24px;">
                    Join {organisation}
                </h2>
                <p style="color:#6B7280;margin-bottom:24px;font-size:14px;">
                    {who} to join {organisation}. Set your password to sign in.
                </p>
                <div style="text-align:center;margin:24px 0;">
                    <a href="{link}"
                       style="display:inline-block;padding:12px 28px;background:{button};
                              color:#fff;text-decoration:none;border-radius:8px;
                              font-size:15px;font-weight:600;">
                        Set your password
                    </a>
                </div>
                <p style="color:#6B7280;font-size:13px;margin-top:24px;">
                    This link expires in {expires_days} days.
                </p>
                <hr style="border:none;border-top:1px solid #E5E7EB;margin:24px 0;">
                <p style="color:#9CA3AF;font-size:12px;text-align:center;">
                    {footer}
                </p>
            </div>
        </body>
        </html>
        """


@lru_cache
def get_email_service() -> EmailService:
    """Return a process-wide EmailService (SES client built lazily on use)."""
    return EmailService()


class _EmailServiceProxy:
    """Backward-compatible module-level proxy.

    Existing call sites do ``from app.lib.email import email_service`` and
    call methods on it. This proxy defers to the cached instance so no SES
    client is constructed at import time while keeping that API.
    """

    def __getattr__(self, name: str) -> Any:
        return getattr(get_email_service(), name)


email_service = _EmailServiceProxy()
