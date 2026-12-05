"""DOCX and XLSX document generators for Dokumen Lembur (Laporan, SPKL, Daftar Hadir)."""
import io
import math
from pathlib import Path
import re

import docx
from docx.shared import Pt, Cm, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.section import WD_ORIENTATION
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

import documentation
import generator
import lembur_store

DEFAULT_HEADER_LOGO = Path(__file__).resolve().parent / 'web' / 'lembur-header-logo-default.png'


def _add_bookmark(paragraph, idx):
    """Add wfa_item_{idx} bookmark so scripts/word-export.ps1 tracks page starts."""
    b_start = OxmlElement('w:bookmarkStart')
    b_start.set(qn('w:id'), str(idx))
    b_start.set(qn('w:name'), f'wfa_item_{idx}')
    b_end = OxmlElement('w:bookmarkEnd')
    b_end.set(qn('w:id'), str(idx))
    paragraph._p.extend([b_start, b_end])


def _apply_borders(table, color='000000', sz='4'):
    tblPr = table._tbl.tblPr
    existing = tblPr.find(qn('w:tblBorders'))
    if existing is not None:
        tblPr.remove(existing)
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        '</w:tblBorders>'
    )
    tblPr.append(borders)


def _clear_borders(table):
    tblPr = table._tbl.tblPr
    existing = tblPr.find(qn('w:tblBorders'))
    if existing is not None:
        tblPr.remove(existing)
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '</w:tblBorders>'
    )
    tblPr.append(borders)


def _set_col_widths(table, widths, header=False):
    table.autofit = False
    tblPr = table._tbl.tblPr
    layout = tblPr.find(qn('w:tblLayout'))
    if layout is None:
        layout = OxmlElement('w:tblLayout')
        tblPr.append(layout)
    layout.set(qn('w:type'), 'fixed')
    tbl_w = tblPr.find(qn('w:tblW'))
    if tbl_w is None:
        tbl_w = OxmlElement('w:tblW')
        tblPr.append(tbl_w)
    tbl_w.set(qn('w:w'), str(round(sum(widths) / 635)))
    tbl_w.set(qn('w:type'), 'dxa')

    for column, width in zip(table.columns, widths):
        column.width = width
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = width

    if header and len(table.rows) > 0:
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for cell in table.rows[0].cells:
            shading = OxmlElement('w:shd')
            shading.set(qn('w:fill'), 'F1F5F9')
            cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_padding(cell, top=80, bottom=80, left=120, right=120):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for side, val in (('top', top), ('bottom', bottom), ('left', left), ('right', right)):
        node = OxmlElement(f'w:{side}')
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_row_min_height(row, height):
    trPr = row._tr.get_or_add_trPr()
    trHeight = OxmlElement('w:trHeight')
    trHeight.set(qn('w:val'), str(round(height / 635)))
    trHeight.set(qn('w:hRule'), 'atLeast')
    trPr.append(trHeight)


def _prevent_row_split(row):
    row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))


def _add_run(p, text, *, size=10.5, bold=False, italic=False, underline=False, color=None):
    run = p.add_run(text)
    run.font.name = 'Arial'
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.underline = underline
    if color is not None:
        run.font.color.rgb = color
    return run


def _embed_signature_image(cell, image_id, *, max_width_cm, max_height_cm, fallback_space_pt=48):
    """Embed signature/paraf PNG safely inside a paragraph with single line spacing."""
    p = cell.paragraphs[0] if len(cell.paragraphs) == 1 and not cell.paragraphs[0].text else cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    if image_id:
        path = documentation.paraf_path(image_id)
        if not path.is_file():
            raise ValueError('Gambar tanda tangan / paraf tidak ditemukan. Unggah ulang gambar tersebut sebelum mengekspor.')
        p.paragraph_format.line_spacing = 1.0  # Single spacing prevents vertical clipping in Word.
        max_w_pt = max_width_cm * 28.3464567
        max_h_pt = max_height_cm * 28.3464567
        w_pt, h_pt = documentation.paraf_dimensions(str(path), max_w_pt, max_h_pt)
        p.add_run().add_picture(str(path), width=Pt(w_pt), height=Pt(h_pt))
    else:
        p.paragraph_format.space_before = Pt(fallback_space_pt)
        p.paragraph_format.space_after = Pt(0)


