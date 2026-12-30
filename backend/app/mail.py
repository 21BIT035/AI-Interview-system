import smtplib
import ssl
from email.message import EmailMessage
from .config import smtp

TEMPLATES = {
    "Shortlisted": (
        "Congratulations - AI Interview Screening Round",
        """Congratulations!

You have successfully cleared the AI Interview Screening Round.

You have been shortlisted for the next stages of our recruitment process.

The upcoming selection rounds are:

1. Aptitude Test
2. Group Discussion (GD)
3. Technical Interview

Kindly bring an updated copy of your resume when attending the next round.

Our HR team will contact you soon with further details regarding the schedule and process.

Best wishes!""",
    ),
    "Rejected": (
        "Update Regarding Your Interview Screening",
        """Thank you for participating in our AI Interview Screening Round.

We appreciate your time and interest in the opportunity.

After reviewing your interview performance, we regret to inform you that you have not been shortlisted for the next round at this time.

We appreciate your interest and wish you success in your future opportunities.""",
    ),
}


def deliver(item):
    cfg = smtp(private=True)
    subject, template = TEMPLATES[item["selection"]]
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["sender"]
    msg["To"] = item["candidate"]["email"]
    msg["Message-ID"] = f"<{item['mailId']}@{cfg['sender'].split('@')[-1]}>"
    msg.set_content(
        f"Dear {item['candidate']['name']},\n\n{template}\n\nRegards,\nHR Team"
    )
    if not cfg["host"] or not cfg["sender"]:
        raise ValueError("Configure SMTP")
    secure = ssl.create_default_context()
    conn = (
        smtplib.SMTP_SSL(cfg["host"], int(cfg["port"]), timeout=20, context=secure)
        if cfg["security"] == "SSL"
        else smtplib.SMTP(cfg["host"], int(cfg["port"]), timeout=20)
    )
    with conn:
        if cfg["security"] == "STARTTLS":
            conn.starttls(context=secure)
        if cfg["username"]:
            conn.login(cfg["username"], cfg["password"])
        conn.send_message(msg)
