"""Konfigurasi pytest: aplikasi terisolasi dengan database sementara per uji."""

import os
import sqlite3
import tempfile

import pytest

# Set environment SEBELUM mengimpor paket aplikasi agar konfigurasi terbaca.
# Panjang >= 32 byte sesuai rekomendasi RFC 7518 untuk kunci HMAC-SHA256.
os.environ.setdefault("SECRET_KEY", "kunci-pengujian-inventaris-32byte-aman-hs256")
# Pengujian bawaan memakai SQLite terisolasi; pastikan env DATABASE_URL global
# (jika ada) tidak mengarahkan pengujian ke database PostgreSQL produksi.
os.environ.setdefault("DATABASE_URL", "")
os.environ.setdefault("SEED_DATA", "")


@pytest.fixture()
def app(tmp_path):
    """Membuat instance aplikasi dengan database baru untuk setiap fungsi uji."""
    # Impor di dalam fixture agar env di atas sudah terpasang
    from inventaris import create_app
    from inventaris.config import Config

    db_path = str(tmp_path / "uji_inventaris.db")

    class KonfigUji(Config):
        TESTING = True
        WTF_CSRF_ENABLED = False  # uji fokus pada logika; CSRF diuji terpisah
        DATABASE_URL = ""         # uji bawaan: SQLite terisolasi per uji
        DATABASE_PATH = db_path
        SECRET_KEY = "kunci-pengujian-inventaris-32byte-aman-hs256"
        SERVER_NAME = "localhost"

    aplikasi = create_app(KonfigUji)
    yield aplikasi

    # Bersihkan
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture()
def klien(app):
    """Klien uji tanpa login."""
    return app.test_client()


@pytest.fixture()
def db(app):
    """Koneksi database langsung untuk pemeriksaan data (mengikuti config uji)."""
    koneksi = sqlite3.connect(app.config["DATABASE_PATH"])
    koneksi.row_factory = sqlite3.Row
    yield koneksi
    koneksi.close()


def _login(klien, username, password):
    """Membantu login melalui halaman web (tanpa CSRF karena TESTING)."""
    return klien.post("/login", data={"username": username, "password": password})


@pytest.fixture()
def klien_admin(app):
    """Klien uji TERPISAH yang sudah login sebagai admin."""
    klien = app.test_client()
    hasil = _login(klien, "admin", "admin123")
    assert hasil.status_code == 302
    return klien


@pytest.fixture()
def klien_staff(app):
    """Klien uji TERPISAH yang sudah login sebagai staff."""
    klien = app.test_client()
    hasil = _login(klien, "staff", "staff123")
    assert hasil.status_code == 302
    return klien


@pytest.fixture()
def api_admin(app):
    """Klien uji yang sudah login sebagai admin."""
    klien = app.test_client()
    hasil = klien.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    assert hasil.status_code == 200
    return klien


@pytest.fixture()
def api_staff(app):
    """Klien uji yang sudah login sebagai staff."""
    klien = app.test_client()
    hasil = klien.post(
        "/api/v1/auth/login",
        json={"username": "staff", "password": "staff123"},
    )
    assert hasil.status_code == 200
    return klien
