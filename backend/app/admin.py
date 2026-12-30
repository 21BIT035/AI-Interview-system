import csv
import io
import os
import re
from collections import Counter
from bson import ObjectId
from flask import Blueprint, abort, request, send_file
from cryptography.fernet import Fernet
from openpyxl import Workbook
from . import ai
from .config import settings, smtp, validate_settings
from .interview import FINAL
from .store import body, change, database, field, now, oid, public_user, require, uid

bp = Blueprint("admin", __name__, url_prefix="/api/admin")
bp.before_request(require("admin")(lambda: None))


def get_item(key):
    i = database().interviews.find_one({"_id": oid(key)})
    if not i:
        abort(404, "Interview not found")
    return i


def event(label, **extra):
    return dict(
        event=label,
        actor=database().users.find_one({"_id": uid()})["email"],
        time=now(),
        **extra,
    )


def row(i):
    r = i.get("report") or {}
    return dict(
        **i["candidate"],
        id=str(i["_id"]),
        position=i["role"],
        date=i["created"],
        status=i["status"],
        resume=i["filename"],
        total=r.get("total"),
        percentage=r.get("percentage"),
        communication=r.get("communication"),
        camera=i["policy"]["camera"],
        tabs=sum(v["kind"] == "tab_hidden" for v in i.get("violations", [])),
        selection=i.get("selection"),
        emailState=i.get("emailState"),
        attempt=i["attempt"],
        rank=None,
    )


def candidates(role=None):
    # Rank the latest attempt per student in the selected role scope.
    query = {"role": role} if role else {}
    result = []
    seen = set()
    for i in (
        database()
        .interviews.find(query, {"questions": 0, "audit": 0})
        .sort("attempt", -1)
    ):
        if i["owner"] in seen:
            continue
        seen.add(i["owner"])
        result.append(row(i))
    if not role:
        for user in database().users.find(
            {"role": "student", "_id": {"$nin": list(seen)}}
        ):
            result.append(
                dict(
                    **public_user(user),
                    id=None,
                    status="Registered",
                    rank=None,
                    total=None,
                    percentage=None,
                    date=user["registered"],
                )
            )
    result.sort(
        key=lambda r: (r.get("total") is None, -(r.get("total") or 0), r["roll"])
    )
    prev = None
    for j, r in enumerate(result, 1):
        if r["total"] is None:
            continue
        if r["total"] != prev:
            rank = j
        r["rank"] = rank
        prev = r["total"]
    return result


def filters():
    args = request.args
    rows = candidates(args.get("role") or None)
    term = args.get("search", "").strip().casefold()
    if term:
        rows = [
            r
            for r in rows
            if any(term in r[k].casefold() for k in ("name", "roll", "email"))
        ]
    if args.get("status"):
        rows = [r for r in rows if r["status"] == args["status"]]
    for key, lower in [("min", True), ("max", False)]:
        if args.get(key):
            try:
                n = float(args[key])
            except ValueError:
                abort(400, "Invalid score filter")
            rows = [
                r
                for r in rows
                if r["total"] is not None
                and (r["total"] >= n if lower else r["total"] <= n)
            ]
    if args.get("order") == "asc":
        rows.sort(key=lambda r: (r["total"] is None, r["total"] or 0))
    return rows


@bp.get("/dashboard")
def dashboard():
    db = database()
    rows = candidates()
    interviews = list(db.interviews.find({}, {"status": 1}))
    status = Counter(i["status"] for i in interviews)
    scores = [r["percentage"] for r in rows if r["percentage"] is not None]
    bands = {"0–49": 0, "50–69": 0, "70–84": 0, "85–100": 0}
    for x in scores:
        bands[
            "0–49" if x < 50 else "50–69" if x < 70 else "70–84" if x < 85 else "85–100"
        ] += 1
    return dict(
        metrics=dict(
            Students=len(rows),
            Interviews=len(interviews),
            Completed=status["Completed"] + status["Submitted"],
            Pending=sum(v for k, v in status.items() if k not in FINAL),
            Terminated=status["Terminated"],
            Shortlisted=sum(r.get("selection") == "Shortlisted" for r in rows),
            Rejected=sum(r.get("selection") == "Rejected" for r in rows),
            Average=round(sum(scores) / len(scores), 1) if scores else None,
        ),
        status=dict(status),
        scores=bands,
        roles=dict(Counter(r["position"] for r in rows if r.get("position"))),
    )


@bp.get("/candidates")
@bp.get("/rank-list")
def listing():
    rows = filters()
    if request.path.endswith("rank-list"):
        rows = [r for r in rows if r["rank"] is not None]
    page = max(1, request.args.get("page", 1, type=int))
    size = min(100, max(1, request.args.get("size", 20, type=int)))
    return dict(items=rows[(page - 1) * size : page * size], total=len(rows))


@bp.get("/candidates/export")
def export():
    rows = filters()
    keys = [
        "rank",
        "name",
        "roll",
        "email",
        "position",
        "date",
        "status",
        "total",
        "percentage",
        "communication",
        "camera",
        "tabs",
        "selection",
        "emailState",
    ]
    data = [keys] + [[r.get(k) for k in keys] for r in rows]
    data = [
        [
            (
                "'" + x
                if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@"))
                else x
            )
            for x in line
        ]
        for line in data
    ]
    stream = io.BytesIO()
    ext = request.args.get("format", "csv")
    if ext == "xlsx":
        wb = Workbook()
        for line in data:
            wb.active.append(line)
        wb.save(stream)
    elif ext == "csv":
        txt = io.StringIO(newline="")
        csv.writer(txt).writerows(data)
        stream.write(txt.getvalue().encode("utf-8-sig"))
    else:
        abort(400, "Invalid format")
    stream.seek(0)
    return send_file(stream, as_attachment=True, download_name="candidates." + ext)


