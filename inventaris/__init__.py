"""Paket aplikasi Sistem Informasi Inventaris Toko Elektronik.

Aplikasi web lengkap dengan struktur modular (application factory + blueprints):

- inventaris/config.py      : konfigurasi (environment variables, DATABASE_URL)
- inventaris/db.py          : koneksi terpusat PostgreSQL/SQLite + pool aman
- inventaris/migrasi.py     : migrasi skema terlacak (schema_migrations)
- inventaris/validators.py  : validasi input (dipakai web dan API)
- inventaris/decorators.py  : otorisasi role untuk halaman web
- inventaris/auth.py        : blueprint login/logout + kelola pengguna
- inventaris/main.py        : blueprint dashboard, profil, bantuan, health
- inventaris/barang.py      : blueprint CRUD data barang
- inventaris/transaksi.py   : blueprint transaksi masuk/keluar + riwayat
- inventaris/notifikasi.py  : blueprint Notifikasi & Peringatan Stok
                              (pengganti modul laporan)
- inventaris/api.py         : blueprint REST API (JSON) /api/v1

Titik masuk aplikasi: create_app() di modul ini (dipakai app.py, wsgi.py,
dan pengujian pytest).
"""

import logging
from datetime import date, datetime

from flask import Flask, render_template
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

from .config import Config

# Ekstensi dibuat sekali di level paket dan diinisialisasi pada create_app()
csrf = CSRFProtect()
login_manager = LoginManager()

# Nilai SECRET_KEY bawaan yang HARUS diganti di produksi (lihat .env.example)
_SECRET_KEY_BAWAAN = "kunci-pengembangan-ganti-di-produksi"


