import os
from cryptography.fernet import Fernet
from flask import abort
from .store import database

DEFAULT = dict(
    count=15,
    seconds=120,
    minutes=30,
    camera=True,
    fullscreen=True,
    tab=True,
    focus=True,
    violationAction="Terminated",
    autoSubmit=True,
    retakes=False,
    maxRetakes=1,
    marks=10,
    visible=False,
    speech="browser",
    language="en-US",
    rate=1.0,
)


def settings():
    doc = database().settings.find_one({"_id": "platform"}) or {}
    return {
        **DEFAULT,
        "model": os.getenv("GROQ_TEXT_MODEL", "openai/gpt-oss-20b"),
        **{k: v for k, v in doc.items() if k in DEFAULT or k == "model"},
    }


def smtp(private=False):
    doc = database().settings.find_one({"_id": "smtp"}) or {}
    result = {
        k: doc.get(k, os.getenv("SMTP_" + k.upper(), d))
        for k, d in [
            ("host", ""),
            ("port", "587"),
            ("username", ""),
            ("sender", ""),
            ("security", "STARTTLS"),
        ]
    }
    if private:
        result["password"] = (
            Fernet(os.environ["SETTINGS_KEY"]).decrypt(doc["encrypted"]).decode()
            if doc.get("encrypted")
            else os.getenv("SMTP_PASSWORD", "")
        )
    else:
        result["passwordConfigured"] = bool(
            doc.get("encrypted") or os.getenv("SMTP_PASSWORD")
        )
    return result


def validate_settings(data):
    current = settings()
    for k, v in data.items():
        if k not in current:
            abort(400, "Unknown setting")
        if k in ("count", "seconds", "minutes", "maxRetakes", "marks"):
            lo, hi = {
                "count": (1, 30),
                "seconds": (5, 600),
                "minutes": (1, 180),
                "maxRetakes": (0, 10),
                "marks": (1, 100),
            }[k]
            if type(v) != int or not lo <= v <= hi:
                abort(400, f"Invalid {k}")
        elif isinstance(current[k], bool):
            if type(v) != bool:
                abort(400, f"Invalid {k}")
        elif k == "rate":
            if type(v) not in (int, float) or not 0.5 <= v <= 2:
                abort(400, "Invalid speech rate")
        elif k == "violationAction" and v not in ("Terminated", "Submitted"):
            abort(400, "Invalid action")
        elif k == "speech" and v not in ("browser", "groq"):
            abort(400, "Invalid transcription provider")
        elif not isinstance(v, str) or not 1 <= len(v) <= 100:
            abort(400, f"Invalid {k}")
    return data
