"""Local, evidence-based WFA date detection for text and scanned PDFs."""

from contextlib import closing
from datetime import date
from pathlib import Path
import json
import re
import subprocess
import tempfile
import threading
import unicodedata

import pypdfium2 as pdfium
from PIL import Image

MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni",
          "Juli", "Agustus", "September", "Oktober", "November", "Desember")
MONTH_NUMBERS = {name.lower(): index + 1 for index, name in enumerate(MONTHS)}
MONTH_NUMBERS.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6,
                      "jul": 7, "agu": 8, "ags": 8, "agustvs": 8, "agt": 8,
                      "sep": 9, "sept": 9, "okt": 10, "0ktober": 10,
                      "nov": 11, "des": 12})
MONTH_PATTERN = "|".join(sorted(MONTH_NUMBERS, key=len, reverse=True))
NUMERIC_DATE = re.compile(r"(?<![\w/])([0-3OoIl]?\d)\s*[-/.]\s*([01OoIl]?\d|1[OoIl])\s*[-/.]\s*((?:19|20)[\dOoIl]{2})(?!\d)", re.I)
NAMED_DATE = re.compile(rf"(?<!\w)([0-3]?\d)\s*[-/. ]?\s*({MONTH_PATTERN})\.?\s*[-/. ]?\s*((?:19|20)\d{{2}})(?!\d)", re.I)
ISO_DATE = re.compile(r"(?<![\w/])((?:19|20)\d{2})-(\d{1,2})-(\d{1,2})(?!\d)")


def find_date(text, source="Teks PDF"):
    """Choose a dated reporting/execution field; leave competing dates for review."""
    text = unicodedata.normalize("NFKC", text).replace("–", "-").replace("—", "-")
    text = re.sub(r"tangg[ae][l1i!]\.?", "tanggal", text, flags=re.I)
    text = re.sub(r"pe[l!1i]a[\sopb!]*ran", "pelaporan", text, flags=re.I)
    text = re.sub(rf"(?<!\d)([0-3])\s+(\d)(?=\s*(?:{MONTH_PATTERN})\b)", r"\1\2", text, flags=re.I)
    reporting_field = re.search(r"tanggal\s+(?:pela\s*p?oran|pelaksanaan)|waktu\s+pelaksanaan|hari\s*/\s*tanggal", text, re.I)
    candidates = {}
    for pattern in (NUMERIC_DATE, NAMED_DATE, ISO_DATE):
        for match in pattern.finditer(text):
            a, b, c = match.groups()
            try:
                if pattern is ISO_DATE:
                    value = date(int(a), int(b), int(c))
                else:
                    numeric = lambda value: int(value.lower().translate(str.maketrans({"o": "0", "i": "1", "l": "1"})))
                    month = MONTH_NUMBERS[b.lower()] if pattern is NAMED_DATE else numeric(b)
                    value = date(numeric(c), month, numeric(a))
            except (ValueError, KeyError):
                continue
            before = text[max(0, match.start() - 160):match.start()].lower()
            prior = [m.end() for p in (NUMERIC_DATE, NAMED_DATE, ISO_DATE) for m in p.finditer(before)]
            if prior:
                before = before[max(prior):]
            nearby = before[-60:]
            if re.search(r"(?:lahir|nip|nomor\s+surat|ditandatangani)\s*[:,-]?\s*$", nearby):
                continue
            score = 1
            if re.search(r"tanggal\s+(?:pela\s*p?oran|pelaksanaan)|waktu\s+pelaksanaan|hari\s*/\s*tanggal", before):
                score = 3
            elif re.search(r"(?:tanggal|tgl\.?|dilaksanakan\s+pada|dokumenta[bs]i\s+has[i1l]*\s+kerja)\s*[:,-]?\s*$", nearby):
                score = 2
            evidence = re.sub(r"\s+", " ", text[max(0, match.start() - 65):match.end() + 25]).strip()
            previous = candidates.get(value.isoformat())
            if previous is None or score > previous["score"]:
                candidates[value.isoformat()] = {"score": score, "evidence": evidence}
    if not candidates:
        return {"status": "missing", "date": None, "source": source, "evidence": "Tanggal tidak ditemukan", "candidates": []}
    top = max(item["score"] for item in candidates.values())
    best = [value for value, item in candidates.items() if item["score"] == top]
    found = len(best) == 1 and (top >= 2 or (reporting_field and len(candidates) == 1))
    return {"status": "found" if found else "review", "date": best[0] if found else None,
            "source": source, "evidence": candidates[best[0]]["evidence"], "candidates": sorted(candidates)}


