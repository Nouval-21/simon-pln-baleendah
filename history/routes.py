from flask import Blueprint, render_template, request
from flask_login import login_required
from sqlalchemy import case
from app.models import Pelanggan, Pembayaran

history_bp = Blueprint("history", __name__, template_folder="templates")

DAFTAR_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
                "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


@history_bp.route("/history")
@login_required
def index():
    periode = request.args.get("periode", "")
    nama_q = request.args.get("nama", "").strip()
    idpel_q = request.args.get("idpel", "").strip()
    page = request.args.get("page", 1, type=int)

    query = Pembayaran.query.join(Pelanggan, Pembayaran.id_pelanggan == Pelanggan.id)

    if periode:
        query = query.filter(Pembayaran.bulan == periode)
    if nama_q:
        query = query.filter(Pelanggan.nama.ilike(f"%{nama_q}%"))
    if idpel_q:
        query = query.filter(Pelanggan.id_pelanggan.ilike(f"%{idpel_q}%"))

    urutan_bulan = case(
        {bulan: index for index, bulan in enumerate(DAFTAR_BULAN, start=1)},
        value=Pembayaran.bulan,
    )
    pagination = query.order_by(
        Pelanggan.nama,
        Pembayaran.tahun,
        urutan_bulan,
    ).paginate(
        page=page, per_page=10, error_out=False
    )

    return render_template(
        "history/index.html",
        active_page="history",
        pagination=pagination,
        daftar_bulan=DAFTAR_BULAN,
        periode=periode,
        nama_q=nama_q,
        idpel_q=idpel_q,
    )
