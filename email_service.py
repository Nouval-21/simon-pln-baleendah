from flask import current_app
from flask_mail import Message
from app import db, mail
from app.models import RiwayatEmail


def kirim_email_tagihan(pelanggan, pembayaran):
    """Kirim 1 email notifikasi tagihan ke 1 pelanggan. Return (berhasil: bool, pesan: str)."""
    if not pelanggan.email:
        _catat_riwayat(pelanggan, "Gagal", "Email pelanggan belum diisi.")
        return False, "Email pelanggan belum diisi."

    subjek = f"Notifikasi Tagihan Listrik - {pembayaran.bulan} {pembayaran.tahun}"
    isi = (
        f"Yth. {pelanggan.nama},\n\n"
        f"Tagihan listrik Anda (IDPEL: {pelanggan.id_pelanggan}) periode "
        f"{pembayaran.bulan} {pembayaran.tahun} sebesar "
        f"Rp {float(pembayaran.tagihan):,.0f}".replace(",", ".") +
        f" berstatus {pembayaran.status}.\n\n"
        "Mohon segera lakukan pembayaran apabila belum lunas. Abaikan email ini jika sudah membayar.\n\n"
        "Terima kasih,\nPLN ULP Prima Majalaya"
    )

    try:
        msg = Message(subject=subjek, recipients=[pelanggan.email], body=isi)
        mail.send(msg)
        _catat_riwayat(pelanggan, "Terkirim", isi)
        return True, "Terkirim"
    except Exception as e:
        _catat_riwayat(pelanggan, "Gagal", str(e))
        return False, str(e)


def _catat_riwayat(pelanggan, status, pesan):
    riwayat = RiwayatEmail(id_pelanggan=pelanggan.id, status=status, pesan=pesan)
    db.session.add(riwayat)
    db.session.commit()


def blast_email(daftar_pembayaran):
    """Kirim email ke banyak pelanggan sekaligus. Return dict ringkasan."""
    total_berhasil = 0
    total_gagal = 0
    for pembayaran in daftar_pembayaran:
        ok, _ = kirim_email_tagihan(pembayaran.pelanggan, pembayaran)
        if ok:
            total_berhasil += 1
        else:
            total_gagal += 1
    return {"berhasil": total_berhasil, "gagal": total_gagal}
