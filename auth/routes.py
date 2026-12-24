from datetime import datetime, timedelta
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required
from app import db
from app.models import User

auth_bp = Blueprint("auth", __name__, template_folder="templates")

MAKSIMAL_PERCOBAAN = 5
DURASI_KUNCI_MENIT = 15


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        user = User.query.filter_by(username=username).first()

        if user:
            if user.locked_until is not None and user.locked_until <= datetime.utcnow():
                user.gagal_login_count = 0
                user.locked_until = None
                db.session.commit()

            if user.is_locked():
                sisa_menit = int((user.locked_until - datetime.utcnow()).total_seconds() // 60) + 1
                flash(
                    f"Akun ini terkunci sementara karena terlalu banyak percobaan gagal. "
                    f"Coba lagi dalam {sisa_menit} menit.",
                    "danger",
                )
                return render_template("auth/login.html")

        if user and user.check_password(password):
            user.gagal_login_count = 0
            user.locked_until = None
            db.session.commit()
            login_user(user)
            return redirect(url_for("dashboard.index"))
        else:
            if user:
                user.gagal_login_count += 1
                if user.gagal_login_count >= MAKSIMAL_PERCOBAAN:
                    user.locked_until = datetime.utcnow() + timedelta(minutes=DURASI_KUNCI_MENIT)
                    db.session.commit()
                    flash(
                        f"Terlalu banyak percobaan gagal. Akun dikunci selama {DURASI_KUNCI_MENIT} menit.",
                        "danger",
                    )
                    return render_template("auth/login.html")
                db.session.commit()
            flash("Username atau password salah.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))