def _add_koordinator_signature_block(doc, header, *, page_width_cm, right_col_cm=10.0, show_establishment=False):
    """Add right-aligned Koordinator Sekretariat block matching Bawaslu SPKL / Daftar Hadir."""
    left_col_cm = max(5.0, page_width_cm - right_col_cm)
    tbl = doc.add_table(rows=1, cols=2)
    _clear_borders(tbl)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    widths = [Cm(left_col_cm), Cm(right_col_cm)]
    _set_col_widths(tbl, widths)
    _prevent_row_split(tbl.rows[0])

    cell = tbl.rows[0].cells[1]
    cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
    _set_cell_padding(cell, top=40, bottom=40, left=60, right=60)

    p0 = cell.paragraphs[0]
    p0.paragraph_format.space_before = Pt(0)
    p0.paragraph_format.space_after = Pt(2)
    if show_establishment:
        p0.alignment = WD_ALIGN_PARAGRAPH.LEFT
        kota = header.get('kota_ttd', 'Ampana').strip() or 'Ampana'
        tgl_pen = lembur_store.format_tanggal_id(header.get('tanggal_penetapan', '')) or ''
        _add_run(p0, f'Ditetapkan di  : {kota}', size=10)
        p_tgl = cell.add_paragraph()
        p_tgl.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p_tgl.paragraph_format.space_before = Pt(0)
        p_tgl.paragraph_format.space_after = Pt(8)
        _add_run(p_tgl, f'Pada Tanggal   : {tgl_pen}', size=10)
        p_unit1 = cell.add_paragraph()
    else:
        p_unit1 = p0

    for p, line in [
        (p_unit1, header.get('unit_ttd_baris1', 'BADAN PENGAWAS PEMILIHAN UMUM')),
        (cell.add_paragraph(), header.get('unit_ttd_baris2', 'KABUPATEN TOJO UNA-UNA')),
        (cell.add_paragraph(), header.get('jabatan_atasan', 'KOORDINATOR SEKRETARIAT')),
    ]:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(1)
        _add_run(p, line, size=10, bold=True)

    _embed_signature_image(
        cell,
        header.get('paraf_atasan_id', ''),
        max_width_cm=5.0,
        max_height_cm=2.2,
        fallback_space_pt=42,
    )

    p_nama = cell.add_paragraph()
    p_nama.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_nama.paragraph_format.space_before = Pt(0)
    p_nama.paragraph_format.space_after = Pt(1)
    _add_run(p_nama, header.get('nama_atasan', ''), size=10, bold=True, underline=True)

    nip_atasan = (header.get('nip_atasan') or '').strip()
    if nip_atasan:
        p_nip = cell.add_paragraph()
        p_nip.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_nip.paragraph_format.space_before = Pt(0)
        p_nip.paragraph_format.space_after = Pt(0)
        _add_run(p_nip, f"{_nip_prefix(header.get('status_atasan'))} {nip_atasan}", size=9.5)


def _nip_prefix(status):
    """Return official ID prefix: NIPPPK. for PPPK or NIP. for PNS."""
    return 'NIPPPK.' if str(status or 'PNS').strip().upper() == 'PPPK' else 'NIP.'


def _format_nama_nip(row):
    """Format 'Nama\\nNIP./NIPPPK. <nomor>' consistently for SPKL & Daftar Hadir."""
    nama = (row.get('nama') or '').strip()
    nip_val = (row.get('nip') or '').strip()
    if not nip_val:
        return nama
    pref = _nip_prefix(row.get('status_pegawai'))
    return f'{nama}\n{pref} {nip_val}' if nama else f'{pref} {nip_val}'


def _nama_nip_header(rows):
    """Use NAMA/NIP/NIPPPK column header when any row belongs to PPPK."""
    return 'NAMA/NIP/NIPPPK' if any(str(r.get('status_pegawai') or '').strip().upper() == 'PPPK' for r in (rows or [])) else 'NAMA/NIP'


def _add_laporan_header_logo(sec, header):
    """Add customizable header logo on Laporan Lembur pages and set matching top margin."""
    if not header.get('show_header_logo', True):
        sec.top_margin = Cm(2.0)
        return
    logo_id = (header.get('header_logo_id') or '').strip()
    if logo_id:
        logo_path = documentation.paraf_path(logo_id)
        if not logo_path.is_file():
            raise ValueError('Logo header tidak ditemukan. Unggah ulang logo atau kembalikan logo bawaan.')
    else:
        logo_path = DEFAULT_HEADER_LOGO
        if not logo_path.is_file():
            sec.top_margin = Cm(2.0)
            return

    size_presets = {
        'small': (5.8, 1.5, 2.7),
        'medium': (7.4, 2.0, 3.2),
        'large': (9.0, 2.5, 3.7),
    }
    max_w_cm, max_h_cm, top_margin_cm = size_presets.get(header.get('header_logo_size', 'medium'), size_presets['medium'])
    align_map = {
        'left': WD_ALIGN_PARAGRAPH.LEFT,
        'center': WD_ALIGN_PARAGRAPH.CENTER,
        'right': WD_ALIGN_PARAGRAPH.RIGHT,
    }
    align = align_map.get(header.get('header_logo_align', 'left'), WD_ALIGN_PARAGRAPH.LEFT)

    sec.header_distance = Cm(0.8)
    sec.top_margin = Cm(top_margin_cm)

    hdr_p = sec.header.paragraphs[0]
    hdr_p.alignment = align
    hdr_p.paragraph_format.space_before = Pt(0)
    hdr_p.paragraph_format.space_after = Pt(4)
    hdr_p.paragraph_format.line_spacing = 1.0  # Single line spacing prevents vertical logo clipping in Word.
    max_w_pt = max_w_cm * 28.3464567
    max_h_pt = max_h_cm * 28.3464567
    w_pt, h_pt = documentation.paraf_dimensions(str(logo_path), max_w_pt, max_h_pt)
    hdr_p.add_run().add_picture(str(logo_path), width=Pt(w_pt), height=Pt(h_pt))


