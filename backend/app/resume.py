import io
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path
from docx import Document
from pypdf import PdfReader
from flask import abort
from werkzeug.utils import secure_filename


def extract_pdf_text(pdf_file):
    reader = PdfReader(io.BytesIO(pdf_file))
    return "\n".join(page.extract_text() or "" for page in reader.pages).strip()


def read_resume(upload):
    name = secure_filename(upload.filename or "")
    ext = Path(name).suffix.lower()
    data = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        abort(413, "Resume exceeds 5 MB")
    try:
        if ext == ".pdf" and data.startswith(b"%PDF-"):
            text = extract_pdf_text(data)
        elif ext == ".docx" and data.startswith(b"PK"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(e.file_size for e in archive.infolist()) > 32 * 1024 * 1024:
                    raise ValueError()
                if "word/document.xml" not in archive.namelist():
                    raise ValueError()
            doc = Document(io.BytesIO(data))
            text = "\n".join(
                [p.text for p in doc.paragraphs]
                + [c.text for t in doc.tables for row in t.rows for c in row.cells]
            )
        elif ext == ".doc" and data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "resume.doc"
                path.write_bytes(data)
                out = subprocess.run(
                    [os.getenv("ANTIWORD_PATH", "antiword"), str(path)],
                    capture_output=True,
                    timeout=10,
                    check=True,
                )
                text = out.stdout.decode("utf-8", "replace")
        else:
            raise ValueError()
    except FileNotFoundError:
        abort(
            422,
            "Legacy DOC requires antiword. Upload DOCX/PDF or configure ANTIWORD_PATH.",
        )
    except Exception:
        abort(
            422, "Could not read this file. Upload a valid text-based PDF, DOC or DOCX."
        )
    if len(text.strip()) < 20:
        abort(422, "Insufficient readable text. Use a text-based resume.")
    return name, data, text[:18000]
