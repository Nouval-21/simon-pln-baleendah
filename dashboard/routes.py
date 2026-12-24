from flask import Blueprint, render_template, request
from flask_login import login_required
from sqlalchemy import func
from app import db
from app.models import OlapBulanan, Pelanggan, Pembayaran
from app.scheduler import DAFTAR_BULAN
from app.penjualan.analytics import (
    all_periods, period_label, prev_period, yoy_period, growth_pct, thblrek_to_bulan_tahun,
    years_from_periods, months_for_year, bulan_opsi_untuk_tahun,
)


def _urutan_bulan(nama_bulan):
    return DAFTAR_BULAN.index(nama_bulan) + 1 if nama_bulan in DAFTAR_BULAN else 0


def _susun_growth_rp_dari_pembayaran():
    """Pertumbuhan pendapatan (Rp) per bulan, diambil dari tabel Pembayaran
    (data 1__MONITORING..., semua pelanggan, upload harian) -- bukan dari
    OLAP -- supaya lebih lengkap & selalu ke-update tiap ada upload baru.

    Dihitung dari SELURUH histori (biar selisih bulan Januari terhadap
    Desember tahun sebelumnya tetap benar), baru nanti di index() dipotong
    ke tahun yang lagi dipilih di filter grafik."""
    rows = (
        db.session.query(Pembayaran.tahun, Pembayaran.bulan, func.sum(Pembayaran.tagihan))
        .group_by(Pembayaran.tahun, Pembayaran.bulan)
        .all()
    )
    rows_urut = sorted(rows, key=lambda r: (r[0], _urutan_bulan(r[1])))
    total_per_bulan = [
        {"tahun": tahun, "label": f"{bulan} {tahun}", "total": float(total or 0)}
        for tahun, bulan, total in rows_urut
    ]

    growth_rp_trend = []
    for i, item in enumerate(total_per_bulan):
        if i == 0:
            selisih = None
        else:
            selisih = item["total"] - total_per_bulan[i - 1]["total"]
        growth_rp_trend.append({"tahun": item["tahun"], "label": item["label"], "selisih": selisih})

    return growth_rp_trend

dashboard_bp = Blueprint("dashboard", __name__, template_folder="templates")


def _agg(periode):
    row = (
        db.session.query(
            func.sum(OlapBulanan.pemkwh), func.sum(OlapBulanan.rptag), func.count(OlapBulanan.id)
        )
        .filter(OlapBulanan.thblrek == periode)
        .first()
    )
    return {"kwh": row[0] or 0, "rptag": row[1] or 0, "jumlah": row[2] or 0}


