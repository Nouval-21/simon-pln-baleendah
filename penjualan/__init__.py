from flask import Blueprint

# Nama blueprint: "penjualan"
# template_folder relatif ke folder blueprint ini sendiri (app/penjualan/templates/)
# mengikuti pola blueprint lain di project ini (contoh: app/dashboard/templates/dashboard/...)
penjualan_bp = Blueprint(
    "penjualan",
    __name__,
    template_folder="templates"
)

# Import routes SETELAH blueprint dibuat, supaya route bisa daftar ke blueprint ini
from . import routes  # noqa: E402,F401