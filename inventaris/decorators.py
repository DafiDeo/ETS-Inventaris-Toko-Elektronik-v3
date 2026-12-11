"""Decorator otorisasi berbasis role (RBAC) untuk halaman web.

Pembagian hak akses:
- Admin : seluruh fitur (CRUD barang, kelola pengguna, kelola transaksi, laporan).
- Staff : melihat data barang, melakukan transaksi masuk/keluar, melihat
          laporan/informasi inventaris.

Decorator selalu dipasang SETELAH @login_required, contoh:

    @barang_bp.route("/barang/tambah", methods=["GET", "POST"])
    @login_required
    @admin_required
    def tambah_barang():
        ...
"""

from functools import wraps

from flask import abort
from flask_login import current_user


def admin_required(view):
    """Membatasi akses route hanya untuk pengguna ber-role admin.

    Menghasilkan HTTP 403 Forbidden bila pengguna login tetapi bukan admin.
    Pengguna yang belum login ditangani oleh @login_required (redirect login).
    """

    @wraps(view)
    def pembungkus(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(403)
        if current_user.role != "admin":
            abort(403)
        return view(*args, **kwargs)

    return pembungkus
