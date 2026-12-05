"""
Core Generator for Laporan Kinerja Harian WFA Bawaslu Tojo Una-Una
Menghasilkan dokumen DOCX dan PDF (Legal Landscape, 2 halaman per laporan).
"""

import os
import calendar
import documentation
from datetime import datetime
import docx
from docx.shared import Pt, Cm, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_ORIENTATION
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn


# Nama-nama hari dan bulan dalam bahasa Indonesia
NAMA_HARI = {
    0: "Senin",
    1: "Selasa",
    2: "Rabu",
    3: "Kamis",
    4: "Jum'at",
    5: "Sabtu",
    6: "Minggu"
}

NAMA_BULAN = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember"
}

DEFAULT_PEGAWAI = {
    "nama": "Muh Ilham S",
    "status_pegawai": "PNS",
    "nip": "200008072025051003",
    "jabatan": "Penata Kelola Pengawasan Pemilu Ahli Pertama",
    "unit_kerja": "Sekretariat Bawaslu Kabupaten Tojo Una-Una",
    "atasan_langsung": "Ibrahim Untu",
    "jabatan_atasan": "Koordinator Sekretariat",
    "kota_ttd": "Ampana",
    "link_dok": "https://drive.google.com/drive/folders/1cWaL9LZSOMn5xi9KZzf0hPz6y6EMdVok?usp=drive_link",
    "rencana_default": "Terlaksananya pengawasan pemutakhiran Daftar Pemilih Tetap (DPT) berkelanjutan di wilayah pengawasan"
}


def get_wfa_dates(year=2026, month=10, weekdays=(1, 4)):
    """
    Menghasilkan daftar tanggal WFA berdasarkan hari dalam seminggu.
    weekdays: tuple indeks hari (0=Senin, 1=Selasa, ..., 4=Jum'at).
    Default: Selasa (1) dan Jum'at (4).
    """
    if type(year) is not int or not 2024 <= year <= 2035 or type(month) is not int or not 1 <= month <= 12:
        raise ValueError('Pilih bulan 1–12 dan tahun 2024–2035.')
    if not weekdays or any(type(day) is not int or not 0 <= day <= 6 for day in weekdays) or len(weekdays) != len(set(weekdays)):
        raise ValueError('Pilih hari WFA yang valid, tanpa pengulangan.')
    cal = calendar.monthcalendar(year, month)
    dates = []
    for week in cal:
        for day_idx in weekdays:
            day_num = week[day_idx]
            if day_num != 0:
                dates.append(day_num)
    dates.sort()
    return dates


def get_default_activities_oktober_2026():
    """
    Template kegiatan spesifik untuk Oktober 2026 (Selasa & Jum'at)
    sesuai rutinitas Bawaslu Tojo Una-Una.
    """
    activities = [
        {
            "hari": "Jum'at",
            "tanggal": 2,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Mengikuti Program OBESITAS Bawaslu Provinsi Sulawesi Tengah",
            "output": "Dokumentasi semasa mengikuti Program OBESITAS pada hari Jum'at tanggal 02 Oktober 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Selasa",
            "tanggal": 6,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Menyusun rekapitulasi data hasil pengawasan pemutakhiran Daftar Pemilih Berkelanjutan (PDPB) awal Triwulan IV",
            "output": "Tersusunnya rekapitulasi data hasil pengawasan PDPB awal Triwulan IV Tahun 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Jum'at",
            "tanggal": 9,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Mengikuti Program OBESITAS Bawaslu Provinsi Sulawesi Tengah",
            "output": "Dokumentasi semasa mengikuti Program OBESITAS pada hari Jum'at tanggal 09 Oktober 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Selasa",
            "tanggal": 13,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Mengikuti rapat online / Zoom koordinasi Indeks Kerawanan Pemilu (IKP) Bawaslu",
            "output": "Laporan dan dokumentasi pelaksanaan Zoom koordinasi IKP Bawaslu tanggal 13 Oktober 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Jum'at",
            "tanggal": 16,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Mengikuti Program OBESITAS Bawaslu Provinsi Sulawesi Tengah",
            "output": "Dokumentasi semasa mengikuti Program OBESITAS pada hari Jum'at tanggal 16 Oktober 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Selasa",
            "tanggal": 20,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Melakukan publikasi dan unggahan konten edukasi pengawasan partisipatif pemilih pada media sosial Bawaslu Tojo Una-Una",
            "output": "Terunggahnya konten edukasi pengawasan partisipatif di kanal resmi media sosial Bawaslu Tojo Una-Una tanggal 20 Oktober 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Jum'at",
            "tanggal": 23,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Mengikuti Program OBESITAS Bawaslu Provinsi Sulawesi Tengah",
            "output": "Dokumentasi semasa mengikuti Program OBESITAS pada hari Jum'at tanggal 23 Oktober 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Selasa",
            "tanggal": 27,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Melakukan monitoring dan evaluasi instrumen alat kerja pengawasan (AKP) pemutakhiran data pemilih berkelanjutan",
            "output": "Terselesaikannya monitoring pengisian instrumen alat kerja pengawasan (AKP) PDPB tanggal 27 Oktober 2026",
            "penilaian": "Sangat Baik"
        },
        {
            "hari": "Jum'at",
            "tanggal": 30,
            "bulan": 10,
            "tahun": 2026,
            "rencana_kerja": DEFAULT_PEGAWAI["rencana_default"],
            "rincian_kerja": "Mengikuti Program OBESITAS Bawaslu Provinsi Sulawesi Tengah serta penyusunan rekap laporan kinerja bulanan",
            "output": "Dokumentasi Program OBESITAS dan tersusunnya rekapitulasi laporan kinerja WFA bulan Oktober 2026",
            "penilaian": "Sangat Baik"
        }
    ]
    return activities


