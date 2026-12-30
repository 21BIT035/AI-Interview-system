import getpass
import re
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash
from app.store import connect, indexes, now

if __name__ == "__main__":
    load_dotenv()
    db = connect()
    indexes(db)
    email = input("HR administrator email: ").strip().lower()
    password = getpass.getpass("New password (at least 12 characters): ")
    if (
        not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
        or not 12 <= len(password) <= 128
    ):
        raise SystemExit("Invalid email or password length.")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords differ.")
    if db.users.find_one({"email": email}):
        raise SystemExit("Email already registered.")
    db.users.insert_one(
        dict(
            name="HR administrator",
            role="admin",
            email=email,
            password=generate_password_hash(password),
            epoch=0,
            registered=now(),
        )
    )
    print("Administrator created.")
