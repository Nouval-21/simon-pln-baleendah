from datetime import date, datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required
from sqlalchemy import func, or_
from app import db
from app.models import Pembayaran, Pelanggan
from app.scheduler import DAFTAR_BULAN


def _growth_pct(cur, prev):
    if prev is None or prev == 0 or cur is None:
        return None
    return (cur - prev) / abs(prev) * 100


def _susun_growth_tagihan():
    """Top 10 naik/turun terbesar (MoM) berdasarkan nominal tagihan,
    dibandingkan periode terakhir vs periode sebelumnya (bukan dari
    rentang filter dari/sampai -- ini trend global, sama kaya di
    halaman Pertumbuhan)."""
    periode_rows = db.session.query(Pembayaran.tahun, Pembayaran.bulan).distinct().all()
    if len(periode_rows) < 2:
        return [], []

    periode_urut = sorted(periode_rows, key=lambda r: (r[0], _urutan_bulan(r[1])))
    tahun_terakhir, bulan_terakhir = periode_urut[-1]
    tahun_sebelum, bulan_sebelum = periode_urut[-2]

    rows_cur = (
        Pembayaran.query.join(Pelanggan, Pembayaran.id_pelanggan == Pelanggan.id)
        .filter(Pembayaran.tahun == tahun_terakhir, Pembayaran.bulan == bulan_terakhir)
        .all()
    )
    rows_prev = (
        Pembayaran.query.filter(Pembayaran.tahun == tahun_sebelum, Pembayaran.bulan == bulan_sebelum)
        .all()
    )
    prev_map = {r.id_pelanggan: float(r.tagihan) for r in rows_prev}

    growth_rows = []
    for r in rows_cur:
        prev_tagihan = prev_map.get(r.id_pelanggan)
        pct = _growth_pct(float(r.tagihan), prev_tagihan)
        if pct is None:
            continue
        growth_rows.append({
            "nama": r.pelanggan.nama,
            "id_pelanggan": r.pelanggan.id_pelanggan,
            "tagihan": float(r.tagihan),
            "growth": pct,
        })

    naik = sorted(growth_rows, key=lambda g: -g["growth"])[:10]
    turun = sorted(growth_rows, key=lambda g: g["growth"])[:10]
    return naik, turun

pembayaran_bp = Blueprint("pembayaran", __name__, template_folder="templates")


def _urutan_bulan(nama_bulan):
    return DAFTAR_BULAN.index(nama_bulan) + 1 if nama_bulan in DAFTAR_BULAN else 0


def _parse_tanggal(nilai, default):
    if not nilai:
        return default
    try:
        return datetime.strptime(nilai, "%Y-%m-%d").date()
    except ValueError:
        return default


def _susun_monitoring_terkini(dari, sampai, q):
    query_belum_bayar = Pembayaran.query.join(
        Pelanggan, Pembayaran.id_pelanggan == Pelanggan.id
    ).filter(
        Pembayaran.status == "Belum Lunas",
        Pembayaran.jatuh_tempo.isnot(None),
        Pembayaran.jatuh_tempo >= dari,
        Pembayaran.jatuh_tempo <= sampai,
    )
    if q:
        query_belum_bayar = query_belum_bayar.filter(
            or_(Pelanggan.nama.ilike(f"%{q}%"), Pelanggan.id_pelanggan.ilike(f"%{q}%"))
        )

    nunggak_dalam_rentang = query_belum_bayar.all()

    per_pelanggan = {}
    for pb in nunggak_dalam_rentang:
        if pb.id_pelanggan not in per_pelanggan or pb.id > per_pelanggan[pb.id_pelanggan].id:
            per_pelanggan[pb.id_pelanggan] = pb
    id_pelanggan_terpilih = list(per_pelanggan.keys())

    riwayat_lunas_semua = (
        Pembayaran.query.filter(
            Pembayaran.id_pelanggan.in_(id_pelanggan_terpilih),
            Pembayaran.status == "Lunas",
            Pembayaran.tanggal_bayar.isnot(None),
        ).all()
        if id_pelanggan_terpilih else []
    )
    tanggal_per_pelanggan = {}
    for pb in riwayat_lunas_semua:
        tanggal_per_pelanggan.setdefault(pb.id_pelanggan, []).append(pb.tanggal_bayar.day)

    id_pelanggan_terpilih.sort(
        key=lambda pid: min(tanggal_per_pelanggan[pid]) if pid in tanggal_per_pelanggan else 32
    )

    monitoring_terkini = []
    for id_pelanggan in id_pelanggan_terpilih:
        daftar_nunggak = [pb for pb in nunggak_dalam_rentang if pb.id_pelanggan == id_pelanggan]
        daftar_nunggak_urut = sorted(
            daftar_nunggak, key=lambda pb: (pb.tahun, _urutan_bulan(pb.bulan))
        )
        bulan_pertama = daftar_nunggak_urut[0]
        bulan_terakhir = daftar_nunggak_urut[-1]

        if bulan_pertama.bulan == bulan_terakhir.bulan and bulan_pertama.tahun == bulan_terakhir.tahun:
            rentang_bulan = f"{bulan_pertama.bulan} {bulan_pertama.tahun}"
        else:
            rentang_bulan = f"{bulan_pertama.bulan} - {bulan_terakhir.bulan} {bulan_terakhir.tahun}"

        daftar_tanggal = tanggal_per_pelanggan.get(id_pelanggan)
        if daftar_tanggal:
            tgl_bawah, tgl_atas = min(daftar_tanggal), max(daftar_tanggal)
            biasa_bayar_tanggal = (
                f"Tanggal {tgl_bawah}" if tgl_bawah == tgl_atas
                else f"Tercepat: {tgl_bawah}, Terlama: {tgl_atas}"
            )
        else:
            biasa_bayar_tanggal = "Belum ada riwayat"

        monitoring_terkini.append({
            "pembayaran": bulan_terakhir,
            "jumlah_bulan_nunggak": len(daftar_nunggak_urut),
            "total_tunggakan_pelanggan": sum(float(pb.tagihan) for pb in daftar_nunggak_urut),
            "rentang_bulan": rentang_bulan,
            "biasa_bayar_tanggal": biasa_bayar_tanggal,
        })

    return monitoring_terkini


