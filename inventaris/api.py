# Blueprint REST API versi 1 (JSON) — endpoint /api/v1/...
#
# Standar implementasi:
# - Format pertukaran data: JSON (request body dan response body).
# - HTTP status code yang sesuai:
#     200 OK                -> GET/PUT/DELETE berhasil, POST logout berhasil
#     201 Created           -> POST berhasil membuat data baru
#     400 Bad Request       -> input tidak valid / JSON rusak
#     401 Unauthorized      -> belum login / token salah (atau username/password salah)
#     403 Forbidden         -> login tetapi role tidak berhak
#     404 Not Found         -> data tidak ditemukan
#     405 Method Not Allowed-> metode HTTP tidak didukung endpoint
#     409 Conflict          -> transaksi keluar melebihi stok / kode barang kembar
#
# - Autentikasi DUA MODE (endpoint terlindungi keduanya):
#     1. JWT (utama untuk klien non-browser): POST /api/v1/auth/token
#        mengembalikan access token HS256, lalu kirim header
#        `Authorization: Bearer <token>` pada setiap request.
#     2. Session cookie (kompatibilitas lama): POST /api/v1/auth/login
#        membuat session; cookie otomatis dikelola Postman/HTTP client.
#    Bila klien mengirim header Authorization, session diabaikan.
#
# - Otorisasi: role-based (admin/staff) sama seperti halaman web; role
#   diambil dari session atau klaim token lalu divalidasi ke database.
# - Proteksi CSRF di blueprint ini di-exempt karena bukan form HTML; endpoint
#   tetap wajib autentikasi, dan halaman web tetap dilindungi CSRF token.
#
# Endpoint:
#   POST   /api/v1/auth/token        login API, mengembalikan JWT access token
#   POST   /api/v1/auth/login        login, membuat session (kompatibilitas)
#   POST   /api/v1/auth/logout       logout session
#   GET    /api/v1/auth/me           info pengguna yang sedang login
#   GET    /api/v1/barang            daftar barang (filter q/kategori/kondisi + pagination)
#   POST   /api/v1/barang            tambah barang                (admin)
#   GET    /api/v1/barang/<id>       detail barang
#   PUT    /api/v1/barang/<id>       ubah barang                  (admin)
#   DELETE /api/v1/barang/<id>       hapus barang                 (admin)
#   GET    /api/v1/transaksi         daftar transaksi (filter jenis/tanggal/barang)
#   POST   /api/v1/transaksi         catat transaksi masuk/keluar
#   DELETE /api/v1/transaksi/<id>    hapus transaksi + koreksi stok (admin)
#   GET    /api/v1/laporan/ringkasan ringkasan inventaris (kompatibilitas lama;
#                                    modul utama kini Notifikasi)
#   GET    /api/v1/notifikasi        daftar notifikasi (filter kategori/status/q)
#   GET    /api/v1/notifikasi/ringkasan  ringkasan jumlah notifikasi per kategori
#   POST   /api/v1/notifikasi/<id>/tandai-dibaca     tandai satu notifikasi dibaca
#   POST   /api/v1/notifikasi/tandai-semua-dibaca   tandai semua dibaca
#   DELETE /api/v1/notifikasi/<id>   hapus notifikasi              (admin)
#   POST   /api/v1/notifikasi/periksa  jalankan pemeriksaan stok & kondisi (admin)

from datetime import date

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_user, logout_user
from werkzeug.security import check_password_hash

from .config import Config
from .db import get_db, query_banyak, query_satu
from .jwt_auth import buat_token_akses, pengguna_dari_token
from .notifikasi import (
    KELOMPOK_KATEGORI,
    LABEL_JENIS,
    hitung_belum_dibaca,
    sinkronkan_notifikasi_barang,
    sinkronkan_semua_notifikasi,
    status_stok_barang,
)
from .transaksi import hapus_transaksi_dan_koreksi_stok, proses_transaksi
from .validators import validasi_form_barang, validasi_form_transaksi

api_bp = Blueprint("api", __name__)

