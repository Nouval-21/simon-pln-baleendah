from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required
from sqlalchemy import func
from app import db
from app.models import Pelanggan, Pembayaran
from app.email_service import blast_email, kirim_email_tagihan

monitoring_bp = Blueprint("monitoring", __name__, template_folder="templates")

DAFTAR_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
                "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


def _query_monitoring(periode, status, nama_q, idpel_q):
    """
    Kalau periode dipilih -> tampilkan data bulan itu langsung (semua pelanggan
    yang punya record di bulan tersebut).
    Kalau periode TIDAK dipilih -> tampilkan status TERBARU per pelanggan
    (record dengan id tertinggi / upload paling akhir), supaya default view
    tetap menunjukkan kondisi terkini tiap pelanggan.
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

    if status:
        query = query.filter(Pembayaran.status == status)
    if nama_q:
        query = query.filter(Pelanggan.nama.ilike(f"%{nama_q}%"))
    if idpel_q:
        query = query.filter(Pelanggan.id_pelanggan.ilike(f"%{idpel_q}%"))

    return query.order_by(Pelanggan.nama)


@monitoring_bp.route("/monitoring")
@login_required
def index():
    periode = request.args.get("periode", "")
    status = request.args.get("status", "")
    nama_q = request.args.get("nama", "").strip()
    idpel_q = request.args.get("idpel", "").strip()
    page = request.args.get("page", 1, type=int)

    pagination = _query_monitoring(periode, status, nama_q, idpel_q).paginate(
        page=page, per_page=10, error_out=False
    )

    return render_template(
        "monitoring/index.html",
        active_page="monitoring",
        pagination=pagination,
        daftar_bulan=DAFTAR_BULAN,
        periode=periode,
        status=status,
        nama_q=nama_q,
        idpel_q=idpel_q,
    )


@monitoring_bp.route("/monitoring/blast-email", methods=["POST"])
@login_required
def blast_email_view():
    """Kirim email ke SEMUA pelanggan yang cocok dengan filter yang sedang aktif."""
    periode = request.form.get("periode", "")
    status = request.form.get("status", "")
    nama_q = request.form.get("nama", "").strip()
    idpel_q = request.form.get("idpel", "").strip()

    daftar = _query_monitoring(periode, status, nama_q, idpel_q).all()

    if not daftar:
        flash("Tidak ada pelanggan yang cocok dengan filter untuk dikirimi email.", "danger")
    else:
        hasil = blast_email(daftar)
        flash(
            f"Blast email selesai: {hasil['berhasil']} terkirim, {hasil['gagal']} gagal "
            f"(dari {len(daftar)} pelanggan).",
            "success" if hasil["gagal"] == 0 else "danger",
        )

    return redirect(url_for(
        "monitoring.index", periode=periode, status=status, nama=nama_q, idpel=idpel_q
    ))


@monitoring_bp.route("/monitoring/kirim-email/<idpel>", methods=["POST"])
@login_required
def kirim_email_view(idpel):
    """Kirim email ke 1 pelanggan saja (dari icon amplop di tabel)."""
    pelanggan = Pelanggan.query.filter_by(id_pelanggan=idpel).first()
    if pelanggan is None:
        flash("Pelanggan tidak ditemukan.", "danger")
        return redirect(url_for("monitoring.index"))

    pembayaran = (
        Pembayaran.query.filter_by(id_pelanggan=pelanggan.id)
        .order_by(Pembayaran.id.desc())
        .first()
    )
    if pembayaran is None:
        flash("Belum ada data tagihan untuk pelanggan ini.", "danger")
        return redirect(url_for("monitoring.index"))

    ok, pesan = kirim_email_tagihan(pelanggan, pembayaran)
    flash(
        f"Email ke {pelanggan.nama} berhasil dikirim." if ok else f"Gagal kirim email: {pesan}",
        "success" if ok else "danger",
    )
    return redirect(url_for("monitoring.index"))