def build_laporan_lembur_docx(data):
    """Build Portrait A4 DOCX for Laporan Pelaksanaan Lembur (2+ pages per entry)."""
    laporan_list = data.get('laporan', [])
    if not laporan_list:
        raise ValueError('Belum ada entri Laporan Pelaksanaan Lembur untuk diekspor.')
    header = data.get('header', {})

    doc = docx.Document()
    normal = doc.styles['Normal']
    normal.font.name = 'Arial'
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.15

    sec = doc.sections[0]
    sec.orientation = WD_ORIENTATION.PORTRAIT
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(2.0)
    sec.right_margin = Cm(2.0)
    _add_laporan_header_logo(sec, header)

    for idx, item in enumerate(laporan_list):
        # --------------------------------------------
        # PAGE 1: Laporan Pelaksanaan Lembur + TTD
        # --------------------------------------------
        p_title = doc.add_paragraph()
        p_title.paragraph_format.page_break_before = idx > 0
        _add_bookmark(p_title, idx)
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_title.paragraph_format.space_before = Pt(0)
        p_title.paragraph_format.space_after = Pt(2)
        _add_run(p_title, 'LAPORAN PELAKSANAAN LEMBUR', size=12, bold=True)

        p_sub = doc.add_paragraph()
        p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_sub.paragraph_format.space_before = Pt(0)
        p_sub.paragraph_format.space_after = Pt(14)
        _add_run(p_sub, header.get('instansi_header', 'BAWASLU KABUPATEN TOJO UNA-UNA'), size=12, bold=True)

        # 3-column borderless table (4 rows, printable width 17.0 cm)
        tbl = doc.add_table(rows=4, cols=3)
        _clear_borders(tbl)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_col_widths(tbl, [Cm(4.2), Cm(0.6), Cm(12.2)])

        tgl_text = (item.get('tanggal_label') or '').strip() or lembur_store.format_tanggal_id(item.get('tanggal_iso', ''))
        rows_spec = [
            ('Maksud dan Tujuan', item.get('maksud_tujuan', ''), WD_ALIGN_PARAGRAPH.LEFT),
            ('Tanggal Pelaksanaan', tgl_text, WD_ALIGN_PARAGRAPH.LEFT),
            ('Proses Kegiatan', item.get('proses_kegiatan', ''), WD_ALIGN_PARAGRAPH.JUSTIFY),
            ('Penutup', item.get('penutup', '') or lembur_store.DEFAULT_PENUTUP, WD_ALIGN_PARAGRAPH.JUSTIFY),
        ]

        for r_idx, (label, val, val_align) in enumerate(rows_spec):
            row = tbl.rows[r_idx]
            for c_idx in range(3):
                row.cells[c_idx].vertical_alignment = WD_ALIGN_VERTICAL.TOP
            _set_cell_padding(row.cells[0], top=60, bottom=80, left=0, right=60)
            _set_cell_padding(row.cells[1], top=60, bottom=80, left=40, right=40)
            _set_cell_padding(row.cells[2], top=60, bottom=80, left=60, right=0)

            p_lbl = row.cells[0].paragraphs[0]
            p_lbl.alignment = WD_ALIGN_PARAGRAPH.LEFT
            _add_run(p_lbl, label, size=10.5, bold=True)

            p_sep = row.cells[1].paragraphs[0]
            p_sep.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _add_run(p_sep, ':', size=10.5)

            val_cell = row.cells[2]
            paragraphs = [line for line in str(val or '').split('\n')]
            if not paragraphs:
                paragraphs = ['']
            for p_i, line in enumerate(paragraphs):
                p_val = val_cell.paragraphs[0] if p_i == 0 else val_cell.add_paragraph()
                p_val.alignment = val_align
                p_val.paragraph_format.space_before = Pt(0)
                p_val.paragraph_format.space_after = Pt(4 if p_i < len(paragraphs) - 1 else 0)
                p_val.paragraph_format.line_spacing = 1.15
                _add_run(p_val, line, size=10.5)

        p_gap = doc.add_paragraph()
        p_gap.paragraph_format.space_before = Pt(18)
        p_gap.paragraph_format.space_after = Pt(0)

        # Pelaksana signature block (right aligned via 2-column borderless table)
        t_ttd = doc.add_table(rows=1, cols=2)
        _clear_borders(t_ttd)
        t_ttd.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_col_widths(t_ttd, [Cm(9.5), Cm(7.5)])
        _prevent_row_split(t_ttd.rows[0])

        sig_cell = t_ttd.rows[0].cells[1]
        sig_cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
        _set_cell_padding(sig_cell, top=40, bottom=40, left=60, right=60)

        p_role = sig_cell.paragraphs[0]
        p_role.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_role.paragraph_format.space_after = Pt(2)
        _add_run(p_role, 'Pelaksana', size=10.5)

        ttd_id = (item.get('ttd_id') or header.get('ttd_pelaksana_id') or '').strip()
        _embed_signature_image(
            sig_cell,
            ttd_id,
            max_width_cm=4.5,
            max_height_cm=2.2,
            fallback_space_pt=48,
        )

        nama_pelaksana = (item.get('nama_pelaksana') or header.get('nama_pelaksana') or '').strip()
        p_name = sig_cell.add_paragraph()
        p_name.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_run(p_name, nama_pelaksana, size=10.5, bold=True, underline=True)

        # --------------------------------------------
        # PAGE 2: DOKUMENTASI
        # --------------------------------------------
        p_dok = doc.add_paragraph()
        p_dok.paragraph_format.page_break_before = True
        p_dok.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_dok.paragraph_format.space_before = Pt(0)
        p_dok.paragraph_format.space_after = Pt(12)
        _add_run(p_dok, 'DOKUMENTASI', size=12, bold=True)

        photos = item.get('documentation', [])
        if photos:
            single = len(photos) == 1
            max_w_pt = (15.5 if single else 15.0) * 28.3464567
            max_h_pt = (17.5 if single else 9.5) * 28.3464567
            for entry in photos:
                img_path = documentation.image_path(entry['id'])
                if not img_path.is_file():
                    raise ValueError('File foto dokumentasi tidak ditemukan. Unggah ulang foto terkait.')
                w_pt, h_pt = documentation.paraf_dimensions(str(img_path), max_w_pt, max_h_pt)
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.line_spacing = 1.0  # Single line spacing avoids clipping in Word.
                p_img.paragraph_format.space_before = Pt(6)
                p_img.paragraph_format.space_after = Pt(8)
                p_img.add_run().add_picture(str(img_path), width=Pt(w_pt), height=Pt(h_pt))
        else:
            p_empty = doc.add_paragraph()
            p_empty.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_empty.paragraph_format.space_before = Pt(24)
            _add_run(p_empty, '(Belum ada foto dokumentasi terlampir)', size=10, italic=True, color=RGBColor(100, 116, 139))

    return doc


