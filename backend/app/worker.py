"""Durable jobs. One claim covers one generation request, rubric row, or report."""

import logging
import threading
import time
from bson import ObjectId
from . import ai, mail
from .interview import reconcile
from .store import database, now
from werkzeug.exceptions import Conflict


def ai_step():
    col = database().interviews
    t = now()
    token = str(ObjectId())
    item = col.find_one_and_update(
        {
            "$or": [
                {"status": "Generating"},
                {"evaluation": {"$in": ["Queued", "Retrying"]}},
            ],
            "due": {"$lte": t},
        },
        {"$set": {"due": t + 240, "lease": token}},
        sort=[("due", 1)],
        return_document=True,
    )
    if not item:
        return False
    try:
        if item["status"] == "Generating":
            resume = database().resumes.find_one({"_id": item["resume"]}, {"text": 1})
            update = dict(
                questions=ai.generate(item, resume["text"]), status="Ready", retries=0
            )
        else:
            qs = item["questions"]
            index = next((j for j, q in enumerate(qs) if "grade" not in q), None)
            if index is None:
                update = dict(
                    report=ai.totals(item, ai.summary(item)),
                    evaluation="Evaluated",
                    retries=0,
                )
            else:
                update = {
                    f"questions.{index}.grade": ai.grade(item, qs[index]),
                    "due": now(),
                    "retries": 0,
                    "evaluation": "Queued",
                }
    except Exception as exc:
        logging.warning("AI job %s failed (%s)", item["_id"], type(exc).__name__)
        retry = item.get("retries", 0) + 1
        update = dict(retries=retry, due=now() + min(600, 5 * 2 ** min(retry, 7)))
        if item["status"] == "Generating" and retry >= 3:
            update.update(
                status="Generation failed",
                generationError="Question generation failed. Check the AI configuration and retry preparation.",
            )
        elif item["status"] != "Generating":
            update["evaluation"] = "Retrying"
    col.update_one(
        {"_id": item["_id"], "lease": token},
        {"$set": update, "$unset": {"lease": ""}, "$inc": {"version": 1}},
    )
    return True


def mail_step():
    col = database().interviews
    col.update_many(
        {"emailState": "Sending", "mailStart": {"$lt": now() - 180}},
        {"$set": {"emailState": "Unconfirmed"}},
    )
    item = col.find_one_and_update(
        {"emailState": "Queued"},
        {"$set": {"emailState": "Sending", "mailStart": now()}, "$inc": {"version": 1}},
        return_document=True,
    )
    if not item:
        return False
    try:
        mail.deliver(item)
        state = "Accepted by SMTP"
    except (TimeoutError, ConnectionError, mail.smtplib.SMTPServerDisconnected):
        state = "Unconfirmed"
    except Exception as exc:
        logging.warning("Email job %s failed (%s)", item["_id"], type(exc).__name__)
        state = "Failed"
    col.update_one(
        {"_id": item["_id"], "mailId": item["mailId"]},
        {
            "$set": {"emailState": state},
            "$push": {
                "audit": {
                    "event": "Email " + state,
                    "time": now(),
                    "actor": "SMTP worker",
                }
            },
            "$inc": {"version": 1},
        },
    )
    return True


def start_workers(app):
    def loop(task, delay):
        while True:
            try:
                with app.app_context():
                    busy = task()
            except Exception:
                logging.exception("Worker operation failed")
                busy = False
            time.sleep(0.05 if busy else delay)

    def expire():
        t = now()
        for i in database().interviews.find(
            {
                "status": "Active",
                "$or": [{"deadline": {"$lte": t}}, {"questionEnd": {"$lte": t}}],
            }
        ):
            try:
                reconcile(i, t)
            except Conflict:
                pass

    for task, delay in ((ai_step, 1), (mail_step, 2), (expire, 1)):
        threading.Thread(target=loop, args=(task, delay), daemon=True).start()
