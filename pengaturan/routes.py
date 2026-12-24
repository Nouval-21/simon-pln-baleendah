import re
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from app import db

pengaturan_bp = Blueprint("pengaturan", __name__, template_folder="templates")

POLA_PASSWORD_KUAT = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}$")


@pengaturan_bp.route("/pengaturan", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        password_lama = request.form.get("password_lama", "")
        password_baru = request.form.get("password_baru", "")
        password_baru_konfirmasi = request.form.get("password_baru_konfirmasi", "")

        if not current_user.check_password(password_lama):
            flash("Password lama yang kamu masukkan salah.", "danger")
            return redirect(url_for("pengaturan.index"))

        if not POLA_PASSWORD_KUAT.match(password_baru):
            flash(
                "Password baru minimal 8 karakter, dan harus mengandung huruf besar, huruf kecil, serta angka.",
                "danger",
            )
            return redirect(url_for("pengaturan.index"))

        if password_baru != password_baru_konfirmasi:
            flash("Konfirmasi password baru tidak cocok dengan password baru.", "danger")
            return redirect(url_for("pengaturan.index"))

        current_user.set_password(password_baru)
        db.session.commit()
        flash("Password berhasil diubah.", "success")
        return redirect(url_for("pengaturan.index"))

    return render_template("pengaturan/index.html", active_page="pengaturan")