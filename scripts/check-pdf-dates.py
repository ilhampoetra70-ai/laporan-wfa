"""Real local OCR + Tk integration check. Opens isolated test windows."""

from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import json
import sys
import threading
import time

from PIL import ImageGrab
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pdf_wfa_dates import find_date, segment_date, detect_pdf_dates
from pemisah_pdf_wfa import PDFSplitterApp, BULAN_ID

PROOF = ROOT / ".impeccable" / "review" / "pdf-date-detection"
PROOF.mkdir(parents=True, exist_ok=True)
checks = []


def check(condition, name):
    assert condition, name
    checks.append(name)


def text_pdf(path, text):
    content = f"BT /F1 14 Tf 40 700 Td ({text}) Tj ET".encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, value in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode() + value + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    path.write_bytes(output)


def wait_detection(app):
    deadline = time.monotonic() + 120
    ticks = []
    def poll():
        ticks.append(1)
        if not app.is_detecting or time.monotonic() > deadline:
            app.quit()
        else:
            app.after(40, poll)
    app.after(40, poll)
    app.mainloop()
    check(not app.is_detecting, "date worker completes")
    return len(ticks)


def capture(app, filename):
    app.lift()
    app.update()
    time.sleep(0.3)
    app.update()
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + app.winfo_width(), y + app.winfo_height())).save(PROOF / filename)


