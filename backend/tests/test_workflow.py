"""Integration suite. Uses a unique, disposable MongoDB database for each test."""

import io
import os
import secrets
import unittest
from unittest.mock import patch
from docx import Document
from pymongo import MongoClient
from werkzeug.security import generate_password_hash
from cryptography.fernet import Fernet
from app import create_app, ai
from app.worker import ai_step, mail_step
from app.store import now
from bson import ObjectId


def fixture_response(model, instruction, data, budget):
    if "distinct clear" in instruction:
        count = int(instruction.split()[2])
        return {
            "questions": [
                {
                    "question": f"Explain technique {n + 1}?",
                    "criteria": "Explain the mechanism and a trade-off.",
                }
                for n in range(count)
            ]
        }
    if "Score each" in instruction:
        return {
            **dict.fromkeys(ai.DIMENSIONS, 8),
            "feedback": "Correct mechanism; explain the trade-off.",
        }
    return {"feedback": "Review the trade-off in a follow-up."}


def resume():
    b = io.BytesIO()
    d = Document()
    d.add_paragraph(
        "Student project implementing distributed queues and testing retry behaviour."
    )
    d.save(b)
    b.seek(0)
    return b


class Workflow(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(
            os.environ,
            {
                "JWT_SECRET": secrets.token_hex(32),
                "SETTINGS_KEY": Fernet.generate_key().decode(),
            },
        )
        self.env.start()
        self.mongo = MongoClient(
            os.getenv("TEST_MONGO_URI", "mongodb://127.0.0.1:27017"),
            serverSelectionTimeoutMS=3000,
        )
        self.db = self.mongo["cadence_test_" + secrets.token_hex(8)]
        self.app = create_app(self.db)
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.c = self.app.test_client()
        self.admin_user = "hr@example.test"
        self.db.users.insert_one(
            dict(
                email=self.admin_user,
                role="admin",
                name="Test HR",
                password=generate_password_hash("long-test-password"),
            )
        )
        self.admin = self.login(self.admin_user, "admin")
        self.student = self.register("first")
        self.provider = patch("app.ai.completion", side_effect=fixture_response)
        self.provider.start()

    def tearDown(self):
        self.provider.stop()
        self.ctx.pop()
        self.mongo.drop_database(self.db.name)
        self.mongo.close()
        self.env.stop()

    def login(self, email, role):
        result = self.c.post(
            "/api/auth/login",
            json=dict(email=email, password="long-test-password", portal=role),
        )
        self.assertEqual(result.status_code, 200, result.json)
        return {"Authorization": "Bearer " + result.json["token"]}

    def register(self, name):
        result = self.c.post(
            "/api/auth/register",
            json=dict(
                email=name + "@example.test",
                name=name,
                roll=name,
                password="long-test-password",
                confirm="long-test-password",
            ),
        )
        self.assertEqual(result.status_code, 201)
        return self.login(name + "@example.test", "student")

    def prepare(self):
        r = self.c.post(
            "/api/interviews/prepare",
            data={"resume": (resume(), "resume.docx"), "role": "Software engineer"},
            headers=self.student,
        )
        self.assertIn(r.status_code, (200, 202), r.json)
        return "/api/interviews/" + r.json["id"]

    def post(self, base, action, data=None):
        return self.c.post(base + "/" + action, headers=self.student, json=data or {})

    def start(self):
        base = self.prepare()
        self.assertEqual(self.post(base, "start").status_code, 409)
        ai_step()
        self.assertEqual(
            self.post(base, "start", {"microphone": True}).status_code, 400
        )
        r = self.post(
            base, "start", {"microphone": True, "camera": True, "fullscreen": True}
        )
        self.assertEqual(r.status_code, 200, r.json)
        self.assertNotIn("criteria", r.json["question"])
        return base, r.json["question"]["id"]

    def test_full_interview_review_and_decision(self):
        base, q = self.start()
        name = base.split("/")[-1]
        detail = "/api/admin/candidates/" + name
        other = self.register("other")
        self.assertEqual(self.c.get(base + "/status", headers=other).status_code, 404)
        self.assertEqual(self.c.get(detail, headers=self.student).status_code, 403)
        for n in range(15):
            answer = dict(questionId=q, answer=f"My answer number {n + 1}", revision=1)
            self.assertEqual(self.post(base, "answers", answer).status_code, 200)
            r = self.post(base, "submit" if n == 14 else "next", answer)
            self.assertEqual(r.status_code, 200, r.json)
            if n != 14:
                self.assertEqual(self.post(base, "next", answer).status_code, 409)
                q = r.json["question"]["id"]
        self.assertEqual(r.json["status"], "Completed")
        for _ in range(16):
            self.assertTrue(ai_step())
        doc = self.c.get(detail, headers=self.admin).json
        self.assertEqual(doc["report"]["total"], 120)
        self.assertEqual(doc["report"]["maximum"], 150)
        self.assertEqual(doc["report"]["answered"], 15)
        self.assertNotIn(
            "result",
            self.c.get("/api/student/dashboard", headers=self.student).json[
                "interviews"
            ][0],
        )
        r = self.c.put(
            detail + "/marks",
            headers=self.admin,
            json=dict(
                questionId=q,
                marks=10,
                version=doc["version"],
                reason="Reviewed answer evidence",
            ),
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            self.c.get("/api/admin/rank-list", headers=self.admin).json["items"][0][
                "total"
            ],
            122,
        )
        self.assertEqual(
            self.c.get(detail + "/resume", headers=self.admin).data[:2], b"PK"
        )
        for ext in ("xlsx", "csv"):
            self.assertEqual(
                self.c.get(
                    "/api/admin/candidates/export?format=" + ext, headers=self.admin
                ).status_code,
                200,
            )
        for _ in range(2):
            self.assertEqual(
                self.c.post(detail + "/shortlist", headers=self.admin).status_code, 200
            )
        with patch("app.mail.deliver", side_effect=ValueError()):
            mail_step()
        self.assertEqual(
            self.c.get(detail, headers=self.admin).json["emailState"], "Failed"
        )
        self.c.post("/api/admin/email/retry", headers=self.admin, json={"id": name})
        with patch("app.mail.deliver") as send:
            self.assertTrue(mail_step())
            self.assertFalse(mail_step())
            send.assert_called_once()
        self.assertEqual(
            self.c.get(detail, headers=self.admin).json["emailState"],
            "Accepted by SMTP",
        )
        self.c.put(
            "/api/admin/settings",
            headers=self.admin,
            json={"visible": True, "retakes": True},
        )
        self.assertEqual(
            self.c.post(detail + "/retake", headers=self.admin).status_code, 200
        )
        self.assertEqual(
            self.c.get("/api/student/dashboard", headers=self.student).json[
                "interviews"
            ][0]["result"]["total"],
            122,
        )
        self.assertNotEqual(self.prepare(), base)

    def test_deadline_and_provider_recovery(self):
        base, q = self.start()
        key = ObjectId(base.split("/")[-1])
        self.post(
            base, "answers", dict(questionId=q, revision=1, answer="Preserve my answer")
        )
        self.db.interviews.update_one(
            {"_id": key},
            {"$set": {"questionStart": now() - 121, "questionEnd": now() - 1}},
        )
        r = self.post(
            base, "answers", dict(questionId=q, revision=2, answer="Late change")
        )
        self.assertEqual(r.status_code, 409)
        self.db.interviews.update_one({"_id": key}, {"$set": {"deadline": now() - 1}})
        self.assertEqual(
            self.c.get(base + "/status", headers=self.student).json["status"],
            "Submitted",
        )
        with patch("app.ai.grade", side_effect=TimeoutError()):
            ai_step()
        doc = self.db.interviews.find_one({"_id": key})
        self.assertEqual(doc["questions"][0]["answer"], "Preserve my answer")
        self.assertEqual(doc["evaluation"], "Retrying")
        self.db.interviews.update_one({"_id": key}, {"$set": {"due": now()}})
        for _ in range(16):
            ai_step()
        doc = self.db.interviews.find_one({"_id": key})
        self.assertEqual(doc["report"]["unanswered"], 14)
        self.assertEqual(doc["report"]["total"], 8)

    def test_violation_and_generation_retry(self):
        base = self.prepare()
        key = ObjectId(base.split("/")[-1])
        with patch("app.ai.generate", side_effect=TimeoutError()):
            for _ in range(3):
                self.db.interviews.update_one({"_id": key}, {"$set": {"due": now()}})
                ai_step()
        self.assertEqual(
            self.c.get(base + "/status", headers=self.student).json["status"],
            "Generation failed",
        )
        self.assertEqual(self.prepare(), base)
        ai_step()
        r = self.post(
            base, "start", dict(microphone=True, camera=True, fullscreen=True)
        )
        q = r.json["question"]["id"]
        r = self.post(
            base,
            "violation",
            dict(kind="tab_hidden", questionId=q, revision=1, answer="Draft at exit"),
        )
        self.assertEqual(r.json["status"], "Terminated")
        self.assertEqual(self.post(base, "start").status_code, 409)
        self.assertEqual(
            self.db.interviews.find_one({"_id": key})["questions"][0]["answer"],
            "Draft at exit",
        )
        r = self.c.post("/api/interviews/prepare", headers=self.student)
        self.assertEqual(r.status_code, 409)

    def test_validation_auth_and_settings(self):
        self.assertEqual(
            self.c.post(
                "/api/interviews/prepare",
                headers=self.student,
                data={"role": "Test", "resume": (io.BytesIO(b"invalid"), "test.pdf")},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.c.put(
                "/api/student/profile", headers=self.student, json={"roll": "X"}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.c.put(
                "/api/admin/settings", headers=self.admin, json={"count": 0}
            ).status_code,
            400,
        )
        r = self.c.put(
            "/api/admin/settings",
            headers=self.admin,
            json={
                "smtp": dict(
                    host="test.local",
                    port=465,
                    security="SSL",
                    sender="admin@example.test",
                    username="mail",
                    password="private-fixture",
                )
            },
        )
        self.assertEqual(r.status_code, 200, r.json)
        self.assertNotIn(b"private-fixture", r.data)
        self.assertNotIn("password", r.json["smtp"])
        self.c.post("/api/auth/logout", headers=self.student)
        self.assertEqual(
            self.c.get("/api/auth/me", headers=self.student).status_code, 401
        )

    def test_testing_mode_manual_deadline_and_settings_snapshot(self):
        self.c.put(
            "/api/admin/settings",
            headers=self.admin,
            json=dict(camera=False, autoSubmit=False, seconds=5, count=2, minutes=1),
        )
        base = self.prepare()
        ai_step()
        self.c.put("/api/admin/settings", headers=self.admin, json={"camera": True})
        self.assertEqual(
            self.post(
                base, "start", dict(microphone=False, camera=False, fullscreen=True)
            ).status_code,
            400,
        )
        r = self.post(
            base, "start", dict(microphone=True, camera=False, fullscreen=True)
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json["policy"]["camera"])
        self.db.interviews.update_one(
            {"_id": ObjectId(base.split("/")[-1])}, {"$set": {"deadline": now() - 1}}
        )
        self.assertEqual(
            self.c.get(base + "/status", headers=self.student).json["status"],
            "Awaiting submission",
        )
        self.assertEqual(self.post(base, "answers").status_code, 409)
        self.assertEqual(self.post(base, "submit").json["status"], "Submitted")
        self.assertEqual(self.post(base, "submit").json["status"], "Submitted")

    def test_duplicates_password_and_rate_limits(self):
        res = self.c.post(
            "/api/auth/register",
            json=dict(
                email="different@example.test",
                name="Duplicate",
                roll="first",
                password="long-test-password",
                confirm="long-test-password",
            ),
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(
            self.c.put(
                "/api/student/profile",
                headers=self.student,
                json=dict(
                    password="updated-password", oldPassword="long-test-password"
                ),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.c.get("/api/auth/me", headers=self.student).status_code, 401
        )
        for _ in range(32):
            res = self.c.post(
                "/api/auth/login",
                json={
                    "email": "nobody@example.test",
                    "password": "wrong",
                    "portal": "admin",
                },
            )
        self.assertEqual(res.status_code, 429)

    def test_role_ranks_and_audit_on_overrides(self):
        base, q = self.start()
        self.post(base, "submit", dict(questionId=q, revision=1, answer="First answer"))
        for _ in range(16):
            ai_step()
        first = self.db.interviews.find_one()
        import copy

        for name, role in [
            ("second", "Software engineer"),
            ("third", "Quality engineer"),
        ]:
            self.register(name)
            user = self.db.users.find_one({"email": name + "@example.test"})
            doc = copy.deepcopy(first)
            doc.update(
                _id=ObjectId(),
                owner=user["_id"],
                role=role,
                candidate={
                    k: user[k] for k in ("name", "email", "role", "roll", "registered")
                },
            )
            self.db.interviews.insert_one(doc)

        def rank(scope=""):
            return self.c.get("/api/admin/rank-list" + scope, headers=self.admin).json[
                "items"
            ]

        self.assertEqual([r["rank"] for r in rank()], [1, 1, 1])
        self.assertEqual(len(rank("?role=Software%20engineer")), 2)
        self.assertEqual(
            self.c.put(
                "/api/admin/candidates/" + str(first["_id"]) + "/marks",
                headers=self.admin,
                json=dict(
                    questionId=q,
                    version=first["version"],
                    marks=9,
                    reason="Correct reasoning",
                ),
            ).status_code,
            200,
        )
        self.assertEqual([r["rank"] for r in rank()], [1, 2, 2])
        self.assertEqual(
            self.db.interviews.find_one({"_id": first["_id"]})["audit"][-1]["actor"],
            self.admin_user,
        )
