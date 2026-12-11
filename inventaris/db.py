import logging
import os
import sqlite3
import threading

from flask import current_app, g

# psycopg2 hanya wajib bila DATABASE_URL PostgreSQL dipakai; aplikasi tetap
# bisa berjalan (dev/uji SQLite) pada environment tanpa psycopg2.
try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from psycopg2.pool import ThreadedConnectionPool

    PSYCOPG2_TERSEDIA = True
except ImportError:  # pragma: no cover - dijalankan hanya tanpa psycopg2
    psycopg2 = None
    RealDictCursor = None
    ThreadedConnectionPool = None
    PSYCOPG2_TERSEDIA = False

logger = logging.getLogger("inventaris.db")

DIALECT_SQLITE = "sqlite"
DIALECT_POSTGRESQL = "postgresql"

# 
# Pool koneksi PostgreSQL (satu pool per proses, dipakai bersama request)
# 
_pool = None
_pool_kunci = None
_pool_kunci_lock = threading.Lock()


def _dapatkan_pool(url, config):
    """Membuat/mengembalikan ThreadedConnectionPool untuk URL PostgreSQL.

    Pool dibuat ulang secara otomatis bila konfigurasi kunci berubah
    (terjadi pada lingkungan uji yang memakai database berbeda per uji).
    """
    global _pool, _pool_kunci

    kunci = (
        url,
        config.get("DB_SSLMODE", "require"),
        config.get("DB_CONNECT_TIMEOUT", 10),
        config.get("DB_POOL_MIN", 1),
        config.get("DB_POOL_MAX", 8),
    )

    if _pool is not None and _pool_kunci == kunci:
        return _pool

    with _pool_kunci_lock:
        if _pool is not None and _pool_kunci == kunci:
            return _pool
        if _pool is not None:
            # Konfigurasi berubah (mis. database uji baru): tutup pool lama.
            try:
                _pool.closeall()
            except Exception:  # pragma: no cover
                pass

        _pool = ThreadedConnectionPool(
            minconn=config.get("DB_POOL_MIN", 1),
            maxconn=config.get("DB_POOL_MAX", 8),
            dsn=url,
            sslmode=config.get("DB_SSLMODE", "require"),
            connect_timeout=config.get("DB_CONNECT_TIMEOUT", 10),
            application_name="inventaris-barang",
        )
        _pool_kunci = kunci
        return _pool


def _kembalikan_ke_pool(koneksi):
    """Mengembalikan koneksi psycopg2 ke pool dengan status bersih."""
    try:
        # Buang transaksi yang belum di-commit agar pool tidak membawa
        # status "aborted transaction" ke request berikutnya.
        if not koneksi.closed:
            koneksi.rollback()
    except Exception:  # pragma: no cover
        pass
    try:
        _pool.putconn(koneksi)
    except Exception:  # pragma: no cover
        try:
            koneksi.close()
        except Exception:
            pass


# 
# Pembungkus baris hasil query PostgreSQL
# 
class Baris:


    __slots__ = ("_data", "_urutan")

    def __init__(self, data):
        self._data = dict(data)
        self._urutan = list(self._data.keys())

    def __getitem__(self, kunci):
        if isinstance(kunci, bool):
            raise KeyError("Indeks boolean tidak valid.")
        if isinstance(kunci, int):
            return self._data[self._urutan[kunci]]
        return self._data[kunci]

    def __contains__(self, kunci):
        return kunci in self._data

    def __iter__(self):
        return iter(self._urutan)

    def __len__(self):
        return len(self._data)

    def __repr__(self):  # pragma: no cover - hanya untuk debugging
        return f"Baris({self._data!r})"

    def keys(self):
        return list(self._urutan)

    def get(self, kunci, default=None):
        return self._data.get(kunci, default)


class KursorDB:
    """Kursor hasil execute yang menyatukan perilaku SQLite & PostgreSQL."""

    def __init__(self, kursor, dialect):
        self._kursor = kursor
        self._dialect = dialect

    def fetchone(self):
        baris = self._kursor.fetchone()
        if baris is None:
            return None
        if self._dialect == DIALECT_POSTGRESQL:
            return Baris(baris)
        return baris  # sqlite3.Row asli

    def fetchall(self):
        barisan = self._kursor.fetchall() or []
        if self._dialect == DIALECT_POSTGRESQL:
            return [Baris(b) for b in barisan]
        return list(barisan)

    @property
    def rowcount(self):
        return self._kursor.rowcount

    @property
    def lastrowid(self):
        return getattr(self._kursor, "lastrowid", None)


