"""Regression: preview fits its viewport; exported rotation loses no page pixels."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import sys
import time
from unittest.mock import patch

from PIL import Image, ImageChops, ImageGrab
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pemisah_pdf_wfa import PDFSplitterApp

PROOF = ROOT / ".impeccable" / "review" / "pdf-rotation-fit"
PROOF.mkdir(parents=True, exist_ok=True)
checks = []


def check(condition, name):
    assert condition, name
    checks.append(name)


def settle(app):
    # Run pending resize/render callbacks to measure the final visible image.
    for _ in range(3):
        app.update()
        time.sleep(0.15)
    app.update()


def capture(app, name):
    app.lift()
    settle(app)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + app.winfo_width(), y + app.winfo_height())).save(PROOF / name)


def render(page):
    with closing(page.render(scale=1)) as bitmap:
        return bitmap.to_pil().copy()


def main():
    app = PDFSplitterApp(auto_detect=False)
    sources = (ROOT / "JULI-AGUSTUS 2026.pdf", ROOT / "Oktober WFA 2026" / "ILHAM WFA OKTOBER 2026.pdf")
    hashes = {str(path): sha256(path.read_bytes()).hexdigest() for path in sources}
    try:
        app.entry_pdf.insert(0, str(sources[1]))
        app.generate_segments()
        app.geometry("800x600")
        settle(app)
        paned = next(w for w in app.winfo_children() if w.winfo_class() == "TPanedwindow")
        paned.sashpos(0, 680)
        app.rotate_pages(-90)
        settle(app)
        capture(app, "narrow-panel.png")
        for angle in (270, 0, 90, 180):
            app.page_rotations = {0: angle} if angle else {}
            app.show_preview(0)
            settle(app)
            view, image = app.lbl_preview, app.preview_image
            check(image.width() <= view.winfo_width() - 4 and image.height() <= view.winfo_height() - 4,
                  f"full preview fits narrow panel at {angle} degrees: image {image.width()}x{image.height()}, panel {view.winfo_width()}x{view.winfo_height()}")
        paned.sashpos(0, 430)
        settle(app)
        capture(app, "normal-panel.png")
        rotations = {0: None, 90: Image.Transpose.ROTATE_270,
                     180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}
        # Oracle: render the unmodified page, then rotate pixels with Pillow.
        # This does not use PDFium's rotation option as its expected result.
        for source_path in sources:
            app.page_rotations.clear()
            app.entry_pdf.delete(0, "end")
            app.entry_pdf.insert(0, str(source_path))
            app.generate_segments()
            for angle, transpose in rotations.items():
                app.page_rotations = {i: angle for i in range(len(app.pdf_doc))} if angle else {}
                target = PROOF / f"{source_path.stem}-{angle}.pdf"
                with patch("pemisah_pdf_wfa.filedialog.asksaveasfilename", return_value=str(target)):
                    app.save_rotated_pdf()
                with pdfium.PdfDocument(source_path) as source, pdfium.PdfDocument(target) as result:
                    check(len(source) == len(result), f"page count preserved: {target.name}")
                    for index in range(len(source)):
                        with closing(source[index]) as a, closing(result[index]) as b, render(a) as original, render(b) as actual:
                            with original.transpose(transpose) if transpose is not None else original.copy() as expected:
                                check(expected.size == actual.size and ImageChops.difference(expected, actual).getbbox() is None,
                                      f"all pixels preserved against Pillow rotation: {target.name}, page {index + 1}")
            check(sha256(source_path.read_bytes()).hexdigest() == hashes[str(source_path)],
                  f"source unchanged: {source_path.name}")
        (PROOF / "checks.json").write_text(json.dumps({"passed": len(checks), "checks": checks}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"PASS: {len(checks)} checks; proof: {PROOF}")
    finally:
        if app.preview_after_id is not None:
            app.after_cancel(app.preview_after_id)
        if app.pdf_doc:
            app.pdf_doc.close()
        app.destroy()


if __name__ == "__main__":
    main()
