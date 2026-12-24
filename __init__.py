from flask import Flask, app
from datetime import timedelta
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_mail import Mail
from flask_migrate import Migrate
from config import Config
db = SQLAlchemy()
login_manager = LoginManager()
mail = Mail()
migrate = Migrate()
def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    db.init_app(app)
    login_manager.init_app(app)
    mail.init_app(app)
    migrate.init_app(app, db)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Silakan login terlebih dahulu."
    # Filter Jinja: konversi datetime UTC (tersimpan di database) ke WIB (UTC+7)
    # supaya tampil sesuai jam lokal Indonesia di semua halaman.
    @app.template_filter("wib")
    def to_wib(value, fmt="%d %b %Y, %H:%M"):
        if value is None:
            return "-"
        wib_time = value + timedelta(hours=7)
        return wib_time.strftime(fmt)
    # Fungsi Jinja global: generate link blast WA (wa.me) langsung dari template
    from app.wa_service import link_wa_tagihan
    app.jinja_env.globals["link_wa_tagihan"] = link_wa_tagihan
    # Registrasi blueprint tiap halaman
    from app.auth.routes import auth_bp
    from app.dashboard.routes import dashboard_bp
    from app.monitoring.routes import monitoring_bp
    from app.pelanggan.routes import pelanggan_bp
    from app.upload_excel.routes import upload_bp
    from app.history.routes import history_bp
    from app.laporan.routes import laporan_bp
    from app.riwayat_upload.routes import riwayat_upload_bp
    from app.kelola_pelanggan.routes import kelola_pelanggan_bp
    from app.pengaturan.routes import pengaturan_bp
    from app.penjualan import penjualan_bp
    from app.pembayaran.routes import pembayaran_bp
    from app.pertumbuhan.routes import pertumbuhan_bp

    app.register_blueprint(pembayaran_bp)
    app.register_blueprint(pertumbuhan_bp)
    app.register_blueprint(penjualan_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(monitoring_bp)
    app.register_blueprint(kelola_pelanggan_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(laporan_bp)
    app.register_blueprint(riwayat_upload_bp)
    app.register_blueprint(pelanggan_bp)
    app.register_blueprint(pengaturan_bp)
    from app.models import User
    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))
    from app.scheduler import init_scheduler
    init_scheduler(app)
    return app