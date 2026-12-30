import re
from datetime import datetime, timezone, timedelta
from flask import Blueprint, abort, request
from flask_jwt_extended import create_access_token, get_jwt
from werkzeug.security import generate_password_hash, check_password_hash
from .store import database, require, uid, field, now, public_user, body
from .config import settings

auth = Blueprint("auth", __name__, url_prefix="/api/auth")
student = Blueprint("student", __name__, url_prefix="/api/student")


def email_of(data):
    email = field(data, "email", 254).lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        abort(400, "Invalid email address")
    return email


def limit():
    bucket = int(now()) // 600
    key = f"{request.remote_addr}:{request.path}:{bucket}"
    row = database().limits.find_one_and_update(
        {"_id": key},
        {
            "$inc": {"hits": 1},
            "$setOnInsert": {
                "expires": datetime.now(timezone.utc) + timedelta(minutes=20)
            },
        },
        upsert=True,
        return_document=True,
    )
    if row["hits"] > 30:
        abort(429, "Too many attempts. Try again in ten minutes.")


@auth.post("/register")
def register():
    limit()
    data = body()
    password = field(data, "password", 128, 10, False)
    if data.get("confirm") != password:
        abort(400, "Passwords do not match")
    database().users.insert_one(
        dict(
            name=field(data, "name"),
            email=email_of(data),
            roll=field(data, "roll", 40).upper(),
            password=generate_password_hash(password),
            role="student",
            registered=now(),
            epoch=0,
        )
    )
    return {"message": "Registration successful"}, 201


@auth.post("/login")
def login():
    limit()
    data = body()
    role = data.get("portal", "student")
    if role not in ("student", "admin"):
        abort(400, "Invalid portal")
    user = database().users.find_one({"email": email_of(data), "role": role})
    password = field(data, "password", 128, 1, False)
    if not user or not check_password_hash(user["password"], password):
        abort(401, "Incorrect email or password")
    return {
        "token": create_access_token(
            identity=str(user["_id"]),
            additional_claims={"role": role, "epoch": user.get("epoch", 0)},
        ),
        "user": public_user(user),
    }


@auth.post("/logout")
@require()
def logout():
    jwt = get_jwt()
    database().revoked.update_one(
        {"_id": jwt["jti"]},
        {"$set": {"expires": datetime.fromtimestamp(jwt["exp"], timezone.utc)}},
        upsert=True,
    )
    return {"ok": True}


@auth.get("/me")
@require()
def me():
    return public_user(database().users.find_one({"_id": uid()}))


@student.get("/profile")
@require("student")
def profile():
    return me.__wrapped__()


@student.put("/profile")
@require("student")
def edit():
    data = body()
    if set(data) - {"name", "password", "oldPassword"}:
        abort(400, "Email and roll number are locked")
    updates = {}
    if "name" in data:
        updates["name"] = field(data, "name")
    if "password" in data:
        user = database().users.find_one({"_id": uid()})
        if not check_password_hash(
            user["password"], field(data, "oldPassword", 128, 1, False)
        ):
            abort(400, "Current password is incorrect")
        updates["password"] = generate_password_hash(
            field(data, "password", 128, 10, False)
        )
    if not updates:
        abort(400, "No changes supplied")
    query = {"_id": uid()}
    mutation = {"$set": updates}
    if "password" in updates:
        query["password"] = user["password"]
        mutation["$inc"] = {"epoch": 1}
    if not database().users.update_one(query, mutation).matched_count:
        abort(409, "Profile changed. Sign in again.")
    return {"ok": True}


@student.get("/dashboard")
@student.get("/interviews")
@require("student")
def dashboard():
    rows = []
    visible = settings()["visible"]
    for i in database().interviews.find({"owner": uid()}).sort("attempt", -1):
        row = {
            k: i.get(k)
            for k in (
                "role",
                "status",
                "created",
                "start",
                "end",
                "attempt",
                "retakeGranted",
                "evaluation",
            )
        }
        row.update(id=str(i["_id"]), minutes=i["policy"]["minutes"])
        if visible and i.get("report"):
            row["result"] = i["report"]
        rows.append(row)
    return {"user": profile.__wrapped__(), "interviews": rows}
