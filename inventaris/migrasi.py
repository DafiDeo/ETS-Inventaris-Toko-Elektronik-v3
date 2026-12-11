"""Sistem migrasi skema database — berlaku untuk SQLite dan PostgreSQL.

Struktur:
- Skema dibangun bertahap lewat migrasi bernomor yang TERLACAK pada tabel
  ``schema_migrations``, sehingga aplikasi dapat diperbarui tanpa kehilangan
  data (migrasi hanya berjalan sekali per database).
- Setiap migrasi ditulis agar IDEMPOTEN (aman dijalankan ulang): pembuatan
  tabel memakai ``CREATE TABLE IF NOT EXISTS`` dan penambahan kolom diperiksa
  lebih dulu ke information_schema (PostgreSQL) / PRAGMA table_info (SQLite).
- DDL yang berbeda antar dialect ditangani lewat parameter ``dialect``.

Daftar migrasi:
- 0001_skema_awal                  : tabel pengguna, barang, transaksi (skema
                                     asli proyek ETS + tabel pengguna).
- 0002_kolom_user_id_transaksi     : kolom transaksi.user_id (petugas pelaku).
- 0003_kolom_stok_minimum_barang   : kolom barang.stok_minimum (batas minimum
                                     stok per barang untuk peringatan stok).
- 0004_tabel_notifikasi            : tabel notifikasi untuk modul Notifikasi &
                                     Peringatan Stok (pengganti Laporan).

Modul ini juga menyediakan isi_data_awal() untuk mengisi akun awal (admin dan
staff, password ter-hash) dan data contoh inventaris. Data contoh HANYA diisi
untuk database SQLite (lingkungan pengembangan/uji); pada PostgreSQL produksi
data contoh tidak diisi kecuali SEED_DATA=1 diset secara eksplisit.
"""

import logging
import os
from datetime import datetime

logger = logging.getLogger("inventaris.migrasi")

DIALECT_SQLITE = "sqlite"
DIALECT_POSTGRESQL = "postgresql"


