import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# Folder induk paket = folder akar proyek
BASE_DIR = Path(__file__).resolve().parent.parent

# Muat .env dari folder proyek (tidak error bila file tidak ada)
load_dotenv(BASE_DIR / ".env")


def _env_bool(nama: str, default: str = "0") -> bool:
    """Membaca environment variable boolean ('1'/'true' = True)."""
    return os.environ.get(nama, default).strip().lower() in ("1", "true", "yes", "ya")


class Config:
    """Konfigurasi dasar aplikasi (bisa diwariskan untuk konfigurasi uji)."""

    # ------
    # Aplikasi
    # ------
    NAMA_SISTEM = "Sistem Informasi Inventaris Toko Elektronik"
    SECRET_KEY = os.environ.get("SECRET_KEY", "kunci-pengembangan-ganti-di-produksi")

    # ------
    # Database
    # ------
    # URL PostgreSQL (utama untuk produksi, mis. Supabase):
    #   postgresql://postgres:<password>@db.<ref>.supabase.co:5432/postgres
    #   postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres
    # Prefix lama "postgres://" otomatis dinormalisasi menjadi "postgresql://".
    import logging as _logging

    _URL_DB = (os.environ.get("DATABASE_URL") or "").strip()
    if _URL_DB.startswith("postgres://"):
        _URL_DB = "postgresql://" + _URL_DB[len("postgres://"):]
    if _URL_DB and not _URL_DB.startswith("postgresql://"):
        # Nilai bukan URL PostgreSQL (mis. sisa variabel env dari sistem lain):
        # diabaikan dengan peringatan agar tidak memunculkan error psycopg2
        # yang samar; aplikasi lanjut memakai SQLite lokal.
        _logging.getLogger("inventaris.config").warning(
            "DATABASE_URL tidak diawali 'postgresql://' sehingga diabaikan. "
            "Aplikasi memakai SQLite lokal (INVENTARIS_DB). Untuk PostgreSQL/Supabase, "
            "contoh: DATABASE_URL=postgresql://postgres:<password>@host:5432/postgres"
        )
        _URL_DB = ""
    DATABASE_URL = _URL_DB

    # File SQLite hanya dipakai bila DATABASE_URL kosong (pengembangan/uji).
    DATABASE_PATH = os.environ.get(
        "INVENTARIS_DB", str(BASE_DIR / "inventaris.db")
    )

    # Koneksi PostgreSQL yang aman (nilai dapat diatur lewat .env):
    # - sslmode "require" mengenkripsi koneksi (standar Supabase); gunakan
    #   "disable" hanya untuk PostgreSQL lokal di mesin pengembangan.
    # - connect_timeout mencegah aplikasi menggantung bila DB tak terjangkau.
    DB_SSLMODE = os.environ.get("DB_SSLMODE", "require")
    DB_CONNECT_TIMEOUT = int(os.environ.get("DB_CONNECT_TIMEOUT", "10"))
    DB_POOL_MIN = int(os.environ.get("DB_POOL_MIN", "1"))
    DB_POOL_MAX = int(os.environ.get("DB_POOL_MAX", "8"))

    # ------
    # Aturan bisnis (dipertahankan dari ETS)
    # ------
    KONDISI_BARANG = ["Baik", "Rusak Ringan", "Rusak Berat"]
    # Batas stok rendah global; juga dipakai sebagai nilai awal kolom
    # stok_minimum setiap barang (dapat diatur per barang di formulir).
    BATAS_STOK_RENDAH = int(os.environ.get("BATAS_STOK_RENDAH", "5"))

    # Data contoh (8 barang + 5 transaksi warisan proyek ETS):
    # - SQLite (dev/uji)          : diisi bila SEED_DATA tidak diatur atau 1.
    # - PostgreSQL (produksi)     : TIDAK diisi kecuali SEED_DATA=1 eksplisit,
    #   agar database produksi bebas data dummy.
    SEED_DATA = os.environ.get("SEED_DATA", "")
    LABEL_KOLOM = {
        "kode_barang": "Kode Barang",
        "nama_barang": "Nama Barang",
        "kategori": "Kategori",
        "lokasi": "Lokasi Penyimpanan",
    }
    ROLE_PENGGUNA = ["admin", "staff"]

    # ------
    # Keamanan session (cookie)
    # ------
    SESSION_COOKIE_HTTPONLY = True                 # cookie tidak bisa dibaca JavaScript
    SESSION_COOKIE_SAMESITE = "Lax"                # mitigasi CSRF lintas situs
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE")  # aktifkan saat HTTPS produksi
    PERMANENT_SESSION_LIFETIME = timedelta(        # sesi login maksimal 8 jam
        hours=int(os.environ.get("SESSION_LIFETIME_JAM", "8"))
    )
    WTF_CSRF_ENABLED = True                        # proteksi CSRF untuk semua form

    # ------
    # JWT untuk REST API (POST /api/v1/auth/token -> Bearer token)
    # ------
    # Kunci khusus API; bila kosong memakai SECRET_KEY di atas.
    # Ganti lewat .env di produksi agar token lama tidak valid saat rotasi kunci.
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "")
    # Masa berlaku access token (menit). Default 60 menit, cukup pendek
    # untuk membatasi risiko token bocor.
    JWT_EXPIRE_MENIT = int(os.environ.get("JWT_EXPIRE_MENIT", "60"))

    # ------
    # Batas upload / payload (mencegah request besar yang mencurigakan)
    # ------
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024  # 1 MB

    # ------
    # Akun awal (hanya dibuat saat database pertama kali diinisialisasi).
    # Ganti ADMIN_PASSWORD/STAFF_PASSWORD lewat .env di lingkungan produksi!
    # ------
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
    ADMIN_NAMA = os.environ.get("ADMIN_NAMA", "Administrator Sistem")
    STAFF_USERNAME = os.environ.get("STAFF_USERNAME", "staff")
    STAFF_PASSWORD = os.environ.get("STAFF_PASSWORD", "staff123")
    STAFF_NAMA = os.environ.get("STAFF_NAMA", "Petugas Inventaris")

    # Tampilkan keterangan akun demo pada halaman login (matikan di produksi)
    SHOW_DEMO_HINT = _env_bool("SHOW_DEMO_HINT", "1")

    # ------
    # Server pengembangan
    # ------
    HOST = os.environ.get("HOST", "127.0.0.1")
    PORT = int(os.environ.get("PORT", "5000"))
    # Debug bawaan MATI. Aktifkan hanya di lingkungan pengembangan (DEBUG=1);
    # server produksi (Gunicorn/Render) selalu memakai DEBUG=0.
    DEBUG = _env_bool("DEBUG", "0")