def build_spkl_daftar_hadir_docx(data):
    """Build Landscape A4 DOCX containing SPKL (page 1) and Daftar Hadir Lembur (pages 2..N)."""
    header = data.get('header', {})
    pegawai_list = data.get('pegawai_lembur', [])
    dh_list = data.get('daftar_hadir', [])
    if not pegawai_list and not dh_list:
        raise ValueError('Isi minimal satu Pegawai SPKL atau Daftar Hadir sebelum mengekspor.')

    month_name = generator.NAMA_BULAN.get(data['month'], '')
    year_val = data['year']

    doc = docx.Document()
    normal = doc.styles['Normal']
    normal.font.name = 'Arial'
    normal.font.size = Pt(10)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.15

    sec = doc.sections[0]
    sec.orientation = WD_ORIENTATION.LANDSCAPE
    sec.page_width = Cm(29.7)
    sec.page_height = Cm(21.0)
    sec.top_margin = Cm(1.5)
    sec.bottom_margin = Cm(1.5)
    sec.left_margin = Cm(1.5)
    sec.right_margin = Cm(1.5)
    printable_w_cm = 26.7

    # --------------------------------------------
    # PAGE 1: SURAT PERINTAH KERJA LEMBUR (SPKL)
    # --------------------------------------------
    p_spkl = doc.add_paragraph()
    _add_bookmark(p_spkl, 0)
    p_spkl.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_spkl.paragraph_format.space_after = Pt(2)
    _add_run(p_spkl, 'SURAT PERINTAH KERJA LEMBUR', size=12, bold=True)

    p_no = doc.add_paragraph()
    p_no.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_no.paragraph_format.space_after = Pt(12)
    _add_run(p_no, f"Nomor : {header.get('nomor_spkl', '')}", size=10.5)

    p_open = doc.add_paragraph()
    p_open.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_open.paragraph_format.space_after = Pt(8)
    instansi = header.get('instansi_lengkap', 'Badan Pengawas Pemilihan Umum Kabupaten Tojo Una-Una')
    _add_run(
        p_open,
        f'Sehubungan dengan adanya kegiatan lembur yang akan dilaksanakan oleh Sekretariat {instansi}, '
        'dengan ini kami memerintahkan Pegawai yang namanya tersebut di bawah ini :',
        size=10,
    )

    # 6-col bordered table (printable width 26.7 cm)
    spkl_rows = pegawai_list if pegawai_list else [{'nama': '', 'nip': '', 'tanggal_penugasan': '', 'uraian_spkl': ''}]
    t_spkl = doc.add_table(rows=1 + len(spkl_rows), cols=6)
    _apply_borders(t_spkl)
    t_spkl.alignment = WD_TABLE_ALIGNMENT.CENTER
    spkl_widths = [Cm(1.2), Cm(5.5), Cm(3.4), Cm(2.5), Cm(1.8), Cm(12.3)]
    _set_col_widths(t_spkl, spkl_widths, header=True)

    spkl_headers = ['NO', _nama_nip_header(spkl_rows), 'TANGGAL PENUGASAN', 'BULAN', 'TAHUN', 'URAIAN KEGIATAN']
    for c_i, h_text in enumerate(spkl_headers):
        cell = t_spkl.rows[0].cells[c_i]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_padding(cell, top=80, bottom=80, left=80, right=80)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_run(p, h_text, size=9.5, bold=True)

    for r_i, emp in enumerate(spkl_rows, start=1):
        row = t_spkl.rows[r_i]
        _prevent_row_split(row)
        nama_nip = _format_nama_nip(emp)
        vals = [
            str(r_i),
            nama_nip,
            emp.get('tanggal_penugasan', ''),
            month_name,
            str(year_val),
            emp.get('uraian_spkl', ''),
        ]
        for c_i, val in enumerate(vals):
            cell = row.cells[c_i]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            _set_cell_padding(cell, top=70, bottom=70, left=80, right=80)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if c_i in (0, 2, 3, 4) else WD_ALIGN_PARAGRAPH.LEFT
            _add_run(p, val, size=9.5)

    p_close = doc.add_paragraph()
    p_close.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_close.paragraph_format.space_before = Pt(8)
    p_close.paragraph_format.space_after = Pt(10)
    _add_run(
        p_close,
        f'Untuk menyelesaikan pekerjaan sesuai uraian kegiatan yang dimaksud pada Bulan {month_name} {year_val}.',
        size=10,
    )

    _add_koordinator_signature_block(doc, header, page_width_cm=printable_w_cm, show_establishment=True)

    # --------------------------------------------
    # PAGES 2..N: DAFTAR HADIR LEMBUR PER TANGGAL
    # --------------------------------------------
    for idx, dh in enumerate(dh_list):
        p_dh = doc.add_paragraph()
        p_dh.paragraph_format.page_break_before = True
        _add_bookmark(p_dh, idx + 1)
        p_dh.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_dh.paragraph_format.space_after = Pt(10)
        _add_run(p_dh, 'DAFTAR HADIR LEMBUR', size=12, bold=True)

        # Metadata table (Satuan Kerja, Tanggal)
        t_meta = doc.add_table(rows=2, cols=3)
        _clear_borders(t_meta)
        t_meta.alignment = WD_TABLE_ALIGNMENT.LEFT
        _set_col_widths(t_meta, [Cm(3.2), Cm(0.5), Cm(16.0)])
        tgl_dh = (dh.get('tanggal_label') or '').strip() or lembur_store.format_tanggal_id(dh.get('tanggal_iso', ''))
        for m_i, (k, v) in enumerate([
            ('Satuan Kerja', header.get('satuan_kerja', 'Bawaslu Provinsi Sulawesi Tengah')),
            ('Tanggal', tgl_dh),
        ]):
            row = t_meta.rows[m_i]
            for c_i, txt in enumerate((k, ':', v)):
                _set_cell_padding(row.cells[c_i], top=30, bottom=30, left=40, right=40)
                p = row.cells[c_i].paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if c_i == 1 else WD_ALIGN_PARAGRAPH.LEFT
                _add_run(p, txt, size=10, bold=(c_i == 0))

        p_sp = doc.add_paragraph()
        p_sp.paragraph_format.space_before = Pt(6)
        p_sp.paragraph_format.space_after = Pt(0)

        entries = dh.get('entries', []) or [{'nama': '', 'nip': '', 'mulai': '', 'selesai': '', 'uraian_kegiatan': ''}]
        t_dh = doc.add_table(rows=1 + len(entries), cols=6)
        _apply_borders(t_dh)
        t_dh.alignment = WD_TABLE_ALIGNMENT.CENTER
        dh_widths = [Cm(1.2), Cm(5.5), Cm(2.3), Cm(2.3), Cm(11.4), Cm(4.0)]
        _set_col_widths(t_dh, dh_widths, header=True)

        dh_headers = ['NO', _nama_nip_header(entries), 'MULAI', 'SELESAI', 'URAIAN KEGIATAN', 'TANDA TANGAN']
        for c_i, h_text in enumerate(dh_headers):
            cell = t_dh.rows[0].cells[c_i]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_padding(cell, top=80, bottom=80, left=70, right=70)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _add_run(p, h_text, size=9.5, bold=True)

        for r_i, ent in enumerate(entries, start=1):
            row = t_dh.rows[r_i]
            _prevent_row_split(row)
            _set_row_min_height(row, Cm(1.1))
            nama_nip = _format_nama_nip(ent)
            # Classic staggered numbering in Tanda Tangan column for wet signatures.
            ttd_label = f'{r_i}.' if r_i % 2 == 1 else f'        {r_i}.'
            vals = [
                str(r_i),
                nama_nip,
                ent.get('mulai', ''),
                ent.get('selesai', ''),
                ent.get('uraian_kegiatan', ''),
                ttd_label,
            ]
            for c_i, val in enumerate(vals):
                cell = row.cells[c_i]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP if c_i != 0 else WD_ALIGN_VERTICAL.CENTER
                _set_cell_padding(cell, top=70, bottom=70, left=70, right=70)
                p = cell.paragraphs[0]
                if c_i in (0, 2, 3):
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                else:
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                _add_run(p, val, size=9.5)

        p_gap2 = doc.add_paragraph()
        p_gap2.paragraph_format.space_before = Pt(12)
        p_gap2.paragraph_format.space_after = Pt(0)

        _add_koordinator_signature_block(doc, header, page_width_cm=printable_w_cm, show_establishment=False)

    return doc


