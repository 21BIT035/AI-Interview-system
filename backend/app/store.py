"""Persistence boundary. Interview answers, deadlines and transitions share one atomic document."""

import os
import time
from functools import wraps
from bson import ObjectId
from flask import abort, current_app, request
from flask_jwt_extended import verify_jwt_in_request, get_jwt, get_jwt_identity
from pymongo import MongoClient


def database():
    return current_app.extensions["database"]


def connect():
    return MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=4000)[
        os.getenv("MONGO_DB", "interview_studio")
    ]


def indexes(db):
    db.users.create_index("email", unique=True)
    db.users.create_index("roll", unique=True, sparse=True)
    db.interviews.create_index([("owner", 1), ("attempt", 1)], unique=True)
    db.interviews.create_index([("status", 1), ("due", 1)])
    db.limits.create_index("expires", expireAfterSeconds=0)
    db.revoked.create_index("expires", expireAfterSeconds=0)


def oid(value):
    if not ObjectId.is_valid(value):
        abort(404, "Record not found")
    return ObjectId(value)


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Expected a JSON object")
    return data


def field(data, key, maximum=120, minimum=1, trim=True):
    value = data.get(key)
    if not isinstance(value, str):
        abort(400, f"Invalid {key}")
    if trim:
        value = value.strip()
    if not minimum <= len(value) <= maximum:
        abort(400, f"{key} must contain {minimum}–{maximum} characters")
    return value


def require(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            verify_jwt_in_request()
            if role and get_jwt()["role"] != role:
                abort(403, "Access restricted to your portal")
            return fn(*args, **kwargs)

        return wrapped

    return decorator


def uid():
    return oid(get_jwt_identity())


def owned(key):
    item = database().interviews.find_one({"_id": oid(key), "owner": uid()})
    if not item:
        abort(404, "Interview not found")
    return item


def change(item, values):
    result = database().interviews.update_one(
        {"_id": item["_id"], "version": item["version"]},
        {"$set": values, "$inc": {"version": 1}},
    )
    if not result.modified_count:
        abort(409, "Session changed. Refresh its current state.")
    item.update(values)
    item["version"] += 1
    return item


def public_user(user):
    return {k: user.get(k) for k in ("name", "email", "roll", "role", "registered")}


def now():
    return time.time()
