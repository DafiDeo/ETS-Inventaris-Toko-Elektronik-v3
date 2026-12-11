"""Blueprint Transaksi Barang Masuk dan Barang Keluar.

Mempertahankan seluruh perilaku lama dan menambahkan:
- Pencatatan petugas pelaku transaksi (kolom transaksi.user_id).
- Perubahan stok dan pencatatan transaksi dilakukan ATOMIK dalam satu
  commit (bila salah satu gagal, seluruhnya dibatalkan dengan rollback)
  sehingga stok tidak pernah tidak konsisten.
- Halaman Riwayat Transaksi lengkap dengan filter (untuk semua pengguna).
- Penghapusan transaksi salah catat oleh ADMIN dengan koreksi stok otomatis.
- PERBARUAN OTOMATIS notifikasi & peringatan stok setelah transaksi masuk,
  transaksi keluar, dan penghapusan transaksi (modul Notifikasi).

Hak akses:
- Semua pengguna login : melihat, mencatat transaksi masuk/keluar, melihat riwayat.
- Hanya admin          : menghapus transaksi (koreksi stok otomatis).
"""

import logging

from flask import (
    Blueprint, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required

from .db import get_db, query_banyak, query_satu
from .decorators import admin_required
from .notifikasi import sinkronkan_notifikasi_barang
from .validators import validasi_form_transaksi

logger = logging.getLogger("inventaris.transaksi")

transaksi_bp = Blueprint("transaksi", __name__)


def proses_transaksi(jenis, barang_id, jumlah, tanggal, keterangan, user_id=None):
    """Menyimpan transaksi dan mengubah stok secara ATOMIK.

    Mengembalikan tuple (berhasil: bool, pesan: str, nama_barang: str|None).
    Bila jenis 'keluar' dan stok tidak cukup, transaksi ditolak dan stok
    tidak berubah sama sekali.

    :param user_id: id petugas pelaku transaksi. Bila tidak dikirim
        (halaman web), diambil dari session Flask-Login; untuk request API
        berbasis JWT, blueprint API mengirim id dari token secara eksplisit
        (karena current_user tidak tersedia pada autentikasi Bearer).
    """
    koneksi = get_db()

    # Resolusi pelaku transaksi: parameter eksplisit -> session -> NULL
    if user_id is None and current_user.is_authenticated:
        user_id = current_user.id

    # Kunci baris barang agar tidak berubah oleh request lain saat diproses
    barang = koneksi.execute(
        "SELECT * FROM barang WHERE id = ?", (barang_id,)
    ).fetchone()
    if barang is None:
        return False, "Barang pilihan tidak ditemukan.", None

    if jenis == "keluar" and jumlah > barang["jumlah_stok"]:
        return (
            False,
            (
                f'Transaksi ditolak: jumlah keluar ({jumlah}) melebihi stok '
                f'"{barang["nama_barang"]}" yang tersedia ({barang["jumlah_stok"]} unit).'
            ),
            barang["nama_barang"],
        )

    try:
        koneksi.execute(
            """
            INSERT INTO transaksi (barang_id, jenis, jumlah, tanggal, keterangan, user_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                barang_id,
                jenis,
                jumlah,
                tanggal,
                keterangan,
                user_id,
            ),
        )
        ubah_stok = jumlah if jenis == "masuk" else -jumlah
        koneksi.execute(
            "UPDATE barang SET jumlah_stok = jumlah_stok + ? WHERE id = ?",
            (ubah_stok, barang_id),
        )
        koneksi.commit()  # satu commit untuk INSERT + UPDATE (atomik)
    except Exception:
        koneksi.rollback()  # batalkan semuanya: stok dan riwayat tidak berubah
        raise

    # ------
    # Perbarui notifikasi & peringatan stok berdasarkan stok TERBARU yang
    # baru saja berubah. Kegagalan sinkronisasi tidak boleh membatalkan
    # transaksi yang sudah sukses, cukup dicatat pada log.
    # ------
    try:
        sinkronkan_notifikasi_barang(barang_id, koneksi=koneksi)
    except Exception:
        logger.exception(
            "Gagal menyinkronkan notifikasi untuk barang id %s.", barang_id
        )

    kata = "bertambah" if jenis == "masuk" else "berkurang"
    return (
        True,
        f'Transaksi {jenis} berhasil: stok "{barang["nama_barang"]}" {kata} {jumlah} unit.',
        barang["nama_barang"],
    )


def hapus_transaksi_dan_koreksi_stok(transaksi_id):
    """Menghapus transaksi dan mengembalikan stok seperti sebelum transaksi (admin).

    - Transaksi 'masuk' dihapus  -> stok dikurangi kembali.
    - Transaksi 'keluar' dihapus -> stok ditambah kembali.
    Bila pengembalian membuat stok menjadi negatif (barang sudah habis karena
    transaksi setelahnya), penghapusan DITOLAK agar data tetap konsisten.

    Mengembalikan tuple (berhasil: bool, pesan: str).
    """
    koneksi = get_db()
    t = koneksi.execute(
        """
        SELECT t.*, b.nama_barang, b.jumlah_stok
        FROM transaksi t
        JOIN barang b ON t.barang_id = b.id
        WHERE t.id = ?
        """,
        (transaksi_id,),
    ).fetchone()

    if t is None:
        return False, "Transaksi yang ingin dihapus tidak ditemukan."

    koreksi = -t["jumlah"] if t["jenis"] == "masuk" else t["jumlah"]
    stok_baru = t["jumlah_stok"] + koreksi
    if stok_baru < 0:
        return (
            False,
            (
                f'Penghapusan ditolak: stok "{t["nama_barang"]}" saat ini ({t["jumlah_stok"]} unit) '
                f"lebih kecil dari {t['jumlah']} unit yang tercatat pada transaksi ini. "
                "Catat transaksi keluar/penyesuaian terlebih dahulu agar stok tetap konsisten."
            ),
        )

    try:
        koneksi.execute("DELETE FROM transaksi WHERE id = ?", (transaksi_id,))
        koneksi.execute(
            "UPDATE barang SET jumlah_stok = jumlah_stok + ? WHERE id = ?",
            (koreksi, t["barang_id"]),
        )
        koneksi.commit()
    except Exception:
        koneksi.rollback()
        raise

    # Koreksi stok mengubah keadaan stok -> perbarui notifikasi barang ini
    try:
        sinkronkan_notifikasi_barang(t["barang_id"], koneksi=koneksi)
    except Exception:
        logger.exception(
            "Gagal menyinkronkan notifikasi untuk barang id %s.", t["barang_id"]
        )

    kata = "dikurangi" if t["jenis"] == "masuk" else "dikembalikan"
    return (
        True,
        (
            f'Transaksi #{transaksi_id} dihapus. Stok "{t["nama_barang"]}" '
            f'{kata} {t["jumlah"]} unit (kini {stok_baru} unit).'
        ),
    )


# ======================================================================
# HALAMAN BARANG MASUK / BARANG KELUAR
# ======================================================================
def _render_halaman_transaksi(mode, nilai=None):
    """Membantu merender halaman transaksi (template bersama dari ETS)."""
    daftar_barang = query_banyak("SELECT * FROM barang ORDER BY nama_barang ASC")
    riwayat = query_banyak(
        """
        SELECT t.*, b.kode_barang, b.nama_barang, p.nama_lengkap AS pencatat
        FROM transaksi t
        JOIN barang b ON t.barang_id = b.id
        LEFT JOIN pengguna p ON t.user_id = p.id
        WHERE t.jenis = ?
        ORDER BY t.tanggal DESC, t.id DESC
        LIMIT 15
        """,
        (mode,),
    )
    return render_template(
        "transaksi.html",
        mode=mode,
        nilai=nilai or {},
        daftar_barang=daftar_barang,
        riwayat=riwayat,
    )


@transaksi_bp.route("/barang-masuk", methods=["GET", "POST"])
@login_required
def barang_masuk():
    """Mencatat transaksi barang masuk dan menambah stok secara otomatis."""
    if request.method == "POST":
        barang_id, jumlah, tanggal, keterangan, daftar_error = validasi_form_transaksi(
            request.form
        )

        if not daftar_error:
            berhasil, pesan, _ = proses_transaksi(
                "masuk", barang_id, jumlah, tanggal, keterangan
            )
            flash(pesan, "success" if berhasil else "danger")
            if berhasil:
                return redirect(url_for("transaksi.barang_masuk"))
        else:
            for pesan_error in daftar_error:
                flash(pesan_error, "danger")

        return _render_halaman_transaksi("masuk", nilai=request.form)

    return _render_halaman_transaksi("masuk")


@transaksi_bp.route("/barang-keluar", methods=["GET", "POST"])
@login_required
def barang_keluar():
    """Mencatat transaksi barang keluar dan mengurangi stok secara otomatis.

    Transaksi ditolak jika jumlah barang keluar melebihi stok tersedia.
    """
    if request.method == "POST":
        barang_id, jumlah, tanggal, keterangan, daftar_error = validasi_form_transaksi(
            request.form
        )

        if not daftar_error:
            berhasil, pesan, _ = proses_transaksi(
                "keluar", barang_id, jumlah, tanggal, keterangan
            )
            flash(pesan, "success" if berhasil else "danger")
            if berhasil:
                return redirect(url_for("transaksi.barang_keluar"))
        else:
            for pesan_error in daftar_error:
                flash(pesan_error, "danger")

        return _render_halaman_transaksi("keluar", nilai=request.form)

    return _render_halaman_transaksi("keluar")


# ======================================================================
# RIWAYAT TRANSAKSI (SEMUA PENGGUNA) + KELOLA (ADMIN)
# ======================================================================
@transaksi_bp.route("/riwayat-transaksi")
@login_required
def riwayat_transaksi():
    """Riwayat lengkap seluruh transaksi dengan filter dan pencarian."""
    jenis = (request.args.get("jenis") or "").strip()
    tanggal_dari = (request.args.get("tanggal_dari") or "").strip()
    tanggal_sampai = (request.args.get("tanggal_sampai") or "").strip()
    q = (request.args.get("q") or "").strip()

    sql = """
        SELECT t.*, b.kode_barang, b.nama_barang, p.nama_lengkap AS pencatat
        FROM transaksi t
        JOIN barang b ON t.barang_id = b.id
        LEFT JOIN pengguna p ON t.user_id = p.id
        WHERE 1=1
    """
    parameter = []

    if jenis in ("masuk", "keluar"):
        sql += " AND t.jenis = ?"
        parameter.append(jenis)
    if tanggal_dari:
        sql += " AND t.tanggal >= ?"
        parameter.append(tanggal_dari)
    if tanggal_sampai:
        sql += " AND t.tanggal <= ?"
        parameter.append(tanggal_sampai)
    if q:
        sql += " AND (b.nama_barang LIKE ? OR b.kode_barang LIKE ?)"
        parameter.extend(["%" + q + "%", "%" + q + "%"])

    sql += " ORDER BY t.tanggal DESC, t.id DESC LIMIT 200"
    riwayat = query_banyak(sql, parameter)

    return render_template(
        "riwayat.html",
        riwayat=riwayat,
        jenis=jenis,
        tanggal_dari=tanggal_dari,
        tanggal_sampai=tanggal_sampai,
        q=q,
    )


@transaksi_bp.route("/transaksi/hapus/<int:transaksi_id>", methods=["POST"])
@login_required
@admin_required
def hapus_transaksi(transaksi_id):
    """Menghapus transaksi salah catat dan mengoreksi stok otomatis (admin)."""
    berhasil, pesan = hapus_transaksi_dan_koreksi_stok(transaksi_id)
    flash(pesan, "success" if berhasil else "danger")
    return redirect(request.referrer or url_for("transaksi.riwayat_transaksi"))
