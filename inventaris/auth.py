"""Blueprint Authentication dan Manajemen Pengguna.

Halaman:
- GET/POST /login            : halaman login (username + password).
- POST    /logout            : logout (hanya POST agar tidak bisa dipicu link GET).
- GET     /pengguna          : daftar pengguna (admin).
- GET/POST /pengguna/tambah  : registrasi pengguna baru oleh admin (admin).
- GET/POST /pengguna/edit/<id>  : ubah data pengguna + reset password (admin).
- POST    /pengguna/hapus/<id>  : hapus pengguna (admin).

Catatan keamanan:
- Password disimpan sebagai hash Werkzeug (scrypt/pbkdf2), tidak pernah teks asli.
- Registrasi mandiri TIDAK dibuka ke publik; akun dibuat oleh admin melalui
  menu Kelola Pengguna agar pemberian role terkontrol (keputusan desain,
  dijelaskan di README).
- Flask-Login mengelola session: session baru setelah login, cookie HttpOnly,
  SameSite=Lax (lihat config.py), dan user non-aktif otomatis dianggap logout.
"""

from flask import (
    Blueprint, current_app, flash, redirect, render_template, request, url_for,
)
from flask_login import (
    LoginManager, UserMixin, current_user, login_required, login_user, logout_user,
)
from werkzeug.security import check_password_hash, generate_password_hash

from . import csrf
from .db import get_db, query_banyak, query_satu
from .decorators import admin_required
from .validators import validasi_form_pengguna, validasi_login

auth_bp = Blueprint("auth", __name__)

# 
# Integrasi Flask-Login (didaftarkan dari create_app melalui fungsi ini)
# 
login_manager = LoginManager()


class Pengguna(UserMixin):
    """Model pengguna untuk Flask-Login, membungkus baris tabel pengguna."""

    def __init__(self, baris):
        self.id = str(baris["id"])          # Flask-Login mengharapkan id berupa string
        self.username = baris["username"]
        self.nama_lengkap = baris["nama_lengkap"]
        self.email = baris["email"] or ""
        self.password_hash = baris["password_hash"]
        self.role = baris["role"]
        self.aktif = bool(baris["aktif"])
        self.dibuat_pada = baris["dibuat_pada"]

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_active(self):                    # dipakai Flask-Login saat memuat session
        return self.aktif

    @staticmethod
    def dari_id(pengguna_id):
        """Mengambil pengguna dari database berdasarkan id (None bila tak ada)."""
        baris = query_satu("SELECT * FROM pengguna WHERE id = ?", (pengguna_id,))
        return Pengguna(baris) if baris else None


@login_manager.user_loader
def muat_pengguna(pengguna_id):
    """Callback Flask-Login: memuat ulang pengguna dari id di session."""
    return Pengguna.dari_id(pengguna_id)


# ======================================================================
# HALAMAN LOGIN / LOGOUT
# ======================================================================
@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Halaman login terpisah. Pengguna yang sudah login dialihkan ke dashboard."""
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return _proses_login()


def _proses_login():
    """Logika bersama halaman login: tampilkan formulir & proses POST."""
    username = ""
    if request.method == "POST":
        username, password, daftar_error = validasi_login(request.form)

        if not daftar_error:
            baris = query_satu(
                "SELECT * FROM pengguna WHERE username = ?", (username,)
            )
            pengguna = Pengguna(baris) if baris else None

            # check_password_hash menolak hash korup dengan aman (exception)
            cocok = False
            if pengguna is not None:
                try:
                    cocok = check_password_hash(pengguna.password_hash, password)
                except ValueError:
                    cocok = False

            if pengguna is None or not cocok:
                daftar_error.append("Username atau password salah.")
            elif not pengguna.is_active:
                daftar_error.append(
                    "Akun Anda dinonaktifkan. Silakan hubungi administrator."
                )

        if not daftar_error and pengguna is not None:
            login_user(pengguna, remember=False)
            flash(
                f'Selamat datang, {pengguna.nama_lengkap}! Anda login sebagai {pengguna.role}.',
                "success",
            )
            # `next` bisa datang dari query string atau kolom tersembunyi form
            url_berikutnya = request.values.get("next")
            # Validasi `next` agar tidak dialihkan ke situs luar (open redirect)
            if not url_berikutnya or not url_berikutnya.startswith("/"):
                url_berikutnya = None
            return redirect(url_berikutnya or url_for("main.dashboard"))

        for pesan_error in daftar_error:
            flash(pesan_error, "danger")

    return render_halaman_login(username=username)


def render_halaman_login(username=""):
    """Merender halaman login (dipakai di /login maupun di halaman utama /)."""
    return render_template(
        "login.html",
        username=username,
        next_url=request.values.get("next") or "",
        show_demo_hint=current_app.config.get("SHOW_DEMO_HINT", False),
        admin_user=current_app.config.get("ADMIN_USERNAME", "admin"),
        staff_user=current_app.config.get("STAFF_USERNAME", "staff"),
    )


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Logout: menghapus session pengguna. Hanya menerima POST (aman dari GET link)."""
    logout_user()
    flash("Anda telah keluar dari sistem. Terima kasih!", "success")
    return redirect(url_for("auth.login"))


