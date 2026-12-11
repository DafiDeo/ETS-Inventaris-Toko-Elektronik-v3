"""Uji koneksi database, skema, migrasi, dan data awal."""

import sqlite3

from inventaris.db import init_db


def test_database_terbentuk_otomatis(app):
    """File database dibuat dan seluruh tabel penting ada."""
    import os

    assert os.path.exists(app.config["DATABASE_PATH"])
    koneksi = sqlite3.connect(app.config["DATABASE_PATH"])
    tabel = {b[0] for b in koneksi.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    koneksi.close()
    assert {"barang", "transaksi", "pengguna"}.issubset(tabel)


def test_data_contoh_ets_dipertahankan(db):
    """Data contoh ETS (8 barang, 5 transaksi) tetap diisi saat pertama kali."""
    assert db.execute("SELECT COUNT(*) FROM barang").fetchone()[0] == 8
    assert db.execute("SELECT COUNT(*) FROM transaksi").fetchone()[0] == 5
    barang = db.execute(
        "SELECT * FROM barang WHERE kode_barang = 'INV-001'"
    ).fetchone()
    assert barang["nama_barang"] == "Laptop Lenovo ThinkPad"
    assert barang["jumlah_stok"] == 8


def test_akun_awal_dengan_password_hash(db):
    """Akun admin dan staff dibuat dengan password ter-hash (bukan teks asli)."""
    admin = db.execute(
        "SELECT * FROM pengguna WHERE username = 'admin'"
    ).fetchone()
    staff = db.execute(
        "SELECT * FROM pengguna WHERE username = 'staff'"
    ).fetchone()
    assert admin is not None and staff is not None
    assert admin["role"] == "admin" and staff["role"] == "staff"
    # Hash bukan teks asli dan mengandung penanda format hash werkzeug
    assert admin["password_hash"] != "admin123"
    assert admin["password_hash"].startswith(("scrypt:", "pbkdf2:"))


def test_migrasi_kolom_user_id_pada_database_lama(app, tmp_path):
    """Database lama ETS (tanpa user_id) otomatis dimigrasi tanpa kehilangan data."""
    db_lama = str(tmp_path / "lama.db")
    koneksi = sqlite3.connect(db_lama)
    # Buat skema lama persis seperti proyek ETS (tanpa tabel pengguna/user_id)
    koneksi.executescript(
        """
        CREATE TABLE barang (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kode_barang TEXT NOT NULL UNIQUE,
            nama_barang TEXT NOT NULL,
            kategori TEXT NOT NULL,
            lokasi TEXT NOT NULL,
            jumlah_stok INTEGER NOT NULL DEFAULT 0,
            kondisi TEXT NOT NULL,
            tanggal_pencatatan TEXT NOT NULL
        );
        CREATE TABLE transaksi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            barang_id INTEGER NOT NULL,
            jenis TEXT NOT NULL,
            jumlah INTEGER NOT NULL,
            tanggal TEXT NOT NULL,
            keterangan TEXT,
            FOREIGN KEY (barang_id) REFERENCES barang (id)
        );
        INSERT INTO barang (kode_barang, nama_barang, kategori, lokasi, jumlah_stok, kondisi, tanggal_pencatatan)
        VALUES ('LAMA-1', 'Barang Lama', 'Umum', 'Gudang', 7, 'Baik', '2025-01-01');
        INSERT INTO transaksi (barang_id, jenis, jumlah, tanggal, keterangan)
        VALUES (1, 'masuk', 7, '2025-01-01', 'stok awal');
        """
    )
    koneksi.commit()
    koneksi.close()

    # Jalankan init_db pada database lama -> migrasi berjalan
    init_db(db_lama)

    koneksi = sqlite3.connect(db_lama)
    kolom = {b[1] for b in koneksi.execute("PRAGMA table_info(transaksi)").fetchall()}
    tabel = {b[0] for b in koneksi.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    jumlah_barang = koneksi.execute("SELECT COUNT(*) FROM barang").fetchone()[0]
    data_lama = koneksi.execute(
        "SELECT jumlah_stok FROM barang WHERE kode_barang = 'LAMA-1'"
    ).fetchone()[0]
    koneksi.close()

    assert "user_id" in kolom            # kolom baru ditambahkan
    assert "pengguna" in tabel           # tabel pengguna dibuat
    assert jumlah_barang == 1            # data lama TIDAK ditimpa data contoh
    assert data_lama == 7                # nilai lama tetap utuh


def test_foreign_key_ditegakkan(app):
    """PRAGMA foreign_keys aktif: transaksi tidak bisa menunjuk barang tak ada."""
    with app.app_context():
        from inventaris.db import get_db

        koneksi = get_db()
        status = koneksi.execute("PRAGMA foreign_keys").fetchone()[0]
        assert status == 1