def _waktu_sekarang():
    """Stempel waktu tekstual yang konsisten di kedua dialect (TEXT)."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _kolom_ada(k, tabel, kolom, dialect):
    """Memeriksa keberadaan kolom pada tabel (aman untuk kedua dialect)."""
    if dialect == DIALECT_SQLITE:
        nama_kolom = {
            baris["name"]
            for baris in k.execute(f"PRAGMA table_info({tabel})").fetchall()
        }
        return kolom in nama_kolom
    baris = k.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = ? AND column_name = ? LIMIT 1",
        (tabel, kolom),
    ).fetchone()
    return baris is not None


# ======================================================================
# MIGRASI 0001 — Skema awal (pengguna, barang, transaksi)
# ======================================================================
def _m0001_skema_awal(k, dialect):
    if dialect == DIALECT_SQLITE:
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS pengguna (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                username       TEXT    NOT NULL UNIQUE,
                nama_lengkap   TEXT    NOT NULL,
                email          TEXT,
                password_hash  TEXT    NOT NULL,
                role           TEXT    NOT NULL CHECK (role IN ('admin', 'staff')),
                aktif          INTEGER NOT NULL DEFAULT 1,
                dibuat_pada    TEXT    NOT NULL
            )
            """
        )
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS barang (
                id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                kode_barang        TEXT    NOT NULL UNIQUE,
                nama_barang        TEXT    NOT NULL,
                kategori           TEXT    NOT NULL,
                lokasi             TEXT    NOT NULL,
                jumlah_stok        INTEGER NOT NULL DEFAULT 0,
                kondisi            TEXT    NOT NULL,
                tanggal_pencatatan TEXT    NOT NULL
            )
            """
        )
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS transaksi (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                barang_id  INTEGER NOT NULL,
                jenis      TEXT    NOT NULL,
                jumlah     INTEGER NOT NULL,
                tanggal    TEXT    NOT NULL,
                keterangan TEXT,
                FOREIGN KEY (barang_id) REFERENCES barang (id)
            )
            """
        )
    else:  # PostgreSQL
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS pengguna (
                id             BIGSERIAL PRIMARY KEY,
                username       TEXT    NOT NULL UNIQUE,
                nama_lengkap   TEXT    NOT NULL,
                email          TEXT,
                password_hash  TEXT    NOT NULL,
                role           TEXT    NOT NULL CHECK (role IN ('admin', 'staff')),
                aktif          INTEGER NOT NULL DEFAULT 1,
                dibuat_pada    TEXT    NOT NULL
            )
            """
        )
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS barang (
                id                 BIGSERIAL PRIMARY KEY,
                kode_barang        TEXT    NOT NULL UNIQUE,
                nama_barang        TEXT    NOT NULL,
                kategori           TEXT    NOT NULL,
                lokasi             TEXT    NOT NULL,
                jumlah_stok        INTEGER NOT NULL DEFAULT 0,
                kondisi            TEXT    NOT NULL,
                tanggal_pencatatan TEXT    NOT NULL
            )
            """
        )
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS transaksi (
                id         BIGSERIAL PRIMARY KEY,
                barang_id  BIGINT NOT NULL REFERENCES barang (id),
                jenis      TEXT   NOT NULL,
                jumlah     INTEGER NOT NULL,
                tanggal    TEXT   NOT NULL,
                keterangan TEXT,
                FOREIGN KEY (barang_id) REFERENCES barang (id)
            )
            """
        )

    # Indeks untuk mempercepat penyaringan riwayat/notifikasi berdasarkan tanggal
    k.execute(
        "CREATE INDEX IF NOT EXISTS idx_transaksi_tanggal ON transaksi (tanggal)"
    )
    k.execute(
        "CREATE INDEX IF NOT EXISTS idx_transaksi_barang ON transaksi (barang_id)"
    )


# ======================================================================
# MIGRASI 0002 — Kolom transaksi.user_id (petugas pelaku transaksi)
# ======================================================================
def _m0002_kolom_user_id_transaksi(k, dialect):
    if _kolom_ada(k, "transaksi", "user_id", dialect):
        return
    if dialect == DIALECT_SQLITE:
        k.execute(
            "ALTER TABLE transaksi ADD COLUMN user_id INTEGER REFERENCES pengguna (id)"
        )
    else:
        k.execute(
            "ALTER TABLE transaksi ADD COLUMN user_id BIGINT REFERENCES pengguna (id)"
        )


# ======================================================================
# MIGRASI 0003 — Kolom barang.stok_minimum (batas minimum per barang)
# ======================================================================
def _m0003_kolom_stok_minimum_barang(k, dialect):
    if _kolom_ada(k, "barang", "stok_minimum", dialect):
        return
    from .config import Config

    batas_awal = int(Config.BATAS_STOK_RENDAH)
    # NOT NULL DEFAULT: baris lama otomatis terisi nilai batas awal di kedua
    # dialect, sehingga tidak ada barang tanpa batas minimum.
    k.execute(
        "ALTER TABLE barang ADD COLUMN stok_minimum INTEGER NOT NULL DEFAULT "
        f"{batas_awal}"
    )


# ======================================================================
# MIGRASI 0004 — Tabel notifikasi (modul Notifikasi & Peringatan Stok)
# ======================================================================
def _m0004_tabel_notifikasi(k, dialect):
    if dialect == DIALECT_SQLITE:
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS notifikasi (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                jenis         TEXT    NOT NULL,
                barang_id     INTEGER NOT NULL,
                kode_barang   TEXT    NOT NULL,
                nama_barang   TEXT    NOT NULL,
                pesan         TEXT    NOT NULL,
                stok          INTEGER NOT NULL,
                stok_minimum  INTEGER NOT NULL,
                status_baca   INTEGER NOT NULL DEFAULT 0,
                dibuat_pada   TEXT    NOT NULL,
                dibaca_pada   TEXT,
                FOREIGN KEY (barang_id) REFERENCES barang (id) ON DELETE CASCADE
            )
            """
        )
    else:  # PostgreSQL
        k.execute(
            """
            CREATE TABLE IF NOT EXISTS notifikasi (
                id            BIGSERIAL PRIMARY KEY,
                jenis         TEXT    NOT NULL,
                barang_id     BIGINT  NOT NULL,
                kode_barang   TEXT    NOT NULL,
                nama_barang   TEXT    NOT NULL,
                pesan         TEXT    NOT NULL,
                stok          INTEGER NOT NULL,
                stok_minimum  INTEGER NOT NULL,
                status_baca   INTEGER NOT NULL DEFAULT 0,
                dibuat_pada   TEXT    NOT NULL,
                dibaca_pada   TEXT,
                FOREIGN KEY (barang_id) REFERENCES barang (id) ON DELETE CASCADE
            )
            """
        )

    k.execute(
        "CREATE INDEX IF NOT EXISTS idx_notifikasi_status "
        "ON notifikasi (status_baca, dibuat_pada)"
    )
    k.execute(
        "CREATE INDEX IF NOT EXISTS idx_notifikasi_jenis ON notifikasi (jenis)"
    )
    k.execute(
        "CREATE INDEX IF NOT EXISTS idx_notifikasi_barang ON notifikasi (barang_id)"
    )


# Urutan migrasi (nama tercatat di schema_migrations -> fungsi DDL).
MIGRASI = [
    ("0001_skema_awal", _m0001_skema_awal),
    ("0002_kolom_user_id_transaksi", _m0002_kolom_user_id_transaksi),
    ("0003_kolom_stok_minimum_barang", _m0003_kolom_stok_minimum_barang),
    ("0004_tabel_notifikasi", _m0004_tabel_notifikasi),
]


