"""Skrip migrasi DATA dari SQLite lama ke PostgreSQL (Supabase).

Memindahkan seluruh data (pengguna, barang, transaksi, dan notifikasi bila
ada) dari database SQLite lama ke database PostgreSQL yang dituju tanpa
kehilangan data dan tanpa mengubah ID. Skema target dibuat otomatis lewat
sistem migrasi aplikasi (inventaris/migrasi.py) sebelum data disalin.

Cara pakai (dari folder proyek):
    # Contoh: migrasi ke Supabase (kredensial TIDAK ditulis di kode)
    python -m scripts.migrasi_sqlite_ke_postgres \
        --file-sqlite inventaris.db \
        --database-url "postgresql://postgres:<PASSWORD>@db.<REF>.supabase.co:5432/postgres"

    # Tanpa opsi: file-sqlite = INVENTARIS_DB (default inventaris.db),
    #             database-url = DATABASE_URL pada environment/.env
    python -m scripts.migrasi_sqlite_ke_postgres --hanya-uji   # cek dulu (dry-run)

Perilaku:
1. Validasi DATABASE_URL (wajib PostgreSQL) dan keberadaan file SQLite.
2. Menyiapkan skema target (jalankan seluruh migrasi terlacak).
3. Menghapus data lama pada tabel target (agar hasil migrasi bersih dan
   konsisten), lalu menyalin pengguna -> barang -> transaksi -> notifikasi
   dengan urutan yang menjaga integritas foreign key. ID baris DIPERTAHANKAN.
4. Menyesuaikan ulang sequence PostgreSQL (setval) agar ID baru tidak bentrok.
5. Memverifikasi jumlah baris sumber vs target per tabel; keluar dengan
   status gagal bila tidak cocok.

Opsi:
- --hanya-uji    : hanya menampilkan statistik sumber/target tanpa menulis.
- --tanpa-hapus  : TIDAK menghapus data target yang sudah ada (mode gabung;
                   baris dengan ID kembar akan ditolak PostgreSQL).
- --lanjut       : tanpa pertanyaan konfirmasi (untuk CI/skrip otomatis).

Catatan keamanan: password akun tetap dalam bentuk hash dan URL database
dikirim lewat CLI/env, tidak pernah disimpan di source code.
"""

import argparse
import sqlite3
import sys

from inventaris.config import Config
from inventaris.db import PSYCOPG2_TERSEDIA

# Urutan penyalinan menjaga integritas foreign key
TABEL_URUTAN = [
    # (tabel, kolom-kolom yang disalin bila tersedia di SQLite sumber)
    ("pengguna", ["id", "username", "nama_lengkap", "email", "password_hash",
                  "role", "aktif", "dibuat_pada"]),
    ("barang", ["id", "kode_barang", "nama_barang", "kategori", "lokasi",
                "jumlah_stok", "kondisi", "tanggal_pencatatan", "stok_minimum"]),
    ("transaksi", ["id", "barang_id", "jenis", "jumlah", "tanggal",
                   "keterangan", "user_id"]),
    ("notifikasi", ["id", "jenis", "barang_id", "kode_barang", "nama_barang",
                    "pesan", "stok", "stok_minimum", "status_baca",
                    "dibuat_pada", "dibaca_pada"]),
]


def kolom_sqlite(koneksi_sqlite, tabel):
    """Kumpulan nama kolom tabel pada SQLite lama."""
    return {baris[1] for baris in koneksi_sqlite.execute(
        f"PRAGMA table_info({tabel})"
    ).fetchall()}


def hitung_sumber(koneksi_sqlite):
    """Statistik data sumber (SQLite) per tabel, None bila tabel tidak ada."""
    hasil = {}
    for tabel, _kolom in TABEL_URUTAN:
        tabel_ada = koneksi_sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (tabel,),
        ).fetchone()
        if tabel_ada:
            hasil[tabel] = koneksi_sqlite.execute(
                f"SELECT COUNT(*) FROM {tabel}"
            ).fetchone()[0]
        else:
            hasil[tabel] = None
    return hasil