def segment_date(pages, results):
    found = [(page, results[page]) for page in pages if page in results and results[page]["status"] == "found"]
    dates = sorted({result["date"] for _, result in found})
    if len(dates) == 1:
        page, result = found[0]
        return {**result, "page": page, "candidates": dates}
    if len(dates) > 1:
        return {"status": "review", "date": None, "source": "Beberapa halaman",
                "evidence": "Tanggal berbeda dalam satu bagian. Sesuaikan Per Halaman atau isi manual.", "candidates": dates}
    review = next((results[page] for page in pages if page in results and results[page]["status"] in ("review", "error")), None)
    return review or {"status": "missing", "date": None, "source": "PDF", "evidence": "Tanggal belum ditemukan", "candidates": []}


class WindowsOcr:
    """One reusable local OCR process; each request has a bounded timeout."""

    def __enter__(self):
        script = Path(__file__).resolve().parent / "scripts" / "ocr-pdf-pages.ps1"
        self.process = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        return self

    def read(self, path):
        timer = threading.Timer(30, self.process.kill)
        timer.daemon = True
        timer.start()
        try:
            self.process.stdin.write(json.dumps({"path": str(Path(path).resolve())}) + "\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError("OCR Windows berhenti atau melewati batas waktu. Coba deteksi ulang.")
            result = json.loads(line)
            if result.get("error"):
                raise RuntimeError(result["error"])
            self.last_words = result.get("words", [])
            return result["text"]
        finally:
            timer.cancel()

    def __exit__(self, *args):
        if self.process.poll() is None:
            self.process.terminate()
        self.process.communicate(timeout=5)


def read_date_cell(ocr, image, image_path):
    """Retry only the cell below a recognized date header, without nearby URLs."""
    words = ocr.last_words
    for word in words:
        if not re.fullmatch(r"tangg[ae][l1i!]\.?", word["text"], re.I):
            continue
        neighbours = [w for w in words if 0 <= w["x"] - word["x"] < word["width"] * 4
                      and abs(w["y"] - word["y"]) < word["height"] and re.search(r"pe[l!1i]", w["text"], re.I)]
        if not neighbours:
            continue
        right = max(w["x"] + w["width"] for w in (word, *neighbours))
        box = (max(0, int(word["x"] - 8)), int(word["y"] + word["height"] + 5),
               min(image.width, int(right + 8)), min(image.height, int(word["y"] + word["height"] * 5)))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        with image.crop(box) as cell:
            # Border padding improves recognition of dates close to table rules.
            from PIL import ImageOps
            with ImageOps.expand(cell, border=20, fill="white") as padded:
                padded.save(image_path)
        result = find_date("Tanggal Pelaporan\n" + ocr.read(image_path), "OCR kolom tanggal")
        if result["status"] == "found":
            return result
    return None


def detect_pdf_dates(pdf_path, lock, cancel, emit, cached=None):
    """Emit (page_index, result) without accessing Tk; OCR only when text fails."""
    cached = cached or {}
    document = None
    ocr = None
    preferred_angle = 0
    try:
        with lock:
            document = pdfium.PdfDocument(pdf_path)
            total = len(document)
        with tempfile.TemporaryDirectory(prefix="wfa-date-ocr-") as work:
            image_path = Path(work).resolve() / "page.png"
            for index in range(total):
                if cancel.is_set():
                    return
                if index in cached and cached[index]["status"] == "found":
                    emit(index, cached[index])
                    continue
                with lock, closing(document[index]) as page, closing(page.get_textpage()) as textpage:
                    text = textpage.get_text_bounded()
                result = find_date(text)
                if result["status"] != "found":
                    try:
                        if ocr is None:
                            ocr = WindowsOcr().__enter__()
                        with lock, closing(document[index]) as page:
                            scale = min(2.5, 3000 / max(page.get_size()))
                            with closing(page.render(scale=scale)) as bitmap:
                                image = bitmap.to_pil().copy()
                        try:
                            attempts = []
                            for angle in dict.fromkeys((preferred_angle, 270, 0, 90, 180)):
                                if cancel.is_set():
                                    return
                                transpose = {0: None, 90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[angle]
                                with image.transpose(transpose) if transpose is not None else image.copy() as rotated:
                                    rotated.save(image_path)
                                    detected = find_date(ocr.read(image_path), "OCR Windows")
                                    if detected["status"] != "found":
                                        detected = read_date_cell(ocr, rotated, image_path) or detected
                                detected["angle"] = angle
                                attempts.append(detected)
                                if detected["status"] == "found":
                                    preferred_angle = angle
                                    result = detected
                                    break
                                if detected["status"] == "review" and len(detected["candidates"]) == 1 and angle == preferred_angle and preferred_angle != 0:
                                    result = detected
                                    break
                            else:
                                result = next((r for r in (result, *attempts) if r["status"] == "review"), result)
                        finally:
                            image.close()
                    except Exception as error:
                        if result["status"] == "missing":
                            result = {**result, "status": "error", "evidence": str(error)}
                emit(index, result)
    finally:
        if ocr is not None:
            ocr.__exit__()
        if document is not None:
            with lock:
                document.close()
