from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from werkzeug.exceptions import Conflict
from flask import Blueprint, abort, request
from . import ai
from .config import settings
from .resume import read_resume
from .store import body, change, database, field, now, owned, public_user, require, uid

bp = Blueprint("interviews", __name__, url_prefix="/api/interviews")
FINAL = ("Completed", "Submitted", "Terminated")


def seal(item, status, t):
    for q in item["questions"]:
        if q["answer"].strip():
            q["status"] = "Answered"
    return change(
        item,
        dict(
            status=status,
            end=t,
            questions=item["questions"],
            evaluation="Queued",
            due=t,
        ),
    )


def advance(item, t):
    index = item["index"] + 1
    if index == len(item["questions"]):
        return (
            seal(item, "Completed", t)
            if item["policy"]["autoSubmit"]
            else change(
                item, dict(status="Awaiting submission", questions=item["questions"])
            )
        )
    return change(
        item,
        dict(
            index=index,
            questions=item["questions"],
            questionStart=t,
            questionEnd=t + item["policy"]["seconds"],
        ),
    )


def reconcile(item, t=None):
    t = now() if t is None else t
    while (
        item["status"] == "Active" and min(item["deadline"], item["questionEnd"]) <= t
    ):
        stop = min(item["deadline"], item["questionEnd"])
        q = item["questions"][item["index"]]
        q["duration"] = round(stop - item["questionStart"], 2)
        q["status"] = "Answered" if q["answer"] else "Unanswered"
        if item["deadline"] <= stop:
            if item["policy"]["autoSubmit"]:
                return seal(item, "Submitted", stop)
            return change(
                item, dict(status="Awaiting submission", questions=item["questions"])
            )
        advance(item, stop)
    return item


def view(item):
    result = {
        k: item.get(k)
        for k in (
            "version",
            "status",
            "role",
            "index",
            "start",
            "end",
            "questionEnd",
            "deadline",
            "generationError",
            "evaluation",
        )
    }
    result.update(
        id=str(item["_id"]),
        serverTime=now(),
        policy={
            k: v for k, v in item["policy"].items() if k not in ("model", "visible")
        },
    )
    if item["status"] == "Generating":
        result["progress"] = (
            "Contacting the question service and validating its response."
            if item.get("lease")
            else "Retry scheduled after a provider error."
            if item.get("retries")
            else "Resume extracted. Waiting for question generation."
        )
    if item["status"] == "Active":
        q = item["questions"][item["index"]]
        result["question"] = {k: q[k] for k in ("id", "text", "answer", "revision")}
    return result


@bp.post("/prepare")
@require("student")
def prepare():
    db = database()
    previous = db.interviews.find_one({"owner": uid()}, sort=[("attempt", -1)])
    policy = settings()
    if previous and previous["status"] != "Generation failed":
        if previous["status"] not in FINAL:
            return view(previous), 200
        if not (
            policy["retakes"]
            and previous.get("retakeGranted")
            and previous["attempt"] <= policy["maxRetakes"]
        ):
            abort(409, "Ask HR to authorize a retake.")
    role = field(request.form, "role", 100)
    if "resume" not in request.files:
        abort(400, "Choose a resume")
    name, data, doc = read_resume(request.files["resume"])
    key = ObjectId()
    candidate = public_user(db.users.find_one({"_id": uid()}))
    attempt = previous["attempt"] + 1 if previous else 1
    if previous and previous["status"] == "Generation failed":
        # Replace input on the same attempt so a provider outage never consumes a retake.
        key = previous["_id"]
        attempt = previous["attempt"]
    resume_id = ObjectId()
    db.resumes.insert_one(
        dict(_id=resume_id, owner=uid(), name=name, data=data, text=doc)
    )
    item = dict(
        owner=uid(),
        attempt=attempt,
        role=role,
        candidate=candidate,
        resume=resume_id,
        filename=name,
        created=now(),
        due=now(),
        status="Generating",
        policy=policy,
        questions=[],
        index=0,
        violations=[],
        audit=[],
        selection=None,
        emailState=None,
        retries=0,
        generationError=None,
    )
    try:
        if previous and key == previous["_id"]:
            change(previous, item)
        else:
            db.interviews.insert_one(dict(_id=key, version=0, **item))
    except (DuplicateKeyError, Conflict):
        db.resumes.delete_one({"_id": resume_id})
        raise
    return {"id": str(key), "status": "Generating"}, 202


@bp.get("/<key>/status")
@bp.get("/<key>/questions/current")
@require("student")
def state(key):
    return view(reconcile(owned(key)))


@bp.post("/<key>/start")
@require("student")
def start(key):
    item = reconcile(owned(key))
    if item["status"] != "Ready":
        abort(409, "Interview is not ready to start")
    data = body()
    for k in ("microphone", "camera", "fullscreen"):
        if (k == "microphone" or item["policy"][k]) and data.get(k) is not True:
            abort(400, f"{k} is required")
    t = now()
    return view(
        change(
            item,
            dict(
                status="Active",
                start=t,
                deadline=t + 60 * item["policy"]["minutes"],
                questionStart=t,
                questionEnd=t + item["policy"]["seconds"],
                cameraVerified=data.get("camera") is True,
            ),
        )
    )


