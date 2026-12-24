"""
Parser file OLAP (.xls) untuk modul Penjualan TM.
Versi SQLAlchemy -- konsisten dengan pola upload_excel/routes.py yang sudah ada.

Cara pakai (dari route Flask upload):

    from app.penjualan.olap_parser import proses_upload_olap

    hasil = proses_upload_olap(file_path, nama_file=filename, diupload_oleh="admin")
    # hasil = {"periode": "202607", "jumlah_baris": 377,
    #          "jumlah_baru": 3, "jumlah_update": 374}

Catatan penting:
- Cuma baca Sheet1 (index 0) - sheet kedua (tagihan) TIDAK dipakai,
  karena data itu sudah masuk lewat upload Monitoring Pembayaran harian.
- File .xls lama (bukan .xlsx) butuh engine 'xlrd'.
- Beberapa file bulanan ternyata tidak selalu punya kolom yang sama persis
  (contoh: RATA-RATA BAYAR cuma ada di sebagian file) - kolom yang hilang
  diisi None, supaya proses upload tetap jalan.
"""

from datetime import datetime

import pandas as pd
from sqlalchemy.dialects.mysql import insert as mysql_insert

from app import db
from app.models import Pelanggan, OlapBulanan, UploadLogPenjualanTM


KOLOM_YANG_DIPAKAI = {
    "THBLREK": "thblrek",
    "IDPEL": "id_pelanggan",
    "NAMA": "nama",
    "TARIF": "tarip",
    "DAYA": "daya",
    "KOGOL": "kogol",
    "SUBKOGOL": "subkogol",
    "KDGARDU": "kdgardu",
    "NAMAGARDU": "namagardu",
    "PEMKWH": "pemkwh",
    "JAMNYALA": "jamnyala",
    "PEMKVARH": "pemkvarh",
    "RATA-RATA BAYAR": "rata_rata_bayar",
    "DAYAMAKS": "daya_maks",
    "KWHLWBP": "kwhlwbp",
    "KWHWBP": "kwhwbp",
    "RPTAG": "rptag",
}


def baca_sheet_olap(file_path: str) -> pd.DataFrame:
    """Baca Sheet1 (index 0) dari file .xls OLAP, rapikan nama kolom & subset."""
    df = pd.read_excel(file_path, sheet_name=0, engine="xlrd")
    df.columns = [str(c).strip() for c in df.columns]

    kolom_tersedia = [k for k in KOLOM_YANG_DIPAKAI if k in df.columns]
    kolom_hilang = [k for k in KOLOM_YANG_DIPAKAI if k not in df.columns]
    if kolom_hilang:
        print(f"[peringatan] kolom tidak ditemukan di file: {kolom_hilang}")

    df = df[kolom_tersedia].rename(columns=KOLOM_YANG_DIPAKAI)

    for kolom_target in KOLOM_YANG_DIPAKAI.values():
        if kolom_target not in df.columns:
            df[kolom_target] = None

    df["thblrek"] = df["thblrek"].astype(str).str.strip().str.zfill(6)
    df["id_pelanggan"] = df["id_pelanggan"].astype(str).str.strip()

    # NaN -> None, biar SQLAlchemy simpan NULL yang benar (bukan nan float)
    df = df.where(pd.notnull(df), None)

    return df


def _ambil(row, kolom):
    """Ambil nilai dari row pandas, None kalau NaN."""
    nilai = row.get(kolom)
    if nilai is None or (isinstance(nilai, float) and pd.isna(nilai)):
        return None
    return nilai


def proses_upload_olap(file_path: str, nama_file: str = None, diupload_oleh: str = None) -> dict:
    """
    Parsing file lalu simpan ke tabel pelanggan (upsert) & olap_bulanan (upsert)
    lewat SQLAlchemy session. Caller (route) yang bertanggung jawab commit/rollback
    kalau mau atomic dengan hal lain -- di sini sudah langsung commit di akhir.
    """
    df = baca_sheet_olap(file_path)
    periode = df["thblrek"].iloc[0] if len(df) else None

    jumlah_baru = 0
    jumlah_update = 0

    for _, row in df.iterrows():
        id_pelanggan = row["id_pelanggan"]

        pelanggan = Pelanggan.query.filter_by(id_pelanggan=id_pelanggan).first()

        if pelanggan:
            pelanggan.nama = _ambil(row, "nama") or pelanggan.nama
            pelanggan.tarip = _ambil(row, "tarip")
            pelanggan.daya = _ambil(row, "daya")
            pelanggan.kogol = _ambil(row, "kogol")
            pelanggan.subkogol = _ambil(row, "subkogol")
            pelanggan.kdgardu = _ambil(row, "kdgardu")
            pelanggan.namagardu = _ambil(row, "namagardu")
            pelanggan.is_tm = True
            jumlah_update += 1
        else:
            pelanggan = Pelanggan(
                id_pelanggan=id_pelanggan,
                nama=_ambil(row, "nama") or "-",
                tarip=_ambil(row, "tarip"),
                daya=_ambil(row, "daya"),
                kogol=_ambil(row, "kogol"),
                subkogol=_ambil(row, "subkogol"),
                kdgardu=_ambil(row, "kdgardu"),
                namagardu=_ambil(row, "namagardu"),
                is_tm=True,
                aktif=True,
            )
            db.session.add(pelanggan)
            db.session.flush()  # supaya pelanggan.id_pelanggan siap dipakai relasi di bawah
            jumlah_baru += 1

        # UPSERT langsung ke MySQL (INSERT ... ON DUPLICATE KEY UPDATE),
        # bukan pola "cek dulu baru insert/update" -- supaya tidak ada
        # celah race/timing yang bisa bikin Duplicate entry error kalau
        # periode ini kebetulan sudah pernah diupload sebelumnya.
        nilai_olap = dict(
            id_pelanggan=id_pelanggan,
            thblrek=row["thblrek"],
            nama=_ambil(row, "nama"),
            tarip=_ambil(row, "tarip"),
            daya=_ambil(row, "daya"),
            kogol=_ambil(row, "kogol"),
            subkogol=_ambil(row, "subkogol"),
            kdgardu=_ambil(row, "kdgardu"),
            namagardu=_ambil(row, "namagardu"),
            pemkwh=_ambil(row, "pemkwh"),
            jamnyala=_ambil(row, "jamnyala"),
            pemkvarh=_ambil(row, "pemkvarh"),
            rata_rata_bayar=_ambil(row, "rata_rata_bayar"),
            daya_maks=_ambil(row, "daya_maks"),
            kwhlwbp=_ambil(row, "kwhlwbp"),
            kwhwbp=_ambil(row, "kwhwbp"),
            rptag=_ambil(row, "rptag"),
            updated_at=datetime.utcnow(),
        )
        stmt = mysql_insert(OlapBulanan.__table__).values(**nilai_olap)
        kolom_update = {k: stmt.inserted[k] for k in nilai_olap if k not in ("id_pelanggan", "thblrek")}
        stmt = stmt.on_duplicate_key_update(**kolom_update)
        db.session.execute(stmt)

    log = UploadLogPenjualanTM(
        nama_file=nama_file,
        periode=periode,
        jumlah_baris=len(df),
        jumlah_baru=jumlah_baru,
        diupload_oleh=diupload_oleh,
    )
    db.session.add(log)

    db.session.commit()

    return {
        "periode": periode,
        "jumlah_baris": len(df),
        "jumlah_baru": jumlah_baru,
        "jumlah_update": jumlah_update,
    }