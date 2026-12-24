from flask import Blueprint, render_template, request
from flask_login import login_required
from app.models import OlapBulanan
from app.penjualan.analytics import (
    all_periods, period_label, prev_period, growth_pct,
    years_from_periods, months_for_year, bulan_opsi_untuk_tahun,
)

pertumbuhan_bp = Blueprint("pertumbuhan", __name__, template_folder="templates")


@pertumbuhan_bp.route("/pertumbuhan")
@login_required
def index():
    periods = all_periods()
    if not periods:
        return render_template("pertumbuhan/index.html", active_page="pertumbuhan", ada_data=False)

    tahun_list = years_from_periods(periods)

    # --- Filter Tahun + Bulan: buat MoM naik/turun & Pertumbuhan per Tarif,
    # dan sekaligus jadi acuan tahun buat grafik tren (1 filter aja, gak
    # ada dropdown tahun terpisah) ---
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
    has_prev = prev_p in periods

    def agg_rptag(p):
        rows = OlapBulanan.query.filter_by(thblrek=p).all()
        return sum(r.rptag or 0 for r in rows)

    periode_tahun_sel = months_for_year(periods, tahun_sel)
    trend = [{"label": period_label(p), "rptag": agg_rptag(p)} for p in periode_tahun_sel]

    naik, turun, tarif_groups = [], [], []
    if has_prev:
        cur_rows = OlapBulanan.query.filter_by(thblrek=periode).all()
        prev_map = {r.id_pelanggan: r for r in OlapBulanan.query.filter_by(thblrek=prev_p).all()}

        growth_rows = []
        for r in cur_rows:
            p = prev_map.get(r.id_pelanggan)
            if p is None:
                continue
            pct = growth_pct(r.pemkwh, p.pemkwh)
            if pct is None:
                continue
            growth_rows.append({
                "id_pelanggan": r.id_pelanggan, "nama": r.nama, "kwh": r.pemkwh, "growth": pct,
            })

        naik = sorted(growth_rows, key=lambda g: -g["growth"])[:10]
        turun = sorted(growth_rows, key=lambda g: g["growth"])[:10]

        tarif_cur, tarif_prev = {}, {}
        for r in cur_rows:
            key = r.tarip or "LAINNYA"
            tarif_cur[key] = tarif_cur.get(key, 0) + (r.pemkwh or 0)
        for r in OlapBulanan.query.filter_by(thblrek=prev_p).all():
            key = r.tarip or "LAINNYA"
            tarif_prev[key] = tarif_prev.get(key, 0) + (r.pemkwh or 0)

        for key, kwh_cur in sorted(tarif_cur.items(), key=lambda kv: -kv[1]):
            kwh_prev = tarif_prev.get(key)
            tarif_groups.append({
                "tarif": key,
                "kwh_cur": kwh_cur,
                "kwh_prev": kwh_prev or 0,
                "growth": growth_pct(kwh_cur, kwh_prev) if kwh_prev else None,
            })

    return render_template(
        "pertumbuhan/index.html",
        active_page="pertumbuhan",
        ada_data=True,
        tahun_list=tahun_list,
        tahun_sel=tahun_sel,
        bulan_opsi=bulan_opsi,
        bulan_sel=bulan_sel,
        periode_label=period_label(periode),
        has_prev=has_prev,
        trend=trend,
        naik=naik,
        turun=turun,
        tarif_groups=tarif_groups,
    )