def main():
    for text, expected in (
        ("Tanggal Pelaporan: 02-10-2026", "2026-10-02"),
        ("Tanggal pelaksanaan WFA: 4 Oktober 2026", "2026-10-04"),
        ("Tanggal Pela oran 24-07-2026", "2026-07-24"),
        ("Tanggal Pe!aporan 28-07-2026", "2026-07-28"),
        ("Tanggal: 2026-10-02", "2026-10-02"),
        ("Tanggal Pelaporan: 31-02-2026", None),
        ("NIP 200008072025051003", None),
        ("Tanggal lahir: 07 Agustus 2000", None),
        ("Ampana, 1 1 Agustus 2026", None),
        ("DOKUMENTASI HASIL KERJA 02 Oktober 2026", "2026-10-02"),
        ("DOKUMENTABI HASL KERJA 30 Oktober 2026", "2026-10-30"),
        ("Tanggal Pelaporan: 02 Oktober 2026\nAmpana, 09 Oktober 2026", "2026-10-02"),
        ("Tanggal Pelaporan 02-10-2026\nTanggal Pelaporan 09-10-2026", None),
    ):
        check(find_date(text)["date"] == expected, f"parser: {text}")
    check(find_date("Ampana, 1 1 Agustus 2026")["candidates"] == ["2026-08-11"], "split OCR digits do not become wrong day 01")
    check(segment_date([0, 1], {0: find_date("Tanggal 02 Oktober 2026"), 1: find_date("Tanggal 06 Oktober 2026")})["status"] == "review", "mixed dates in a segment are not guessed")
    fixture = PROOF / "text-layer.pdf"
    text_pdf(fixture, "Tanggal Pelaksanaan WFA: 04 Oktober 2026")
    text_results = {}
    with patch("pdf_wfa_dates.WindowsOcr", side_effect=AssertionError("Text PDF must not need OCR")):
        detect_pdf_dates(fixture, threading.RLock(), threading.Event(), lambda page, result: text_results.update({page: result}))
    check(text_results[0]["date"] == "2026-10-04" and text_results[0]["source"] == "Teks PDF", "text PDF detected without OCR")

    app = PDFSplitterApp(auto_detect=False)
    errors = []
    app.report_callback_exception = lambda *args: errors.append(str(args))
    evidence = {}
    try:
        for source, per_page, dates in (
            ("JULI-AGUSTUS 2026.pdf", 2, ["2026-08-04", "2026-08-07", "2026-08-11", "2026-08-14", "2026-08-18", "2026-08-21", "2026-08-28", "2026-07-24", "2026-07-28", "2026-07-31"]),
            ("Oktober WFA 2026/ILHAM WFA OKTOBER 2026.pdf", 3, ["2026-10-02", "2026-10-06", "2026-10-09", "2026-10-13", "2026-10-16", "2026-10-20", "2026-10-23", "2026-10-27", "2026-10-30"]),
        ):
            path = ROOT / source
            before = sha256(path.read_bytes()).hexdigest()
            app.entry_pdf.delete(0, "end")
            app.entry_pdf.insert(0, str(path))
            app.spin_per_page.set(per_page)
            app.generate_segments()
            check(all(not row["month_var"].get() for row in app.row_entries), f"no invented default month: {source}")
            app.start_date_detection()
            ticks = wait_detection(app)
            check(ticks > 5, f"GUI remains responsive during OCR: {source}")
            actual = []
            for row, expected in zip(app.row_entries, dates):
                actual_date = f"{row['year_var'].get()}-{BULAN_ID.index(row['month_var'].get()) + 1:02d}-{int(row['day_var'].get()):02d}"
                actual.append(actual_date)
                check(actual_date == expected, f"real scan date: {expected}")
                day = expected[-2:]
                month = BULAN_ID[int(expected[5:7]) - 1]
                check(row["entry_name"].get() == f"{day}-{month}-2026-MUH ILHAM S.pdf", f"automatic filename: {expected}")
            check(len(actual) == len(dates), f"all segments detected: {source}")
            check(sha256(path.read_bytes()).hexdigest() == before, f"source untouched: {source}")
            evidence[source] = {"dates": actual, "pages": app.page_date_cache, "sha256": before}

        row = app.row_entries[0]
        row["day_var"].focus_force()
        app.update()
        row["day_var"].set("05")
        row["day_var"].event_generate("<KeyRelease>", keysym="5")
        app.update()
        check(row["date_manual"], "manual date change recorded")
        app._apply_detected_dates()
        check(row["day_var"].get() == "05", "automatic results preserve manual date")
        row["name_manual"] = True
        row["date_manual"] = False
        row["entry_name"].delete(0, "end")
        row["entry_name"].insert(0, "nama-kustom.pdf")
        app._apply_detected_dates()
        check(row["entry_name"].get() == "nama-kustom.pdf", "automatic results preserve custom filename")
        app.generate_segments()
        check(app.row_entries[0]["day_var"].get() == "02" and not app.is_detecting, "regrouping uses cached page dates immediately")
        app.rotation_scope.set("Semua halaman")
        app.rotate_pages(-90)
        output = PROOF / "october-split"
        output.mkdir(exist_ok=True)
        app.entry_outdir.delete(0, "end")
        app.entry_outdir.insert(0, str(output))
        filenames = [row["entry_name"].get() for row in app.row_entries]
        with patch("pemisah_pdf_wfa.messagebox.askyesno", return_value=False):
            app.start_split_thread()
            deadline = time.monotonic() + 15
            def poll_split():
                if not app.is_splitting or time.monotonic() > deadline:
                    app.quit()
                else:
                    app.after(20, poll_split)
            app.after(20, poll_split)
            app.mainloop()
        check(not app.is_splitting, "dated split finishes")
        for filename in filenames:
            with pdfium.PdfDocument(output / filename) as part:
                check(len(part) == 3, f"three-page dated output: {filename}")
                with closing(part[0]) as page:
                    check(page.get_rotation() == 270, f"date feature retains rotation: {filename}")
        capture(app, "october-desktop.png")
        app.geometry("800x600")
        capture(app, "october-minimum.png")
        app.spin_per_page.set(2)
        app.generate_segments()
        check(any("PERIKSA-TANGGAL" in row["entry_name"].get() for row in app.row_entries), "wrong grouping exposes unresolved or conflicting dates")
        with patch("pemisah_pdf_wfa.messagebox.showwarning") as warning:
            app.start_split_thread()
        check(warning.called and not app.is_splitting, "unresolved dates stop accidental placeholder exports")
        app.spin_per_page.set(3)
        app.generate_segments()
        app.start_date_detection()
        app.toggle_date_detection()
        wait_detection(app)
        check(not app.is_detecting and app.btn_detect_dates.cget("text") == "Baca tanggal PDF", "cancellation restores date action")
        saved = dict(app.page_date_cache)
        app.date_events.put((app.date_job - 1, 0, find_date("Tanggal 01 Januari 2020")))
        app._poll_date_detection()
        check(app.page_date_cache == saved, "late results from an old PDF are ignored")
        check(not errors, "no Tk callback errors")
    finally:
        app.date_cancel.set()
        for pending in (app.preview_after_id, app.date_poll_id):
            if pending is not None:
                app.after_cancel(pending)
        if app.pdf_doc:
            app.pdf_doc.close()
        app.destroy()
    automatic = PDFSplitterApp()
    try:
        automatic.entry_pdf.insert(0, str(fixture))
        automatic.generate_segments()
        check(automatic.auto_detect_dates.get() and automatic.is_detecting, "choosing PDF starts date detection by default")
        wait_detection(automatic)
        check(automatic.row_entries[0]["entry_name"].get() == "04-Oktober-2026-MUH ILHAM S.pdf", "automatic load fills dated filename without another action")
    finally:
        automatic.date_cancel.set()
        for pending in (automatic.preview_after_id, automatic.date_poll_id):
            if pending is not None:
                automatic.after_cancel(pending)
        automatic.pdf_doc.close()
        automatic.destroy()
    (PROOF / "checks.json").write_text(json.dumps({"passed": len(checks), "checks": checks, "evidence": evidence}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"PASS: {len(checks)} checks; proof: {PROOF}")


if __name__ == "__main__":
    main()