def create_app(config_class=Config):
    """Application factory: merakit dan mengembalikan aplikasi Flask.

    :param config_class: kelas konfigurasi (Config untuk umum; kelas turunan
                         untuk pengujian dengan database terpisah).
    """
    app = Flask(__name__)
    app.config.from_object(config_class)

    # ------
    # Ekstensi: CSRF protection + Flask-Login (session management)
    # ------
    csrf.init_app(app)
    login_manager.init_app(app)
    # Halaman yang dituju untuk pengguna anonim: halaman utama "/" yang
    # menampilkan formulir login (bukan redirect terpisah).
    login_manager.login_view = "main.dashboard"
    login_manager.login_message = "Silakan login terlebih dahulu untuk mengakses halaman ini."
    login_manager.login_message_category = "warning"

    # Callback user_loader Flask-Login (didefinisikan di modul auth)
    from .auth import muat_pengguna

    login_manager.user_loader(muat_pengguna)

    # ------
    # Database: jalankan migrasi skema (terlacak di schema_migrations) +
    # data awal, lalu daftarkan pelepasan koneksi otomatis di akhir request.
    # PostgreSQL dipakai bila DATABASE_URL diatur; SQLite untuk dev/uji.
    # ------
    from .db import close_db, init_db

    if app.config.get("DATABASE_URL"):
        init_db(database_url=app.config["DATABASE_URL"])
    else:
        init_db(db_path=app.config["DATABASE_PATH"])
    app.teardown_appcontext(close_db)

    # ------
    # Peringatan keamanan produksi: SECRET_KEY bawaan tidak boleh dipakai
    # saat DEBUG mati (produksi). Tidak mematikan aplikasi agar deployment
    # tetap berjalan, tetapi jelas tercatat pada log.
    # ------
    if not app.config.get("DEBUG") and app.config.get("SECRET_KEY") == _SECRET_KEY_BAWAAN:
        app.logger.warning(
            "SECRET_KEY masih memakai nilai bawaan pengembangan. "
            "WAJIB set SECRET_KEY pada environment produksi "
            "(contoh: python -c \"import secrets; print(secrets.token_hex(32))\")."
        )

    # ------
    # Pendaftaran seluruh blueprint.
    # URL dan nama endpoint dipertahankan identik dengan proyek ETS agar
    # seluruh tautan lama tetap berfungsi; API memakai prefiks /api/v1.
    # ------
    from .auth import auth_bp
    from .main import main_bp
    from .barang import barang_bp
    from .transaksi import transaksi_bp
    from .notifikasi import notifikasi_bp
    from .api import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(barang_bp)
    app.register_blueprint(transaksi_bp)
    app.register_blueprint(notifikasi_bp)
    app.register_blueprint(api_bp, url_prefix="/api/v1")

    # API dikecualikan dari CSRF token karena dikonsumsi non-form (Postman/
    # aplikasi lain). Keamanan API tetap terjaga: wajib login (session) dan
    # role-based; halaman web HTML tetap sepenuhnya dilindungi CSRF token.
    csrf.exempt(api_bp)

    # ------
    # Variabel dan fungsi bantu untuk semua template (dipertahankan ETS)
    # ------
    @app.context_processor
    def variabel_global_template():
        def warna_badge_kondisi(kondisi):
            """Kelas warna Bootstrap sesuai kondisi barang."""
            peta_warna = {
                "Baik": "success",
                "Rusak Ringan": "warning",
                "Rusak Berat": "danger",
            }
            return peta_warna.get(kondisi, "secondary")

        def warna_badge_role(role):
            """Kelas warna badge role pengguna."""
            return {"admin": "danger", "staff": "primary"}.get(role, "secondary")

        from .notifikasi import (
            KELAS_BADGE_JENIS,
            LABEL_JENIS,
            hitung_belum_dibaca,
        )

        def label_jenis_notifikasi(jenis):
            """Label ramah untuk jenis notifikasi."""
            return LABEL_JENIS.get(jenis, jenis)

        def badge_jenis_notifikasi(jenis):
            """Kelas warna badge untuk jenis notifikasi."""
            return KELAS_BADGE_JENIS.get(jenis, "secondary")

        def jumlah_notifikasi_belum_dibaca():
            """Jumlah notifikasi belum dibaca (badge sidebar & navbar)."""
            try:
                return hitung_belum_dibaca()["total"]
            except Exception:
                # Bila database sedang bermasalah, tampilan tetap boleh
                # dirender; badge cukup disembunyikan.
                return 0

        def waktu_relatif(stempel):
            """Menampilkan waktu relatif sederhana (mis. "5 menit lalu")."""
            try:
                masa = datetime.strptime(str(stempel), "%Y-%m-%d %H:%M:%S")
            except (TypeError, ValueError):
                return str(stempel or "-")
            selisih = int((datetime.now() - masa).total_seconds())
            if selisih < 0:
                selisih = 0
            if selisih < 60:
                return "baru saja"
            if selisih < 3600:
                return f"{selisih // 60} menit lalu"
            if selisih < 86400:
                return f"{selisih // 3600} jam lalu"
            if selisih < 604800:
                return f"{selisih // 86400} hari lalu"
            return masa.strftime("%d-%m-%Y %H:%M")

        return {
            "nama_sistem": Config.NAMA_SISTEM,
            "KONDISI_BARANG": Config.KONDISI_BARANG,
            "batas_stok_rendah": Config.BATAS_STOK_RENDAH,
            "tahun_sekarang": date.today().year,
            "tanggal_hari_ini": date.today().strftime("%d-%m-%Y"),
            "tanggal_iso_hari_ini": date.today().strftime("%Y-%m-%d"),
            "badge_kondisi": warna_badge_kondisi,
            "badge_role": warna_badge_role,
            "label_jenis_notifikasi": label_jenis_notifikasi,
            "badge_jenis_notifikasi": badge_jenis_notifikasi,
            "jumlah_notifikasi_belum_dibaca": jumlah_notifikasi_belum_dibaca,
            "waktu_relatif": waktu_relatif,
        }

    # ------
    # Halaman error rapi (403 akses ditolak, 404 tidak ditemukan, 500)
    # ------
    @app.errorhandler(403)
    def halaman_403(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def halaman_404(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def halaman_500(_error):
        return render_template("errors/500.html"), 500

    return app
