"""
Scheduler untuk versi manual (self-managed billing).

Alur yang dipakai: scheduler tetap jalan otomatis tiap tanggal 1 jam 00:05,
generate tagihan placeholder pakai nominal_tagihan TETAP (bukan riil) untuk
semua pelanggan aktif -- supaya tabel "Jatuh Tempo" & data tagihan tetap
muncul dari awal bulan, walau file OLAP bulan itu belum di-upload.

Begitu file OLAP bulan itu di-upload lewat menu Upload OLAP, nominal
placeholder ini OTOMATIS DITIMPA jadi nominal riil (RPTAG), dan ditandai
dari_olap=True. Kalau belum di-upload, dari_olap tetap False -- dipakai
di Dashboard buat kasih tanda "Tagihan sementara, silakan upload OLAP".
"""
import calendar
from datetime import datetime, date
DAFTAR_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
                "Juli", "Agustus", "September", "Oktober", "November", "Desember"]
# Tanggal tiap bulan kapan tagihan baru otomatis dibuat (1 = tanggal 1 tiap bulan)
TANGGAL_GENERATE = 1
def _hitung_jatuh_tempo(bulan_index, tahun, tanggal):
    """Hitung tanggal jatuh tempo, aman kalau tanggalnya lebih besar dari jumlah
    hari di bulan itu (misal tanggal_jatuh_tempo=31 tapi bulan itu cuma 30 hari)."""
    hari_maks = calendar.monthrange(tahun, bulan_index)[1]
    tanggal_aman = min(tanggal or 20, hari_maks)
    return date(tahun, bulan_index, tanggal_aman)
def generate_tagihan_bulanan(app, force=False):
    """
    Generate tagihan PLACEHOLDER bulan berjalan untuk semua pelanggan aktif,
    pakai nominal_tagihan TETAP (bukan riil, karena OLAP bulan itu mungkin
    belum tersedia). dari_olap disetel False -- nanti ditimpa otomatis jadi
    nominal riil begitu OLAP bulan itu di-upload.
    force=True -> abaikan cek tanggal (dipakai tombol "Generate Sekarang" manual).
    Aman dipanggil berkali-kali: pelanggan yang sudah punya tagihan bulan ini
    di-skip, tidak dibuat dobel.
    """
    with app.app_context():
        from app import db
        from app.models import Pelanggan, Pembayaran
        hari_ini = datetime.now()
        if not force and hari_ini.day != TANGGAL_GENERATE:
            return {"jalan": False, "alasan": "Bukan tanggal generate"}
        bulan_ini = DAFTAR_BULAN[hari_ini.month - 1]
        tahun_ini = hari_ini.year
        pelanggan_aktif = Pelanggan.query.filter_by(aktif=True).all()
        existing_ids = {
            pb.id_pelanggan
            for pb in Pembayaran.query.filter_by(bulan=bulan_ini, tahun=tahun_ini).all()
        }
        dibuat = 0
        for p in pelanggan_aktif:
            if p.id in existing_ids:
                continue  # sudah ada tagihan bulan ini, skip (anti duplikat)
            tagihan_baru = Pembayaran(
                id_pelanggan=p.id,
                bulan=bulan_ini,
                tahun=tahun_ini,
                tagihan=p.nominal_tagihan or 0,
                status="Belum Lunas",
                tanggal_bayar=None,
                jatuh_tempo=_hitung_jatuh_tempo(hari_ini.month, tahun_ini, p.tanggal_jatuh_tempo),
                dari_olap=False,
            )
            db.session.add(tagihan_baru)
            dibuat += 1
        db.session.commit()
        return {"jalan": True, "bulan": bulan_ini, "tahun": tahun_ini, "dibuat": dibuat, "total_aktif": len(pelanggan_aktif)}
def init_scheduler(app):
    """Daftarkan job harian ke APScheduler, dipanggil sekali dari create_app()."""
    import os
    from apscheduler.schedulers.background import BackgroundScheduler
    # Guard: Flask reloader (debug=True) menjalankan proses dua kali.
    # Tanpa guard ini, scheduler bisa nyala 2x dan generate tagihan dobel.
    if os.environ.get("WERKZEUG_RUN_MAIN") != "true" and app.config.get("DEBUG"):
        return
    scheduler = BackgroundScheduler(daemon=True)
    scheduler.add_job(
        func=lambda: generate_tagihan_bulanan(app),
        trigger="cron",
        hour=0,
        minute=5,
        id="generate_tagihan_bulanan_harian",
        replace_existing=True,
    )
    scheduler.start()