@bp.get("/candidates/<key>")
@bp.get("/candidates/<key>/report")
def detail(key):
    i = get_item(key)
    return {
        **row(i),
        "rank": next((r["rank"] for r in candidates() if r["id"] == key), None),
        **{
            k: i.get(k)
            for k in (
                "questions",
                "report",
                "start",
                "end",
                "violations",
                "audit",
                "policy",
                "evaluation",
                "cameraVerified",
                "version",
                "retakeGranted",
            )
        },
        "history": [
            dict(id=str(h["_id"]), attempt=h["attempt"], status=h["status"])
            for h in database()
            .interviews.find({"owner": i["owner"]}, {"attempt": 1, "status": 1})
            .sort("attempt", -1)
        ],
    }


@bp.get("/candidates/<key>/resume")
def resume(key):
    i = get_item(key)
    doc = database().resumes.find_one({"_id": i["resume"]})
    if not doc:
        abort(404, "Resume not found")
    return send_file(
        io.BytesIO(doc["data"]),
        as_attachment=True,
        download_name=doc["name"],
        mimetype="application/octet-stream",
    )


@bp.put("/candidates/<key>/marks")
def marks(key):
    i = get_item(key)
    data = body()
    if not i.get("report") or data.get("version") != i["version"]:
        abort(409, "Refresh the evaluated report before editing")
    reason = field(data, "reason", 500)
    q = next((q for q in i["questions"] if q["id"] == data.get("questionId")), None)
    mark = data.get("marks")
    if not q or type(mark) not in (int, float) or not 0 <= mark <= i["policy"]["marks"]:
        abort(400, "Invalid mark")
    old = q["grade"]["marks"]
    q["grade"]["marks"] = round(mark, 2)
    change(
        i,
        dict(
            questions=i["questions"],
            report=ai.totals(i, i["report"]["feedback"]),
            audit=i["audit"]
            + [
                event(
                    "Mark override", question=q["id"], old=old, new=mark, reason=reason
                )
            ],
        ),
    )
    return {"ok": True}


@bp.post("/candidates/<key>/retake")
def retake(key):
    i = get_item(key)
    cfg = settings()
    if (
        i["status"] not in FINAL
        or not cfg["retakes"]
        or i["attempt"] > cfg["maxRetakes"]
    ):
        abort(409, "Retake unavailable under current policy")
    if not i.get("retakeGranted"):
        change(
            i, dict(retakeGranted=True, audit=i["audit"] + [event("Retake authorized")])
        )
    return {"ok": True}


@bp.post("/candidates/<key>/<decision>")
def select(key, decision):
    if decision not in ("shortlist", "reject"):
        abort(404)
    i = get_item(key)
    if i["status"] not in FINAL:
        abort(409, "Interview has not ended")
    label = {"shortlist": "Shortlisted", "reject": "Rejected"}[decision]
    if i.get("selection") == label:
        return {"ok": True, "emailState": i.get("emailState")}
    if i.get("emailState") in ("Sending", "Queued"):
        abort(409, "Previous email is pending")
    change(
        i,
        dict(
            selection=label,
            emailState="Queued",
            mailId=str(ObjectId()),
            audit=i["audit"] + [event(label)],
        ),
    )
    return {"ok": True, "emailState": "Queued"}


@bp.post("/email/retry")
def retry():
    i = get_item(field(body(), "id", 24))
    if i.get("emailState") not in ("Failed", "Unconfirmed"):
        abort(409, "Email is not eligible for retry")
    change(
        i,
        dict(emailState="Queued", audit=i["audit"] + [event("Email retry authorized")]),
    )
    return {"ok": True}


@bp.route("/settings", methods=["GET", "PUT"])
def configuration():
    if request.method == "PUT":
        data = body()
        if "smtp" in data:
            cfg = data["smtp"]
            if not isinstance(cfg, dict):
                abort(400, "Invalid SMTP configuration")
            fields = {k: field(cfg, k, 254, 0) for k in ("host", "username", "sender")}
            if fields["sender"] and not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+", fields["sender"]
            ):
                abort(400, "Invalid sender email")
            if (
                type(cfg.get("port")) != int
                or not 1 <= cfg["port"] <= 65535
                or cfg.get("security") not in ("SSL", "STARTTLS")
            ):
                abort(400, "Invalid SMTP transport")
            fields.update(port=cfg["port"], security=cfg["security"])
            if cfg.get("password"):
                fields["encrypted"] = Fernet(os.environ["SETTINGS_KEY"]).encrypt(
                    field(cfg, "password", 500, 1, False).encode()
                )
            database().settings.update_one(
                {"_id": "smtp"}, {"$set": fields}, upsert=True
            )
        else:
            database().settings.update_one(
                {"_id": "platform"}, {"$set": validate_settings(data)}, upsert=True
            )
    return dict(policy=settings(), smtp=smtp())