def capture(item, data):
    q = item["questions"][item["index"]]
    if q["id"] != data.get("questionId"):
        abort(409, "This question has closed")
    answer = field(data, "answer", 5000, 0)
    revision = data.get("revision")
    if type(revision) != int or revision < q["revision"] or revision > 2147483647:
        abort(409, "Newer draft already saved")
    if revision == q["revision"] and q["answer"] != answer:
        abort(409, "Draft revision conflict")
    q.update(
        answer=answer,
        revision=revision,
        status="Answered" if answer else "Unanswered",
        duration=round(
            min(now(), item["questionEnd"], item["deadline"]) - item["questionStart"], 2
        ),
    )
    return q


@bp.post("/<key>/<action>")
@require("student")
def respond(key, action):
    if action not in ("answers", "next", "skip", "violation", "submit"):
        abort(404)
    item = reconcile(owned(key))
    data = body()
    if item["status"] in FINAL:
        return view(item)
    if item["status"] == "Awaiting submission" and action == "submit":
        return view(seal(item, "Submitted", now()))
    if item["status"] != "Active":
        abort(409, "Interview is not active")
    if action == "violation":
        kind = data.get("kind")
        flags = {
            "tab_hidden": "tab",
            "fullscreen_exit": "fullscreen",
            "focus_lost": "focus",
            "page_left": None,
            "camera_disconnected": "camera",
            "camera_permission": "camera",
            "microphone_interrupted": None,
        }
        if not isinstance(kind, str) or kind not in flags:
            abort(400, "Unknown event")
        if (
            data.get("questionId") == item["questions"][item["index"]]["id"]
            and type(data.get("revision")) == int
            and data["revision"] >= item["questions"][item["index"]]["revision"]
        ):
            capture(item, data)
        event = {"kind": kind, "time": now(), "question": item["index"] + 1}
        if kind == "camera_permission" and data.get("permission") in (
            "granted",
            "prompt",
            "denied",
        ):
            event["permission"] = data["permission"]
        item["violations"].append(event)
        enforce = kind == "page_left" or (flags[kind] and item["policy"][flags[kind]])
        if kind == "camera_permission":
            enforce = enforce and data.get("permission") == "denied"
        updates = dict(
            violations=item["violations"][-300:], questions=item["questions"]
        )
        if enforce:
            updates.update(
                status=item["policy"]["violationAction"],
                end=now(),
                evaluation="Queued",
                due=now(),
            )
        return view(change(item, updates))
    q = capture(item, data)
    if action == "answers":
        change(item, {"questions": item["questions"]})
    elif action == "submit":
        seal(item, "Completed", now())
    else:
        if action == "skip" and not q["answer"]:
            q["status"] = "Skipped"
        advance(item, now())
    return view(item)


@bp.post("/<key>/transcribe")
@require("student")
def transcribe(key):
    item = reconcile(owned(key))
    if (
        item["status"] != "Active"
        or item["policy"]["speech"] != "groq"
        or request.form.get("questionId") != item["questions"][item["index"]]["id"]
    ):
        abort(409, "Recording is not enabled for this question")
    f = request.files.get("audio")
    if not f or f.mimetype not in ("audio/webm", "audio/mp4", "audio/ogg"):
        abort(415, "Unsupported recording format")
    raw = f.read(5 * 1024 * 1024 + 1)
    if not 100 <= len(raw) <= 5 * 1024 * 1024:
        abort(422, "Invalid recording size")
    try:
        import os

        ext = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg"}[f.mimetype]
        result = ai.client().audio.transcriptions.create(
            file=("answer." + ext, raw, f.mimetype),
            model=os.getenv("GROQ_AUDIO_MODEL", "whisper-large-v3"),
            response_format="text",
        )
        transcript = result if isinstance(result, str) else result.text
        if not transcript.strip():
            raise ValueError()
    except Exception:
        abort(502, "Transcription unavailable. Retry or correct the text manually.")
    # Store transcription metadata only. Recording bytes never enter MongoDB.
    latest = reconcile(owned(key))
    if latest["status"] != "Active" or latest["questions"][latest["index"]][
        "id"
    ] != request.form.get("questionId"):
        abort(409, "Question time elapsed during transcription")
    q = latest["questions"][latest["index"]]
    q["recording"] = {
        "provider": "Groq",
        "bytes": len(raw),
        "mime": f.mimetype,
        "transcribedAt": now(),
        "clips": q.get("recording", {}).get("clips", 0) + 1,
    }
    change(latest, {"questions": latest["questions"]})
    return {"text": transcript[:5000]}
