import os
from datetime import datetime
import pandas as pd
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required
from werkzeug.utils import secure_filename
from app import db
from app.models import Pelanggan, Pembayaran, UploadLog
from app.scheduler import _hitung_jatuh_tempo
from app.penjualan.olap_parser import proses_upload_olap

upload_bp = Blueprint("upload_excel", __name__, template_folder="templates")

DAFTAR_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
                "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in current_app.config["ALLOWED_EXTENSIONS"]
    )


def _parse_tgl_lunas(tgl_lunas_raw, bulan_index=None):
    """Parse TGL LUNAS dari Excel. Return None kalau kosong/tidak valid --
    dipakai sebagai sumber KEBENARAN utama status Lunas/Belum Lunas.

    bulan_index (1-12): bulan periode sheet yang sedang diupload. Dipakai
    buat auto-koreksi format tanggal yang ambigu (DD/MM vs MM/DD) -- kalau
    hasil baca pertama (asumsi DD/MM, format Indonesia) menghasilkan bulan
    yang TIDAK cocok dengan periode sheet-nya, coba baca ulang sebagai MM/DD.
    Ini nolong kasus baris yang diketik manual dengan format kebalikan dari
    baris lain di kolom yang sama (misal "08/03/2026" di sheet AGUSTUS yang
    seharusnya dibaca 3 Agustus, bukan 8 Maret)."""
    raw_str = str(tgl_lunas_raw).strip()
    nilai_kosong = (
        pd.isna(tgl_lunas_raw)
        or raw_str in ("", "--", "-", "0", "0.0", "nan", "None")
    )
    if nilai_kosong:
        return None


    if isinstance(tgl_lunas_raw, (pd.Timestamp, datetime)):
        hasil = tgl_lunas_raw.date()
        if bulan_index and hasil.month != bulan_index:
            try:
                hasil_tukar = hasil.replace(day=hasil.month, month=hasil.day)
                if hasil_tukar.month == bulan_index:
                    hasil = hasil_tukar
            except ValueError:
                pass 
        return hasil

    try:
        angka = float(raw_str)
        if angka > 1000:
            kandidat = pd.to_datetime(angka, unit="D", origin="1899-12-30", errors="coerce")
            if pd.notna(kandidat) and kandidat.date() != datetime(1970, 1, 1).date():
                return kandidat.date()
        return None
    except ValueError:
        kandidat = pd.to_datetime(tgl_lunas_raw, dayfirst=True, errors="coerce")
        if pd.isna(kandidat) or kandidat.date() == datetime(1970, 1, 1).date():
            return None
        hasil = kandidat.date()

        if bulan_index and hasil.month != bulan_index:
            kandidat_tukar = pd.to_datetime(tgl_lunas_raw, dayfirst=False, errors="coerce")
            if (
                pd.notna(kandidat_tukar)
                and kandidat_tukar.date() != datetime(1970, 1, 1).date()
                and kandidat_tukar.date().month == bulan_index
            ):
                hasil = kandidat_tukar.date()

        return hasil


def _bank_kosong(bank_raw):
    """Cek apakah kolom BANK kosong/tidak valid. Dipakai sebagai lapisan
    validasi KEDUA -- kalau BANK kosong, pembayaran dianggap Belum Lunas
    walaupun TGL LUNAS somehow keisi (jaga-jaga data yang gak konsisten)."""
    raw_str = str(bank_raw).strip()
    return (
        pd.isna(bank_raw)
        or raw_str in ("", "--", "-", "0", "0.0", "nan", "None")
    )