def jalankan_migrasi(k):
    """Menjalankan seluruh migrasi yang belum diterapkan pada database.

    Setiap migrasi dicatat pada tabel schema_migrations agar hanya berjalan
    sekali; migrasi yang sudah tercatat dilewati. Fungsi tetap idempoten
    sehingga aman terhadap database lama maupun baru.
    """
    dialect = k.dialect

    k.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            nama           TEXT NOT NULL PRIMARY KEY,
            dijalankan_pada TEXT NOT NULL
        )
        """
    )
    k.commit()

    tercatat = {
        baris["nama"]
        for baris in k.execute("SELECT nama FROM schema_migrations").fetchall()
    }

    for nama, fungsi in MIGRASI:
        if nama in tercatat:
            continue
        fungsi(k, dialect)
        k.execute(
            "INSERT INTO schema_migrations (nama, dijalankan_pada) VALUES (?, ?)",
            (nama, _waktu_sekarang()),
        )
        k.commit()
        logger.info("Migrasi %s selesai dijalankan (%s).", nama, dialect)


# ======================================================================
# Data awal (akun aplikasi; data contoh hanya untuk lingkungan dev)
# ======================================================================
def isi_data_awal(k):
    """Mengisi data awal non-destruktif (hanya saat tabel masih kosong).

    - Akun admin & staff : selalu dibuat bila tabel pengguna kosong (wajib
      agar sistem dapat diakses pertama kali). Password disimpan sebagai
      HASH, bukan teks asli, dan berasal dari environment variables.
    - Data contoh inventaris (8 barang + 5 transaksi warisan proyek ETS):
      hanya untuk database SQLite (dev/uji) atau bila SEED_DATA=1 diset
      eksplisit. PostgreSQL produksi bebas data dummy secara bawaan.
    """
    from .config import Config
    from werkzeug.security import generate_password_hash

    dialect = k.dialect

    # ---- 1. Data contoh inventaris -----
    mode_seed = (os.environ.get("SEED_DATA") or "").strip().lower()
    if mode_seed in ("1", "true", "yes", "ya"):
        seed_contoh = True
    elif mode_seed in ("0", "false", "no", "tidak"):
        seed_contoh = False
    else:
        # Tidak diset: SQLite (dev/uji) memakai data contoh; PostgreSQL
        # (produksi) tidak.
        seed_contoh = dialect == DIALECT_SQLITE

    if seed_contoh and k.execute("SELECT COUNT(*) FROM barang").fetchone()[0] == 0:
        data_barang_contoh = [
            ("INV-001", "Laptop Lenovo ThinkPad", "Laptop & Komputer", "Etalase Depan", 8, "Baik", "2025-01-10"),
            ("INV-002", "Printer Epson L3210", "Printer & Kamera", "Ruang Display", 3, "Rusak Ringan", "2025-01-12"),
            ("INV-003", "Mouse Wireless Logitech", "Laptop & Komputer", "Rak Aksesori", 20, "Baik", "2025-01-15"),
            ("INV-004", "Earphone TWS", "Audio", "Rak Aksesori", 15, "Baik", "2025-01-18"),
            ("INV-005", "Speaker Bluetooth JBL", "Audio", "Etalase Depan", 4, "Baik", "2025-01-20"),
            ("INV-006", "Proyektor Epson EB-X51", "TV & Hiburan", "Gudang Belakang", 2, "Rusak Berat", "2025-02-01"),
            ("INV-007", "Router WiFi TP-Link", "Jaringan", "Rak Aksesori", 6, "Baik", "2025-02-05"),
            ("INV-008", "Kabel Data USB-C", "Aksesori Ponsel", "Rak Aksesori", 25, "Baik", "2025-02-08"),
        ]
        k.executemany(
            """
            INSERT INTO barang
                (kode_barang, nama_barang, kategori, lokasi, jumlah_stok, kondisi, tanggal_pencatatan)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            data_barang_contoh,
        )

        data_transaksi_contoh = [
            (1, "masuk", 10, "2025-01-15", "Stok awal dari supplier"),
            (3, "masuk", 5, "2025-02-01", "Restock mouse dari distributor"),
            (8, "masuk", 40, "2025-02-10", "Restock kabel data bulanan"),
            (8, "keluar", 15, "2025-03-05", "Terjual eceran ke pelanggan"),
            (1, "keluar", 2, "2025-03-12", "Terjual ke pelanggan"),
        ]
        k.executemany(
            """
            INSERT INTO transaksi (barang_id, jenis, jumlah, tanggal, keterangan)
            VALUES (?, ?, ?, ?, ?)
            """,
            data_transaksi_contoh,
        )

    # ---- 2. Akun awal admin & staff ----
    if k.execute("SELECT COUNT(*) FROM pengguna").fetchone()[0] == 0:
        waktu_sekarang = _waktu_sekarang()

        k.executemany(
            """
            INSERT INTO pengguna (username, nama_lengkap, email, password_hash, role, aktif, dibuat_pada)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            [
                (
                    Config.ADMIN_USERNAME,
                    Config.ADMIN_NAMA,
                    None,
                    generate_password_hash(Config.ADMIN_PASSWORD),
                    "admin",
                    waktu_sekarang,
                ),
                (
                    Config.STAFF_USERNAME,
                    Config.STAFF_NAMA,
                    None,
                    generate_password_hash(Config.STAFF_PASSWORD),
                    "staff",
                    waktu_sekarang,
                ),
            ],
        )


def executemany_helper(k, sql, barisan):
    """Pembantu INSERT banyak baris (menyatukan antarmuka kedua dialect)."""
    k.executemany(sql, barisan)
