"""Blueprint Manajemen Data Barang (CRUD) — mempertahankan seluruh perilaku lama.

Pembagian hak akses:
- Semua pengguna yang login  : melihat dan mencari/memfilter data barang.
- Hanya admin                : menambah, mengedit, dan menghapus barang.

Tambahan integrasi modul Notifikasi & Peringatan Stok:
- Setiap barang memiliki batas minimum stok sendiri (stok_minimum).
- Penambahan/perubahan barang otomatis menyinkronkan notifikasi stok dan
  kondisi barang; penghapusan barang otomatis menghapus notifikasinya.
"""

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .config import Config
from .db import get_db, query_banyak, query_satu
from .decorators import admin_required
from .notifikasi import sinkronkan_notifikasi_barang
from .validators import validasi_form_barang

barang_bp = Blueprint("barang", __name__)


def ambil_barang(barang_id):
    """Mengambil satu data barang berdasarkan ID. Mengembalikan None jika tidak ada."""
    return query_satu("SELECT * FROM barang WHERE id = ?", (barang_id,))


@barang_bp.route("/barang")
@login_required
def data_barang():
    """Menampilkan tabel data barang dengan pencarian dan filter."""
    q = (request.args.get("q") or "").strip()
    kategori = (request.args.get("kategori") or "").strip()
    kondisi = (request.args.get("kondisi") or "").strip()

    sql = "SELECT * FROM barang WHERE 1=1"
    parameter = []

    # Pencarian berdasarkan nama atau kode barang
    if q:
        sql += " AND (nama_barang LIKE ? OR kode_barang LIKE ?)"
        parameter.extend(["%" + q + "%", "%" + q + "%"])
    # Filter berdasarkan kategori
    if kategori:
        sql += " AND kategori = ?"
        parameter.append(kategori)
    # Filter berdasarkan kondisi
    if kondisi:
        sql += " AND kondisi = ?"
        parameter.append(kondisi)

    sql += " ORDER BY id DESC"

    daftar_barang = query_banyak(sql, parameter)
    daftar_kategori = query_banyak(
        "SELECT DISTINCT kategori FROM barang ORDER BY kategori ASC"
    )

    return render_template(
        "data_barang.html",
        daftar_barang=daftar_barang,
        daftar_kategori=daftar_kategori,
        q=q,
        kategori=kategori,
        kondisi=kondisi,
    )