# 
# Koneksi terpadu
# 
class KoneksiDB:
    """Pembungkus koneksi SQLite/PostgreSQL dengan antarmuka yang sama."""

    def __init__(self, koneksi, dialect):
        self._koneksi = koneksi
        self._dialect = dialect

    @property
    def dialect(self):
        return self._dialect

    @property
    def koneksi_asli(self):
        """Koneksi mentah (sqlite3.Connection / psycopg2.connection)."""
        return self._koneksi

    def execute(self, sql, parameter=()):
        """Menjalankan SQL dengan placeholder '?' yang dikonversi otomatis."""
        if self._dialect == DIALECT_POSTGRESQL:
            sql = sql.replace("?", "%s")
            # SQLite LIKE tidak peka huruf besar/kecil (ASCII); PostgreSQL
            # LIKE peka. ILIKE menjaga perilaku pencarian tetap konsisten.
            sql = sql.replace(" LIKE ", " ILIKE ")
            # psycopg2.Connection tidak punya execute() langsung (berbeda
            # dengan sqlite3.Connection) -> selalu lewat cursor; baris hasil
            # dibuat dict-like (RealDictCursor) agar terbaca per nama kolom.
            kursor = self._koneksi.cursor(cursor_factory=RealDictCursor)
            kursor.execute(sql, parameter)
            return KursorDB(kursor, self._dialect)
        return KursorDB(self._koneksi.execute(sql, parameter), self._dialect)

    def executemany(self, sql, daftar_parameter):
        """Menjalankan SQL yang sama untuk banyak baris sekaligus."""
        if self._dialect == DIALECT_POSTGRESQL:
            sql = sql.replace("?", "%s")
            kursor = self._koneksi.cursor()
            kursor.executemany(sql, daftar_parameter)
        else:
            self._koneksi.executemany(sql, daftar_parameter)
        return None

    def commit(self):
        self._koneksi.commit()

    def rollback(self):
        self._koneksi.rollback()

    def close(self):
        """Menutup koneksi sepenuhnya (dipakai init_db/skrip maintenance)."""
        try:
            self._koneksi.close()
        except Exception:  # pragma: no cover
            pass

    def lepas(self):
        
        if self._dialect == DIALECT_SQLITE:
            self.close()
        else:
            _kembalikan_ke_pool(self._koneksi)


def get_db():
    
    if "database" not in g:
        url = current_app.config.get("DATABASE_URL") or ""
        if url:
            if not PSYCOPG2_TERSEDIA:  # pragma: no cover
                raise RuntimeError(
                    "DATABASE_URL PostgreSQL diatur tetapi driver psycopg2 "
                    "belum terpasang. Jalankan: pip install psycopg2-binary"
                )
            pool = _dapatkan_pool(url, current_app.config)
            koneksi = pool.getconn()
            if koneksi.closed:
                # Koneksi di pool sudah mati (mis. restart DB): buang lalu
                # ambil koneksi segar sekali lagi.
                try:
                    pool.putconn(koneksi, close=True)
                except Exception:  # pragma: no cover
                    pass
                koneksi = pool.getconn()
            g.database = KoneksiDB(koneksi, DIALECT_POSTGRESQL)
        else:
            koneksi = sqlite3.connect(
                current_app.config["DATABASE_PATH"], timeout=30
            )
            koneksi.row_factory = sqlite3.Row
            koneksi.execute("PRAGMA foreign_keys = ON")
            g.database = KoneksiDB(koneksi, DIALECT_SQLITE)
    return g.database


def close_db(_eksepsi=None):
    """Melepas koneksi database di akhir request (dipanggil Flask otomatis)."""
    koneksi = g.pop("database", None)
    if koneksi is not None:
        koneksi.lepas()


def query_satu(sql, parameter=()):
    """Menjalankan SELECT dan mengembalikan satu baris (Row/Baris) atau None."""
    return get_db().execute(sql, parameter).fetchone()


def query_banyak(sql, parameter=()):
    """Menjalankan SELECT dan mengembalikan list baris."""
    return get_db().execute(sql, parameter).fetchall()


def dialect_aktif():
    
    try:
        return get_db().dialect
    except RuntimeError:
        url = (os.environ.get("DATABASE_URL") or "").strip()
        return DIALECT_POSTGRESQL if url else DIALECT_SQLITE


def uji_koneksi():
    # Menguji koneksi database aktif (dipakai endpoint /health).

    # :returns: tuple (berhasil: bool, pesan_error: str | None).
    
    try:
        query_satu("SELECT 1")
        return True, None
    except Exception as eksepsi:
        return False, str(eksepsi)


# 
# Inisialisasi skema + data awal
# 
def init_db(db_path=None, database_url=None):
   
    from .config import Config
    from .migrasi import isi_data_awal, jalankan_migrasi

    if db_path is not None:
        # Mode eksplisit SQLite (dipakai pengujian migrasi database lama).
        koneksi = sqlite3.connect(str(db_path), timeout=30)
        koneksi.row_factory = sqlite3.Row
        koneksi.execute("PRAGMA foreign_keys = ON")
        kerangka = KoneksiDB(koneksi, DIALECT_SQLITE)
    else:
        url = database_url if database_url is not None else Config.DATABASE_URL
        if url:
            if not PSYCOPG2_TERSEDIA:  # pragma: no cover
                raise RuntimeError(
                    "DATABASE_URL PostgreSQL diatur tetapi driver psycopg2 "
                    "belum terpasang. Jalankan: pip install psycopg2-binary"
                )
            koneksi = psycopg2.connect(
                dsn=url,
                sslmode=Config.DB_SSLMODE,
                connect_timeout=Config.DB_CONNECT_TIMEOUT,
                application_name="inventaris-barang-init",
            )
            kerangka = KoneksiDB(koneksi, DIALECT_POSTGRESQL)
        else:
            koneksi = sqlite3.connect(Config.DATABASE_PATH, timeout=30)
            koneksi.row_factory = sqlite3.Row
            koneksi.execute("PRAGMA foreign_keys = ON")
            kerangka = KoneksiDB(koneksi, DIALECT_SQLITE)

    try:
        jalankan_migrasi(kerangka)
        isi_data_awal(kerangka)
        kerangka.commit()
    except Exception:
        kerangka.rollback()
        raise
    finally:
        kerangka.close()

    return kerangka.dialect
