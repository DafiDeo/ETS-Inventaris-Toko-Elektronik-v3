"""Pengujian terhadap PostgreSQL SUNGGUHAN (embedded via pgserver).

Pengujian di file ini menjalankan aplikasi langsung di atas PostgreSQL untuk
memastikan kompatibilitas penuh sebelum di-deploy ke Supabase:
- pembuatan skema & migrasi terlacak (schema_migrations),
- idempotensi migrasi,
- CRUD/transaksi/notifikasi lewat REST API di atas PostgreSQL,
- perilaku pencarian ILIKE (huruf besar/kecil konsisten dengan SQLite),
- integritas foreign key,
- endpoint health check,
- migrasi data SQLite lama -> PostgreSQL (scripts/migrasi_sqlite_ke_postgres).

Seluruh uji otomatis DILEWATI (skip) bila pgserver/psycopg2 tidak terpasang,
sehingga suite pengujian biasa tetap berjalan pada lingkungan tanpa PostgreSQL.
"""

import sqlite3 as modul_sqlite
import uuid
from urllib.parse import urlsplit, urlunsplit

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg2 = pytest.importorskip("psycopg2")


# 
# Perangkat uji PostgreSQL
# 
@pytest.fixture(scope="module")
def server_postgres(tmp_path_factory):
    """Menjalankan satu server PostgreSQL embedded untuk seluruh modul uji."""
    folder_data = tmp_path_factory.mktemp("pgdata")
    with pgserver.get_server(str(folder_data)) as server:
        yield server


def _url_database(uri_dasar, nama_db):
    """Mengganti nama database pada URI koneksi."""
    bagian = urlsplit(uri_dasar)
    return urlunsplit((bagian.scheme, bagian.netloc, "/" + nama_db, bagian.query, ""))


@pytest.fixture()
def url_postgres(server_postgres):
    """Database PostgreSQL baru yang bersih untuk setiap fungsi uji."""
    uri_dasar = server_postgres.get_uri()
    nama_db = f"uji_inventaris_{uuid.uuid4().hex[:10]}"

    koneksi_admin = psycopg2.connect(uri_dasar)
    koneksi_admin.autocommit = True
    koneksi_admin.cursor().execute(f'CREATE DATABASE "{nama_db}"')
    koneksi_admin.close()

    yield _url_database(uri_dasar, nama_db)

    koneksi_admin = psycopg2.connect(uri_dasar)
    koneksi_admin.autocommit = True
    kursor = koneksi_admin.cursor()
    kursor.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE datname = %s AND pid <> pg_backend_pid()",
        (nama_db,),
    )
    kursor.execute(f'DROP DATABASE IF EXISTS "{nama_db}"')
    koneksi_admin.close()


@pytest.fixture()
def app_pg(url_postgres):
    """Aplikasi Flask berjalan di atas database PostgreSQL bersih."""
    from inventaris import create_app
    from inventaris.config import Config

    class KonfigUjiPg(Config):
        TESTING = True
        WTF_CSRF_ENABLED = False
        DATABASE_URL = url_postgres
        DB_SSLMODE = "disable"  # server lokal tanpa TLS
        SERVER_NAME = "localhost"

    aplikasi = create_app(KonfigUjiPg)
    yield aplikasi


@pytest.fixture()
def klien_pg(app_pg):
    return app_pg.test_client()


def _login_api(klien, username="admin", password="admin123"):
    return klien.post("/api/v1/auth/login", json={"username": username, "password": password})


@pytest.fixture()
def api_pg(klien_pg):
    hasil = _login_api(klien_pg)
    assert hasil.status_code == 200
    return klien_pg


