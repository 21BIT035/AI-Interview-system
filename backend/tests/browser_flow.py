"""Reproducible browser acceptance test with synthetic provider responses and local TLS mail. Test databases are uniquely named."""

import os, sys, time, json, ssl, secrets, threading, tempfile
from pathlib import Path
from werkzeug.serving import make_server
from werkzeug.security import generate_password_hash
from flask import Flask, request, jsonify
from cryptography.fernet import Fernet
from aiosmtpd.controller import Controller
from playwright.sync_api import sync_playwright, expect
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.worker import start_workers
from test_workflow import resume, fixture_response

# Run with Vite running on 5173 and Flask stopped. The harness starts its own API.
mongo = MongoClient(os.getenv("TEST_MONGO_URI", "mongodb://127.0.0.1:27017"))
db = mongo["cadence_browser_" + secrets.token_hex(6)]
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from datetime import datetime, timedelta, timezone

scratch = tempfile.TemporaryDirectory()
folder = Path(scratch.name)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "localhost")])
today = datetime.now(timezone.utc)
cert = (
    x509.CertificateBuilder()
    .subject_name(name)
    .issuer_name(name)
    .public_key(key.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(today - timedelta(minutes=1))
    .not_valid_after(today + timedelta(days=1))
    .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
    .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
    .add_extension(
        x509.KeyUsage(True, False, True, False, False, True, True, False, False), True
    )
    .add_extension(
        x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), False
    )
    .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
    .sign(key, hashes.SHA256())
)
cert_path = folder / "testcert.pem"
key_path = folder / "testkey.pem"
cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
key_path.write_bytes(
    key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
)
os.environ.update(
    NO_PROXY="localhost,127.0.0.1",
    JWT_SECRET=secrets.token_hex(32),
    SETTINGS_KEY=Fernet.generate_key().decode(),
    GROQ_API_KEY="test-fixture",
    GROQ_BASE_URL="http://127.0.0.1:5104",
    SMTP_HOST="localhost",
    SMTP_PORT="5525",
    SMTP_SECURITY="STARTTLS",
    SMTP_SENDER="hr@example.test",
    SSL_CERT_FILE=str(cert_path),
)


class Sink:
    received = []

    async def handle_DATA(self, server, session, envelope):
        self.received.append(envelope.content)
        return "250 accepted"


context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(cert_path, key_path)
sink = Sink()
smtp = Controller(sink, hostname="127.0.0.1", port=5525, tls_context=context)
smtp.start()


def serve(app, port):
    srv = make_server("127.0.0.1", port, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()


fixture = Flask("fixture")


@fixture.post("/openai/v1/chat/completions")
@fixture.post("/chat/completions")
def chat():
    m = request.json["messages"]
    result = fixture_response("", m[0]["content"], json.loads(m[1]["content"]), 0)
    return jsonify(
        id="fixture",
        object="chat.completion",
        created=int(time.time()),
        model="fixture",
        choices=[
            {
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(result)},
                "finish_reason": "stop",
            }
        ],
    )


@fixture.post("/audio/transcriptions")
@fixture.post("/openai/v1/audio/transcriptions")
def transcribe():
    assert request.files["file"].read()
    return "A queue stores work until a consumer acknowledges it."


serve(fixture, 5104)
app = create_app(db)
db.users.insert_one(
    dict(
        email="hr@example.test",
        role="admin",
        name="Test HR",
        password=generate_password_hash("long-test-password"),
    )
)
db.settings.insert_one({"_id": "platform", "speech": "groq"})
start_workers(app)
serve(app, 5000)
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("TEST_CHROMIUM"),
        headless=True,
        args=[
            "--no-sandbox",
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
        ],
    )
    ctx = browser.new_context(permissions=["microphone", "camera"])
    page = ctx.new_page()
    exceptions = []
    page.on("pageerror", lambda exc: exceptions.append(str(exc)))
    page.set_default_timeout(12000)
    page.add_init_script(
        "window.spokenQuestions=[]; speechSynthesis.speak=(u)=>window.spokenQuestions.push(u.text)"
    )
    page.goto("http://localhost:5173/register")
    page.get_by_label("Full name").fill("Test Student")
    page.get_by_label("Email address").fill("student@example.test")
    page.get_by_label("Roll number").fill("SR01")
    page.get_by_label("Password", exact=True).fill("long-test-password")
    page.get_by_label("Confirm password").fill("long-test-password")
    page.get_by_role("button", name="Create account").click()
    page.wait_for_url("**/login")

    def login(email):
        page.get_by_label("Email address").fill(email)
        page.get_by_label("Password", exact=True).fill("long-test-password")
        page.get_by_role("button", name="Sign in").click()

    login("student@example.test")
    page.get_by_role("link", name="Start interview").click()
    page.get_by_role("combobox").click()
    page.locator(".ant-select-item-option-content").filter(
        has_text="Software engineer"
    ).click()
    page.locator("input[type=file]").set_input_files(
        {
            "name": "cv.docx",
            "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "buffer": resume().getvalue(),
        }
    )
    page.get_by_role("button", name="Ready for interview").click()
    page.get_by_role("button", name="Test devices").click()
    page.get_by_role("button", name="Start interview").click()
    expect(page.get_by_role("heading", name="Explain technique 1?")).to_be_visible()
    page.get_by_role("button", name="Record answer").click()
    page.wait_for_timeout(1500)
    page.get_by_role("button", name="Stop microphone").click()
    expect(page.locator("#transcript")).to_have_value(
        "A queue stores work until a consumer acknowledges it."
    )
    page.locator("#transcript").fill(
        "Reviewed answer about queues and acknowledgments."
    )
    page.get_by_role("button", name="Next question").click()
    expect(page.get_by_role("heading", name="Explain technique 2?")).to_be_visible()
    page.wait_for_timeout(2000)
    assert page.evaluate("window.spokenQuestions") == [
        "Explain technique 1?",
        "Explain technique 2?",
    ]
    page.get_by_role("button", name="Submit interview", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Submit interview").click()
    expect(page.get_by_text("Thank you for your interview")).to_be_visible()
    page.get_by_role("button", name="Return to dashboard").click()
    page.get_by_role("button", name="Log out").click()
    page.goto("http://localhost:5173/hr/login")
    login("hr@example.test")
    page.get_by_role("link", name="View candidates").click()
    page.get_by_role("link", name="Test Student").click()
    expect(page.get_by_text("8 / 150", exact=True)).to_be_visible()
    page.get_by_role("button", name="Shortlist", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Confirm", exact=True).click()
    for _ in range(40):
        if sink.received:
            break
        time.sleep(0.15)
    assert len(sink.received) == 1
    assert b"student@example.test" in sink.received[0]
    page.get_by_role("link", name="Rank list").click()
    expect(page.get_by_role("link", name="Test Student")).to_be_visible()
    assert not exceptions, exceptions
    print(
        "Browser workflow, matching TTS calls, microphone capture, STT HTTP, SMTP STARTTLS delivery, ranking: PASS"
    )
    browser.close()
smtp.stop()
mongo.drop_database(db.name)
mongo.close()
scratch.cleanup()