def generate_schedule_items(year=2026, month=10, weekdays=(1, 4), pegawai=None):
    """
    Menghitung tanggal WFA; rincian dan output diisi berdasarkan pekerjaan aktual.
    """
    peg = pegawai or DEFAULT_PEGAWAI
    dates = get_wfa_dates(year, month, weekdays)
    items = []
    for d in dates:
        dt = datetime(year, month, d)
        day_name = NAMA_HARI[dt.weekday()]
        items.append({
            "hari": day_name,
            "tanggal": d,
            "bulan": month,
            "tahun": year,
            "rencana_kerja": peg.get("rencana_default", DEFAULT_PEGAWAI["rencana_default"]),
            "rincian_kerja": "",
            "output": "",
            "link_dok": peg.get("link_dok", DEFAULT_PEGAWAI["link_dok"]),
        })
    return items


# ==========================================
# DOCX BUILDER
# ==========================================

def _apply_docx_borders(table):
    """Menerapkan border hitam tipis standar pada tabel Word."""
    tblPr = table._tbl.tblPr
    tblBorders = parse_xml(
        '<w:tblBorders %s>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '</w:tblBorders>' % nsdecls('w')
    )
    tblPr.append(tblBorders)


def _set_table_widths(table, widths, header=False):
    table.autofit = False
    for column, width in zip(table.columns, widths):
        column.width = width
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = width
    table._tbl.tblPr.find(qn('w:tblW')).set(qn('w:w'), str(round(sum(widths) / 635)))
    table._tbl.tblPr.find(qn('w:tblW')).set(qn('w:type'), 'dxa')
    if header:
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for cell in table.rows[0].cells:
            shading = OxmlElement('w:shd')
            shading.set(qn('w:fill'), 'F1F5F9')
            cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_padding(cell, top=100, bottom=100, left=150, right=150):
    """Mengatur padding internal sel tabel."""
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for m, val in [('top', top), ('bottom', bottom), ('left', left), ('right', right)]:
        node = OxmlElement(f'w:{m}')
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)


