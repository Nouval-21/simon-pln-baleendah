import math
from flask import Blueprint, render_template, abort, request, redirect, url_for, flash, current_app
from flask_login import login_required
from app.models import Pelanggan, Pembayaran
from app import db
from app.scheduler import generate_tagihan_bulanan

kelola_pelanggan_bp = Blueprint("kelola_pelanggan", __name__, template_folder="templates")

TANGGAL_JATUH_TEMPO_DEFAULT = 20  # dipakai internal saja (perhitungan jatuh_tempo saat upload), tidak lagi diisi manual


def _hitung_rata_rata_bayar(pelanggan):
    """Hitung rentang tanggal bayar (Tercepat-Terlama) dari riwayat Lunas
    pelanggan ini, buat ditampilkan sebagai info otomatis di Kelola
    Pelanggan -- menggantikan input manual 'Jatuh Tempo'. Return None
    kalau belum ada riwayat Lunas sama sekali."""
    riwayat_lunas = (
        Pembayaran.query
        .filter_by(id_pelanggan=pelanggan.id, status="Lunas")
        .filter(Pembayaran.tanggal_bayar.isnot(None))
        .all()
    )
    if not riwayat_lunas:
        return None

    tanggal_list = [h.tanggal_bayar.day for h in riwayat_lunas]
    return {
        "bawah": min(tanggal_list),
        "atas": max(tanggal_list),
        "jumlah_riwayat": len(riwayat_lunas),
    }


@kelola_pelanggan_bp.route("/kelola_pelanggan")
@login_required
def index():
    nama_q = request.args.get("nama", "").strip()
    page = request.args.get("page", 1, type=int)

    query = Pelanggan.query
    if nama_q:
        query = query.filter(Pelanggan.nama.ilike(f"%{nama_q}%"))

    pagination = query.order_by(Pelanggan.nama).paginate(page=page, per_page=10, error_out=False)

    # Hitung rata-rata tanggal bayar tiap pelanggan yang tampil di halaman ini
    rata_rata_map = {
        p.id: _hitung_rata_rata_bayar(p) for p in pagination.items
    }

    return render_template(
        "kelola_pelanggan/index.html",
        active_page="kelola_pelanggan",
        pagination=pagination,
        nama_q=nama_q,
        rata_rata_map=rata_rata_map,
    )


@kelola_pelanggan_bp.route("/kelola_pelanggan/generate_sekarang", methods=["POST"])
@login_required
def generate_sekarang():
    result = generate_tagihan_bulanan(current_app, force=True)
    if result.get("jalan"):
        flash(f"Generate berhasil: dibuat {result.get('dibuat')} dari {result.get('total_aktif')} pelanggan.", "success")
    else:
        flash(f"Generate tidak dijalankan: {result.get('alasan')}", "warning")
    return redirect(url_for("kelola_pelanggan.index"))


@kelola_pelanggan_bp.route("/kelola_pelanggan/tambah", methods=["GET", "POST"])
@login_required
def tambah():
    if request.method == "POST":
        id_pelanggan = request.form.get("id_pelanggan").strip()
        nama = request.form.get("nama").strip()
        if not id_pelanggan or not nama:
            flash("IDPEL dan Nama wajib diisi.", "danger")
            return render_template("kelola_pelanggan/form.html", pelanggan=None, rata_rata_bayar=None)
        if Pelanggan.query.filter_by(id_pelanggan=id_pelanggan).first():
            flash("IDPEL sudah ada.", "danger")
            return render_template("kelola_pelanggan/form.html", pelanggan=None, rata_rata_bayar=None)
        p = Pelanggan(
            id_pelanggan=id_pelanggan,
            nama=nama,
            alamat=request.form.get("alamat"),
            email=request.form.get("email"),
            no_telepon=request.form.get("no_telepon"),
            tarip=request.form.get("tarip"),
            daya=request.form.get("daya") or None,
            nominal_tagihan=request.form.get("nominal_tagihan") or 0,
            tanggal_jatuh_tempo=TANGGAL_JATUH_TEMPO_DEFAULT,
            aktif=True,
        )
        db.session.add(p)
        db.session.commit()
        flash("Pelanggan berhasil ditambahkan.", "success")
        return redirect(url_for("kelola_pelanggan.index"))
    return render_template("kelola_pelanggan/form.html", pelanggan=None, rata_rata_bayar=None)


@kelola_pelanggan_bp.route("/kelola_pelanggan/edit/<idpel>", methods=["GET", "POST"])
@login_required
def edit(idpel):
    pelanggan = Pelanggan.query.filter_by(id_pelanggan=idpel).first_or_404()
    if request.method == "POST":
        pelanggan.nama = request.form.get("nama") or pelanggan.nama
        pelanggan.alamat = request.form.get("alamat")
        pelanggan.email = request.form.get("email")
        pelanggan.no_telepon = request.form.get("no_telepon")
        pelanggan.tarip = request.form.get("tarip")
        pelanggan.daya = request.form.get("daya") or pelanggan.daya
        pelanggan.nominal_tagihan = request.form.get("nominal_tagihan") or pelanggan.nominal_tagihan
        # tanggal_jatuh_tempo TIDAK lagi diedit manual -- dibiarkan apa
        # adanya, cuma dipakai internal buat hitung jatuh_tempo Pembayaran.
        pelanggan.aktif = bool(request.form.get("aktif"))
        db.session.commit()
        flash("Perubahan pelanggan disimpan.", "success")
        return redirect(url_for("kelola_pelanggan.index"))
    return render_template(
        "kelola_pelanggan/form.html",
        pelanggan=pelanggan,
        rata_rata_bayar=_hitung_rata_rata_bayar(pelanggan),
    )


@kelola_pelanggan_bp.route("/kelola_pelanggan/hapus/<idpel>", methods=["POST"])
@login_required
def hapus(idpel):
    pelanggan = Pelanggan.query.filter_by(id_pelanggan=idpel).first_or_404()
    Pembayaran.query.filter_by(id_pelanggan=pelanggan.id).delete()
    db.session.delete(pelanggan)
    db.session.commit()
    flash("Pelanggan dan riwayat pembayarannya dihapus.", "success")
    return redirect(url_for("kelola_pelanggan.index"))