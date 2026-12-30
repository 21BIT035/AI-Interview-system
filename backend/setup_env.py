"""Create a local configuration once, preserving existing credentials on reruns."""

import secrets
from pathlib import Path
from cryptography.fernet import Fernet

if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    template = (base / ".env.example").read_text()
    template = template.replace(
        "JWT_SECRET=\n", "JWT_SECRET=" + secrets.token_urlsafe(48) + "\n"
    )
    template = template.replace(
        "SETTINGS_KEY=\n", "SETTINGS_KEY=" + Fernet.generate_key().decode() + "\n"
    )
    try:
        with (base / ".env").open("x", encoding="utf-8") as output:
            output.write(template)
    except FileExistsError:
        raise SystemExit("Existing .env preserved.")
    print("Created .env. Set GROQ_API_KEY and SMTP credentials before use.")