def migrasikan(file_sqlite, database_url=None, hanya_uji=False, tanpa_hapus=False):
    """Menjalankan migrasi data SQLite -> PostgreSQL.

    :returns: dict laporan {"berhasil", "sumber", "target", "pesan"}.
    """
    if not PSYCOPG2_TERSEDIA:
        return {
            "berhasil": False,
            "pesan": "Driver psycopg2 belum terpasang. Jalankan: pip install psycopg2-binary",
        }

    url = database_url if database_url is not None else Config.DATABASE_URL
    if not url:
        return {
            "berhasil": False,
            "pesan": (
                "DATABASE_URL belum diatur. Berikan lewat --database-url atau "
                "environment variable DATABASE_URL (URL PostgreSQL/Supabase)."
            ),
        }
    if not url.startswith("postgresql://"):
        return {
            "berhasil": False,
            "pesan": "DATABASE_URL harus URL PostgreSQL (diawali postgresql://).",
        }

    try:
        koneksi_sqlite = sqlite3.connect(f"file:{file_sqlite}?mode=ro", uri=True)
    except sqlite3.Error as eksepsi:
        return {"berhasil": False, "pesan": f"File SQLite tidak dapat dibuka: {eksepsi}"}

    statistik_sumber = hitung_sumber(koneksi_sqlite)
    if statistik_sumber["barang"] is None:
        koneksi_sqlite.close()
        return {
            "berhasil": False,
            "pesan": f"File '{file_sqlite}' bukan database inventaris (tabel barang tidak ada).",
        }

    import psycopg2

    try:
        koneksi_pg = psycopg2.connect(
            dsn=url,
            sslmode=Config.DB_SSLMODE,
            connect_timeout=Config.DB_CONNECT_TIMEOUT,
            application_name="inventaris-barang-migrasi",
        )
    except Exception as eksepsi:
        koneksi_sqlite.close()
        return {"berhasil": False, "pesan": f"Gagal terhubung PostgreSQL: {eksepsi}"}

    laporan = {"berhasil": True, "sumber": statistik_sumber, "target": {}}

    try:
        kursor_pg = koneksi_pg.cursor()

        # 1. Siapkan skema target lewat sistem migrasi aplikasi (terlacak).
        from inventaris.db import KoneksiDB
        from inventaris.migrasi import isi_data_awal, jalankan_migrasi

        kerangka = KoneksiDB(koneksi_pg, "postgresql")
        jalankan_migrasi(kerangka)
        isi_data_awal(kerangka)  # akun awal bila tabel pengguna masih kosong
        kerangka.commit()

        if hanya_uji:
            for tabel, _kolom in TABEL_URUTAN:
                kursor_pg.execute(f"SELECT COUNT(*) FROM {tabel}")
                laporan["target"][tabel] = kursor_pg.fetchone()[0]
            koneksi_pg.rollback()
            laporan["pesan"] = (
                "Mode uji: tidak ada data yang ditulis. Statistik di bawah "
                "adalah keadaan sumber dan target saat ini."
            )
            return laporan

        # 2. Kosongkan tabel target (kecuali mode --tanpa-hapus) agar hasil
        #    migrasi identik dengan sumber; urutan menuruti foreign key.
        if not tanpa_hapus:
            for tabel, _kolom in reversed(TABEL_URUTAN):
                kursor_pg.execute(f"DELETE FROM {tabel}")
            koneksi_pg.commit()

        # 3. Salin data dengan ID asli dipertahankan. Kolom yang belum ada di
        #    SQLite lama (mis. stok_minimum) dibiarkan memakai nilai default
        #    skema target sehingga database lama tetap kompatibel.
        for tabel, kolom in TABEL_URUTAN:
            kolom_sumber = kolom_sqlite(koneksi_sqlite, tabel)
            kolom_disalin = [c for c in kolom if c in kolom_sumber]
            if not kolom_disalin:
                continue

            daftar_nilai = koneksi_sqlite.execute(
                f"SELECT {', '.join(kolom_disalin)} FROM {tabel} ORDER BY id"
            ).fetchall()

            if daftar_nilai:
                penanda = ", ".join(["%s"] * len(kolom_disalin))
                kursor_pg.executemany(
                    f"INSERT INTO {tabel} ({', '.join(kolom_disalin)}) "
                    f"VALUES ({penanda})",
                    daftar_nilai,
                )
            koneksi_pg.commit()

        # 4. Sesuaikan sequence agar ID berikutnya tidak bentrok dengan data lama.
        for tabel, _kolom in TABEL_URUTAN:
            kursor_pg.execute(f"SELECT COALESCE(MAX(id), 1) FROM {tabel}")
            nilai_max = kursor_pg.fetchone()[0]
            kursor_pg.execute("SELECT pg_get_serial_sequence(%s, 'id')", (tabel,))
            nama_sequence = kursor_pg.fetchone()[0]
            if nama_sequence:
                kursor_pg.execute(
                    "SELECT setval(%s, %s, %s)",
                    (nama_sequence, nilai_max, (statistik_sumber.get(tabel) or 0) > 0),
                )
        koneksi_pg.commit()

        # 5. Verifikasi jumlah baris sumber vs target.
        semua_cocok = True
        for tabel, _kolom in TABEL_URUTAN:
            kursor_pg.execute(f"SELECT COUNT(*) FROM {tabel}")
            jumlah_target = kursor_pg.fetchone()[0]
            laporan["target"][tabel] = jumlah_target
            jumlah_sumber = statistik_sumber.get(tabel) or 0
            if jumlah_target != jumlah_sumber:
                semua_cocok = False

        if not semua_cocok:
            laporan["berhasil"] = False
            laporan["pesan"] = (
                "Verifikasi GAGAL: jumlah baris target tidak sama dengan sumber. "
                "Periksa laporan di bawah lalu ulangi migrasi."
            )
            koneksi_pg.rollback()
        else:
            laporan["pesan"] = (
                "Migrasi selesai dan terverifikasi: jumlah baris sumber = target."
            )

        return laporan

    finally:
        koneksi_sqlite.close()
        try:
            koneksi_pg.close()
        except Exception:
            pass