# ======================================================================
# KELOLA PENGGUNA (HANYA ADMIN)
# ======================================================================
@auth_bp.route("/pengguna")
@login_required
@admin_required
def daftar_pengguna():
    """Daftar seluruh pengguna sistem beserta role dan status aktif."""
    pengguna_all = query_banyak(
        """
        SELECT p.*,
               (SELECT COUNT(*) FROM transaksi t WHERE t.user_id = p.id) AS jumlah_transaksi
        FROM pengguna p
        ORDER BY p.role ASC, p.username ASC
        """
    )
    return render_template("pengguna.html", daftar_pengguna=pengguna_all)


@auth_bp.route("/pengguna/tambah", methods=["GET", "POST"])
@login_required
@admin_required
def tambah_pengguna():
    """Registrasi pengguna baru oleh admin (alternatif registrasi mandiri)."""
    if request.method == "POST":
        data, daftar_error = validasi_form_pengguna(request.form, mode="tambah")

        if not daftar_error:
            koneksi = get_db()
            sudah_ada = koneksi.execute(
                "SELECT id FROM pengguna WHERE username = ?", (data["username"],)
            ).fetchone()
            if sudah_ada:
                daftar_error.append(
                    f"Username \"{data['username']}\" sudah digunakan, pilih username lain."
                )

        if not daftar_error:
            from datetime import datetime

            koneksi.execute(
                """
                INSERT INTO pengguna (username, nama_lengkap, email, password_hash, role, aktif, dibuat_pada)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["username"],
                    data["nama_lengkap"],
                    data["email"] or None,
                    generate_password_hash(data["password"]),
                    data["role"],
                    1 if data["aktif"] else 0,
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                ),
            )
            koneksi.commit()
            flash(
                f"Pengguna \"{data['username']}\" berhasil didaftarkan sebagai {data['role']}.",
                "success",
            )
            return redirect(url_for("auth.daftar_pengguna"))

        for pesan_error in daftar_error:
            flash(pesan_error, "danger")
        return render_template("form_pengguna.html", mode="tambah", nilai=request.form)

    return render_template("form_pengguna.html", mode="tambah", nilai={})


@auth_bp.route("/pengguna/edit/<int:pengguna_id>", methods=["GET", "POST"])
@login_required
@admin_required
def edit_pengguna(pengguna_id):
    """Mengubah data pengguna: nama, email, role, status aktif, dan password."""
    baris = query_satu("SELECT * FROM pengguna WHERE id = ?", (pengguna_id,))
    if baris is None:
        flash("Pengguna yang ingin diedit tidak ditemukan.", "danger")
        return redirect(url_for("auth.daftar_pengguna"))

    if request.method == "POST":
        data, daftar_error = validasi_form_pengguna(request.form, mode="edit")

        if not daftar_error:
            koneksi = get_db()
            sudah_ada = koneksi.execute(
                "SELECT id FROM pengguna WHERE username = ? AND id != ?",
                (data["username"], pengguna_id),
            ).fetchone()
            if sudah_ada:
                daftar_error.append(
                    f"Username \"{data['username']}\" sudah dipakai pengguna lain."
                )

        # Proteksi: admin terakhir tidak boleh dinonaktifkan/diturunkan rolenya
        if not daftar_error:
            target = Pengguna(baris)
            if target.is_admin and (data["role"] != "admin" or not data["aktif"]):
                jumlah_admin_aktif = query_satu(
                    "SELECT COUNT(*) FROM pengguna WHERE role = 'admin' AND aktif = 1"
                )[0]
                if jumlah_admin_aktif <= 1:
                    daftar_error.append(
                        "Tidak boleh menonaktifkan/menurunkan role admin terakhir yang aktif."
                    )

        if not daftar_error:
            koneksi = get_db()
            if data["password"]:
                koneksi.execute(
                    """
                    UPDATE pengguna
                    SET username = ?, nama_lengkap = ?, email = ?, role = ?,
                        aktif = ?, password_hash = ?
                    WHERE id = ?
                    """,
                    (
                        data["username"],
                        data["nama_lengkap"],
                        data["email"] or None,
                        data["role"],
                        1 if data["aktif"] else 0,
                        generate_password_hash(data["password"]),
                        pengguna_id,
                    ),
                )
                pesan_tambahan = " Password juga telah diperbarui."
            else:
                koneksi.execute(
                    """
                    UPDATE pengguna
                    SET username = ?, nama_lengkap = ?, email = ?, role = ?, aktif = ?
                    WHERE id = ?
                    """,
                    (
                        data["username"],
                        data["nama_lengkap"],
                        data["email"] or None,
                        data["role"],
                        1 if data["aktif"] else 0,
                        pengguna_id,
                    ),
                )
                pesan_tambahan = ""
            koneksi.commit()
            flash(f"Data pengguna \"{data['username']}\" berhasil diperbarui.{pesan_tambahan}", "success")
            return redirect(url_for("auth.daftar_pengguna"))

        for pesan_error in daftar_error:
            flash(pesan_error, "danger")
        return render_template(
            "form_pengguna.html", mode="edit", nilai=request.form, pengguna_id=pengguna_id
        )

    return render_template(
        "form_pengguna.html", mode="edit", nilai=baris, pengguna_id=pengguna_id
    )


@auth_bp.route("/pengguna/hapus/<int:pengguna_id>", methods=["POST"])
@login_required
@admin_required
def hapus_pengguna(pengguna_id):
    """Menghapus pengguna (POST saja).

    Proteksi:
    - Admin tidak dapat menghapus akunnya sendiri.
    - Admin terakhir tidak dapat dihapus.
    - Riwayat transaksi milik pengguna tetap dipertahankan (user_id menjadi
      kosong/NULL) agar laporan tidak kehilangan data historis.
    """
    if current_user.id == str(pengguna_id):
        flash("Anda tidak dapat menghapus akun Anda sendiri.", "danger")
        return redirect(url_for("auth.daftar_pengguna"))

    baris = query_satu("SELECT * FROM pengguna WHERE id = ?", (pengguna_id,))
    if baris is None:
        flash("Pengguna yang ingin dihapus tidak ditemukan.", "danger")
        return redirect(url_for("auth.daftar_pengguna"))

    target = Pengguna(baris)
    if target.is_admin:
        jumlah_admin_aktif = query_satu(
            "SELECT COUNT(*) FROM pengguna WHERE role = 'admin' AND aktif = 1"
        )[0]
        if jumlah_admin_aktif <= 1:
            flash("Admin terakhir tidak dapat dihapus.", "danger")
            return redirect(url_for("auth.daftar_pengguna"))

    koneksi = get_db()
    # Lepaskan kaitan riwayat transaksi (user_id jadi NULL) lalu hapus pengguna
    koneksi.execute("UPDATE transaksi SET user_id = NULL WHERE user_id = ?", (pengguna_id,))
    koneksi.execute("DELETE FROM pengguna WHERE id = ?", (pengguna_id,))
    koneksi.commit()

    flash(f"Pengguna \"{target.username}\" berhasil dihapus.", "success")
    return redirect(url_for("auth.daftar_pengguna"))