# Pesan bantuan yang dikirim ketika endpoint dilindungi diakses tanpa kredensial
PESAN_401 = (
    "Belum terautentikasi. Kirim POST /api/v1/auth/token untuk mendapat JWT "
    "lalu sertakan header 'Authorization: Bearer <token>' (atau login session "
    "melalui POST /api/v1/auth/login)."
)


# 
# Pembantu respons JSON
# 
def respons_error(status, pesan, detail=None):
    # Membangun respons JSON untuk kegagalan dengan format konsisten."""
    isi = {"sukses": False, "pesan": pesan}
    if detail:
        isi["detail"] = detail
    return jsonify(isi), status


def respons_sukses(status, pesan=None, **tambahan):
    # Membangun respons JSON untuk keberhasilan dengan format konsisten."""
    isi = {"sukses": True}
    if pesan:
        isi["pesan"] = pesan
    isi.update(tambahan)
    return jsonify(isi), status


def autentikasi_request_api():
    # Menentukan pengguna yang sedang mengakses API.
#
# Urutan pengecekan:
# 1. Header `Authorization: Bearer <JWT>` — bila ada, session diabaikan
#    dan token wajib valid (token salah -> None, diproses sebagai 401).
# 2. Session Flask-Login (mode kompatibilitas, dipertahankan dari versi
#    sebelumnya agar klien lama tetap berfungsi).
#
# :returns: tuple (pengguna_atau_None, pesan_error_atau_None).

    header = request.headers.get("Authorization", "")

    if header.startswith("Bearer "):
        pengguna = pengguna_dari_token(header[7:].strip())
        if pengguna is None:
            return None, "Token JWT tidak valid, kedaluwarsa, atau akun sudah tidak aktif."
        return pengguna, None

    if current_user.is_authenticated:
        return current_user, None
    return None, PESAN_401


def wajib_login_api(view):
    # Decorator: endpoint wajib terautentikasi (JWT Bearer ATAU session)."""
    from functools import wraps

    @wraps(view)
    def pembungkus(*args, **kwargs):
        pengguna, pesan = autentikasi_request_api()
        if pengguna is None:
            return respons_error(401, pesan)
        # Simpan ke request agar handler bisa mengakses data pengguna
        request.pengguna_api = pengguna
        return view(*args, **kwargs)

    return pembungkus


def wajib_admin_api(view):
    # Decorator: endpoint wajib terautentikasi DAN ber-role admin."""
    from functools import wraps

    @wraps(view)
    def pembungkus(*args, **kwargs):
        pengguna, pesan = autentikasi_request_api()
        if pengguna is None:
            return respons_error(401, pesan)
        if pengguna.role != "admin":
            return respons_error(403, "Akses ditolak: endpoint ini hanya untuk admin.")
        request.pengguna_api = pengguna
        return view(*args, **kwargs)

    return pembungkus


def isi_json():
    # Mengambil body JSON aman; mengembalikan (dict, pesan_error|None)."""
    data = request.get_json(silent=True)
    if data is None:
        return None, "Body request harus berupa JSON yang valid dengan Content-Type: application/json."
    if not isinstance(data, dict):
        return None, "Body JSON harus berupa object."
    return data, None


def baris_barang_json(b):
    # Mengubah baris tabel barang menjadi dict JSON rapi."""
    return {
        "id": b["id"],
        "kode_barang": b["kode_barang"],
        "nama_barang": b["nama_barang"],
        "kategori": b["kategori"],
        "lokasi": b["lokasi"],
        "jumlah_stok": b["jumlah_stok"],
        "kondisi": b["kondisi"],
        "tanggal_pencatatan": b["tanggal_pencatatan"],
        "stok_minimum": b["stok_minimum"],
        "status_stok": status_stok_barang(b),  # habis / menipis / aman
        "stok_rendah": b["jumlah_stok"] <= b["stok_minimum"],
    }


