"""OTP delivery.

OTP_MODE=demo  -> nothing is sent. The OTP is returned to the browser and clearly labelled
                  as DEMO. This is only for the college prototype.
OTP_MODE=email -> sent through your SMTP server (configure SMTP_* in .env).
OTP_MODE=sms   -> placeholder. Add your provider's API call in send_sms() (Twilio, MSG91 ...).
"""
import smtplib
from email.message import EmailMessage

from flask import current_app


class DeliveryError(Exception):
    pass


def deliver_otp(channel, identifier, otp):
    """Returns a dict telling the caller what happened.
    {'delivered': bool, 'demo': bool, 'message': str}"""
    mode = current_app.config["OTP_MODE"]
    if mode == "demo":
        return {"delivered": False, "demo": True,
                "message": "DEMO MODE: no SMS or email was sent. The OTP is shown on screen for testing."}
    if channel == "email" and mode == "email":
        send_email(identifier, otp)
        return {"delivered": True, "demo": False, "message": "OTP sent to your email address."}
    if channel == "mobile" and mode == "sms":
        send_sms(identifier, otp)
        return {"delivered": True, "demo": False, "message": "OTP sent to your mobile number."}
    raise DeliveryError(f"OTP_MODE '{mode}' cannot deliver OTP by {channel}. "
                        "Choose the other method or change OTP_MODE in .env.")


def send_email(address, otp):
    c = current_app.config
    if not (c["SMTP_HOST"] and c["SMTP_FROM"]):
        raise DeliveryError("Email is not configured. Set SMTP_* values in .env.")
    msg = EmailMessage()
    msg["Subject"] = "Your TUTRIVA login code"
    msg["From"] = c["SMTP_FROM"]
    msg["To"] = address
    msg.set_content(f"Your TUTRIVA one-time code is {otp}. It expires in "
                    f"{c['OTP_EXPIRY_MINUTES']} minutes. Do not share it with anyone.")
    try:
        with smtplib.SMTP(c["SMTP_HOST"], c["SMTP_PORT"], timeout=15) as s:
            s.starttls()
            if c["SMTP_USER"]:
                s.login(c["SMTP_USER"], c["SMTP_PASSWORD"])
            s.send_message(msg)
    except Exception as exc:                       # network/auth problems
        raise DeliveryError(f"Could not send email: {exc}")


def send_sms(mobile, otp):
    """TODO (future deployment): call your SMS provider here."""
    raise DeliveryError("SMS provider is not configured. See services/otp_sender.py.")
