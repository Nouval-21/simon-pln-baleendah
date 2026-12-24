from app import db
from app.models import OlapBulanan

BULAN_SHORT = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
               "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
DAFTAR_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni",
                "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


def all_periods():
    """Semua thblrek yang ada di olap_bulanan, urut lama -> baru."""
    rows = db.session.query(OlapBulanan.thblrek).distinct().order_by(OlapBulanan.thblrek).all()
    return [r[0] for r in rows]


def period_label(p):
    """'202607' -> 'Jul 2026'"""
    if not p or len(p) != 6:
        return p or "-"
    y, m = p[:4], int(p[4:6])
    try:
        return f"{BULAN_SHORT[m]} {y}"
    except IndexError:
        return p


def prev_period(p):
    """'202607' -> '202606'"""
    y, m = int(p[:4]), int(p[4:6])
    if m == 1:
        y, m = y - 1, 12
    else:
        m -= 1
    return f"{y}{m:02d}"


def yoy_period(p):
    """'202607' -> '202507'"""
    y, m = int(p[:4]), int(p[4:6])
    return f"{y - 1}{m:02d}"


def growth_pct(cur, prev):
    if prev is None or prev == 0 or cur is None:
        return None
    return (cur - prev) / abs(prev) * 100


def thblrek_to_bulan_tahun(p):
    """'202607' -> ('Juli', 2026) -- buat query ke tabel Pembayaran yang
    pakai nama bulan Indonesia, bukan thblrek."""
    y, m = int(p[:4]), int(p[4:6])
    return DAFTAR_BULAN[m - 1], y


def years_from_periods(periods):
    """['202501','202607',...] -> ['2025','2026'] urut naik, unik.
    Dipakai buat isi dropdown Tahun (baik utk filter periode maupun
    filter tahun grafik) supaya gak numpuk jadi satu list panjang
    kalau datanya udah lintas banyak tahun."""
    return sorted({p[:4] for p in periods})


def months_for_year(periods, tahun):
    """Ambil daftar thblrek yg tahunnya cocok, urut bulan naik."""
    return sorted([p for p in periods if p[:4] == tahun], key=lambda p: p[4:6])


def bulan_opsi_untuk_tahun(periods, tahun):
    """Daftar (value, label) buat dropdown Bulan, cuma bulan yg datanya
    ada di tahun tsb -- misal [('01','Jan'), ('02','Feb'), ...]."""
    return [(p[4:6], BULAN_SHORT[int(p[4:6])]) for p in months_for_year(periods, tahun)]