# 
# Skema, migrasi, dan data awal
# 
def test_skema_dan_migrasi_postgres(app_pg, url_postgres):
    """Seluruh tabel terbentuk; migrasi tercatat; data dummy TIDAK diisi di PG."""
    koneksi = psycopg2.connect(url_postgres)
    kursor = koneksi.cursor()
    kursor.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
    )
    tabel = {baris[0] for baris in kursor.fetchall()}
    koneksi.close()

    assert {"pengguna", "barang", "transaksi", "notifikasi", "schema_migrations"} <= tabel

    # Produksi PostgreSQL bebas data dummy: tabel barang kosong, akun awal dibuat
    koneksi = psycopg2.connect(url_postgres)
    kursor = koneksi.cursor()
    kursor.execute("SELECT COUNT(*) FROM barang")
    assert kursor.fetchone()[0] == 0
    kursor.execute("SELECT COUNT(*) FROM pengguna WHERE username = 'admin'")
    assert kursor.fetchone()[0] == 1
    kursor.execute("SELECT COUNT(*) FROM schema_migrations")
    assert kursor.fetchone()[0] == 4
    koneksi.close()


def test_migrasi_idempoten_dan_database_lama(app_pg, url_postgres):
    """init_db dijalankan ulang tetap aman; skema lama otomatis ditambah kolom."""
    from inventaris.db import init_db

    # Jalankan ulang init_db pada database yang sudah ada -> tidak error
    init_db(database_url=url_postgres)

    koneksi = psycopg2.connect(url_postgres)
    kursor = koneksi.cursor()
    kursor.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'barang'"
    )
    kolom_barang = {baris[0] for baris in kursor.fetchall()}
    kursor.execute("SELECT COUNT(*) FROM schema_migrations")
    jumlah_migrasi = kursor.fetchone()[0]
    koneksi.close()

    assert "stok_minimum" in kolom_barang
    assert jumlah_migrasi == 4


def test_foreign_key_ditegakkan_postgres(url_postgres):
    """FK transaksi.barang_id ditegakkan PostgreSQL (bukan hanya pragma)."""
    from inventaris.db import init_db

    init_db(database_url=url_postgres)

    koneksi = psycopg2.connect(url_postgres)
    kursor = koneksi.cursor()
    with pytest.raises(psycopg2.errors.IntegrityError):
        kursor.execute(
            "INSERT INTO transaksi (barang_id, jenis, jumlah, tanggal) "
            "VALUES (9999, 'masuk', 1, '2026-01-01')"
        )
    koneksi.rollback()
    koneksi.close()


# 
# CRUD, transaksi, notifikasi, pencarian di atas PostgreSQL
# 
def test_crud_barang_dan_pencarian_ilike(api_pg):
    """CRUD barang via REST API di PostgreSQL + pencarian tidak peka huruf."""
    hasil = api_pg.post(
        "/api/v1/barang",
        json={
            "kode_barang": "PG-001",
            "nama_barang": "Kursi Lipat Besi",
            "kategori": "Perabot Kantor",
            "lokasi": "Gudang Utama",
            "jumlah_stok": 30,
            "kondisi": "Baik",
            "stok_minimum": 6,
        },
    )
    assert hasil.status_code == 201
    data = hasil.get_json()["data"]
    assert data["stok_minimum"] == 6
    assert data["status_stok"] == "aman"

    # Pencarian huruf kecil menemukan nama berhuruf besar (ILIKE, seperti SQLite)
    for kata_kunci in ("kursi", "KURSI", "Kursi"):
        hasil = api_pg.get(f"/api/v1/barang?q={kata_kunci}")
        assert hasil.get_json()["meta"]["total"] == 1

    # Edit dan hapus
    hasil = api_pg.put(
        "/api/v1/barang/1",
        json={
            "kode_barang": "PG-001",
            "nama_barang": "Kursi Lipat Besi",
            "kategori": "Perabot Kantor",
            "lokasi": "Ruang Kelas A",
            "jumlah_stok": 4,
            "kondisi": "Baik",
        },
    )
    assert hasil.status_code == 200
    assert hasil.get_json()["data"]["status_stok"] == "menipis"

    hasil = api_pg.get("/api/v1/barang/1")
    assert hasil.get_json()["data"]["jumlah_stok"] == 4