def _cetak_laporan(laporan):
    print("=" * 62)
    print("MIGRASI DATA SQLITE -> POSTGRESQL")
    print("=" * 62)
    for label, statistik in (("Sumber (SQLite)", laporan.get("sumber")),
                             ("Target (PostgreSQL)", laporan.get("target"))):
        if statistik:
            for tabel, jumlah in statistik.items():
                tanda = "-" if jumlah is None else jumlah
                print(f"  {label:22s} {tabel:12s} : {tanda}")
    print("-" * 62)
    print(laporan.get("pesan", ""))
    print("=" * 62)


def utama():
    parser = argparse.ArgumentParser(
        description="Migrasi data dari SQLite lama ke PostgreSQL (Supabase)."
    )
    parser.add_argument(
        "--file-sqlite", default=Config.DATABASE_PATH,
        help="Path file SQLite lama (bawaan: nilai INVENTARIS_DB / inventaris.db)",
    )
    parser.add_argument(
        "--database-url", default=Config.DATABASE_URL,
        help="URL PostgreSQL target (bawaan: DATABASE_URL pada .env/environment)",
    )
    parser.add_argument(
        "--hanya-uji", action="store_true",
        help="Dry-run: hanya menampilkan statistik tanpa menulis data",
    )
    parser.add_argument(
        "--tanpa-hapus", action="store_true",
        help="Jangan kosongkan tabel target (mode gabung; ID kembar ditolak)",
    )
    parser.add_argument(
        "--lanjut", action="store_true",
        help="Lewati pertanyaan konfirmasi (untuk skrip otomatis)",
    )
    args = parser.parse_args()

    if not args.hanya_uji and not args.lanjut:
        jawab = input(
            "\nPerhatian: data tabel target (pengguna/barang/transaksi/notifikasi) "
            "AKAN DIGANTI dengan data dari file SQLite. Lanjutkan? (ya/tidak): "
        ).strip().lower()
        if jawab not in ("ya", "y", "yes"):
            print("Migrasi dibatalkan.")
            sys.exit(1)

    laporan = migrasikan(
        file_sqlite=args.file_sqlite,
        database_url=args.database_url,
        hanya_uji=args.hanya_uji,
        tanpa_hapus=args.tanpa_hapus,
    )
    _cetak_laporan(laporan)
    sys.exit(0 if laporan["berhasil"] else 1)


if __name__ == "__main__":
    utama()