def build_docx_document(items, pegawai=None):
    """
    Membangun file DOCX lengkap (Legal Landscape, 2 halaman per item laporan).
    Persis seperti format 'September/Lengkap September 2026.docx'.
    """
    peg = pegawai or DEFAULT_PEGAWAI
    doc = docx.Document()
    paraf = documentation.paraf_for(peg)
    normal = doc.styles['Normal']
    normal.font.name = 'Arial'
    normal.font.size = Pt(9.5)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = Pt(12)

    # Setup halaman: Legal Landscape (35.56 cm x 21.59 cm)
    section = doc.sections[0]
    section.orientation = WD_ORIENTATION.LANDSCAPE
    section.page_width = Cm(35.56)
    section.page_height = Cm(21.59)
    section.top_margin = Cm(1.27)
    section.bottom_margin = Cm(1.27)
    section.left_margin = Cm(1.27)
    section.right_margin = Cm(1.27)

    total_items = len(items)

    for idx, item in enumerate(items):
        tgl_d = item["tanggal"]
        bln_num = item["bulan"]
        thn_num = item["tahun"]
        bln_name = NAMA_BULAN.get(bln_num, "Oktober")
        tgl_str_format = f"{tgl_d:02d}-{bln_num:02d}-{thn_num}"
        tgl_str_lengkap = f"{tgl_d:02d} {bln_name} {thn_num}"

        # ----------------------------------------------------
        # HALAMAN 1: Header + Identitas Pegawai + Hasil Kerja
        # ----------------------------------------------------
        
        # Header Judul
        p_hdr = doc.add_paragraph()
        p_hdr.paragraph_format.page_break_before = idx > 0
        bookmark_start = OxmlElement('w:bookmarkStart')
        bookmark_start.set(qn('w:id'), str(idx))
        bookmark_start.set(qn('w:name'), f'wfa_item_{idx}')
        bookmark_end = OxmlElement('w:bookmarkEnd')
        bookmark_end.set(qn('w:id'), str(idx))
        p_hdr._p.extend([bookmark_start, bookmark_end])
        p_hdr.paragraph_format.space_before = Pt(0)
        p_hdr.paragraph_format.space_after = Pt(6)
        r_hdr = p_hdr.add_run("Instrumen Laporan Kinerja Harian Pegawai yang Melaksanakan ")
        r_hdr.font.name = "Arial"
        r_hdr.font.size = Pt(11)
        r_hdr.bold = True
        r_wfa = p_hdr.add_run("Work From Anywhere (WFA)")
        r_wfa.font.name = "Arial"
        r_wfa.font.size = Pt(11)
        r_wfa.bold = True
        r_wfa.italic = True

        # Sub-judul A. Identitas Pegawai
        p_id = doc.add_paragraph()
        p_id.paragraph_format.space_before = Pt(4)
        p_id.paragraph_format.space_after = Pt(4)
        r_id = p_id.add_run("Identitas Pegawai")
        r_id.font.name = "Arial"
        r_id.font.size = Pt(11)
        r_id.bold = True

        # Tabel 1: Identitas Pegawai (5 baris x 3 kolom)
        t1 = doc.add_table(rows=5, cols=3)
        _apply_docx_borders(t1)
        t1.alignment = WD_TABLE_ALIGNMENT.CENTER

        col_w1 = [Pt(187.2), Pt(18.72), Pt(730.08)]
        _set_table_widths(t1, col_w1)
        id_label = "NIPPPK" if peg.get("status_pegawai") == "PPPK" else "NIP"
        id_data = [
            ("Nama", ":", peg.get("nama", DEFAULT_PEGAWAI["nama"])),
            (id_label, ":", peg.get("nip", DEFAULT_PEGAWAI["nip"])),
            ("Jabatan", ":", peg.get("jabatan", DEFAULT_PEGAWAI["jabatan"])),
            ("Unit Kerja", ":", peg.get("unit_kerja", DEFAULT_PEGAWAI["unit_kerja"])),
            ("Atasan Langsung", ":", peg.get("atasan_langsung", DEFAULT_PEGAWAI["atasan_langsung"]))
        ]

        for r_i, (k, sep, val) in enumerate(id_data):
            row = t1.rows[r_i]
            for c_i, text_val in enumerate([k, sep, val]):
                cell = row.cells[c_i]
                cell.width = col_w1[c_i]
                _set_cell_padding(cell, top=60, bottom=60, left=100, right=100)
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                r = p.add_run(text_val)
                r.font.name = "Arial"
                r.font.size = Pt(10)

        # Sub-judul B. Hasil Kerja
        p_hk = doc.add_paragraph()
        p_hk.paragraph_format.space_before = Pt(10)
        p_hk.paragraph_format.space_after = Pt(4)
        r_hk = p_hk.add_run("Hasil Kerja")
        r_hk.font.name = "Arial"
        r_hk.font.size = Pt(11)
        r_hk.bold = True

        # Tabel 2: Hasil Kerja (2 baris x 6 kolom)
        t2 = doc.add_table(rows=2, cols=6)
        _apply_docx_borders(t2)
        t2.alignment = WD_TABLE_ALIGNMENT.CENTER

        col_w2 = [Pt(37.44), Pt(205.92), Pt(234), Pt(234), Pt(93.6), Pt(131.04)]
        _set_table_widths(t2, col_w2, header=True)
        headers_t2 = [
            "No", "Rencana Hasil Kerja", "Rincian Kerja Harian",
            "Output", "Tanggal Pelaporan", "Tautan/Dokumentasi"
        ]

        # Baris Header Tabel 2
        for c_i, h_text in enumerate(headers_t2):
            cell = t2.rows[0].cells[c_i]
            cell.width = col_w2[c_i]
            _set_cell_padding(cell, top=80, bottom=80, left=80, right=80)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(h_text)
            r.font.name = "Arial"
            r.font.size = Pt(9.5)
            r.bold = True

        # Baris Data Tabel 2
        data_t2 = [
            "1.",
            item.get("rencana_kerja", DEFAULT_PEGAWAI["rencana_default"]),
            item.get("rincian_kerja", ""),
            item.get("output", ""),
            tgl_str_format,
            item.get("link_dok", peg.get("link_dok", DEFAULT_PEGAWAI["link_dok"]))
        ]

        for c_i, d_text in enumerate(data_t2):
            cell = t2.rows[1].cells[c_i]
            cell.width = col_w2[c_i]
            _set_cell_padding(cell, top=100, bottom=100, left=80, right=80)
            p = cell.paragraphs[0]
            if c_i in (0, 4):
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            else:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(d_text)
            r.font.name = "Arial"
            r.font.size = Pt(9)

        # PAGE BREAK MENUJU HALAMAN 2

        # ----------------------------------------------------
        # HALAMAN 2: Pengendalian Kinerja / Penilaian + TTD
        # ----------------------------------------------------

        # Judul Bagian C: Pengendalian Kinerja
        p_pk = doc.add_paragraph()
        p_pk.paragraph_format.page_break_before = True
        p_pk.paragraph_format.space_before = Pt(0)
        p_pk.paragraph_format.space_after = Pt(4)
        r_pk = p_pk.add_run("PENGENDALIAN KINERJA (VERIFIKASI/PENILAIAN ATASAN LANGSUNG)")
        r_pk.font.name = "Arial"
        r_pk.font.size = Pt(11)
        r_pk.bold = True

        # Tabel 3: Penilaian (7 baris x 3 kolom)
        t3 = doc.add_table(rows=7, cols=3)
        _apply_docx_borders(t3)
        t3.alignment = WD_TABLE_ALIGNMENT.CENTER

        col_w3 = [Pt(37.44), Pt(421.2), Pt(477.36)]
        _set_table_widths(t3, col_w3, header=True)
        headers_t3 = ["No", "Uraian", "Penilaian"]

        for c_i, h_text in enumerate(headers_t3):
            cell = t3.rows[0].cells[c_i]
            cell.width = col_w3[c_i]
            _set_cell_padding(cell, top=80, bottom=80, left=80, right=80)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(h_text)
            r.font.name = "Arial"
            r.font.size = Pt(9.5)
            r.bold = True

        penilaian_pilihan = [
            "1. Sangat Baik",
            "2. Baik",
            "3. Butuh Perbaikan",
            "4. Kurang",
            "5. Sangat Kurang"
        ]

        # Baris 1: No=1., Uraian=Penilaian..., Penilaian=1. Sangat Baik
        row1 = t3.rows[1]
        row1.cells[0].paragraphs[0].add_run("1.").font.name = "Arial"
        row1.cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        row1.cells[1].paragraphs[0].add_run("Penilaian terhadap kinerja harian pegawai").font.name = "Arial"
        
        # Isi pilihan penilaian baris 1 s/d 5 (standar tanpa centang)
        for p_idx, text_opt in enumerate(penilaian_pilihan):
            r_row = t3.rows[1 + p_idx]
            for c_i in range(3):
                r_row.cells[c_i].width = col_w3[c_i]
                _set_cell_padding(r_row.cells[c_i], top=50, bottom=50, left=80, right=80)
            
            p_pen = r_row.cells[2].paragraphs[0]
            p_pen.paragraph_format.space_before = Pt(0)
            p_pen.paragraph_format.space_after = Pt(0)
            r_pen = p_pen.add_run(text_opt)
            r_pen.font.name = "Arial"
            r_pen.font.size = Pt(9)

        # Baris 6: Rekomendasi/Tindak Lanjut
        row6 = t3.rows[6]
        row6.cells[0].width = col_w3[0]
        row6.cells[1].width = col_w3[1]
        row6.cells[2].width = col_w3[2]
        _set_cell_padding(row6.cells[0], top=60, bottom=60, left=80, right=80)
        _set_cell_padding(row6.cells[1], top=60, bottom=60, left=80, right=80)
        _set_cell_padding(row6.cells[2], top=60, bottom=60, left=80, right=80)
        p_rek_no = row6.cells[0].paragraphs[0]
        p_rek_no.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_rek_no.add_run("2.").font.name = "Arial"
        row6.cells[1].paragraphs[0].add_run("Rekomendasi/Tindak Lanjut").font.name = "Arial"

        # Blok Tanda Tangan Atasan di Kanan Bawah
        p_space = doc.add_paragraph()
        p_space.paragraph_format.space_before = Pt(12)
        p_space.paragraph_format.space_after = Pt(0)

        # Tabel TTD tak kasat mata di kanan
        t_ttd = doc.add_table(rows=4, cols=2)
        t_ttd.alignment = WD_TABLE_ALIGNMENT.CENTER
        col_ttd = [Pt(684), Pt(252)]
        _set_table_widths(t_ttd, col_ttd)
        for r_i in range(4):
            t_ttd.rows[r_i].cells[0].width = col_ttd[0]
            t_ttd.rows[r_i].cells[1].width = col_ttd[1]

        # Baris 0: Lokasi & Tanggal
        c_tgl = t_ttd.rows[0].cells[1].paragraphs[0]
        c_tgl.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_tgl = c_tgl.add_run(f"{peg.get('kota_ttd', 'Ampana')}, {tgl_str_lengkap}")
        r_tgl.font.name = "Arial"
        r_tgl.font.size = Pt(10)

        # Baris 1: Jabatan Atasan
        c_jab = t_ttd.rows[1].cells[1].paragraphs[0]
        c_jab.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_jab = c_jab.add_run(peg.get("jabatan_atasan", "Koordinator Sekretariat"))
        r_jab.font.name = "Arial"
        r_jab.font.size = Pt(10)
        r_jab.bold = True

        # Baris 2: Ruang Tanda Tangan / Stempel
        c_sp = t_ttd.rows[2].cells[1].paragraphs[0]
        c_sp.paragraph_format.space_before = Pt(36)
        c_sp.paragraph_format.space_after = Pt(0)
        if paraf:
            c_sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            c_sp.paragraph_format.space_before = Pt(4)
            c_sp.paragraph_format.space_after = Pt(4)
            c_sp.paragraph_format.line_spacing = 1.0
            # Leave 12 pt on each side of the column and a generous 1.5-inch height.
            width, height = documentation.paraf_dimensions(paraf, col_ttd[1].pt - 24, 108)
            c_sp.add_run().add_picture(paraf, width=Pt(width), height=Pt(height))

        # Baris 3: Nama Atasan
        c_nama = t_ttd.rows[3].cells[1].paragraphs[0]
        c_nama.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_nama = c_nama.add_run(peg.get("atasan_langsung", DEFAULT_PEGAWAI["atasan_langsung"]))
        r_nama.font.name = "Arial"
        r_nama.font.size = Pt(10)
        r_nama.bold = True
        r_nama.underline = True

        for image in documentation.images_for(item):
            heading = doc.add_paragraph('DOKUMENTASI HASIL KERJA')
            heading.paragraph_format.page_break_before = True
            heading.runs[0].bold = True
            doc.add_paragraph(f"{tgl_str_lengkap} — {peg.get('nama', '')}")
            picture = doc.add_paragraph()
            picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
            # Text uses exactly 12 pt; an inline image needs automatic line height.
            # Inheriting the text rule clips the picture despite a correct 3.3-inch extent.
            picture.paragraph_format.line_spacing = 1.0
            # Set height alone; uniform DPI guarantees the original pixel ratio in Word.
            shape = picture.add_run().add_picture(image['path'], height=Inches(documentation.HEIGHT_INCHES))
            locks = shape._inline.xpath('.//a:graphicFrameLocks')
            if locks:
                locks[0].set('noChangeAspect', '1')
            hari_caption = str(item.get("hari") or "").replace("Jum'at", "Jumat").strip()
            caption_text = f"Dokumentasi WFA {hari_caption}, {tgl_str_lengkap}" if hari_caption else f"Dokumentasi WFA {tgl_str_lengkap}"
            caption = doc.add_paragraph(caption_text)
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER

    return doc


def build_pdf_document(output_path, items, pegawai=None):
    """PDF uses the same Word document and layout as preview and DOCX."""
    from report_export import render_report
    import shutil
    shutil.copy2(render_report(items, pegawai)['pdf'], output_path)


def export_all_files(items, pegawai=None, output_dir=None):
    from report_export import save_report
    return save_report(items, pegawai, output_dir)
