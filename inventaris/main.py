"""Blueprint utama: Dashboard, Profil, Bantuan, dan Health Check.

Dashboard mempertahankan seluruh ringkasan lama (jenis/unit barang, ringkasan
kondisi, total masuk/keluar, barang terbaru) dan kini memakai batas minimum
stok per barang (barang.stok_minimum) untuk daftar stok rendah. Dashboard juga
terintegrasi dengan modul Notifikasi & Peringatan Stok (pengganti modul
Laporan): kartu ringkasan notifikasi dan daftar notifikasi terbaru.

/health adalah endpoint health check untuk deployment (Render/Docker):
mengembalikan JSON status aplikasi dan keterhubungan database aktif.
"""

from datetime import date

from flask import Blueprint, jsonify, render_template
from flask_login import current_user, login_required

from .auth import render_halaman_login
from .config import Config
from .db import uji_koneksi, query_banyak, query_satu
from .notifikasi import hitung_belum_dibaca, notifikasi_terbaru

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def dashboard():
    """Halaman utama sistem.

    Bila pengguna belum login, halaman ini menampilkan formulir login
    (status 200) alih-alih mengalihkan, sehingga halaman utama selalu
    dapat dibuka. Bila sudah login, dashboard ringkasan ditampilkan.
    """
    if not current_user.is_authenticated:
        return render_halaman_login()
    return _render_dashboard()


def _render_dashboard():
    """Menampilkan ringkasan inventaris dan notifikasi pada Dashboard."""
    total_jenis_barang = query_satu("SELECT COUNT(*) FROM barang")[0]
    total_unit_barang = query_satu(
        "SELECT COALESCE(SUM(jumlah_stok), 0) FROM barang"
    )[0]

    # Ringkasan jumlah barang per kondisi (Baik / Rusak Ringan / Rusak Berat)
    ringkasan_kondisi = []
    for kondisi in Config.KONDISI_BARANG:
        baris = query_satu(
            "SELECT COUNT(*), COALESCE(SUM(jumlah_stok), 0) FROM barang WHERE kondisi = ?",
            (kondisi,),
        )
        persen = round(baris[0] * 100 / total_jenis_barang) if total_jenis_barang > 0 else 0
        ringkasan_kondisi.append(
            {"kondisi": kondisi, "jumlah_jenis": baris[0], "jumlah_unit": baris[1], "persen": persen}
        )

    total_barang_masuk = query_satu(
        "SELECT COALESCE(SUM(jumlah), 0) FROM transaksi WHERE jenis = 'masuk'"
    )[0]
    total_barang_keluar = query_satu(
        "SELECT COALESCE(SUM(jumlah), 0) FROM transaksi WHERE jenis = 'keluar'"
    )[0]

    # Barang dengan stok di bawah batas minimum masing-masing barang
    # (bukan lagi batas global — batas minimum diatur per barang).
    barang_stok_rendah = query_banyak(
        """
        SELECT * FROM barang
        WHERE jumlah_stok <= stok_minimum
        ORDER BY jumlah_stok ASC, nama_barang ASC
        LIMIT 5
        """
    )

    barang_terbaru = query_banyak(
        "SELECT * FROM barang ORDER BY id DESC LIMIT 5"
    )

    # Integrasi modul Notifikasi & Peringatan Stok
    ringkasan_notifikasi = hitung_belum_dibaca()
    notifikasi_terkini = notifikasi_terbaru(jumlah=5)

    return render_template(
        "dashboard.html",
        total_jenis_barang=total_jenis_barang,
        total_unit_barang=total_unit_barang,
        ringkasan_kondisi=ringkasan_kondisi,
        total_barang_masuk=total_barang_masuk,
        total_barang_keluar=total_barang_keluar,
        barang_stok_rendah=barang_stok_rendah,
        barang_terbaru=barang_terbaru,
        ringkasan_notifikasi=ringkasan_notifikasi,
        notifikasi_terkini=notifikasi_terkini,
        tanggal_hari_ini=date.today().strftime("%d-%m-%Y"),
    )


@main_bp.route("/profil")
@login_required
def profil():
    """Menampilkan informasi tentang sistem dan akun yang sedang login."""
    return render_template("halaman_info.html", halaman="profil")


@main_bp.route("/bantuan")
@login_required
def bantuan():
    """Menampilkan panduan penggunaan sistem."""
    return render_template("halaman_info.html", halaman="bantuan")


@main_bp.route("/health")
def health():
    """Health check untuk deployment (Render/Docker/monitoring).

    Endpoint publik tanpa login: hanya mengungkap status, tanpa data
    inventaris. Memeriksa keterhubungan database aktif (PostgreSQL saat
    DATABASE_URL diatur, SQLite saat pengembangan lokal).
    """
    berhasil, pesan_error = uji_koneksi()
    status_db = "terhubung" if berhasil else "terputus"
    isi = {
        "status": "ok" if berhasil else "error",
        "database": status_db,
        "waktu": date.today().strftime("%Y-%m-%d"),
    }
    return jsonify(isi), (200 if berhasil else 503)