def test_transaksi_notifikasi_dan_konsistensi_stok(api_pg):
    """Transaksi di PostgreSQL: stok atomik + notifikasi otomatis + status baca."""
    api_pg.post(
        "/api/v1/barang",
        json={
            "kode_barang": "PG-002",
            "nama_barang": "Tinta Printer",
            "kategori": "ATK",
            "lokasi": "Gudang Utama",
            "jumlah_stok": 10,
            "kondisi": "Baik",
            "stok_minimum": 4,
        },
    )

    hasil = api_pg.get("/api/v1/barang?q=PG-002")
    id_barang = hasil.get_json()["data"][0]["id"]

    # Keluar 7 -> sisa 3 (< minimum 4) -> notifikasi menipis dibuat otomatis
    hasil = api_pg.post(
        "/api/v1/transaksi",
        json={"barang_id": id_barang, "jenis": "keluar", "jumlah": 7, "keterangan": "uji PG"},
    )
    assert hasil.status_code == 201
    assert hasil.get_json()["stok_terbaru"] == 3

    hasil = api_pg.get("/api/v1/notifikasi?kategori=stok_menipis&status=belum")
    isi = hasil.get_json()
    assert isi["meta"]["total"] == 1
    notif = isi["data"][0]
    assert notif["kode_barang"] == "PG-002"
    assert notif["status_baca"] is False

    # Tandai dibaca lewat API
    hasil = api_pg.post(f"/api/v1/notifikasi/{notif['id']}/tandai-dibaca")
    assert hasil.status_code == 200
    hasil = api_pg.get("/api/v1/notifikasi?status=belum")
    assert hasil.get_json()["meta"]["total"] == 0

    # Transaksi keluar melebihi stok ditolak, stok tidak berubah (atomik)
    hasil = api_pg.post(
        "/api/v1/transaksi",
        json={"barang_id": id_barang, "jenis": "keluar", "jumlah": 999},
    )
    assert hasil.status_code == 409
    hasil = api_pg.get("/api/v1/barang/1")
    assert hasil.get_json()["data"]["jumlah_stok"] == 3


def test_hapus_barang_menghapus_notifikasi_postgres(api_pg):
    """ON DELETE CASCADE bekerja di PostgreSQL: notifikasi ikut terhapus."""
    hasil = api_pg.post(
        "/api/v1/barang",
        json={
            "kode_barang": "PG-003",
            "nama_barang": "Proyektor Mini",
            "kategori": "Elektronik",
            "lokasi": "Ruang Kelas B",
            "jumlah_stok": 0,
            "kondisi": "Baik",
        },
    )
    assert hasil.status_code == 201

    hasil = api_pg.get("/api/v1/notifikasi?kategori=stok_habis")
    assert hasil.get_json()["meta"]["total"] == 1

    api_pg.delete("/api/v1/barang/1")
    hasil = api_pg.get("/api/v1/notifikasi")
    assert hasil.get_json()["meta"]["total"] == 0


def test_health_check_postgres(klien_pg):
    """Endpoint /health melaporkan keterhubungan PostgreSQL."""
    hasil = klien_pg.get("/health")
    assert hasil.status_code == 200
    isi = hasil.get_json()
    assert isi["status"] == "ok"
    assert isi["database"] == "terhubung"


# 
# Migrasi data SQLite lama -> PostgreSQL
# 
def _buat_sqlite_lama(path_file):
    """Membuat database SQLite lama (skema ETS + pengguna) berisi data uji."""
    koneksi = modul_sqlite.connect(path_file)
    koneksi.executescript(
        """
        CREATE TABLE pengguna (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            username       TEXT    NOT NULL UNIQUE,
            nama_lengkap   TEXT    NOT NULL,
            email          TEXT,
            password_hash  TEXT    NOT NULL,
            role           TEXT    NOT NULL CHECK (role IN ('admin', 'staff')),
            aktif          INTEGER NOT NULL DEFAULT 1,
            dibuat_pada    TEXT    NOT NULL
        );
        CREATE TABLE barang (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            kode_barang        TEXT    NOT NULL UNIQUE,
            nama_barang        TEXT    NOT NULL,
            kategori           TEXT    NOT NULL,
            lokasi             TEXT    NOT NULL,
            jumlah_stok        INTEGER NOT NULL DEFAULT 0,
            kondisi            TEXT    NOT NULL,
            tanggal_pencatatan TEXT    NOT NULL
        );
        CREATE TABLE transaksi (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            barang_id  INTEGER NOT NULL,
            jenis      TEXT    NOT NULL,
            jumlah     INTEGER NOT NULL,
            tanggal    TEXT    NOT NULL,
            keterangan TEXT,
            user_id    INTEGER REFERENCES pengguna (id),
            FOREIGN KEY (barang_id) REFERENCES barang (id)
        );
        INSERT INTO pengguna (username, nama_lengkap, email, password_hash, role, aktif, dibuat_pada)
        VALUES ('penggunalama', 'Petugas Lama', NULL, 'scrypt:hashlama', 'staff', 1, '2025-06-01 08:00:00');
        INSERT INTO barang (kode_barang, nama_barang, kategori, lokasi, jumlah_stok, kondisi, tanggal_pencatatan)
        VALUES
            ('LAMA-1', 'Laptop Lama', 'Elektronik', 'Gudang', 7, 'Baik', '2025-01-01'),
            ('LAMA-2', 'Meja Lama', 'Perabot', 'Gudang', 12, 'Rusak Ringan', '2025-01-02'),
            ('LAMA-3', 'Kursi Lama', 'Perabot', 'Kelas', 3, 'Baik', '2025-01-03');
        INSERT INTO transaksi (barang_id, jenis, jumlah, tanggal, keterangan, user_id)
        VALUES (1, 'masuk', 7, '2025-01-01', 'stok awal', 1);
        """
    )
    koneksi.commit()
    koneksi.close()


