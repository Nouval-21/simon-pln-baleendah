from flask import Blueprint, render_template, request
from flask_login import login_required
from app.models import UploadLog

riwayat_upload_bp = Blueprint("riwayat_upload", __name__, template_folder="templates")


@riwayat_upload_bp.route("/riwayat-upload")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    pagination = UploadLog.query.order_by(UploadLog.tanggal_upload.desc()).paginate(
        page=page, per_page=10, error_out=False
    )
    return render_template("riwayat_upload/index.html", active_page="riwayat_upload", pagination=pagination)
