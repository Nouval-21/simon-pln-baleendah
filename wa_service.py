import urllib.parse


def _normalisasi_nomor(no_telepon):
    """Normalisasi nomor telepon Indonesia ke format 62xxxxxxxxxx (format yang
    dibutuhkan wa.me). Terima input dengan awalan 08xx, 62xx, +62xx, atau
    yang ada spasi/strip di dalamnya."""
    if not no_telepon:
        return None
    bersih = "".join(ch for ch in str(no_telepon) if ch.isdigit())
    if not bersih:
        return None
    if bersih.startswith("0"):
        bersih = "62" + bersih[1:]
    elif not bersih.startswith("62"):
        bersih = "62" + bersih
    return bersih


def link_wa_tagihan(pelanggan, pembayaran):
    """Generate link wa.me dengan pesan tagihan yang sudah siap kirim
    (format pesan konsisten dengan email_service.py).
    Return None kalau pelanggan tidak punya nomor telepon valid,
    supaya template bisa sembunyikan tombolnya."""
    nomor = _normalisasi_nomor(pelanggan.no_telepon)
    if not nomor:
        return None

    pesan = (
        f"Yth. {pelanggan.nama},\n\n"
        f"Tagihan listrik Anda (IDPEL: {pelanggan.id_pelanggan}) periode "
        f"{pembayaran.bulan} {pembayaran.tahun} sebesar "
        f"Rp {float(pembayaran.tagihan):,.0f}".replace(",", ".") +
        f" berstatus {pembayaran.status}.\n\n"
        "Mohon segera lakukan pembayaran apabila belum lunas. "
        "Abaikan pesan ini jika sudah membayar.\n\n"
        "Terima kasih,\nPLN ULP Prima Majalaya"
    )
    return f"https://wa.me/{nomor}?text={urllib.parse.quote(pesan)}"