def test_migrasi_data_sqlite_ke_postgres(app_pg, url_postgres, tmp_path):
    """Skrip migrasi data: seluruh data SQLite pindah dengan ID terjaga."""
    from scripts.migrasi_sqlite_ke_postgres import migrasikan

    file_sqlite = str(tmp_path / "lama.db")
    _buat_sqlite_lama(file_sqlite)

    laporan = migrasikan(file_sqlite=file_sqlite, database_url=url_postgres)
    assert laporan["berhasil"], laporan.get("pesan")
    assert laporan["sumber"]["barang"] == 3
    assert laporan["target"]["barang"] == 3
    assert laporan["target"]["pengguna"] == 1
    assert laporan["target"]["transaksi"] == 1

    koneksi = psycopg2.connect(url_postgres)
    kursor = koneksi.cursor()
    # ID terjaga + stok_minimum terisi nilai default skema (database lama tidak punya kolom itu)
    kursor.execute("SELECT id, kode_barang, jumlah_stok, stok_minimum FROM barang ORDER BY id")
    barisan = kursor.fetchall()
    assert barisan == [
        (1, "LAMA-1", 7, 5),
        (2, "LAMA-2", 12, 5),
        (3, "LAMA-3", 3, 5),
    ]
    # Foreign key transaksi.user_id tetap menunjuk pengguna yang benar
    kursor.execute(
        "SELECT p.username FROM transaksi t JOIN pengguna p ON t.user_id = p.id"
    )
    assert kursor.fetchone()[0] == "penggunalama"

    # Sequence disesuaikan: ID baru tidak bentrok dengan data lama
    kursor.execute(
        "INSERT INTO barang (kode_barang, nama_barang, kategori, lokasi, jumlah_stok, kondisi, tanggal_pencatatan) "
        "VALUES ('BARU-1', 'Barang Setelah Migrasi', 'Umum', 'Gudang', 5, 'Baik', '2026-01-01') "
        "RETURNING id"
    )
    id_baru = kursor.fetchone()[0]
    assert id_baru == 4
    koneksi.rollback()
    koneksi.close()


def test_migrasi_data_hanya_uji_tidak_menulis(url_postgres, tmp_path):
    """Mode --hanya-uji (dry-run) tidak mengubah isi database target."""
    from scripts.migrasi_sqlite_ke_postgres import migrasikan

    file_sqlite = str(tmp_path / "lama.db")
    _buat_sqlite_lama(file_sqlite)

    laporan = migrasikan(file_sqlite=file_sqlite, database_url=url_postgres, hanya_uji=True)
    assert laporan["berhasil"]

    koneksi = psycopg2.connect(url_postgres)
    kursor = koneksi.cursor()
    kursor.execute("SELECT COUNT(*) FROM barang")
    assert kursor.fetchone()[0] == 0  # tetap kosong (data contoh tidak diisi di PG)
    koneksi.close()
