import os
import pymysql
from flask import render_template, request, redirect, url_for, flash
from werkzeug.utils import secure_filename

from . import penjualan_bp
from .olap_parser import proses_upload_olap

# ------------------------------------------------------------
# Konfigurasi koneksi database.
# Sesuaikan dengan setting Laragon kamu (biasanya user root
# tanpa password). Kalau project ini sudah punya cara koneksi
# sendiri (misal lewat SQLAlchemy db.engine), ganti fungsi ini
# supaya ambil koneksi dari situ saja, tidak usah bikin baru.
# ------------------------------------------------------------
DB_CONFIG = dict(
    host="localhost",
    user="root",
    password="",
    database="simon_pln_manual",
    charset="utf8mb4",
)


def get_db_connection():
    return pymysql.connect(**DB_CONFIG)


# Folder sementara untuk simpan file upload sebelum diparsing
UPLOAD_FOLDER = os.path.join(os.getcwd(), "uploads_tmp")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {"xls", "xlsx"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@penjualan_bp.route("/penjualan/upload", methods=["GET"])
def upload_olap_form():
    return render_template("penjualan/upload.html")


@penjualan_bp.route("/penjualan/upload", methods=["POST"])
def upload_olap_submit():
    file = request.files.get("file_olap")

    if not file or file.filename == "":
        flash("Belum ada file yang dipilih.", "danger")
        return redirect(url_for("penjualan.upload_olap_form"))

    if not allowed_file(file.filename):
        flash("File harus berformat .xls atau .xlsx", "danger")
        return redirect(url_for("penjualan.upload_olap_form"))

    filename = secure_filename(file.filename)
    save_path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(save_path)

    conn = get_db_connection()
    try:
        hasil = proses_upload_olap(
            save_path,
            conn,
            nama_file=filename,
            diupload_oleh=request.form.get("diupload_oleh", "admin"),
        )
        flash(
            f"Berhasil! Periode {hasil['periode']}: "
            f"{hasil['jumlah_baris']} baris diproses "
            f"({hasil['jumlah_baru']} pelanggan baru, "
            f"{hasil['jumlah_update']} diupdate).",
            "success",
        )
    except Exception as e:
        conn.rollback()
        flash(f"Gagal memproses file: {e}", "danger")
    finally:
        conn.close()
        os.remove(save_path)  # bersihkan file sementara

    return redirect(url_for("penjualan.upload_olap_form"))