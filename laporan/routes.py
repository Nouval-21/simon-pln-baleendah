import io
from datetime import datetime
import pandas as pd
from flask import Blueprint, render_template, request, send_file
from flask_login import login_required
from sqlalchemy import func
from app import db
from app.models import Pelanggan, Pembayaran
from collections import Counter

laporan_bp = Blueprint("laporan", __name__, template_folder="templates")

DAFTAR_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
                "Juli", "Agustus", "September", "Oktober", "November", "Desember"]




def _tanggal_paling_sering(daftar_tanggal):
    """Tentukan 'tanggal biasa bayar' dari kumpulan tanggal bayar sepanjang
    tahun: ambil tanggal yang PALING SERING muncul (minimal 2 kali). Kalau
    semua tanggal beda-beda (gak ada yang muncul >=2x), fallback ke tanggal
    TERCEPAT -- supaya hasilnya tetap bulat (bukan pecahan rata-rata) dan
    lebih mencerminkan kebiasaan bayar yang sebenarnya."""
    if not daftar_tanggal:
        return None

    hitung = Counter(daftar_tanggal)
    tanggal_terbanyak, jumlah_terbanyak = hitung.most_common(1)[0]

    if jumlah_terbanyak >= 2:
        return tanggal_terbanyak
    return min(daftar_tanggal)

def _query_rekap(periode):
    """
    Kalau periode dipilih -> tampilkan record bulan itu langsung.
    Kalau periode TIDAK dipilih -> tampilkan record TERBARU per pelanggan
    (id tertinggi / upload paling akhir), sebagai ringkasan status terkini.
    """
    if periode:
        query = (
            db.session.query(Pembayaran)
            .join(Pelanggan, Pembayaran.id_pelanggan == Pelanggan.id)
            .filter(Pembayaran.bulan == periode)
        )
    else:
        subq = (
            db.session.query(
                Pembayaran.id_pelanggan,
                func.max(Pembayaran.id).label("max_id")
            )
            .group_by(Pembayaran.id_pelanggan)
            .subquery()
        )
        query = (
            db.session.query(Pembayaran)
            .join(subq, Pembayaran.id == subq.c.max_id)
            .join(Pelanggan, Pembayaran.id_pelanggan == Pelanggan.id)
        )
    return query.order_by(Pelanggan.nama)


@laporan_bp.route("/laporan")
@login_required
def index():
    periode = request.args.get("periode", "")
    page = request.args.get("page", 1, type=int)

    pagination = _query_rekap(periode).paginate(page=page, per_page=10, error_out=False)

    # Daftar tahun yang ada datanya -- dipakai buat dropdown "Export Rekap Tahunan".
    daftar_tahun = [
        row[0] for row in
        db.session.query(Pembayaran.tahun).distinct().order_by(Pembayaran.tahun.desc()).all()
    ]
    tahun_dipilih = request.args.get("tahun", type=int)
    if tahun_dipilih not in daftar_tahun:
        tahun_dipilih = daftar_tahun[0] if daftar_tahun else datetime.now().year

    return render_template(
        "laporan/index.html",
        active_page="laporan",
        pagination=pagination,
        daftar_bulan=DAFTAR_BULAN,
        periode=periode,
        daftar_tahun=daftar_tahun,
        tahun_dipilih=tahun_dipilih,
    )


@laporan_bp.route("/laporan/export/excel")
@login_required
def export_excel():
    periode = request.args.get("periode", "")
    rows = _query_rekap(periode).all()

    data = [{
        "IDPEL": p.pelanggan.id_pelanggan,
        "Nama": p.pelanggan.nama,
        "Total Tagihan": float(p.tagihan),
        "Status": p.status,
        "Terakhir Bayar": p.tanggal_bayar.strftime("%d-%m-%Y") if p.tanggal_bayar else "-",
    } for p in rows]

    df = pd.DataFrame(data)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Laporan")
    buffer.seek(0)

    filename = f"laporan_pembayaran_{periode or 'semua'}_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@laporan_bp.route("/laporan/export/rekap")
@login_required
def export_rekap():
    """Export format REKAP tahunan: 1 baris per pelanggan, kolom per bulan
    isinya TANGGAL berapa dia bayar (Lunas) di bulan itu, plus kolom
    Rata-rata Bayar (rata-rata tanggal bayar sepanjang tahun itu)."""
    tahun = request.args.get("tahun", type=int) or datetime.now().year

    pelanggan_list = Pelanggan.query.order_by(Pelanggan.nama).all()
    header_bulan = [b.upper() for b in DAFTAR_BULAN]

    rows = []
    for p in pelanggan_list:
        pembayaran_lunas = (
            Pembayaran.query
            .filter_by(id_pelanggan=p.id, tahun=tahun, status="Lunas")
            .filter(Pembayaran.tanggal_bayar.isnot(None))
            .all()
        )
        tanggal_per_bulan = {pb.bulan: pb.tanggal_bayar.day for pb in pembayaran_lunas}

        # Skip pelanggan yang sama sekali gak punya data tahun ini (biar
        # laporan gak penuh baris kosong buat pelanggan yang belum ada
        # tagihan di tahun tsb).
        ada_data_tahun_ini = (
            Pembayaran.query.filter_by(id_pelanggan=p.id, tahun=tahun).first() is not None
        )
        if not ada_data_tahun_ini:
            continue

        row = {
            "IDPEL": p.id_pelanggan,
            "NAMA": p.nama,
            "TARIP": p.tarip or "",
            "DAYA": p.daya or "",
        }
        tanggal_terkumpul = []
        for bulan_nama, header in zip(DAFTAR_BULAN, header_bulan):
            tgl = tanggal_per_bulan.get(bulan_nama)
            row[header] = tgl
            if tgl is not None:
                tanggal_terkumpul.append(tgl)

        row["RATA RATA BAYAR"] = _tanggal_paling_sering(tanggal_terkumpul)
        rows.append(row)

    kolom_urut = ["IDPEL", "NAMA", "TARIP", "DAYA"] + header_bulan + ["RATA RATA BAYAR"]
    df = pd.DataFrame(rows, columns=kolom_urut)

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="REKAP")
    buffer.seek(0)

    filename = f"rekap_tahunan_{tahun}_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@laporan_bp.route("/laporan/export/pdf")
@login_required
def export_pdf():
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm

    periode = request.args.get("periode", "")
    rows = _query_rekap(periode).all()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4))
    styles = getSampleStyleSheet()

    elements = [
        Paragraph(f"Laporan Pembayaran Pelanggan{' - ' + periode if periode else ''}", styles["Title"]),
        Spacer(1, 0.5 * cm),
    ]

    table_data = [["IDPEL", "Nama", "Total Tagihan", "Status", "Terakhir Bayar"]]
    for p in rows:
        table_data.append([
            p.pelanggan.id_pelanggan,
            p.pelanggan.nama,
            f"Rp {float(p.tagihan):,.0f}".replace(",", "."),
            p.status,
            p.tanggal_bayar.strftime("%d-%m-%Y") if p.tanggal_bayar else "-",
        ])

    table = Table(table_data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1091B4")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E4E7EC")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F6FA")]),
    ]))
    elements.append(table)
    doc.build(elements)
    buffer.seek(0)

    filename = f"laporan_pembayaran_{periode or 'semua'}_{datetime.now().strftime('%Y%m%d')}.pdf"
    return send_file(buffer, as_attachment=True, download_name=filename, mimetype="application/pdf")