@upload_bp.route("/upload", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        periode = request.form.get("periode")
        file = request.files.get("file_excel")

        if not periode:
            flash("Pilih periode terlebih dahulu.", "danger")
            return redirect(url_for("upload_excel.index"))

        if not file or file.filename == "":
            flash("Pilih file Excel terlebih dahulu.", "danger")
            return redirect(url_for("upload_excel.index"))

        if not allowed_file(file.filename):
            flash("Format file harus .xlsx atau .xls.", "danger")
            return redirect(url_for("upload_excel.index"))

        filename = secure_filename(file.filename)
        os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
        filepath = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
        file.save(filepath)

        tahun_form = request.form.get("tahun", type=int)
        tahun = tahun_form or datetime.now().year

        try:
            bulan_index = DAFTAR_BULAN.index(periode) + 1
        except ValueError:
            bulan_index = datetime.now().month

        try:
            try:
                df = pd.read_excel(filepath, sheet_name=periode.upper())
            except ValueError:
                raise ValueError(
                    f"Sheet '{periode.upper()}' tidak ditemukan di file Excel. "
                    f"Pastikan nama sheet sesuai periode yang dipilih."
                )

            df.columns = [str(c).strip().upper() for c in df.columns]

            total_baris = 0
            total_lunas = 0
            total_belum = 0

            peta_pelanggan = {p.id_pelanggan: p for p in Pelanggan.query.all()}
            peta_pembayaran = {
                (pb.id_pelanggan, pb.bulan, pb.tahun): pb for pb in Pembayaran.query.all()
            }
            id_pelanggan_di_file = set()

            for _, row in df.iterrows():
                idpel = str(row.get("IDPEL", "")).strip()
                if not idpel or idpel.lower() == "nan":
                    continue

                nama = str(row.get("NAMA", "")).strip()
                tarip = str(row.get("TARIP", "")).strip()
                daya = row.get("DAYA")

                rupiah_raw = row.get("RUPIAH", 0)
                try:
                    tagihan = float(str(rupiah_raw).replace(",", "").replace(".", ""))
                except (ValueError, TypeError):
                    tagihan = 0

                # Status ditentukan dari TGL LUNAS (sumber kebenaran utama),
                # diperkuat dengan pengecekan kolom BANK sebagai lapisan kedua.
                tanggal_bayar = _parse_tgl_lunas(row.get("TGL LUNAS"), bulan_index)
                status_raw = row.get("STATUS")
                status_pending = str(status_raw).strip().lower() == "pending"
                bank_kosong = _bank_kosong(row.get("BANK"))

                if tanggal_bayar is None or status_pending or bank_kosong:
                    status = "Belum Lunas"
                    tanggal_bayar = None
                else:
                    status = "Lunas"

                pelanggan = peta_pelanggan.get(idpel)
                if pelanggan is None:
                    pelanggan = Pelanggan(id_pelanggan=idpel, nama=nama, tarip=tarip, daya=daya)
                    db.session.add(pelanggan)
                    db.session.flush()
                    peta_pelanggan[idpel] = pelanggan
                else:
                    pelanggan.nama = nama
                    pelanggan.tarip = tarip
                    pelanggan.daya = daya

                jatuh_tempo = _hitung_jatuh_tempo(bulan_index, tahun, pelanggan.tanggal_jatuh_tempo)
                id_pelanggan_di_file.add(pelanggan.id)

                key_pembayaran = (pelanggan.id, periode, tahun)
                pembayaran = peta_pembayaran.get(key_pembayaran)
                if pembayaran is None:
                    pembayaran = Pembayaran(
                        id_pelanggan=pelanggan.id, bulan=periode, tahun=tahun,
                        tagihan=tagihan, status=status, tanggal_bayar=tanggal_bayar,
                        jatuh_tempo=jatuh_tempo,
                    )
                    db.session.add(pembayaran)
                    peta_pembayaran[key_pembayaran] = pembayaran
                else:
                    pembayaran.tagihan = tagihan
                    pembayaran.status = status
                    pembayaran.tanggal_bayar = tanggal_bayar
                    pembayaran.jatuh_tempo = jatuh_tempo

                total_baris += 1
                total_lunas += 1 if status == "Lunas" else 0
                total_belum += 1 if status == "Belum Lunas" else 0

            dihapus = (
                Pembayaran.query
                .filter_by(bulan=periode, tahun=tahun)
                .filter(~Pembayaran.id_pelanggan.in_(id_pelanggan_di_file))
                .delete(synchronize_session=False)
            )

            db.session.add(UploadLog(periode=f"{periode} {tahun}", nama_file=filename, status="Berhasil"))
            db.session.commit()

            pesan_sukses = (
                f"Upload berhasil! {total_baris} pelanggan diproses "
                f"({total_lunas} lunas, {total_belum} belum lunas)."
            )
            if dihapus:
                pesan_sukses += f" {dihapus} data lama yang sudah tidak ada di file ini otomatis dibersihkan."
            flash(pesan_sukses, "success")
        except Exception as e:
            db.session.rollback()
            db.session.add(UploadLog(periode=f"{periode} {tahun}", nama_file=filename, status="Gagal"))
            db.session.commit()
            flash(f"Upload gagal: {str(e)}", "danger")

        return redirect(url_for("upload_excel.index"))

    tahun_sekarang = datetime.now().year
    daftar_tahun_pilihan = list(range(tahun_sekarang - 2, tahun_sekarang + 1))
    return render_template(
        "upload_excel/index.html",
        active_page="upload",
        daftar_bulan=DAFTAR_BULAN,
        daftar_tahun_pilihan=daftar_tahun_pilihan,
        tahun_sekarang=tahun_sekarang,
    )


@upload_bp.route("/upload/olap", methods=["POST"])
@login_required
def upload_olap():
    """Upload data OLAP (Penjualan TM) -- baca Sheet1 saja, sheet
    tagihan diabaikan karena datanya sudah masuk lewat upload di atas."""
    file = request.files.get("file_olap")

    if not file or file.filename == "":
        flash("Belum ada file OLAP yang dipilih.", "danger")
        return redirect(url_for("upload_excel.index"))

    if not allowed_file(file.filename):
        flash("File OLAP harus berformat .xls atau .xlsx", "danger")
        return redirect(url_for("upload_excel.index"))

    filename = secure_filename(file.filename)
    upload_folder = current_app.config.get("UPLOAD_FOLDER", os.path.join(os.getcwd(), "uploads_tmp"))
    os.makedirs(upload_folder, exist_ok=True)
    save_path = os.path.join(upload_folder, filename)
    file.save(save_path)

    try:
        hasil = proses_upload_olap(save_path, nama_file=filename, diupload_oleh="admin")
        flash(
            f"Upload OLAP berhasil! Periode {hasil['periode']}: "
            f"{hasil['jumlah_baris']} baris diproses "
            f"({hasil['jumlah_baru']} pelanggan baru, "
            f"{hasil['jumlah_update']} diupdate).",
            "success",
        )
    except Exception as e:
        db.session.rollback()
        flash(f"Upload OLAP gagal: {e}", "danger")
    finally:
        if os.path.exists(save_path):
            os.remove(save_path)

    return redirect(url_for("upload_excel.index"))