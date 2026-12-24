from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    nama = db.Column(db.String(100), nullable=False)
    gagal_login_count = db.Column(db.Integer, default=0, nullable=False)
    locked_until = db.Column(db.DateTime, nullable=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def is_locked(self):
        return self.locked_until is not None and self.locked_until > datetime.utcnow()


class Pelanggan(db.Model):
    __tablename__ = "pelanggan"

    id = db.Column(db.Integer, primary_key=True)
    id_pelanggan = db.Column(db.String(20), unique=True, nullable=False, index=True)
    nama = db.Column(db.String(150), nullable=False)
    alamat = db.Column(db.String(255))
    email = db.Column(db.String(150))
    no_telepon = db.Column(db.String(20))
    tarip = db.Column(db.String(10))
    daya = db.Column(db.Float)
    nominal_tagihan = db.Column(db.Numeric(15, 2), default=0)
    aktif = db.Column(db.Boolean, default=True, nullable=False)
    tanggal_jatuh_tempo = db.Column(db.Integer, default=20)

    # --- Kolom tambahan dari data OLAP (modul Penjualan TM) ---
    kogol = db.Column(db.String(10))
    subkogol = db.Column(db.String(10))
    kdgardu = db.Column(db.String(30))
    namagardu = db.Column(db.String(30))
    is_tm = db.Column(db.Boolean, default=False, nullable=False)
    # Flag is_tm = True kalau pelanggan ini pernah muncul di data OLAP TM.
    # Dipakai buat nge-filter query & nentuin apakah chart pemakaian OLAP
    # ditampilkan di halaman Detail Pelanggan.

    pembayaran = db.relationship("Pembayaran", backref="pelanggan", lazy="dynamic")
    riwayat_email = db.relationship("RiwayatEmail", backref="pelanggan", lazy="dynamic")
    olap_bulanan = db.relationship(
        "OlapBulanan",
        backref="pelanggan",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )


class Pembayaran(db.Model):
    __tablename__ = "pembayaran"

    id = db.Column(db.Integer, primary_key=True)
    id_pelanggan = db.Column(db.Integer, db.ForeignKey("pelanggan.id"), nullable=False)
    bulan = db.Column(db.String(15), nullable=False)
    tahun = db.Column(db.Integer, nullable=False)
    tagihan = db.Column(db.Numeric(15, 2), nullable=False)
    status = db.Column(db.String(20), default="Belum Lunas")
    tanggal_bayar = db.Column(db.Date, nullable=True)
    jatuh_tempo = db.Column(db.Date, nullable=True)
    dari_olap = db.Column(db.Boolean, default=False, nullable=False)
    bank = db.Column(db.String(50), nullable=True)  # kanal/bank pembayaran, buat breakdown di halaman Pembayaran


class OlapBulanan(db.Model):
    """Data pemakaian kWh & jam nyala bulanan pelanggan TM, dari upload
    file OLAP (Sheet1). 1 baris = 1 pelanggan per periode (thblrek).

    Catatan: FK di sini merujuk ke pelanggan.id_pelanggan (varchar/IDPEL),
    BUKAN pelanggan.id seperti Pembayaran -- karena tabel ini sudah lebih
    dulu dibuat manual lewat migration SQL dengan skema begitu, dan sudah
    ada data yang terupload. Query relasinya tetap sama enaknya lewat
    id_pelanggan (varchar), cuma beda dari konvensi Pembayaran.
    """
    __tablename__ = "olap_bulanan"

    id = db.Column(db.Integer, primary_key=True)
    id_pelanggan = db.Column(
        db.String(20), db.ForeignKey("pelanggan.id_pelanggan"), nullable=False
    )
    thblrek = db.Column(db.String(6), nullable=False)  # format YYYYMM, ex: 202607
    nama = db.Column(db.String(150))
    tarip = db.Column(db.String(10))
    daya = db.Column(db.Float)
    kogol = db.Column(db.String(10))
    subkogol = db.Column(db.String(10))
    kdgardu = db.Column(db.String(30))
    namagardu = db.Column(db.String(30))
    pemkwh = db.Column(db.Integer)
    jamnyala = db.Column(db.Integer)
    pemkvarh = db.Column(db.Integer)
    rata_rata_bayar = db.Column(db.Numeric(15, 2))
    daya_maks = db.Column(db.Integer)
    kwhlwbp = db.Column(db.Numeric(15, 2))
    kwhwbp = db.Column(db.Numeric(15, 2))
    rptag = db.Column(db.BigInteger)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("id_pelanggan", "thblrek", name="uq_idpel_periode"),
    )


class UploadLogPenjualanTM(db.Model):
    """Riwayat upload modul Penjualan TM (terpisah dari UploadLog modul
    Monitoring Pembayaran yang lama)."""
    __tablename__ = "upload_log_penjualan_tm"

    id = db.Column(db.Integer, primary_key=True)
    nama_file = db.Column(db.String(255), nullable=False)
    periode = db.Column(db.String(6), nullable=False)
    jumlah_baris = db.Column(db.Integer, nullable=False)
    jumlah_baru = db.Column(db.Integer, nullable=False, default=0)
    diupload_oleh = db.Column(db.String(100))
    waktu_upload = db.Column(db.DateTime, default=datetime.utcnow)


class UploadLog(db.Model):
    __tablename__ = "upload"

    id = db.Column(db.Integer, primary_key=True)
    periode = db.Column(db.String(20), nullable=False)
    nama_file = db.Column(db.String(255), nullable=False)
    tanggal_upload = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default="Berhasil")


class RiwayatEmail(db.Model):
    __tablename__ = "riwayat_email"

    id = db.Column(db.Integer, primary_key=True)
    id_pelanggan = db.Column(db.Integer, db.ForeignKey("pelanggan.id"), nullable=False)
    tanggal = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default="Terkirim")
    pesan = db.Column(db.Text)