def baris_notifikasi_json(n):
    # Mengubah baris tabel notifikasi menjadi dict JSON rapi."""
    return {
        "id": n["id"],
        "jenis": n["jenis"],
        "label_jenis": LABEL_JENIS.get(n["jenis"], n["jenis"]),
        "barang_id": n["barang_id"],
        "kode_barang": n["kode_barang"],
        "nama_barang": n["nama_barang"],
        "pesan": n["pesan"],
        "stok": n["stok"],
        "stok_minimum": n["stok_minimum"],
        "status_baca": bool(n["status_baca"]),
        "dibuat_pada": n["dibuat_pada"],
        "dibaca_pada": n["dibaca_pada"],
    }


def baris_transaksi_json(t):
    # Mengubah baris tabel transaksi menjadi dict JSON rapi."""
    hasil = {
        "id": t["id"],
        "barang_id": t["barang_id"],
        "kode_barang": t["kode_barang"],
        "nama_barang": t["nama_barang"],
        "jenis": t["jenis"],
        "jumlah": t["jumlah"],
        "tanggal": t["tanggal"],
        "keterangan": t["keterangan"],
    }
    # Kolom user_id hanya ada pada database yang sudah dimigrasi
    if "user_id" in t.keys():
        hasil["user_id"] = t["user_id"]
        hasil["pencatat"] = t["pencatat"] if "pencatat" in t.keys() else None
    return hasil


# ======================================================================
# AUTENTIKASI API
# ======================================================================
@api_bp.post("/auth/token")
def api_token():
# Login API berbasis JWT: body JSON {"username": "...", "password": "..."}.
#
# Respons 200:
# {
#   "sukses": true,
#   "token": "<JWT-HS256>",
#   "token_type": "Bearer",
#   "expired_in": 3600,          (detik)
#   "user": {"id", "username", "nama_lengkap", "role"}
# }
#
# Gunakan token pada header: Authorization: Bearer <token>

    data, error = isi_json()
    if error:
        return respons_error(400, error)

    username = (str(data.get("username") or "")).strip().lower()
    password = str(data.get("password") or "")

    if not username or not password:
        return respons_error(400, "Kolom username dan password wajib diisi.")

    baris = query_satu("SELECT * FROM pengguna WHERE username = ?", (username,))
    if baris is None or not check_password_hash(baris["password_hash"], password):
        return respons_error(401, "Username atau password salah.")
    if not baris["aktif"]:
        return respons_error(403, "Akun dinonaktifkan. Hubungi administrator.")

    token = buat_token_akses(baris)
    return jsonify(
        {
            "sukses": True,
            "pesan": "Token JWT berhasil dibuat. Simpan token ini dan sertakan pada header Authorization.",
            "token": token,
            "token_type": "Bearer",
            "expired_in": Config.JWT_EXPIRE_MENIT * 60,
            "user": {
                "id": baris["id"],
                "username": baris["username"],
                "nama_lengkap": baris["nama_lengkap"],
                "role": baris["role"],
            },
        }
    )


@api_bp.post("/auth/login")
def api_login():
    """Login melalui API (mode session): body JSON {"username": "...", "password": "..."}.

    Mode ini dipertahankan untuk kompatibilitas klien lama; untuk REST API
    stateless gunakan POST /api/v1/auth/token (JWT).
    """
    data, error = isi_json()
    if error:
        return respons_error(400, error)

    username = (str(data.get("username") or "")).strip().lower()
    password = str(data.get("password") or "")

    if not username or not password:
        return respons_error(400, "Kolom username dan password wajib diisi.")

    baris = query_satu("SELECT * FROM pengguna WHERE username = ?", (username,))
    if baris is None or not check_password_hash(baris["password_hash"], password):
        return respons_error(401, "Username atau password salah.")
    if not baris["aktif"]:
        return respons_error(403, "Akun dinonaktifkan. Hubungi administrator.")

    # Gunakan model Pengguna dari blueprint auth agar session terkelola rapi
    from .auth import Pengguna

    login_user(Pengguna(baris), remember=False)
    return respons_sukses(
        200,
        "Login berhasil.",
        user={
            "id": baris["id"],
            "username": baris["username"],
            "nama_lengkap": baris["nama_lengkap"],
            "role": baris["role"],
        },
    )


@api_bp.post("/auth/logout")
@wajib_login_api
def api_logout():
    """Logout melalui API: menghapus session."""
    logout_user()
    return respons_sukses(200, "Logout berhasil.")