@barang_bp.route("/barang/tambah", methods=["GET", "POST"])
@login_required
@admin_required
def tambah_barang():
    """Menampilkan formulir (GET) dan memproses penambahan (POST) barang baru."""
    if request.method == "POST":
        data, daftar_error = validasi_form_barang(request.form)

        if not daftar_error:
            koneksi = get_db()
            sudah_ada = koneksi.execute(
                "SELECT id FROM barang WHERE kode_barang = ?", (data["kode_barang"],)
            ).fetchone()

            if sudah_ada:
                daftar_error.append(
                    f"Kode barang {data['kode_barang']} sudah digunakan, gunakan kode lain."
                )

        if not daftar_error:
            koneksi.execute(
                """
                INSERT INTO barang
                    (kode_barang, nama_barang, kategori, lokasi,
                     jumlah_stok, kondisi, tanggal_pencatatan, stok_minimum)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["kode_barang"],
                    data["nama_barang"],
                    data["kategori"],
                    data["lokasi"],
                    data["jumlah_stok"],
                    data["kondisi"],
                    data["tanggal_pencatatan"],
                    # Batas minimum stok per barang; kosong = nilai bawaan
                    data["stok_minimum"]
                    if data["stok_minimum"] is not None
                    else Config.BATAS_STOK_RENDAH,
                ),
            )
            koneksi.commit()

            # Sinkronkan notifikasi stok/kondisi untuk barang baru
            # (mis. barang langsung dicatat dengan stok 0 atau kondisi rusak).
            try:
                id_baru = koneksi.execute(
                    "SELECT id FROM barang WHERE kode_barang = ?",
                    (data["kode_barang"],),
                ).fetchone()
                sinkronkan_notifikasi_barang(id_baru["id"], koneksi=koneksi)
            except Exception:
                pass

            flash(f'Barang "{data["nama_barang"]}" berhasil ditambahkan.', "success")
            return redirect(url_for("barang.data_barang"))

        # Jika validasi gagal: tampilkan semua pesan error lalu buka formulir lagi
        for pesan_error in daftar_error:
            flash(pesan_error, "danger")
        return render_template("form_barang.html", mode="tambah", nilai=request.form)

    # GET: tampilkan formulir kosong dengan tanggal hari ini sebagai nilai awal
    nilai_awal = {"tanggal_pencatatan": date.today().strftime("%Y-%m-%d")}
    return render_template("form_barang.html", mode="tambah", nilai=nilai_awal)


@barang_bp.route("/barang/edit/<int:barang_id>", methods=["GET", "POST"])
@login_required
@admin_required
def edit_barang(barang_id):
    """Menampilkan formulir (GET) dan memproses perubahan (POST) data barang."""
    barang = ambil_barang(barang_id)
    if barang is None:
        flash("Barang yang ingin diedit tidak ditemukan.", "danger")
        return redirect(url_for("barang.data_barang"))

    if request.method == "POST":
        data, daftar_error = validasi_form_barang(request.form)

        if not daftar_error:
            koneksi = get_db()
            sudah_ada = koneksi.execute(
                "SELECT id FROM barang WHERE kode_barang = ? AND id != ?",
                (data["kode_barang"], barang_id),
            ).fetchone()

            if sudah_ada:
                daftar_error.append(
                    f"Kode barang {data['kode_barang']} sudah dipakai oleh barang lain."
                )

        if not daftar_error:
            koneksi = get_db()
            koneksi.execute(
                """
                UPDATE barang
                SET kode_barang = ?, nama_barang = ?, kategori = ?, lokasi = ?,
                    jumlah_stok = ?, kondisi = ?, tanggal_pencatatan = ?,
                    stok_minimum = ?
                WHERE id = ?
                """,
                (
                    data["kode_barang"],
                    data["nama_barang"],
                    data["kategori"],
                    data["lokasi"],
                    data["jumlah_stok"],
                    data["kondisi"],
                    data["tanggal_pencatatan"],
                    # Kosong = tetap memakai batas minimum lama barang ini
                    data["stok_minimum"]
                    if data["stok_minimum"] is not None
                    else barang["stok_minimum"],
                    barang_id,
                ),
            )
            koneksi.commit()

            # Stok/kondisi/batas minimum bisa berubah -> sinkronkan notifikasi
            try:
                sinkronkan_notifikasi_barang(barang_id, koneksi=koneksi)
            except Exception:
                pass

            flash(f'Data barang "{data["nama_barang"]}" berhasil diperbarui.', "success")
            return redirect(url_for("barang.data_barang"))

        for pesan_error in daftar_error:
            flash(pesan_error, "danger")
        return render_template(
            "form_barang.html", mode="edit", nilai=request.form, barang_id=barang_id
        )

    # GET: isi formulir dengan data barang yang sudah ada di database
    return render_template(
        "form_barang.html", mode="edit", nilai=barang, barang_id=barang_id
    )


@barang_bp.route("/barang/hapus/<int:barang_id>", methods=["POST"])
@login_required
@admin_required
def hapus_barang(barang_id):
    """Menghapus data barang (POST saja).

    Hanya menerima metode POST (penghapusan tidak boleh dilakukan melalui
    tautan GET demi keamanan data). Riwayat transaksi barang ikut dihapus
    agar data tetap konsisten — perilaku sama seperti proyek ETS.
    """
    barang = ambil_barang(barang_id)
    if barang is None:
        flash("Barang yang ingin dihapus tidak ditemukan.", "danger")
        return redirect(url_for("barang.data_barang"))

    koneksi = get_db()
    # Hapus juga riwayat transaksi barang tersebut agar data tetap konsisten
    koneksi.execute("DELETE FROM transaksi WHERE barang_id = ?", (barang_id,))
    koneksi.execute("DELETE FROM barang WHERE id = ?", (barang_id,))
    koneksi.commit()

    flash(
        f'Barang "{barang["nama_barang"]}" beserta riwayat transaksinya berhasil dihapus.',
        "success",
    )
    return redirect(url_for("barang.data_barang"))
