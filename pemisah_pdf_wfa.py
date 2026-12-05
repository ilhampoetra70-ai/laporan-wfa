"""
Aplikasi Pemisah PDF Laporan WFA
Memisahkan PDF per N halaman (default 2 halaman) dengan penamaan otomatis atau kustom.
"""

import os
import sys
import tempfile
import threading
import tkinter as tk
import queue
from contextlib import closing
from datetime import date
from tkinter import ttk, filedialog, messagebox
import pypdfium2 as pdfium
from PIL import Image, ImageTk
from pdf_wfa_dates import detect_pdf_dates, segment_date

# Bulan standar Indonesia
BULAN_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember"
]

PDFIUM_LOCK = threading.RLock()


def apply_page_rotations(document, rotations, page_indices=None):
    """Apply extra clockwise rotation, preserving each page's original angle."""
    if page_indices is None:
        page_indices = range(len(document))
    for output_index, source_index in enumerate(page_indices):
        angle = rotations.get(source_index, 0)
        if angle:
            with closing(document[output_index]) as page:
                page.set_rotation((page.get_rotation() + angle) % 360)


def save_pdf_atomic(document, target_path):
    """Keep an existing output intact if PDFium cannot finish writing."""
    fd, temporary_path = tempfile.mkstemp(
        prefix=".wfa-pdf-", suffix=".pdf", dir=os.path.dirname(target_path) or "."
    )
    os.close(fd)
    try:
        document.save(temporary_path)
        os.replace(temporary_path, target_path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


class PDFSplitterApp(tk.Tk):
    def __init__(self, auto_detect=True):
        super().__init__()
        self.title("Pemisah PDF Laporan WFA - Multi Halaman")
        self.geometry("900" + "x680")
        self.minsize(800, 600)
        
        self.pdf_doc = None
        self.pdf_path = ""
        self.preview_image = None
        self.row_entries = []  # list of dicts for each split segment
        self.page_rotations = {}  # extra clockwise rotation by zero-based page
        self.current_page = 0
        self.is_splitting = False
        self.pdf_controls = []
        self.preview_after_id = None
        self.page_date_cache = {}
        self.date_events = queue.Queue()
        self.date_cancel = threading.Event()
        self.date_job = 0
        self.is_detecting = False
        self.date_poll_id = None
        self.auto_detect_dates = tk.BooleanVar(self, value=auto_detect)

        # Setup styling modern
        self._configure_styles()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self.close_app)

    def _configure_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        
        # Palet Warna Modern (Navy / Slate Blue)
        style.configure(".", font=("Segoe UI", 9))
        style.configure("Header.TLabel", font=("Segoe UI", 14, "bold"), foreground="#1e293b")
        style.configure("SubHeader.TLabel", font=("Segoe UI", 9), foreground="#64748b")
        style.configure("Card.TFrame", background="#ffffff", relief="flat")
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), background="#0284c7", foreground="#ffffff")
        style.map("Accent.TButton", background=[("active", "#0369a1"), ("disabled", "#94a3b8")])
        style.configure("Action.TButton", font=("Segoe UI", 9, "bold"), background="#10b981", foreground="#ffffff")
        style.map("Action.TButton", background=[("active", "#059669")])

    def _build_ui(self):
        # Header Container
        header_frame = tk.Frame(self, bg="#f8fafc", padx=18, pady=12, highlightthickness=1, highlightbackground="#e2e8f0")
        header_frame.pack(fill=tk.X, side=tk.TOP)
        
        lbl_title = tk.Label(
            header_frame, 
            text="📑 Pemisah PDF Laporan Kinerja WFA", 
            font=("Segoe UI", 15, "bold"), 
            bg="#f8fafc", 
            fg="#0f172a"
        )
        lbl_title.pack(anchor="w")
        lbl_sub = tk.Label(
            header_frame, 
            text="Pisahkan PDF dengan nama TANGGAL-BULAN-TAHUN-NAMA. Tanggal dibaca dari isi dokumen.",
            font=("Segoe UI", 9), 
            bg="#f8fafc", 
            fg="#64748b"
        )
        lbl_sub.pack(anchor="w")

        # Top Control Frame (File selection & default settings)
        ctrl_frame = ttk.LabelFrame(self, text=" 1. Pengaturan Sumber & Pola Penamaan ", padding=12)
        ctrl_frame.pack(fill=tk.X, padx=14, pady=10)

        # Baris Pilih File
        row1 = ttk.Frame(ctrl_frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="File PDF:", width=12).pack(side=tk.LEFT)
        self.entry_pdf = ttk.Entry(row1)
        self.entry_pdf.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.btn_browse = ttk.Button(row1, text="Pilih PDF...", command=self.browse_pdf)
        self.btn_browse.pack(side=tk.LEFT)

        # Baris Nama Pegawai & Folder Output & Pages per split
        row2 = ttk.Frame(ctrl_frame)
        row2.pack(fill=tk.X, pady=(6, 2))
        ttk.Label(row2, text="Nama Pegawai:", width=12).pack(side=tk.LEFT)
        self.entry_nama = ttk.Entry(row2, width=22)
        self.entry_nama.insert(0, "MUH ILHAM S")
        self.entry_nama.pack(side=tk.LEFT, padx=5)
        self.entry_nama.bind("<KeyRelease>", lambda e: self.update_all_filenames())

        ttk.Label(row2, text="Per Halaman:").pack(side=tk.LEFT, padx=(10, 2))
        self.spin_per_page = ttk.Spinbox(row2, from_=1, to=10, width=4)
        self.spin_per_page.set(2)
        self.spin_per_page.pack(side=tk.LEFT, padx=5)

        ttk.Label(row2, text="Folder Simpan:").pack(side=tk.LEFT, padx=(15, 2))
        self.entry_outdir = ttk.Entry(row2)
        self.entry_outdir.insert(0, os.getcwd())
        self.entry_outdir.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        ttk.Button(row2, text="Folder...", command=self.browse_outdir).pack(side=tk.LEFT)

        # Tombol Muat Ulang Daftar Segmen
        row3 = ttk.Frame(ctrl_frame)
        row3.pack(fill=tk.X, pady=(6, 0))
        btn_generate = ttk.Button(row3, text="🔄 Analisis / Siapkan Daftar Halaman", command=self.generate_segments)
        btn_generate.pack(side=tk.LEFT)
        self.btn_generate = btn_generate
        self.lbl_info = ttk.Label(row3, text="Silakan pilih file PDF terlebih dahulu.", foreground="#0284c7")
        self.lbl_info.pack(side=tk.LEFT, padx=12)

        date_controls = ttk.Frame(ctrl_frame)
        date_controls.pack(fill=tk.X, pady=(6, 0))
        ttk.Checkbutton(date_controls, text="Baca tanggal otomatis saat memilih PDF", variable=self.auto_detect_dates).pack(side=tk.LEFT)
        self.btn_detect_dates = ttk.Button(date_controls, text="Baca tanggal PDF", command=self.toggle_date_detection)
        self.btn_detect_dates.pack(side=tk.RIGHT)

        # Main Body: Split table on Left, Preview thumbnail on Right
        body_paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        body_paned.pack(fill=tk.BOTH, expand=True, padx=14, pady=5)

        # Frame Kiri: Tabel Segmen & Tanggal
        left_frame = ttk.LabelFrame(body_paned, text=" 2. Sesuaikan Tanggal & Nama File Tiap Bagian ", padding=8)
        body_paned.add(left_frame, weight=3)

        # Canvas dengan Scrollbar untuk daftar baris
        self.canvas_scroll = tk.Canvas(left_frame, highlightthickness=0, bg="#ffffff")
        self.scrollbar = ttk.Scrollbar(left_frame, orient="vertical", command=self.canvas_scroll.yview)
        self.scroll_content = tk.Frame(self.canvas_scroll, bg="#ffffff")

        self.scroll_content.bind(
            "<Configure>",
            lambda e: self.canvas_scroll.configure(scrollregion=self.canvas_scroll.bbox("all"))
        )
        self.canvas_window = self.canvas_scroll.create_window((0, 0), window=self.scroll_content, anchor="nw")
        self.canvas_scroll.configure(yscrollcommand=self.scrollbar.set)
        self.canvas_scroll.bind('<Configure>', lambda e: self.canvas_scroll.itemconfig(self.canvas_window, width=e.width))

        self.canvas_scroll.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Frame Kanan: Preview Cepat Halaman
        right_frame = ttk.LabelFrame(body_paned, text=" 3. Pratinjau Halaman ", padding=8)
        body_paned.add(right_frame, weight=2)

        self.lbl_preview_title = ttk.Label(right_frame, text="Pratinjau Halaman Terpilih", font=("Segoe UI", 9, "bold"))
        self.lbl_preview_title.pack(anchor="w", pady=(0, 4))

        navigation = ttk.Frame(right_frame)
        navigation.pack(fill=tk.X, pady=(0, 6))
        self.btn_previous = ttk.Button(navigation, text="Sebelumnya", command=lambda: self.show_preview(self.current_page - 1))
        self.btn_previous.pack(side=tk.LEFT)
        self.btn_next = ttk.Button(navigation, text="Berikutnya", command=lambda: self.show_preview(self.current_page + 1))
        self.btn_next.pack(side=tk.RIGHT)
        self.pdf_controls.extend((self.btn_previous, self.btn_next))

        # Reserve the bottom toolbar before the expanding preview/table.
        bottom_frame = tk.Frame(self, bg="#f8fafc", padx=14, pady=10, highlightthickness=1, highlightbackground="#e2e8f0")
        bottom_frame.pack(fill=tk.X, side=tk.BOTTOM, before=body_paned)
        rotation_frame = ttk.Frame(bottom_frame)
        rotation_frame.pack(fill=tk.X, pady=(0, 5))
        ttk.Label(rotation_frame, text="Putar:").pack(side=tk.LEFT, padx=(0, 5))
        self.rotation_scope = ttk.Combobox(
            rotation_frame, values=("Halaman ini", "Semua halaman"), state="readonly", width=17
        )
        self.rotation_scope.set("Halaman ini")
        self.rotation_scope.pack(side=tk.LEFT, padx=(0, 8))
        rotation_buttons = ttk.Frame(rotation_frame)
        rotation_buttons.pack(side=tk.LEFT)
        for label, angle in (("Kiri 90°", -90), ("Kanan 90°", 90), ("Reset", None)):
            button = ttk.Button(rotation_buttons, text=label, command=lambda a=angle: self.rotate_pages(a))
            button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=1)
            self.pdf_controls.append(button)
        self.btn_save_rotated = ttk.Button(rotation_frame, text="Simpan salinan PDF...", command=self.save_rotated_pdf)
        self.btn_save_rotated.pack(side=tk.RIGHT)
        self.pdf_controls.append(self.btn_save_rotated)
        rotation_notes = ttk.Frame(bottom_frame)
        rotation_notes.pack(fill=tk.X, pady=(0, 8))
        self.lbl_rotation = ttk.Label(rotation_notes, text="Belum ada rotasi.")
        self.lbl_rotation.pack(side=tk.LEFT)
        ttk.Label(
            rotation_notes, text="Sumber tetap utuh. Rotasi ikut hasil pemisahan.", foreground="#475569"
        ).pack(side=tk.RIGHT)
        self.lbl_preview = tk.Label(right_frame, text="Pilih atau klik baris\nuntuk melihat pratinjau", bg="#f1f5f9", relief="groove")
        self.lbl_preview.pack(fill=tk.BOTH, expand=True)
        self.lbl_preview.bind("<Configure>", self._schedule_preview)
        self._update_pdf_controls()

        # Bottom Frame: Status & Tombol Eksekusi
        self.progress = ttk.Progressbar(bottom_frame, mode="determinate")
        self.progress.pack(fill=tk.X, side=tk.TOP, pady=(0, 6))

        self.lbl_status = tk.Label(bottom_frame, text="Siap.", bg="#f8fafc", fg="#475569", anchor="w", width=1)
        self.lbl_status.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.btn_execute = ttk.Button(bottom_frame, text="🚀 PROSES & PISAHKAN PDF", style="Accent.TButton", command=self.start_split_thread)
        self.btn_execute.pack(side=tk.RIGHT)

    def browse_pdf(self):
        if self.is_splitting:
            return
        f = filedialog.askopenfilename(
            title="Pilih File PDF",
            filetypes=[("PDF Documents", "*.pdf"), ("Semua File", "*.*")]
        )
        if f:
            self.entry_pdf.delete(0, tk.END)
            self.entry_pdf.insert(0, f)
            # Default output dir = folder asal PDF
            self.entry_outdir.delete(0, tk.END)
            self.entry_outdir.insert(0, os.path.dirname(f))
            self.generate_segments()

    def browse_outdir(self):
        d = filedialog.askdirectory(title="Pilih Folder Penyimpanan")
        if d:
            self.entry_outdir.delete(0, tk.END)
            self.entry_outdir.insert(0, d)

    def generate_segments(self):
        if self.is_splitting:
            return
        pdf_path = os.path.abspath(self.entry_pdf.get().strip())
        if not os.path.exists(pdf_path):
            messagebox.showwarning("Peringatan", "File PDF tidak ditemukan atau belum dipilih.")
            return

        try:
            if not self.pdf_doc or not self._is_source_path(pdf_path):
                if self.page_rotations and not messagebox.askyesno(
                    "Ganti PDF?", "Rotasi saat ini akan dilepas. Simpan salinan terlebih dahulu jika diperlukan.\n\nLanjut mengganti PDF?", parent=self
                ):
                    self.entry_pdf.delete(0, tk.END)
                    self.entry_pdf.insert(0, self.pdf_path)
                    return
                with PDFIUM_LOCK:
                    new_doc = pdfium.PdfDocument(pdf_path)
                    if self.pdf_doc:
                        self.pdf_doc.close()
                    self.pdf_doc = new_doc
                self.date_cancel.set()
                self.date_job += 1
                self.is_detecting = False
                self.btn_detect_dates.config(text="Baca tanggal PDF")
                self.page_date_cache.clear()
                self.pdf_path = pdf_path
                self.page_rotations.clear()
                self.current_page = 0
            total_pages = len(self.pdf_doc)
        except Exception as e:
            messagebox.showerror("Error", f"Gagal membaca PDF:\n{e}")
            return

        try:
            per_page = int(self.spin_per_page.get())
            if per_page < 1:
                per_page = 2
        except Exception:
            per_page = 2

        # Bersihkan tabel lama
        for widget in self.scroll_content.winfo_children():
            widget.destroy()
        self.row_entries.clear()

        # Buat Header Tabel
        hdr = tk.Frame(self.scroll_content, bg="#e2e8f0", pady=4, padx=4)
        hdr.pack(fill=tk.X, pady=(0, 2))
        tk.Label(hdr, text="Bagian", width=6, font=("Segoe UI", 8, "bold"), bg="#e2e8f0").pack(side=tk.LEFT)
        tk.Label(hdr, text="Halaman", width=8, font=("Segoe UI", 8, "bold"), bg="#e2e8f0").pack(side=tk.LEFT)
        tk.Label(hdr, text="Tgl", width=4, font=("Segoe UI", 8, "bold"), bg="#e2e8f0").pack(side=tk.LEFT)
        tk.Label(hdr, text="Bulan", width=10, font=("Segoe UI", 8, "bold"), bg="#e2e8f0").pack(side=tk.LEFT)
        tk.Label(hdr, text="Tahun", width=6, font=("Segoe UI", 8, "bold"), bg="#e2e8f0").pack(side=tk.LEFT)
        tk.Label(hdr, text="Nama File Hasil", font=("Segoe UI", 8, "bold"), bg="#e2e8f0").pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(hdr, text="Aksi", width=6, font=("Segoe UI", 8, "bold"), bg="#e2e8f0").pack(side=tk.RIGHT)

        part_idx = 0
        for start_p in range(0, total_pages, per_page):
            end_p = min(start_p + per_page, total_pages)
            page_indices = list(range(start_p, end_p))
            
            def_day = def_month = def_year = ""

            row_container = tk.Frame(self.scroll_content, bg="#ffffff" if part_idx % 2 == 0 else "#f8fafc", pady=4, padx=4)
            row_container.pack(fill=tk.X, pady=1)
            row_frame = tk.Frame(row_container, bg=row_container["bg"])
            row_frame.pack(fill=tk.X)

            lbl_part = tk.Label(row_frame, text=f"#{part_idx+1}", width=6, bg=row_frame["bg"])
            lbl_part.pack(side=tk.LEFT)

            page_label = f"Hal {start_p+1}-{end_p}" if start_p + 1 != end_p else f"Hal {end_p}"
            lbl_hal = tk.Label(row_frame, text=page_label, width=8, bg=row_frame["bg"])
            lbl_hal.pack(side=tk.LEFT)

            sp_day = ttk.Spinbox(row_frame, from_=1, to=31, width=3, format="%02.0f")
            sp_day.set(def_day)
            sp_day.pack(side=tk.LEFT, padx=1)

            cb_month = ttk.Combobox(row_frame, values=BULAN_ID, width=9, state="readonly")
            cb_month.set(def_month)
            cb_month.pack(side=tk.LEFT, padx=2)

            sp_year = ttk.Spinbox(row_frame, from_=2020, to=2035, width=5)
            sp_year.set(def_year)
            sp_year.pack(side=tk.LEFT, padx=2)

            entry_out_name = ttk.Entry(row_frame)
            entry_out_name.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)

            btn_view = ttk.Button(
                row_frame, 
                text="👁 Cek", 
                width=5, 
                command=lambda p=start_p: self.show_preview(p)
            )
            btn_view.pack(side=tk.RIGHT)
            date_status = tk.Label(row_container, text="Tanggal belum dibaca", bg=row_container["bg"], fg="#92400e", anchor="w")
            date_status.pack(fill=tk.X, pady=(3, 0))

            item_data = {
                "part": part_idx + 1,
                "page_indices": page_indices,
                "start_page": start_p,
                "day_var": sp_day,
                "month_var": cb_month,
                "year_var": sp_year,
                "entry_name": entry_out_name,
                "date_status": date_status,
                "date_manual": False,
                "name_manual": False,
            }
            entry_out_name.bind("<KeyRelease>", lambda e, data=item_data: data.update(name_manual=True))

            # Update auto file name
            def make_update_handler(data):
                def update(*args):
                    data["date_manual"] = True
                    data["date_status"].config(text="Tanggal diisi manual", fg="#475569")
                    self.compute_row_filename(data)
                return update

            handler = make_update_handler(item_data)
            sp_day.config(command=handler)
            sp_year.config(command=handler)
            sp_day.bind("<KeyRelease>", handler)
            cb_month.bind("<<ComboboxSelected>>", handler)
            sp_year.bind("<KeyRelease>", handler)

            self.compute_row_filename(item_data)
            self.row_entries.append(item_data)
            part_idx += 1

        self.lbl_info.config(
            text=f"Total: {total_pages} halaman terdeteksi → {len(self.row_entries)} file output.",
            foreground="#15803d"
        )
        if total_pages > 0:
            self.show_preview(self.current_page)
        self._update_pdf_controls()
        self._apply_detected_dates()
        if self.auto_detect_dates.get() and not self.is_detecting and len(self.page_date_cache) < total_pages:
            self.start_date_detection()

    def compute_row_filename(self, data):
        day_str = data["day_var"].get().strip()
        try:
            day_str = f"{int(day_str):02d}"
        except Exception:
            pass
        month_str = data["month_var"].get().strip()
        year_str = data["year_var"].get().strip()
        nama = self.entry_nama.get().strip()

        try:
            date(int(year_str), BULAN_ID.index(month_str) + 1, int(day_str))
            valid_date = True
        except (ValueError, TypeError):
            valid_date = False
        fname = (f"{day_str}-{month_str}-{year_str}-{nama}.pdf" if valid_date
                 else f"Bagian-{data['part']:03d}-PERIKSA-TANGGAL-{nama}.pdf")
        data["entry_name"].delete(0, tk.END)
        data["entry_name"].insert(0, fname)

    def update_all_filenames(self):
        for data in self.row_entries:
            self.compute_row_filename(data)

    def toggle_date_detection(self):
        if self.is_detecting:
            self.date_cancel.set()
            self.lbl_status.config(text="Menghentikan deteksi tanggal; hasil yang sudah dibaca tetap tersedia.")
        else:
            self.start_date_detection()

    def start_date_detection(self):
        if self.is_splitting or self.is_detecting or not self.pdf_doc:
            return
        self.date_job += 1
        job = self.date_job
        self.date_cancel = threading.Event()
        self.is_detecting = True
        self.btn_detect_dates.config(text="Batal deteksi")
        self.lbl_status.config(text="Membaca tanggal dari teks PDF / OCR lokal...")
        cancel = self.date_cancel
        source_path = self.pdf_path
        cached = dict(self.page_date_cache)

        def worker():
            error = None
            try:
                detect_pdf_dates(source_path, PDFIUM_LOCK, cancel,
                                 lambda page, result: self.date_events.put((job, page, result)), cached)
            except Exception as exc:
                error = str(exc)
            self.date_events.put((job, None, {"error": error, "cancelled": cancel.is_set()}))

        threading.Thread(target=worker, daemon=True).start()
        if self.date_poll_id is None:
            self.date_poll_id = self.after(80, self._poll_date_detection)

    def _poll_date_detection(self):
        self.date_poll_id = None
        while not self.date_events.empty():
            job, page, result = self.date_events.get_nowait()
            if job != self.date_job:
                continue
            if page is None:
                self.is_detecting = False
                self.btn_detect_dates.config(text="Baca tanggal PDF")
                if result["error"]:
                    self.lbl_status.config(text=f"Deteksi gagal: {result['error']}. Coba Baca tanggal PDF lagi.")
                else:
                    ready = sum(bool(row["day_var"].get()) and bool(row["month_var"].get()) and bool(row["year_var"].get()) for row in self.row_entries)
                    prefix = "Deteksi dihentikan" if result["cancelled"] else "Deteksi selesai"
                    self.lbl_status.config(text=f"{prefix}: {ready}/{len(self.row_entries)} bagian terisi. Periksa bagian bertanda kuning.")
                    self.lbl_info.config(text=f"Tanggal: {ready}/{len(self.row_entries)} bagian terisi · {len(self.page_date_cache)} halaman dibaca.")
            else:
                self.page_date_cache[page] = result
                self._apply_detected_dates()
                self.lbl_info.config(text=f"Tanggal: {len(self.page_date_cache)}/{len(self.pdf_doc)} halaman dibaca.")
        if self.is_detecting:
            self.date_poll_id = self.after(80, self._poll_date_detection)

    def _apply_detected_dates(self):
        for row in self.row_entries:
            if row["date_manual"]:
                continue
            result = segment_date(row["page_indices"], self.page_date_cache)
            row["date_detection"] = result
            value = date.fromisoformat(result["date"]) if result["status"] == "found" else None
            for key, text in (("day_var", f"{value.day:02d}" if value else ""),
                              ("month_var", BULAN_ID[value.month - 1] if value else ""),
                              ("year_var", str(value.year) if value else "")):
                row[key].set(text)
            if value:
                row["date_status"].config(text=f"Otomatis: {value.day:02d} {BULAN_ID[value.month - 1]} {value.year} · {result['source']} hal. {result.get('page', row['start_page']) + 1}", fg="#15803d")
            else:
                message = "Menunggu deteksi" if not self.page_date_cache else result["evidence"]
                row["date_status"].config(text=f"Periksa: {message[:95]}", fg="#92400e")
            if not row["name_manual"]:
                self.compute_row_filename(row)

    def show_preview(self, page_index):
        if self.is_splitting or not self.pdf_doc or not 0 <= page_index < len(self.pdf_doc):
            return
        self.current_page = page_index
        try:
            box_w = max(1, self.lbl_preview.winfo_width() - 12)
            box_h = max(1, self.lbl_preview.winfo_height() - 12)
            angle = self.page_rotations.get(page_index, 0)
            with PDFIUM_LOCK, closing(self.pdf_doc[page_index]) as page:
                width, height = page.get_size()
                if angle in (90, 270):
                    width, height = height, width
                scale = min(box_w / width, box_h / height, 1.5)
                with closing(page.render(scale=scale, rotation=angle)) as bitmap:
                    pil_img = bitmap.to_pil().copy()
            # PDFium rounds bitmap dimensions up; fit the complete page to the
            # actual viewport, including when its pane is narrower than 120px.
            pil_img.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
            self.preview_image = ImageTk.PhotoImage(pil_img)
            pil_img.close()
            self.lbl_preview.config(image=self.preview_image, text="")
            self.lbl_preview_title.config(text=f"Pratinjau Halaman {page_index + 1} dari {len(self.pdf_doc)}")
        except Exception as e:
            self.lbl_preview.config(image="", text=f"Gagal pratinjau:\n{e}")
        self._update_pdf_controls()

    def _schedule_preview(self, event=None):
        if self.preview_after_id is not None:
            self.after_cancel(self.preview_after_id)
        self.preview_after_id = self.after(120, self._refresh_preview)

    def _refresh_preview(self):
        self.preview_after_id = None
        self.show_preview(self.current_page)

    def _update_pdf_controls(self):
        available = not self.is_splitting and self.pdf_doc is not None and len(self.pdf_doc) > 0
        for button in self.pdf_controls:
            button.config(state="normal" if available else "disabled")
        self.rotation_scope.config(state="readonly" if available else "disabled")
        self.btn_detect_dates.config(state="normal" if available else "disabled")
        if available:
            self.btn_previous.config(state="normal" if self.current_page > 0 else "disabled")
            self.btn_next.config(state="normal" if self.current_page < len(self.pdf_doc) - 1 else "disabled")
        angle = self.page_rotations.get(self.current_page, 0)
        self.lbl_rotation.config(
            text=f"Halaman {self.current_page + 1}: tambahan {angle}°. {len(self.page_rotations)} halaman diubah."
        )

    def rotate_pages(self, angle):
        if self.is_splitting or not self.pdf_doc:
            return
        pages = range(len(self.pdf_doc)) if self.rotation_scope.get() == "Semua halaman" else (self.current_page,)
        for page_index in pages:
            rotation = 0 if angle is None else (self.page_rotations.get(page_index, 0) + angle) % 360
            if rotation:
                self.page_rotations[page_index] = rotation
            else:
                self.page_rotations.pop(page_index, None)
        self.show_preview(self.current_page)
        self.lbl_status.config(text="Rotasi diperbarui. Simpan salinan PDF atau proses pemisahan untuk menyimpan hasil.")

    def _is_source_path(self, path):
        if not self.pdf_path:
            return False
        if os.path.normcase(os.path.realpath(path)) == os.path.normcase(os.path.realpath(self.pdf_path)):
            return True
        return os.path.exists(path) and os.path.samefile(path, self.pdf_path)

    def save_rotated_pdf(self):
        if self.is_splitting or not self.pdf_doc:
            return
        target_path = filedialog.asksaveasfilename(
            parent=self, title="Simpan salinan PDF dengan rotasi",
            initialdir=os.path.dirname(self.pdf_path),
            initialfile=os.path.splitext(os.path.basename(self.pdf_path))[0] + "-rotasi.pdf",
            defaultextension=".pdf", filetypes=[("PDF Documents", "*.pdf")]
        )
        if not target_path:
            return
        try:
            if self._is_source_path(target_path):
                messagebox.showwarning("Pilih nama lain", "File sumber tidak boleh ditimpa. Pilih nama file salinan yang berbeda.", parent=self)
                return
            with PDFIUM_LOCK, pdfium.PdfDocument(self.pdf_path) as document:
                apply_page_rotations(document, self.page_rotations)
                save_pdf_atomic(document, target_path)
            self.lbl_status.config(text=f"Salinan PDF tersimpan: {target_path}")
        except Exception as e:
            messagebox.showerror("Gagal menyimpan PDF", f"Salinan belum tersimpan. Pilih lokasi yang dapat ditulis lalu coba lagi.\n\n{e}", parent=self)

    def close_app(self):
        if self.is_splitting:
            messagebox.showinfo("PDF sedang diproses", "Tunggu pemisahan selesai sebelum menutup aplikasi.", parent=self)
            return
        if self.page_rotations and not messagebox.askyesno(
            "Tutup aplikasi?", "Rotasi hanya tersimpan jika Anda sudah menyimpan salinan atau hasil pemisahan.\n\nTutup aplikasi sekarang?", parent=self
        ):
            return
        if self.preview_after_id is not None:
            self.after_cancel(self.preview_after_id)
        self.date_cancel.set()
        if self.date_poll_id is not None:
            self.after_cancel(self.date_poll_id)
        with PDFIUM_LOCK:
            if self.pdf_doc:
                self.pdf_doc.close()
        self.destroy()

    def start_split_thread(self):
        if self.is_splitting:
            return
        if self.is_detecting:
            messagebox.showinfo("Tanggal sedang dibaca", "Tunggu deteksi selesai atau pilih Batal deteksi sebelum memisahkan PDF.", parent=self)
            return
        if not self.pdf_path or not os.path.exists(self.pdf_path):
            messagebox.showwarning("Peringatan", "Pilih file PDF terlebih dahulu!")
            return
        if not self.row_entries:
            messagebox.showwarning("Peringatan", "Daftar halaman kosong. Silakan muat ulang analisis halaman.")
            return

        unresolved = [str(row["part"]) for row in self.row_entries
                      if "PERIKSA-TANGGAL" in row["entry_name"].get()]
        if unresolved:
            messagebox.showwarning(
                "Tanggal perlu diperiksa",
                "Tanggal belum dipastikan untuk bagian " + ", ".join(unresolved[:12])
                + ".\n\nGunakan Baca tanggal PDF, sesuaikan Per Halaman jika tanggal bercampur, atau isi tanggal/nama file hasil secara manual.", parent=self
            )
            return

        out_dir = self.entry_outdir.get().strip()
        if not out_dir:
            out_dir = os.path.dirname(self.pdf_path)
        try:
            items = []
            for item in self.row_entries:
                fname = item["entry_name"].get().strip()
                if not fname:
                    raise ValueError("Nama file hasil tidak boleh kosong.")
                if not fname.lower().endswith(".pdf"):
                    fname += ".pdf"
                if os.path.basename(fname) != fname or any(c in fname for c in '<>:"/\\|?*'):
                    raise ValueError(f"Nama file tidak valid: {fname}")
                if self._is_source_path(os.path.join(out_dir, fname)):
                    raise ValueError("Nama file hasil sama dengan file sumber. Ganti nama hasil atau folder simpan.")
                if fname.casefold() in {name.casefold() for _, name in items}:
                    raise ValueError(f"Nama file hasil berulang: {fname}. Gunakan nama berbeda untuk tiap bagian.")
                items.append((tuple(item["page_indices"]), fname))
            os.makedirs(out_dir, exist_ok=True)
        except (OSError, ValueError) as e:
            messagebox.showwarning("Periksa lokasi dan nama hasil", str(e), parent=self)
            return

        self.is_splitting = True
        self._update_pdf_controls()
        self.btn_browse.config(state="disabled")
        self.btn_generate.config(state="disabled")
        self.btn_detect_dates.config(state="disabled")
        self.btn_execute.config(state="disabled")
        self.progress["maximum"] = len(self.row_entries)
        self.progress["value"] = 0
        self.lbl_status.config(text="Memproses pemisahan dokumen...")

        threading.Thread(
            target=self._run_split,
            args=(out_dir, self.pdf_path, items, dict(self.page_rotations)), daemon=True
        ).start()

    def _run_split(self, out_dir, source_path, items, rotations):
        total = len(items)
        errors = []
        created_files = []

        try:
            with PDFIUM_LOCK, pdfium.PdfDocument(source_path) as src_doc:
                for idx, (pages, fname) in enumerate(items):
                    target_path = os.path.join(out_dir, fname)
                    try:
                        with pdfium.PdfDocument.new() as dest:
                            dest.import_pages(src_doc, pages)
                            apply_page_rotations(dest, rotations, pages)
                            save_pdf_atomic(dest, target_path)
                        created_files.append(fname)
                    except Exception as ex:
                        errors.append(f"{fname}: {ex}")

                    self.after(0, self._update_progress, idx + 1, total, fname)

        except Exception as e:
            errors.append(f"Gagal membuka dokumen induk: {e}")

        self.after(0, self._finish_split, created_files, errors, out_dir)

    def _update_progress(self, current, total, cur_file):
        self.progress["value"] = current
        self.lbl_status.config(text=f"Menyimpan ({current}/{total}): {cur_file}")

    def _finish_split(self, created_files, errors, out_dir):
        self.is_splitting = False
        self.btn_browse.config(state="normal")
        self.btn_generate.config(state="normal")
        self.btn_detect_dates.config(state="normal")
        self._update_pdf_controls()
        self.btn_execute.config(state="normal")
        if not errors:
            self.lbl_status.config(text=f"Selesai! Berhasil membuat {len(created_files)} file di {out_dir}")
            res = messagebox.askyesno(
                "Pemisahan Selesai",
                f"Sukses memisahkan {len(created_files)} file PDF!\n\nFolder tujuan:\n{out_dir}\n\nApakah ingin membuka folder tujuan sekarang?"
            )
            if res:
                os.startfile(out_dir)
        else:
            self.lbl_status.config(text=f"Selesai dengan {len(errors)} kendala.")
            err_msg = "\n".join(errors[:5])
            messagebox.showwarning("Perhatian", f"Sebagian file gagal disimpan:\n{err_msg}")


if __name__ == "__main__":
    app = PDFSplitterApp()
    
    # Jika PDF default ada di direktori kerja, otomatis muatkan
    default_target = os.path.join(os.getcwd(), "JULI-AGUSTUS 2026.pdf")
    if os.path.exists(default_target):
        app.entry_pdf.insert(0, default_target)
        app.generate_segments()
        
    app.mainloop()
