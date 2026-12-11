"""Autentikasi JWT (JSON Web Token) untuk REST API — /api/v1.

Mengapa JWT?
- REST API idealnya bersifat stateless: klien seperti Postman, aplikasi
  mobile, atau integrasi antar sistem tidak selalu menyimpan/menerima
  cookie session browser.
- JWT memungkinkan endpoint API dilindungi menggunakan header
  `Authorization: Bearer <token>` tanpa menyimpan state sesi di server.

Standar implementasi pada proyek ini:
- Algoritma penandatanganan : HS256 (HMAC-SHA256).
- Kunci rahasia             : environment variable JWT_SECRET_KEY;
                              bila kosong dipakai SECRET_KEY session.
- Penerbitan token          : POST /api/v1/auth/token (username + password
                              diverifikasi ke database, hash dicek dengan
                              Werkzeug — password TIDAK pernah masuk token).
- Masa berlaku              : klaim `exp` = JWT_EXPIRE_MENIT menit
                              (default 60) sejak terbit.
- Klaim token               : sub (id pengguna), username, role,
                              iat (terbit), exp (kedaluwarsa),
                              jti (id unik token), typ ("akses").
- Verifikasi                : tanda tangan, masa berlaku, tipe token,
                              lalu pengguna dicek ULANG ke database agar
                              akun yang dinonaktifkan/dihapus langsung
                              kehilangan akses (revokasi efektif).

Modul ini hanya dipakai blueprint API; halaman web tetap memakai session
Flask-Login yang dilindungi CSRF (lihat auth.py dan decorators.py).
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from .db import query_satu

# Tipe token yang diterima (mencegah token lain dipakai selang-seling)
TIPE_TOKEN = "akses"


def kunci_jwt(app_config=None):
    """Mengambil kunci penandatanganan JWT dari konfigurasi aplikasi.

    Prioritas: JWT_SECRET_KEY (khusus API) -> SECRET_KEY (session Flask).
    """
    if app_config is not None:
        return app_config.get("JWT_SECRET_KEY") or app_config.get("SECRET_KEY")
    # Fallback bila dipanggil di luar context (tidak terjadi pada alur normal)
    return os.environ.get("JWT_SECRET_KEY") or os.environ.get("SECRET_KEY", "")


def buat_token_akses(baris_pengguna, app_config=None):
    """Membuat JWT access token untuk pengguna yang sudah terverifikasi.

    :param baris_pengguna: sqlite3.Row tabel `pengguna`.
    :param app_config: konfigurasi Flask (opsional; dipakai saat context aktif).
    :returns: string token JWT.
    """
    from .config import Config  # impor lokal agar tidak circular

    config = app_config
    if config is None:
        from flask import current_app

        config = current_app.config

    masa_berlaku = int(config.get("JWT_EXPIRE_MENIT", 60))
    sekarang = datetime.now(timezone.utc)

    payload = {
        # RFC 7519: klaim `sub` (subject) wajib berupa string.
        # PyJWT >= 2.10 menegakkan aturan ini saat verifikasi.
        "sub": str(baris_pengguna["id"]),               # subject: id pengguna
        "username": baris_pengguna["username"],
        "role": baris_pengguna["role"],
        "iat": sekarang,                                # issued at
        "exp": sekarang + timedelta(minutes=masa_berlaku),
        "jti": uuid.uuid4().hex,                        # id unik token
        "typ": TIPE_TOKEN,
    }
    return jwt.encode(payload, kunci_jwt(config), algorithm="HS256")


def verifikasi_token(token):
    """Memverifikasi JWT dan mengembalikan payload-nya (dict) atau None.

    Token ditolak (None) bila:
    - tanda tangan tidak cocok (token dipalsukan / kunci berbeda),
    - sudah kedaluwarsa (klaim exp lewat),
    - tipe token bukan "akses",
    - format token rusak atau klaim wajib hilang.
    """
    try:
        payload = jwt.decode(token, kunci_jwt(), algorithms=["HS256"])
    except jwt.PyJWTError:
        # Mencakup InvalidSignatureError, ExpiredSignatureError,
        # DecodeError, InvalidTokenError, dsb.
        return None

    if payload.get("typ") != TIPE_TOKEN:
        return None
    if payload.get("sub") is None or payload.get("role") not in ("admin", "staff"):
        return None
    return payload


def pengguna_dari_token(token):
    """Mengembalikan objek Pengguna dari token yang valid, atau None.

    Pengguna dicek ulang ke database: token milik akun yang sudah
    dihapus/dinonaktifkan otomatis ditolak meskipun tanda tangannya sah.
    """
    from .auth import Pengguna

    payload = verifikasi_token(token)
    if payload is None:
        return None

    baris = query_satu(
        "SELECT * FROM pengguna WHERE id = ?", (int(payload["sub"]),)
    )
    if baris is None or not baris["aktif"]:
        return None
    return Pengguna(baris)
