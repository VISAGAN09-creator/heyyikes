"""Bounded Linux child. A password arrives only through the pipe on stdin."""
import io
import json
import math
import os
import re
import resource
import subprocess
import sys

import pdfplumber
from pypdf import PdfReader, PdfWriter


class ExtractionError(Exception):
    pass


def ocr(page):
    if max(page.width, page.height) > 1500 or min(page.width, page.height) <= 0:
        raise ExtractionError("unsupported_page_size")
    image = page.to_image(resolution=180).original
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "6"],
                            input=stream.getvalue(), capture_output=True, timeout=12, check=False)
    if result.returncode:
        raise ExtractionError("ocr_failed")
    text = result.stdout.decode("utf-8").strip()
    if not text:
        raise ExtractionError("ocr_empty")
    return text


def extract(path, password):
    pages = []
    reader = PdfReader(path, strict=True)
    if reader.is_encrypted:
        if not password or not reader.decrypt(password):
            raise ExtractionError("password_required")
        if not 1 <= len(reader.pages) <= 12:
            raise ExtractionError("page_limit")
        writer = PdfWriter()
        writer.append_pages_from_reader(reader)
        path = io.BytesIO()
        writer.write(path)
        path.seek(0)
    with pdfplumber.open(path) as pdf:
        if not 1 <= len(pdf.pages) <= 12:
            raise ExtractionError("page_limit")
        for page in pdf.pages:
            if not all(math.isfinite(v) and 0 < v <= 1500 for v in (page.width, page.height)):
                raise ExtractionError("unsupported_page_size")
            text = page.extract_text() or ""
            # A short text overlay such as a page number is insufficient for a scanned table.
            use_ocr = len(text.strip()) < 20 or bool(page.images and not any(c.isdigit() for c in text))
            if not re.search(r"(?m)^\d{2}/\d{2}/\d{4}\s", text) and any(
                abs(i["width"] * i["height"]) >= page.width * page.height * .45 for i in page.images
            ):
                use_ocr = True
            if use_ocr:
                text = ocr(page)
            lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
            if len(lines) > 160 or any(len(line) > 600 for line in lines):
                raise ExtractionError("text_limit")
            pages.append({"method": "ocr" if use_ocr else "native", "lines": lines})
    return pages


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CPU, (35, 36))
    resource.setrlimit(resource.RLIMIT_FSIZE, (24*1024**2, 24*1024**2))
    os.environ["OMP_THREAD_LIMIT"] = "1"
    try:
        result = {"pages": extract(sys.argv[1], sys.stdin.buffer.read(512).decode())}
    except ExtractionError as exc:
        result = {"error": str(exc)}
    except subprocess.TimeoutExpired:
        result = {"error": "ocr_timeout"}
    except Exception:  # noqa: BLE001 - third-party parser errors must not expose PDF content
        result = {"error": "invalid_or_unreadable_pdf"}
    print(json.dumps(result))