def _sanitize_sheet_title(raw_title, used_titles):
    cleaned = re.sub(r'[\[\]:*?/\\]', '-', str(raw_title or 'DH')).strip().strip("'")
    if not cleaned:
        cleaned = 'Daftar Hadir'
    candidate = cleaned[:31]
    counter = 2
    while candidate in used_titles:
        suffix = f' ({counter})'
        candidate = cleaned[: 31 - len(suffix)] + suffix
        counter += 1
    used_titles.add(candidate)
    return candidate


def _estimate_row_height(texts_and_widths, *, min_height=22, line_height=15):
    max_lines = 1
    for text_val, col_width in texts_and_widths:
        s = str(text_val or '')
        if not s:
            continue
        lines = 0
        eff_chars = max(8, int(col_width * 0.92))
        for para in s.split('\n'):
            lines += max(1, math.ceil(len(para) / eff_chars))
        if lines > max_lines:
            max_lines = lines
    return max(min_height, max_lines * line_height + 10)


def build_spkl_daftar_hadir_xlsx(data):
    """Build Excel (.xlsx) workbook with SPKL sheet and one sheet per Daftar Hadir date."""
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    except ImportError as exc:
        raise RuntimeError('Library openpyxl belum tersedia untuk ekspor Excel.') from exc

    header = data.get('header', {})
    pegawai_list = data.get('pegawai_lembur', [])
    dh_list = data.get('daftar_hadir', [])
    if not pegawai_list and not dh_list:
        raise ValueError('Isi minimal satu Pegawai SPKL atau Daftar Hadir sebelum mengekspor Excel.')

    month_name = generator.NAMA_BULAN.get(data['month'], '')
    year_val = data['year']

    wb = openpyxl.Workbook()
    thin = Side(style='thin', color='000000')
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_header = PatternFill(start_color='F1F5F9', end_color='F1F5F9', fill_type='solid')

    f_title = Font(name='Arial', size=12, bold=True)
    f_bold = Font(name='Arial', size=10, bold=True)
    f_regular = Font(name='Arial', size=10)
    f_underline = Font(name='Arial', size=10, bold=True, underline='single')

    al_center = Alignment(horizontal='center', vertical='center', wrap_text=True)
    al_left = Alignment(horizontal='left', vertical='top', wrap_text=True)
    al_center_top = Alignment(horizontal='center', vertical='top', wrap_text=True)

    used_titles = set()

    # --------------------------------------------
    # SHEET 1: SPKL
    # --------------------------------------------
    ws = wb.active
    ws.title = _sanitize_sheet_title('SPKL', used_titles)
    spkl_col_widths = {'A': 6, 'B': 28, 'C': 20, 'D': 14, 'E': 10, 'F': 54}
    for col_letter, width in spkl_col_widths.items():
        ws.column_dimensions[col_letter].width = width

    ws.merge_cells('A1:F1')
    ws['A1'] = 'SURAT PERINTAH KERJA LEMBUR'
    ws['A1'].font = f_title
    ws['A1'].alignment = al_center

    ws.merge_cells('A2:F2')
    ws['A2'] = f"Nomor : {header.get('nomor_spkl', '')}"
    ws['A2'].font = f_regular
    ws['A2'].alignment = al_center

    ws.merge_cells('A4:F4')
    instansi = header.get('instansi_lengkap', 'Badan Pengawas Pemilihan Umum Kabupaten Tojo Una-Una')
    ws['A4'] = (
        f'Sehubungan dengan adanya kegiatan lembur yang akan dilaksanakan oleh Sekretariat {instansi}, '
        'dengan ini kami memerintahkan Pegawai yang namanya tersebut di bawah ini :'
    )
    ws['A4'].font = f_regular
    ws['A4'].alignment = al_left
    ws.row_dimensions[4].height = 32

    spkl_rows = pegawai_list if pegawai_list else [{'nama': '', 'nip': '', 'tanggal_penugasan': '', 'uraian_spkl': ''}]
    spkl_headers = ['NO', _nama_nip_header(spkl_rows), 'TANGGAL PENUGASAN', 'BULAN', 'TAHUN', 'URAIAN KEGIATAN']
    header_row = 6
    ws.row_dimensions[header_row].height = 24
    for idx, text in enumerate(spkl_headers, start=1):
        cell = ws.cell(row=header_row, column=idx, value=text)
        cell.font = f_bold
        cell.alignment = al_center
        cell.border = border_all
        cell.fill = fill_header

    cur_row = header_row + 1
    for idx, emp in enumerate(spkl_rows, start=1):
        nama_nip = _format_nama_nip(emp)
        vals = [idx, nama_nip, emp.get('tanggal_penugasan', ''), month_name, year_val, emp.get('uraian_spkl', '')]
        for c_i, val in enumerate(vals, start=1):
            cell = ws.cell(row=cur_row, column=c_i, value=val)
            cell.font = f_regular
            cell.border = border_all
            cell.alignment = al_center_top if c_i in (1, 3, 4, 5) else al_left
        ws.row_dimensions[cur_row].height = _estimate_row_height([
            (nama_nip, spkl_col_widths['B']),
            (emp.get('uraian_spkl', ''), spkl_col_widths['F']),
        ], min_height=28)
        cur_row += 1

    close_row = cur_row + 1
    ws.merge_cells(start_row=close_row, start_column=1, end_row=close_row, end_column=6)
    ws.cell(row=close_row, column=1, value=f'Untuk menyelesaikan pekerjaan sesuai uraian kegiatan yang dimaksud pada Bulan {month_name} {year_val}.').font = f_regular

    sig_row = close_row + 2
    kota = (header.get('kota_ttd') or 'Ampana').strip() or 'Ampana'
    tgl_pen = lembur_store.format_tanggal_id(header.get('tanggal_penetapan', ''))
    ws.cell(row=sig_row, column=5, value='Ditetapkan di').font = f_regular
    ws.cell(row=sig_row, column=6, value=f': {kota}').font = f_regular
    ws.cell(row=sig_row + 1, column=5, value='Pada Tanggal').font = f_regular
    ws.cell(row=sig_row + 1, column=6, value=f': {tgl_pen}').font = f_regular

    for offset, text in enumerate([
        header.get('unit_ttd_baris1', 'BADAN PENGAWAS PEMILIHAN UMUM'),
        header.get('unit_ttd_baris2', 'KABUPATEN TOJO UNA-UNA'),
        header.get('jabatan_atasan', 'KOORDINATOR SEKRETARIAT'),
    ], start=3):
        ws.merge_cells(start_row=sig_row + offset, start_column=5, end_row=sig_row + offset, end_column=6)
        c = ws.cell(row=sig_row + offset, column=5, value=text)
        c.font = f_bold
        c.alignment = al_center

    name_row = sig_row + 9
    ws.merge_cells(start_row=name_row, start_column=5, end_row=name_row, end_column=6)
    c_nm = ws.cell(row=name_row, column=5, value=header.get('nama_atasan', ''))
    c_nm.font = f_underline
    c_nm.alignment = al_center

    atasan_nip_prefix = _nip_prefix(header.get('status_atasan'))
    nip_atasan = (header.get('nip_atasan') or '').strip()
    if nip_atasan:
        ws.merge_cells(start_row=name_row + 1, start_column=5, end_row=name_row + 1, end_column=6)
        c_nip = ws.cell(row=name_row + 1, column=5, value=f'{atasan_nip_prefix} {nip_atasan}')
        c_nip.font = f_regular
        c_nip.alignment = al_center

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    # --------------------------------------------
    # SHEETS 2..N: DAFTAR HADIR LEMBUR
    # --------------------------------------------
    for idx, dh in enumerate(dh_list):
        tgl_dh = (dh.get('tanggal_label') or '').strip() or lembur_store.format_tanggal_id(dh.get('tanggal_iso', ''))
        short_lbl = tgl_dh[:18] if tgl_dh else f'{idx + 1:02d}'
        ws_dh = wb.create_sheet(title=_sanitize_sheet_title(f'DH {idx + 1:02d} {short_lbl}', used_titles))
        dh_col_widths = {'A': 6, 'B': 28, 'C': 12, 'D': 12, 'E': 52, 'F': 22}
        for col_letter, width in dh_col_widths.items():
            ws_dh.column_dimensions[col_letter].width = width

        ws_dh.merge_cells('A1:F1')
        ws_dh['A1'] = 'DAFTAR HADIR LEMBUR'
        ws_dh['A1'].font = f_title
        ws_dh['A1'].alignment = al_center

        ws_dh['A3'] = 'Satuan Kerja'
        ws_dh['A3'].font = f_bold
        ws_dh['C3'] = f": {header.get('satuan_kerja', 'Bawaslu Provinsi Sulawesi Tengah')}"
        ws_dh['C3'].font = f_regular

        ws_dh['A4'] = 'Tanggal'
        ws_dh['A4'].font = f_bold
        ws_dh['C4'] = f': {tgl_dh}'
        ws_dh['C4'].font = f_regular

        entries = dh.get('entries', []) or [{'nama': '', 'nip': '', 'mulai': '', 'selesai': '', 'uraian_kegiatan': ''}]
        dh_headers = ['NO', _nama_nip_header(entries), 'MULAI', 'SELESAI', 'URAIAN KEGIATAN', 'TANDA TANGAN']
        h_row = 6
        ws_dh.row_dimensions[h_row].height = 24
        for c_i, text in enumerate(dh_headers, start=1):
            c = ws_dh.cell(row=h_row, column=c_i, value=text)
            c.font = f_bold
            c.alignment = al_center
            c.border = border_all
            c.fill = fill_header

        row_ptr = h_row + 1
        for e_i, ent in enumerate(entries, start=1):
            nama_nip = _format_nama_nip(ent)
            ttd_label = f'{e_i}.' if e_i % 2 == 1 else f'        {e_i}.'
            vals = [e_i, nama_nip, ent.get('mulai', ''), ent.get('selesai', ''), ent.get('uraian_kegiatan', ''), ttd_label]
            for c_i, val in enumerate(vals, start=1):
                c = ws_dh.cell(row=row_ptr, column=c_i, value=val)
                c.font = f_regular
                c.border = border_all
                c.alignment = al_center_top if c_i in (1, 3, 4) else al_left
            ws_dh.row_dimensions[row_ptr].height = _estimate_row_height([
                (nama_nip, dh_col_widths['B']),
                (ent.get('uraian_kegiatan', ''), dh_col_widths['E']),
            ], min_height=34)
            row_ptr += 1

        s_row = row_ptr + 2
        for offset, text in enumerate([
            header.get('unit_ttd_baris1', 'BADAN PENGAWAS PEMILIHAN UMUM'),
            header.get('unit_ttd_baris2', 'KABUPATEN TOJO UNA-UNA'),
            header.get('jabatan_atasan', 'KOORDINATOR SEKRETARIAT'),
        ]):
            ws_dh.merge_cells(start_row=s_row + offset, start_column=5, end_row=s_row + offset, end_column=6)
            c = ws_dh.cell(row=s_row + offset, column=5, value=text)
            c.font = f_bold
            c.alignment = al_center

        nm_row = s_row + 6
        ws_dh.merge_cells(start_row=nm_row, start_column=5, end_row=nm_row, end_column=6)
        c_nm = ws_dh.cell(row=nm_row, column=5, value=header.get('nama_atasan', ''))
        c_nm.font = f_underline
        c_nm.alignment = al_center

        if nip_atasan:
            ws_dh.merge_cells(start_row=nm_row + 1, start_column=5, end_row=nm_row + 1, end_column=6)
            c_nip = ws_dh.cell(row=nm_row + 1, column=5, value=f'{atasan_nip_prefix} {nip_atasan}')
            c_nip.font = f_regular
            c_nip.alignment = al_center

        ws_dh.page_setup.orientation = ws_dh.ORIENTATION_LANDSCAPE
        ws_dh.page_setup.paperSize = ws_dh.PAPERSIZE_A4
        ws_dh.sheet_properties.pageSetUpPr.fitToPage = True
        ws_dh.page_setup.fitToWidth = 1
        ws_dh.page_setup.fitToHeight = 1

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
