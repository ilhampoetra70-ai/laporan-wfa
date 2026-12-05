"""Run with: rtk proxy python scripts/check-pdf-rotation.py (opens test windows)."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import sys
import tempfile
import time
from unittest.mock import patch

from PIL import ImageChops, ImageGrab
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pemisah_pdf_wfa import PDFSplitterApp, save_pdf_atomic

PROOF = ROOT / ".impeccable" / "review" / "pdf-rotation"
PROOF.mkdir(parents=True, exist_ok=True)
checks = []


def check(condition, name):
    assert condition, name
    checks.append(name)


def set_entry(widget, value):
    widget.delete(0, "end")
    widget.insert(0, str(value))


def render(page, rotation=0):
    with closing(page.render(scale=0.4, rotation=rotation)) as bitmap:
        return bitmap.to_pil().copy()


def compare_pages(source_path, target_path, indices, rotations):
    with pdfium.PdfDocument(source_path) as source, pdfium.PdfDocument(target_path) as target:
        check(len(target) == len(indices), f"page count: {Path(target_path).name}")
        for output_index, source_index in enumerate(indices):
            with closing(source[source_index]) as original, closing(target[output_index]) as result:
                angle = rotations.get(source_index, 0)
                check(result.get_rotation() == (original.get_rotation() + angle) % 360,
                      f"stored angle: {Path(target_path).name} page {output_index + 1}")
                with render(original, angle) as expected, render(result) as actual:
                    check(expected.size == actual.size and ImageChops.difference(expected, actual).getbbox() is None,
                          f"preview pixel parity: {Path(target_path).name} page {output_index + 1}")
                with closing(original.get_textpage()) as a, closing(result.get_textpage()) as b:
                    check(a.get_text_range() == b.get_text_range(),
                          f"text preserved: {Path(target_path).name} page {output_index + 1}")


def wait_for_split(app):
    deadline = time.monotonic() + 15
    def poll():
        if not app.is_splitting or time.monotonic() >= deadline:
            app.quit()
        else:
            app.after(10, poll)
    app.after(10, poll)
    app.mainloop()
    check(not app.is_splitting, "worker completes and restores controls")


def capture(app, name):
    app.lift()
    app.update()
    time.sleep(0.4)
    app.update()
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + app.winfo_width(), y + app.winfo_height())).save(PROOF / name)


def main():
    original = ROOT / "JULI-AGUSTUS 2026.pdf"
    original_hash = sha256(original.read_bytes()).hexdigest()
    warnings, errors = [], []
    app = PDFSplitterApp(auto_detect=False)
    app.report_callback_exception = lambda *args: errors.append(str(args))
    try:
        with tempfile.TemporaryDirectory(prefix="pdf-rotation-", dir=PROOF) as work, \
                patch("pemisah_pdf_wfa.messagebox.askyesno", return_value=False), \
                patch("pemisah_pdf_wfa.messagebox.showwarning", side_effect=lambda *a, **k: warnings.append(a)), \
                patch("pemisah_pdf_wfa.messagebox.showerror", side_effect=lambda *a, **k: errors.append(a)):
            work = Path(work)
            fixture = work / "mixed-original-rotations.pdf"
            with pdfium.PdfDocument(original) as source, pdfium.PdfDocument.new() as document:
                document.import_pages(source, [0, 1, 2, 3, 4])
                for index, angle in enumerate((0, 90, 180, 270, 90)):
                    with closing(document[index]) as page:
                        page.set_rotation(angle)
                document.save(fixture)
            fixture_hash = sha256(fixture.read_bytes()).hexdigest()
            check(all(b.instate(["disabled"]) for b in app.pdf_controls), "controls disabled before loading")
            set_entry(app.entry_pdf, fixture)
            app.generate_segments()
            app.update()
            check(len(app.row_entries) == 3, "five pages split into 2 + 2 + 1")
            check(app.lbl_preview.cget("text") == "", "preview renders without error")
            check(app.btn_previous.instate(["disabled"]), "first-page navigation boundary")
            right = next(b for b in app.pdf_controls if b.cget("text") == "Kanan 90°")
            left = next(b for b in app.pdf_controls if b.cget("text") == "Kiri 90°")
            reset = next(b for b in app.pdf_controls if b.cget("text") == "Reset")
            right.invoke()
            check(app.page_rotations == {0: 90}, "right button rotates selected page")
            left.invoke()
            check(app.page_rotations == {}, "left button reverses right rotation")
            for _ in range(4):
                right.invoke()
            check(app.page_rotations == {}, "four turns restore original rotation")
            app.btn_next.invoke()
            check(app.current_page == 1, "navigate to second page inside first segment")
            left.invoke()
            check(app.page_rotations == {1: 270}, "left turn normalized to 270 degrees")
            app.rotation_scope.set("Semua halaman")
            right.invoke()
            check(app.page_rotations == {0: 90, 2: 90, 3: 90, 4: 90}, "all-page rotation preserves relative differences")
            app.rotation_scope.set("Halaman ini")
            app.show_preview(2)
            reset.invoke()
            expected_rotations = {0: 90, 3: 90, 4: 90}
            check(app.page_rotations == expected_rotations, "reset affects only selected scope")
            app.spin_per_page.set(3)
            app.btn_generate.invoke()
            check(app.page_rotations == expected_rotations and len(app.row_entries) == 2,
                  "reanalyzing same PDF preserves rotations")
            app.spin_per_page.set(2)
            app.generate_segments()
            copy = PROOF / "mixed-rotated-copy.pdf"
            with patch("pemisah_pdf_wfa.filedialog.asksaveasfilename", return_value=str(copy)):
                app.btn_save_rotated.invoke()
            compare_pages(fixture, copy, list(range(5)), expected_rotations)
            with patch("pemisah_pdf_wfa.filedialog.asksaveasfilename", return_value=""):
                app.btn_save_rotated.invoke()
            check(app.page_rotations == expected_rotations, "cancel save retains pending rotations")
            with patch("pemisah_pdf_wfa.filedialog.asksaveasfilename", return_value=str(fixture)):
                app.btn_save_rotated.invoke()
            check(len(warnings) == 1 and "Pilih nama lain" in warnings.pop()[0], "saving over source rejected")
            output = PROOF / "split-mixed"
            output.mkdir(exist_ok=True)
            set_entry(app.entry_outdir, output)
            names = ["part-1.pdf", "part-2.pdf", "part-3.pdf"]
            for item, name in zip(app.row_entries, names):
                set_entry(item["entry_name"], name)
            app.btn_execute.invoke()
            check(app.is_splitting and all(b.instate(["disabled"]) for b in app.pdf_controls),
                  "PDF controls locked while worker runs")
            app.rotate_pages(90)
            check(app.page_rotations == expected_rotations, "rotation cannot change during split")
            set_entry(app.row_entries[0]["entry_name"], "edited-after-start.pdf")
            wait_for_split(app)
            check(not (output / "edited-after-start.pdf").exists(), "worker uses captured filenames")
            for indices, name in zip(([0, 1], [2, 3], [4]), names):
                compare_pages(fixture, output / name, indices, expected_rotations)
            check(not warnings and not errors, "copy and split finish without errors")
            set_entry(app.entry_outdir, fixture.parent)
            set_entry(app.row_entries[0]["entry_name"], fixture.name)
            app.start_split_thread()
            check(not app.is_splitting and len(warnings) == 1, "splitting over source rejected")
            warnings.clear()
            set_entry(app.row_entries[0]["entry_name"], "duplicate.pdf")
            set_entry(app.row_entries[1]["entry_name"], "DUPLICATE.pdf")
            app.start_split_thread()
            check(not app.is_splitting and len(warnings) == 1, "duplicate output names rejected")
            warnings.clear()
            existing = work / "existing.pdf"
            existing.write_bytes(b"previous output")
            with pdfium.PdfDocument(fixture) as document, \
                    patch.object(pdfium.PdfDocument, "save", side_effect=OSError("simulated write failure")):
                try:
                    save_pdf_atomic(document, str(existing))
                except OSError:
                    pass
            check(existing.read_bytes() == b"previous output" and not list(work.glob(".wfa-pdf-*")),
                  "failed save preserves previous file and removes temporary file")
            with patch("pemisah_pdf_wfa.filedialog.asksaveasfilename", return_value=str(existing)), \
                    patch("pemisah_pdf_wfa.save_pdf_atomic", side_effect=OSError("simulated save failure")):
                app.save_rotated_pdf()
            check(len(errors) == 1 and errors.pop()[0] == "Gagal menyimpan PDF"
                  and app.page_rotations == expected_rotations, "save error reported and pending rotation retained")
            failure_output = work / "failed-split"
            failure_output.mkdir()
            (failure_output / "blocked.pdf").mkdir()
            set_entry(app.entry_outdir, failure_output)
            for item, name in zip(app.row_entries, ("blocked.pdf", "ok-2.pdf", "ok-3.pdf")):
                set_entry(item["entry_name"], name)
            app.start_split_thread()
            wait_for_split(app)
            check(len(warnings) == 1 and warnings.pop()[0] == "Perhatian",
                  "worker reports write failure instead of claiming success")
            check((failure_output / "ok-2.pdf").is_file() and (failure_output / "ok-3.pdf").is_file()
                  and app.btn_execute.instate(["!disabled"]), "partial failure saves remaining parts and restores actions")
            check(not list(failure_output.glob(".wfa-pdf-*")), "worker failure leaves no incomplete temporary PDFs")
            compare_pages(fixture, failure_output / "ok-3.pdf", [4], expected_rotations)
            set_entry(app.entry_pdf, original)
            app.generate_segments()
            check(Path(app.pdf_path) == fixture and app.page_rotations == expected_rotations,
                  "cancel changing PDF preserves active document and rotations")
            app.rotation_scope.set("Semua halaman")
            reset.invoke()
            check(app.page_rotations == {}, "reset all restores original angles")
            set_entry(app.entry_pdf, original)
            app.generate_segments()
            app.rotation_scope.set("Semua halaman")
            right.invoke()
            check(len(app.page_rotations) == 20 and len(app.row_entries) == 10,
                  "real 20-page source loads and rotates all pages")
            real_copy = PROOF / "JULI-AGUSTUS-2026-rotasi-uji.pdf"
            with patch("pemisah_pdf_wfa.filedialog.asksaveasfilename", return_value=str(real_copy)):
                app.save_rotated_pdf()
            compare_pages(original, real_copy, list(range(20)), dict(app.page_rotations))
            app.show_preview(19)
            check(app.btn_next.instate(["disabled"]), "last-page navigation boundary")
            app.show_preview(0)
            capture(app, "desktop-900x680.png")
            app.geometry("800x600")
            capture(app, "minimum-800x600.png")
            check(all(b.winfo_ismapped() and b.winfo_rooty() + b.winfo_height() <= app.winfo_rooty() + app.winfo_height()
                      for b in app.pdf_controls), "all PDF controls reachable at minimum window size")
            check(app.lbl_preview.winfo_width() > 100 and app.lbl_preview.winfo_height() > 50,
                  "preview retains usable area at minimum window size")
            check(sha256(fixture.read_bytes()).hexdigest() == fixture_hash, "mixed-rotation source unchanged")
            check(sha256(original.read_bytes()).hexdigest() == original_hash, "original 20-page PDF unchanged")
            check(not errors and not warnings, "no Tk callback or PDF errors")
    finally:
        if app.preview_after_id is not None:
            app.after_cancel(app.preview_after_id)
        if app.pdf_doc:
            app.pdf_doc.close()
        app.destroy()
    result = {"passed": len(checks), "checks": checks, "original_sha256": original_hash}
    (PROOF / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"PASS: {len(checks)} checks; proof: {PROOF}")


if __name__ == "__main__":
    main()