@api_bp.get("/auth/me")
@wajib_login_api
def api_me():
    """Informasi pengguna yang sedang login (via JWT Bearer atau session)."""
    u = request.pengguna_api
    return respons_sukses(
        200,
        user={
            "id": u.id,
            "username": u.username,
            "nama_lengkap": u.nama_lengkap,
            "email": u.email,
            "role": u.role,
        },
    )


# ======================================================================
# CRUD BARANG (REST)
# ======================================================================
@api_bp.get("/barang")
@wajib_login_api
def api_list_barang():
    """Daftar barang. Filter: q, kategori, kondisi. Pagination: page, per_page."""
    q = (request.args.get("q") or "").strip()
    kategori = (request.args.get("kategori") or "").strip()
    kondisi = (request.args.get("kondisi") or "").strip()

    # Validasi pagination sederhana
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        return respons_error(400, "Parameter page dan per_page harus berupa angka.")

    sql = "SELECT * FROM barang WHERE 1=1"
    parameter = []
    if q:
        sql += " AND (nama_barang LIKE ? OR kode_barang LIKE ?)"
        parameter.extend(["%" + q + "%", "%" + q + "%"])
    if kategori:
        sql += " AND kategori = ?"
        parameter.append(kategori)
    if kondisi:
        sql += " AND kondisi = ?"
        parameter.append(kondisi)

    total = query_satu(
        sql.replace("SELECT *", "SELECT COUNT(*)", 1), parameter
    )[0]

    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    parameter.extend([per_page, (page - 1) * per_page])
    daftar = query_banyak(sql, parameter)

    return jsonify(
        {
            "sukses": True,
            "data": [baris_barang_json(b) for b in daftar],
            "meta": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "total_pages": max(1, -(-total // per_page)),
            },
        }
    )


@api_bp.get("/barang/<int:barang_id>")
@wajib_login_api
def api_detail_barang(barang_id):
    """Detail satu barang."""
    b = query_satu("SELECT * FROM barang WHERE id = ?", (barang_id,))
    if b is None:
        return respons_error(404, f"Barang dengan id {barang_id} tidak ditemukan.")
    return jsonify({"sukses": True, "data": baris_barang_json(b)})


@api_bp.post("/barang")
@wajib_admin_api
def api_tambah_barang():
    """Menambah barang baru. Body JSON: kode_barang, nama_barang, kategori, lokasi, jumlah_stok, kondisi, tanggal_pencatatan."""
    data, error = isi_json()
    if error:
        return respons_error(400, error)

    nilai, daftar_error = validasi_form_barang(data)

    if not daftar_error:
        koneksi = get_db()
        sudah_ada = koneksi.execute(
            "SELECT id FROM barang WHERE kode_barang = ?", (nilai["kode_barang"],)
        ).fetchone()
        if sudah_ada:
            return respons_error(
                409, f"Kode barang {nilai['kode_barang']} sudah digunakan."
            )

        koneksi.execute(
            """
            INSERT INTO barang
                (kode_barang, nama_barang, kategori, lokasi, jumlah_stok, kondisi, tanggal_pencatatan, stok_minimum)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                nilai["kode_barang"],
                nilai["nama_barang"],
                nilai["kategori"],
                nilai["lokasi"],
                nilai["jumlah_stok"],
                nilai["kondisi"],
                nilai["tanggal_pencatatan"],
                nilai["stok_minimum"]
                if nilai["stok_minimum"] is not None
                else Config.BATAS_STOK_RENDAH,
            ),
        )
        koneksi.commit()
        baru = query_satu(
            "SELECT * FROM barang WHERE kode_barang = ?", (nilai["kode_barang"],)
        )
        # Barang baru bisa langsung berstatus peringatan (stok 0 / kondisi rusak)
        try:
            sinkronkan_notifikasi_barang(baru["id"], koneksi=koneksi)
        except Exception:
            pass
        return respons_sukses(201, "Barang berhasil ditambahkan.", data=baris_barang_json(baru))

    return respons_error(400, "Input tidak valid.", daftar_error)


@api_bp.put("/barang/<int:barang_id>")
@api_bp.patch("/barang/<int:barang_id>")
@wajib_admin_api
def api_edit_barang(barang_id):
    """Mengubah barang. Body JSON sama seperti POST (semua kolom)."""
    data, error = isi_json()
    if error:
        return respons_error(400, error)

    b = query_satu("SELECT * FROM barang WHERE id = ?", (barang_id,))
    if b is None:
        return respons_error(404, f"Barang dengan id {barang_id} tidak ditemukan.")

    nilai, daftar_error = validasi_form_barang(data)

    if not daftar_error:
        koneksi = get_db()
        sudah_ada = koneksi.execute(
            "SELECT id FROM barang WHERE kode_barang = ? AND id != ?",
            (nilai["kode_barang"], barang_id),
        ).fetchone()
        if sudah_ada:
            return respons_error(
                409, f"Kode barang {nilai['kode_barang']} sudah dipakai barang lain."
            )

        koneksi.execute(
            """
            UPDATE barang
            SET kode_barang = ?, nama_barang = ?, kategori = ?, lokasi = ?,
                jumlah_stok = ?, kondisi = ?, tanggal_pencatatan = ?,
                stok_minimum = ?
            WHERE id = ?
            """,
            (
                nilai["kode_barang"],
                nilai["nama_barang"],
                nilai["kategori"],
                nilai["lokasi"],
                nilai["jumlah_stok"],
                nilai["kondisi"],
                nilai["tanggal_pencatatan"],
                nilai["stok_minimum"]
                if nilai["stok_minimum"] is not None
                else b["stok_minimum"],
                barang_id,
            ),
        )
        koneksi.commit()
        diperbarui = query_satu("SELECT * FROM barang WHERE id = ?", (barang_id,))
        # Stok/kondisi/batas minimum bisa berubah -> sinkronkan notifikasi
        try:
            sinkronkan_notifikasi_barang(barang_id, koneksi=koneksi)
        except Exception:
            pass
        return respons_sukses(200, "Barang berhasil diperbarui.", data=baris_barang_json(diperbarui))

    return respons_error(400, "Input tidak valid.", daftar_error)


@api_bp.delete("/barang/<int:barang_id>")
@wajib_admin_api
def api_hapus_barang(barang_id):
    """Menghapus barang beserta riwayat transaksinya (konsistensi data)."""
    b = query_satu("SELECT * FROM barang WHERE id = ?", (barang_id,))
    if b is None:
        return respons_error(404, f"Barang dengan id {barang_id} tidak ditemukan.")

    koneksi = get_db()
    koneksi.execute("DELETE FROM transaksi WHERE barang_id = ?", (barang_id,))
    koneksi.execute("DELETE FROM barang WHERE id = ?", (barang_id,))
    koneksi.commit()
    return respons_sukses(
        200, f'Barang "{b["nama_barang"]}" beserta riwayat transaksinya dihapus.'
    )


# ======================================================================
# TRANSAKSI (REST)
# ======================================================================
@api_bp.get("/transaksi")
@wajib_login_api
def api_list_transaksi():
    """Daftar transaksi. Filter: jenis (masuk|keluar), barang_id, tanggal_dari, tanggal_sampai."""
    jenis = (request.args.get("jenis") or "").strip()
    barang_id = request.args.get("barang_id", type=int)
    tanggal_dari = (request.args.get("tanggal_dari") or "").strip()
    tanggal_sampai = (request.args.get("tanggal_sampai") or "").strip()

    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        return respons_error(400, "Parameter page dan per_page harus berupa angka.")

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
    if barang_id:
        sql += " AND t.barang_id = ?"
        parameter.append(barang_id)
    if tanggal_dari:
        sql += " AND t.tanggal >= ?"
        parameter.append(tanggal_dari)
    if tanggal_sampai:
        sql += " AND t.tanggal <= ?"
        parameter.append(tanggal_sampai)

    total = query_satu(
        sql.replace(
            "SELECT t.*, b.kode_barang, b.nama_barang, p.nama_lengkap AS pencatat",
            "SELECT COUNT(*)",
            1,
        ),
        parameter,
    )[0]

    sql += " ORDER BY t.tanggal DESC, t.id DESC LIMIT ? OFFSET ?"
    parameter.extend([per_page, (page - 1) * per_page])
    daftar = query_banyak(sql, parameter)

    return jsonify(
        {
            "sukses": True,
            "data": [baris_transaksi_json(t) for t in daftar],
            "meta": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "total_pages": max(1, -(-total // per_page)),
            },
        }
    )


@api_bp.post("/transaksi")
@wajib_login_api
def api_tambah_transaksi():
    """Mencatat transaksi. Body JSON: barang_id, jenis ("masuk"/"keluar"), jumlah, tanggal, keterangan.

    Stok diperbarui otomatis (atomik); transaksi keluar ditolak (409) bila stok kurang.
    """
    data, error = isi_json()
    if error:
        return respons_error(400, error)

    jenis = (str(data.get("jenis") or "")).strip().lower()
    if jenis not in ("masuk", "keluar"):
        return respons_error(400, 'Kolom jenis wajib "masuk" atau "keluar".')

    # Wrapper supaya dict JSON terbaca seperti form oleh validator
    class Pembungkus(dict):
        def get(self, kunci, default=None):
            return super().get(kunci, default)

        def getint(self, kunci, default=None):
            try:
                return int(super().get(kunci, default))
            except (TypeError, ValueError):
                return default

    barang_id, jumlah, tanggal, keterangan, daftar_error = validasi_form_transaksi(
        Pembungkus(data)
    )
    if daftar_error:
        return respons_error(400, "Input tidak valid.", daftar_error)

    # user_id dari token/session API (bukan current_user, karena autentikasi
    # Bearer JWT bersifat stateless dan tidak mengisi session Flask-Login)
    berhasil, pesan, _ = proses_transaksi(
        jenis, barang_id, jumlah, tanggal, keterangan, user_id=request.pengguna_api.id
    )
    if not berhasil:
        # 409 Conflict: transaksi keluar melebihi stok / barang tidak ditemukan
        status = 409 if "melebihi stok" in pesan else 400
        return respons_error(status, pesan)

    terbaru = query_satu(
        """
        SELECT t.*, b.kode_barang, b.nama_barang
        FROM transaksi t JOIN barang b ON t.barang_id = b.id
        ORDER BY t.id DESC LIMIT 1
        """
    )
    stok_terbaru = query_satu("SELECT jumlah_stok FROM barang WHERE id = ?", (barang_id,))[0]
    return respons_sukses(
        201,
        pesan,
        data=baris_transaksi_json(terbaru),
        stok_terbaru=stok_terbaru,
    )


@api_bp.delete("/transaksi/<int:transaksi_id>")
@wajib_admin_api
def api_hapus_transaksi(transaksi_id):
    """Menghapus transaksi dan mengembalikan stok otomatis (admin)."""
    berhasil, pesan = hapus_transaksi_dan_koreksi_stok(transaksi_id)
    if not berhasil:
        return respons_error(400, pesan)
    return respons_sukses(200, pesan)


# ======================================================================
# LAPORAN (REST) — dipertahankan sebagai endpoint kompatibilitas lama.
# Modul utama kini Notifikasi (lihat bagian NOTIFIKASI di bawah).
# ======================================================================
@api_bp.get("/laporan/ringkasan")
@wajib_login_api
def api_ringkasan_laporan():
    """Ringkasan inventaris berdasarkan data aktual di database.

    Endpoint lama dipertahankan agar klien API yang sudah ada tidak rusak;
    untuk fitur baru gunakan GET /api/v1/notifikasi/ringkasan.
    """
    total_jenis = query_satu("SELECT COUNT(*) FROM barang")[0]
    total_unit = query_satu("SELECT COALESCE(SUM(jumlah_stok), 0) FROM barang")[0]

    ringkasan_kondisi = []
    for kondisi in Config.KONDISI_BARANG:
        baris = query_satu(
            "SELECT COUNT(*), COALESCE(SUM(jumlah_stok), 0) FROM barang WHERE kondisi = ?",
            (kondisi,),
        )
        ringkasan_kondisi.append(
            {
                "kondisi": kondisi,
                "jumlah_jenis": baris[0],
                "jumlah_unit": baris[1],
            }
        )

    barang_stok_rendah = query_banyak(
        """
        SELECT * FROM barang WHERE jumlah_stok <= stok_minimum
        ORDER BY jumlah_stok ASC, nama_barang ASC
        """
    )

    total_masuk = query_satu(
        "SELECT COALESCE(SUM(jumlah), 0) FROM transaksi WHERE jenis = 'masuk'"
    )[0]
    total_keluar = query_satu(
        "SELECT COALESCE(SUM(jumlah), 0) FROM transaksi WHERE jenis = 'keluar'"
    )[0]

    return jsonify(
        {
            "sukses": True,
            "data": {
                "total_jenis_barang": total_jenis,
                "total_unit_barang": total_unit,
                "ringkasan_kondisi": ringkasan_kondisi,
                "total_barang_masuk": total_masuk,
                "total_barang_keluar": total_keluar,
                "batas_stok_rendah": Config.BATAS_STOK_RENDAH,
                "barang_stok_rendah": [baris_barang_json(b) for b in barang_stok_rendah],
                "dibuat_pada": date.today().strftime("%Y-%m-%d"),
            },
        }
    )


# ======================================================================
# NOTIFIKASI & PERINGATAN STOK (REST) — modul utama pengganti Laporan
# ======================================================================
def _parameter_notifikasi_dari_args():
    """Menyiapkan filter notifikasi dari query string API (validasi aman)."""
    kategori = (request.args.get("kategori") or "semua").strip()
    if kategori not in KELOMPOK_KATEGORI:
        kategori = "semua"
    status = (request.args.get("status") or "").strip()
    if status not in ("", "belum", "sudah"):
        status = ""
    q = (request.args.get("q") or "").strip()
    return kategori, status, q


def _sql_filter_notifikasi(kategori, status, q):
    """Membangun klausa WHERE + parameter untuk filter notifikasi."""
    sql = " WHERE 1=1"
    parameter = []

    if kategori != "semua":
        jenis_kelompok = KELOMPOK_KATEGORI[kategori]
        penanda = ", ".join("?" for _ in jenis_kelompok)
        sql += f" AND jenis IN ({penanda})"
        parameter.extend(jenis_kelompok)

    if status == "belum":
        sql += " AND status_baca = 0"
    elif status == "sudah":
        sql += " AND status_baca = 1"

    if q:
        sql += " AND (nama_barang LIKE ? OR kode_barang LIKE ?)"
        parameter.extend(["%" + q + "%", "%" + q + "%"])

    return sql, parameter


@api_bp.get("/notifikasi")
@wajib_login_api
def api_list_notifikasi():
    """Daftar notifikasi. Filter: kategori (semua|stok_menipis|stok_habis|kondisi),
    status (belum|sudah), q (nama/kode barang). Pagination: page, per_page."""
    kategori, status, q = _parameter_notifikasi_dari_args()

    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        return respons_error(400, "Parameter page dan per_page harus berupa angka.")

    sql = "SELECT * FROM notifikasi"
    klausa, parameter = _sql_filter_notifikasi(kategori, status, q)
    sql += klausa

    total = query_satu(sql.replace("SELECT *", "SELECT COUNT(*)", 1), parameter)[0]

    sql += " ORDER BY dibuat_pada DESC, id DESC LIMIT ? OFFSET ?"
    parameter.extend([per_page, (page - 1) * per_page])
    daftar = query_banyak(sql, parameter)

    return jsonify(
        {
            "sukses": True,
            "data": [baris_notifikasi_json(n) for n in daftar],
            "meta": {
                "page": page,
                "per_page": per_page,
                "total": int(total),
                "total_pages": max(1, -(-int(total) // per_page)),
            },
        }
    )


@api_bp.get("/notifikasi/ringkasan")
@wajib_login_api
def api_ringkasan_notifikasi():
    """Ringkasan jumlah notifikasi belum dibaca per kategori + data pendukung."""
    ringkasan = hitung_belum_dibaca()

    barang_habis = query_banyak(
        "SELECT * FROM barang WHERE jumlah_stok <= 0 ORDER BY nama_barang ASC"
    )
    barang_menipis = query_banyak(
        "SELECT * FROM barang WHERE jumlah_stok > 0 AND jumlah_stok <= stok_minimum "
        "ORDER BY jumlah_stok ASC, nama_barang ASC"
    )
    barang_kondisi = query_banyak(
        "SELECT * FROM barang WHERE kondisi IN (?, ?) ORDER BY nama_barang ASC",
        ("Rusak Ringan", "Rusak Berat"),
    )

    return jsonify(
        {
            "sukses": True,
            "data": {
                "belum_dibaca": ringkasan,
                "barang_stok_habis": [baris_barang_json(b) for b in barang_habis],
                "barang_stok_menipis": [baris_barang_json(b) for b in barang_menipis],
                "barang_perlu_diperiksa": [
                    baris_barang_json(b) for b in barang_kondisi
                ],
                "dibuat_pada": date.today().strftime("%Y-%m-%d"),
            },
        }
    )


@api_bp.post("/notifikasi/<int:notifikasi_id>/tandai-dibaca")
@wajib_login_api
def api_tandai_dibaca(notifikasi_id):
    """Menandai satu notifikasi sebagai sudah dibaca."""
    from datetime import datetime

    k = get_db()
    kursor = k.execute(
        "UPDATE notifikasi SET status_baca = 1, dibaca_pada = ? "
        "WHERE id = ? AND status_baca = 0",
        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), notifikasi_id),
    )
    k.commit()
    if not kursor.rowcount:
        return respons_error(404, "Notifikasi tidak ditemukan atau sudah dibaca.")
    n = query_satu("SELECT * FROM notifikasi WHERE id = ?", (notifikasi_id,))
    return respons_sukses(200, "Notifikasi ditandai sudah dibaca.", data=baris_notifikasi_json(n))


@api_bp.post("/notifikasi/tandai-semua-dibaca")
@wajib_login_api
def api_tandai_semua_dibaca():
    """Menandai semua notifikasi (atau per kategori) sebagai sudah dibaca."""
    from datetime import datetime

    kategori, _status, _q = _parameter_notifikasi_dari_args()
    k = get_db()
    sql = "UPDATE notifikasi SET status_baca = 1, dibaca_pada = ? WHERE status_baca = 0"
    parameter = [datetime.now().strftime("%Y-%m-%d %H:%M:%S")]

    jenis_kelompok = KELOMPOK_KATEGORI[kategori]
    if kategori != "semua":
        penanda = ", ".join("?" for _ in jenis_kelompok)
        sql += f" AND jenis IN ({penanda})"
        parameter.extend(jenis_kelompok)

    kursor = k.execute(sql, parameter)
    k.commit()
    return respons_sukses(
        200, f"{kursor.rowcount or 0} notifikasi ditandai sudah dibaca.",
        jumlah=int(kursor.rowcount or 0),
    )


@api_bp.delete("/notifikasi/<int:notifikasi_id>")
@wajib_admin_api
def api_hapus_notifikasi(notifikasi_id):
    """Menghapus satu notifikasi (hanya admin)."""
    k = get_db()
    kursor = k.execute("DELETE FROM notifikasi WHERE id = ?", (notifikasi_id,))
    k.commit()
    if not kursor.rowcount:
        return respons_error(404, "Notifikasi tidak ditemukan.")
    return respons_sukses(200, "Notifikasi berhasil dihapus.")


@api_bp.post("/notifikasi/periksa")
@wajib_admin_api
def api_periksa_notifikasi():
    """Menjalankan pemeriksaan stok & kondisi seluruh barang (admin)."""
    jumlah_dibuat, jumlah_barang = sinkronkan_semua_notifikasi()
    return respons_sukses(
        200,
        f"Pemeriksaan selesai untuk {jumlah_barang} barang.",
        jumlah_notifikasi_baru=jumlah_dibuat,
        jumlah_barang=jumlah_barang,
    )
