"""Lexical retrieval with Persian normalization and page-level provenance."""

import io
import math
import re
from collections import Counter
from pathlib import Path

from fastapi import HTTPException
from pypdf import PdfReader

MAX_BYTES = 5 * 1024 * 1024
MAX_CHARS = 400_000


def extract(name: str, raw: bytes):
    if not raw or len(raw) > MAX_BYTES:
        raise HTTPException(413, "فایل خالی است یا بیشتر از ۵ مگابایت حجم دارد.")
    ext = Path(name).suffix.lower()
    if ext == ".pdf":
        try:
            pdf = PdfReader(io.BytesIO(raw))
            if pdf.is_encrypted or len(pdf.pages) > 120:
                raise HTTPException(422, "فقط PDF بدون رمز تا ۱۲۰ صفحه قابل استفاده است.")
            pages = []
            total = 0
            for page in pdf.pages:
                value = page.extract_text() or ""
                total += len(value)
                if total > MAX_CHARS:
                    raise HTTPException(413, "متن فایل بیش از حد طولانی است.")
                pages.append(value)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(422, "خواندن این PDF ممکن نشد.") from exc
    elif ext in {".txt", ".md"}:
        try:
            pages = [raw.decode("utf-8-sig")]
        except UnicodeDecodeError as exc:
            raise HTTPException(422, "فایل متنی باید با UTF-8 ذخیره شده باشد.") from exc
    else:
        raise HTTPException(415, "فایل متنی، مارک‌داون یا PDF انتخاب کنید.")
    if sum(map(len, pages)) > MAX_CHARS:
        raise HTTPException(413, "متن فایل بیش از ۴۰۰ هزار نویسه است.")
    chunks = []
    for number, page_text in enumerate(pages, 1):
        content = re.sub(r"\s+", " ", page_text.replace("\x00", " ")).strip()
        for start in range(0, len(content), 680):
            if content[start : start + 800]:
                chunks.append((number, content[start : start + 800]))
            if start + 800 >= len(content):
                break
    if not chunks:
        raise HTTPException(422, "متن قابل خواندن پیدا نشد. برای اسکن، ابتدا OCR انجام بده.")
    return chunks


TABLE = str.maketrans("يكى۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "یکی01234567890123456789")
STOP = {
    "از",
    "این",
    "است",
    "در",
    "به",
    "با",
    "برای",
    "و",
    "را",
    "که",
    "یک",
    "یا",
    "چه",
    "چطور",
    "های",
    "رو",
    "هم",
    "تا",
    "آن",
    "من",
    "کن",
    "می",
    "the",
    "is",
    "of",
    "a",
    "to",
    "and",
    "what",
    "in",
}


def tokens(text):
    text = re.sub(r"[\u064b-\u065f\u200c]", "", text.casefold().translate(TABLE))
    return [t for t in re.findall(r"\w+", text) if t not in STOP]


def retrieve(rows, query, limit=3):
    """BM25 ranking. For generic summaries cover different positions in the text."""
    if not rows:
        return []
    docs = [Counter(tokens(r["content"])) for r in rows]
    terms = set(tokens(query))
    lengths = [sum(d.values()) for d in docs]
    avg = max(sum(lengths) / len(rows), 1)
    document_frequency = Counter(k for d in docs for k in d if k in terms)
    weights = {
        k: math.log(1 + (len(docs) - df + 0.5) / (df + 0.5)) for k, df in document_frequency.items()
    }
    ranked = []
    for i, doc in enumerate(docs):
        norm = 1.5 * (0.25 + 0.75 * lengths[i] / avg)
        score = sum(weights[k] * doc[k] * 2.5 / (doc[k] + norm) for k in doc if k in weights)
        if score:
            ranked.append((score, i))
    indices = [i for _, i in sorted(ranked, key=lambda pair: (-pair[0], pair[1]))[:limit]]
    if not indices:
        indices = sorted({round(i * (len(rows) - 1) / max(1, limit - 1)) for i in range(limit)})
    return [rows[i] for i in indices]
