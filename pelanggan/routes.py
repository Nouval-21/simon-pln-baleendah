from flask import Blueprint, render_template, abort, request
from flask_login import login_required
from sqlalchemy import case
from app.models import Pelanggan, Pembayaran, OlapBulanan

pelanggan_bp = Blueprint("pelanggan", __name__, template_folder="templates")

BULAN_MAP = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
             "Juli", "Agustus", "September", "Oktober", "November", "Desember"]
URUTAN_BULAN = {bulan: index for index, bulan in enumerate(BULAN_MAP) if bulan}


def _susun_data_olap(pelanggan, tahun_dipilih):
    """Ambil history OLAP pelanggan ini (kalau ada, is_tm=True) UNTUK TAHUN
    YANG DIPILIH SAJA (ikut dropdown Tahun yang sama dengan Ringkasan
    Pembayaran), urut berdasarkan periode, siap dipakai buat tabel & chart
    pemakaian kWh."""
    if not pelanggan.is_tm or tahun_dipilih is None:
        return None

    riwayat = (
        OlapBulanan.query
        .filter(
            OlapBulanan.id_pelanggan == pelanggan.id_pelanggan,
            OlapBulanan.thblrek.like(f"{tahun_dipilih}%"),
        )
        .order_by(OlapBulanan.thblrek)
        .all()
    )
    if not riwayat:
        return None

    def label_periode(thblrek):
        tahun, bulan = thblrek[:4], int(thblrek[4:6])
        return f"{BULAN_MAP[bulan]} {tahun}"

    rows = [
        {
            "periode": label_periode(r.thblrek),
            "pemkwh": r.pemkwh or 0,
            "jamnyala": r.jamnyala or 0,
            "rptag": r.rptag or 0,
        }
        for r in riwayat
    ]

    jumlah_bulan = len(rows)
    avg_pemkwh = sum(row["pemkwh"] for row in rows) / jumlah_bulan
    avg_jamnyala = sum(row["jamnyala"] for row in rows) / jumlah_bulan

    return {
        "rows": list(reversed(rows)),  # terbaru di atas, buat tabel
        "labels": [row["periode"] for row in rows],  # urut lama->baru, buat chart
        "pemkwh": [row["pemkwh"] for row in rows],
        "jamnyala": [row["jamnyala"] for row in rows],
        "avg_pemkwh": avg_pemkwh,
        "avg_jamnyala": avg_jamnyala,
        "jumlah_bulan": jumlah_bulan,
    }


@pelanggan_bp.route("/pelanggan/<idpel>")
@login_required
def detail(idpel):
    pelanggan = Pelanggan.query.filter_by(id_pelanggan=idpel).first()
    if pelanggan is None:
        abort(404)

    semua_history = (
        Pembayaran.query
        .filter_by(id_pelanggan=pelanggan.id)
        .order_by(
            Pembayaran.tahun,
            case(
                URUTAN_BULAN,
                value=Pembayaran.bulan,
            ),
        )
        .all()
    )
    status_terkini = semua_history[-1].status if semua_history else "Belum Ada Data"

    daftar_tahun = sorted({h.tahun for h in semua_history}, reverse=True)

    tahun_dipilih = request.args.get("tahun", type=int)
    if tahun_dipilih not in daftar_tahun:
        tahun_dipilih = daftar_tahun[0] if daftar_tahun else None

    history = [h for h in semua_history if h.tahun == tahun_dipilih] if tahun_dipilih else []
    history = sorted(
        history,
        key=lambda h: URUTAN_BULAN.get(h.bulan, 0),
    )

    riwayat_lunas = [h for h in history if h.status == "Lunas" and h.tanggal_bayar]

    if riwayat_lunas:
        tanggal_list = [h.tanggal_bayar.day for h in riwayat_lunas]
        tanggal_tercepat = min(tanggal_list)
        tanggal_terlama = max(tanggal_list)
        total_nominal_bayar = sum(float(h.tagihan) for h in riwayat_lunas)
        rata_rata_bayar = total_nominal_bayar / len(riwayat_lunas)
    else:
        tanggal_tercepat = None
        tanggal_terlama = None
        total_nominal_bayar = None
        rata_rata_bayar = None

    riwayat_lunas_urut = sorted(
        riwayat_lunas,
        key=lambda h: (URUTAN_BULAN.get(h.bulan, 0), h.tanggal_bayar),
    )
    grafik_labels = [f"{h.bulan} {h.tahun}" for h in riwayat_lunas_urut]
    grafik_nominal = [float(h.tagihan) for h in riwayat_lunas_urut]
    grafik_tanggal = [h.tanggal_bayar.day for h in riwayat_lunas_urut]

    data_olap = _susun_data_olap(pelanggan, tahun_dipilih)

    return render_template(
        "pelanggan/detail.html",
        active_page="pelanggan",
        pelanggan=pelanggan,
        history=history,
        status_terkini=status_terkini,
        daftar_tahun=daftar_tahun,
        tahun_dipilih=tahun_dipilih,
        tanggal_tercepat=tanggal_tercepat,
        tanggal_terlama=tanggal_terlama,
        total_nominal_bayar=total_nominal_bayar,
        rata_rata_bayar=rata_rata_bayar,
        grafik_labels=grafik_labels,
        grafik_nominal=grafik_nominal,
        grafik_tanggal=grafik_tanggal,
        data_olap=data_olap,
    )