@pembayaran_bp.route("/pembayaran")
@login_required
def index():
    hari_ini = date.today()
    dari = _parse_tanggal(request.args.get("dari"), hari_ini.replace(day=1))
    sampai = _parse_tanggal(request.args.get("sampai"), hari_ini)
    if sampai < dari:
        dari, sampai = sampai, dari
    q = request.args.get("q", "").strip()
    tahun_chart = sampai.year  # grafik ikut tahun dari "Sampai Tanggal", tanpa dropdown tambahan

    ada_data = Pembayaran.query.first() is not None
    if not ada_data:
        return render_template("pembayaran/index.html", active_page="pembayaran", ada_data=False)

    sudah_bayar = Pembayaran.query.filter(
        Pembayaran.status == "Lunas",
        Pembayaran.tanggal_bayar.isnot(None),
        Pembayaran.tanggal_bayar >= dari,
        Pembayaran.tanggal_bayar <= sampai,
    ).count()

    query_belum_bayar = Pembayaran.query.filter(
        Pembayaran.status == "Belum Lunas",
        Pembayaran.jatuh_tempo.isnot(None),
        Pembayaran.jatuh_tempo >= dari,
        Pembayaran.jatuh_tempo <= sampai,
    )
    belum_bayar = query_belum_bayar.count()
    total_pelanggan = sudah_bayar + belum_bayar

    total_tunggakan = db.session.query(func.sum(Pembayaran.tagihan)).filter(
        Pembayaran.status == "Belum Lunas",
        Pembayaran.jatuh_tempo.isnot(None),
        Pembayaran.jatuh_tempo >= dari,
        Pembayaran.jatuh_tempo <= sampai,
    ).scalar() or 0

    # --- Grafik nominal & jumlah per bulan: cuma tahun dari "Sampai Tanggal",
    # biar gak numpuk kalau datanya sudah lintas beberapa tahun. Label cukup
    # nama bulan saja (tahunnya sama semua, sudah kefilter). ---
    nominal_raw = (
        db.session.query(Pembayaran.bulan, func.sum(Pembayaran.tagihan))
        .filter(Pembayaran.status == "Lunas", Pembayaran.tahun == tahun_chart)
        .group_by(Pembayaran.bulan)
        .all()
    )
    nominal_raw_urut = sorted(nominal_raw, key=lambda row: _urutan_bulan(row[0]))
    nominal_per_bulan = [(bulan, float(total)) for bulan, total in nominal_raw_urut]

    jumlah_raw = (
        db.session.query(Pembayaran.bulan, func.count(Pembayaran.id))
        .filter(Pembayaran.tahun == tahun_chart)
        .group_by(Pembayaran.bulan)
        .all()
    )
    jumlah_raw_urut = sorted(jumlah_raw, key=lambda row: _urutan_bulan(row[0]))
    jumlah_per_bulan = [(bulan, jumlah) for bulan, jumlah in jumlah_raw_urut]

    monitoring_terkini = _susun_monitoring_terkini(dari, sampai, q)
    naik_tagihan, turun_tagihan = _susun_growth_tagihan()

    return render_template(
        "pembayaran/index.html",
        active_page="pembayaran",
        ada_data=True,
        dari=dari,
        sampai=sampai,
        q=q,
        tahun_chart=tahun_chart,
        total_pelanggan=total_pelanggan,
        sudah_bayar=sudah_bayar,
        belum_bayar=belum_bayar,
        total_tunggakan=total_tunggakan,
        nominal_per_bulan=nominal_per_bulan,
        jumlah_per_bulan=jumlah_per_bulan,
        monitoring_terkini=monitoring_terkini,
        naik_tagihan=naik_tagihan,
        turun_tagihan=turun_tagihan,
    )


@pembayaran_bp.route("/pembayaran/tandai-lunas/<int:id_pembayaran>", methods=["POST"])
@login_required
def tandai_lunas(id_pembayaran):
    pembayaran = Pembayaran.query.get_or_404(id_pembayaran)
    pembayaran.status = "Lunas"
    pembayaran.tanggal_bayar = date.today()
    db.session.commit()
    flash(f"Pembayaran {pembayaran.pelanggan.nama} ditandai Lunas.", "success")
    return redirect(url_for("pembayaran.index"))