@dashboard_bp.route("/")
@dashboard_bp.route("/dashboard")
@login_required
def index():
    periods = all_periods()
    if not periods:
        return render_template("dashboard/index.html", active_page="dashboard", ada_data=False)

    tahun_list = years_from_periods(periods)

    # --- Filter Tahun + Bulan: buat KPI, MoM/YoY, Komposisi per Tarif,
    # dan sekaligus jadi acuan tahun buat grafik tren (biar cuma 1 filter,
    # gak ada dropdown tahun terpisah lagi) ---
    tahun_sel = request.args.get("tahun")
    if tahun_sel not in tahun_list:
        tahun_sel = periods[-1][:4]

    bulan_opsi = bulan_opsi_untuk_tahun(periods, tahun_sel)
    bulan_opsi_values = [v for v, _ in bulan_opsi]

    bulan_sel = request.args.get("bulan")
    if bulan_sel not in bulan_opsi_values:
        bulan_sel = bulan_opsi_values[-1]

    periode = f"{tahun_sel}{bulan_sel}"
    if periode not in periods:
        periode = periods[-1]
        tahun_sel, bulan_sel = periode[:4], periode[4:6]
        bulan_opsi = bulan_opsi_untuk_tahun(periods, tahun_sel)

    prev_p = prev_period(periode)
    yoy_p = yoy_period(periode)

    cur = _agg(periode)
    prev = _agg(prev_p) if prev_p in periods else None
    yoy = _agg(yoy_p) if yoy_p in periods else None

    mom_kwh = growth_pct(cur["kwh"], prev["kwh"]) if prev else None
    mom_rp = growth_pct(cur["rptag"], prev["rptag"]) if prev else None
    yoy_kwh = growth_pct(cur["kwh"], yoy["kwh"]) if yoy else None

    jumlah_pelanggan_tm = Pelanggan.query.filter_by(is_tm=True).count()

    # Tagihan belum lunas untuk pelanggan TM di periode yang sama
    bulan_nama, tahun = thblrek_to_bulan_tahun(periode)
    belum_lunas = (
        db.session.query(func.sum(Pembayaran.tagihan), func.count(Pembayaran.id))
        .join(Pelanggan, Pembayaran.id_pelanggan == Pelanggan.id)
        .filter(
            Pelanggan.is_tm.is_(True),
            Pembayaran.bulan == bulan_nama,
            Pembayaran.tahun == tahun,
            Pembayaran.status != "Lunas",
        )
        .first()
    )
    tagihan_belum_lunas_rp = float(belum_lunas[0] or 0)
    tagihan_belum_lunas_jumlah = belum_lunas[1] or 0

    # --- Grafik tren kWh & Pertumbuhan Pendapatan: ikut tahun dari filter
    # Periode (tahun_sel) di atas, biar gak numpuk lintas tahun, tanpa
    # dropdown tahun terpisah. ---
    periode_tahun_sel = months_for_year(periods, tahun_sel)
    trend = [{"label": period_label(p), "kwh": _agg(p)["kwh"]} for p in periode_tahun_sel]

    # Dihitung dari semua histori (supaya MoM Januari vs Desember tahun lalu
    # tetap benar), lalu dipotong ke tahun_sel saja buat ditampilkan.
    growth_rp_trend_full = _susun_growth_rp_dari_pembayaran()
    growth_rp_trend = [g for g in growth_rp_trend_full if str(g["tahun"]) == tahun_sel]

    rows_cur = OlapBulanan.query.filter_by(thblrek=periode).all()
    rows_prev = OlapBulanan.query.filter_by(thblrek=prev_p).all() if prev_p in periods else []

    tarif_cur = {}
    for r in rows_cur:
        key = r.tarip or "LAINNYA"
        g = tarif_cur.setdefault(key, {"jumlah": 0, "kwh": 0})
        g["jumlah"] += 1
        g["kwh"] += r.pemkwh or 0

    tarif_prev = {}
    for r in rows_prev:
        key = r.tarip or "LAINNYA"
        tarif_prev[key] = tarif_prev.get(key, 0) + (r.pemkwh or 0)

    total_kwh_cur = sum(g["kwh"] for g in tarif_cur.values()) or 1
    tarif_groups = []
    for key, g in sorted(tarif_cur.items(), key=lambda kv: -kv[1]["kwh"]):
        prev_kwh = tarif_prev.get(key)
        tarif_groups.append({
            "tarif": key,
            "jumlah": g["jumlah"],
            "kwh": g["kwh"],
            "pct_total": g["kwh"] / total_kwh_cur * 100,
            "mom": growth_pct(g["kwh"], prev_kwh) if prev_kwh else None,
        })

    return render_template(
        "dashboard/index.html",
        active_page="dashboard",
        ada_data=True,
        tahun_list=tahun_list,
        tahun_sel=tahun_sel,
        bulan_opsi=bulan_opsi,
        bulan_sel=bulan_sel,
        periode_label=period_label(periode),
        cur=cur,
        mom_kwh=mom_kwh,
        mom_rp=mom_rp,
        yoy_kwh=yoy_kwh,
        jumlah_pelanggan_tm=jumlah_pelanggan_tm,
        tagihan_belum_lunas_rp=tagihan_belum_lunas_rp,
        tagihan_belum_lunas_jumlah=tagihan_belum_lunas_jumlah,
        trend=trend,
        tarif_groups=tarif_groups,
        growth_rp_trend=growth_rp_trend,
    )
