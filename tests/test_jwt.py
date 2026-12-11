"""Pengujian autentikasi JWT untuk REST API (/api/v1).

Menguji alur lengkap sesuai ketentuan pengembangan:
- POST /api/v1/auth/token menerbitkan JWT untuk kredensial yang benar.
- Token melindungi seluruh endpoint: tanpa token -> 401, token salah
  (dipalsukan/korup) -> 401, token kedaluwarsa -> 401.
- RBAC lewat token: staff ditolak di endpoint admin (403), admin diizinkan.
- Token akun yang dinonaktifkan/dihapus otomatis ditolak.
- Mode session lama tetap berfungsi (kompatibilitas tidak rusak).
"""

import time

import jwt as pyjwt

from inventaris.jwt_auth import verifikasi_token

# 
# Pembantu
# 
def dapatkan_token(klien, username="admin", password="admin123"):
    """Meminta JWT access token dan mengembalikan (respons, token)."""
    hasil = klien.post(
        "/api/v1/auth/token", json={"username": username, "password": password}
    )
    return hasil, (hasil.get_json() or {}).get("token")


def header_bearer(token):
    """Membangun header Authorization untuk klien uji."""
    return {"Authorization": f"Bearer {token}"}


# 
# Penerbitan token
# 
def test_token_berhasil_diterbitkan(klien):
    hasil, token = dapatkan_token(klien, "admin", "admin123")
    assert hasil.status_code == 200
    assert token  # token ada

    isi = hasil.get_json()
    assert isi["sukses"] is True
    assert isi["token_type"] == "Bearer"
    assert isi["expired_in"] > 0
    assert isi["user"]["role"] == "admin"

    # Struktur token: HS256, klaim lengkap (sub berupa string sesuai RFC 7519)
    payload = pyjwt.decode(token, options={"verify_signature": False})
    assert int(payload["sub"]) == isi["user"]["id"]
    assert payload["username"] == "admin"
    assert payload["role"] == "admin"
    assert payload["typ"] == "akses"
    assert "exp" in payload and "jti" in payload


def test_token_kredensial_salah_401(klien):
    hasil, _ = dapatkan_token(klien, "admin", "password-ngawur")
    assert hasil.status_code == 401
    assert hasil.get_json()["sukses"] is False


def test_token_username_tidak_ada_401(klien):
    hasil, _ = dapatkan_token(klien, "pengguna_hantu", "bebas123")
    assert hasil.status_code == 401


def test_token_body_tanpa_password_400(klien):
    hasil = klien.post("/api/v1/auth/token", json={"username": "admin"})
    assert hasil.status_code == 400


def test_token_body_bukan_json_400(klien):
    hasil = klien.post(
        "/api/v1/auth/token",
        data="ini bukan json",
        content_type="text/plain",
    )
    assert hasil.status_code == 400


def test_token_akun_nonaktif_403(klien, db):
    # Admin menonaktifkan akun staff lewat database (skenario penguatan keamanan)
    db.execute("UPDATE pengguna SET aktif = 0 WHERE username = 'staff'")
    db.commit()
    hasil, _ = dapatkan_token(klien, "staff", "staff123")
    assert hasil.status_code == 403


# 
# Proteksi endpoint dengan Bearer token
# 
def test_endpoint_tanpa_auth_401(klien):
    hasil = klien.get("/api/v1/barang")
    assert hasil.status_code == 401
    # Pesan mengarahkan cara autentikasi
    assert "auth/token" in hasil.get_json()["pesan"]


def test_endpoint_bearer_token_valid_200(klien):
    _, token = dapatkan_token(klien, "admin", "admin123")
    hasil = klien.get("/api/v1/barang", headers=header_bearer(token))
    assert hasil.status_code == 200
    assert hasil.get_json()["sukses"] is True
    assert isinstance(hasil.get_json()["data"], list)


def test_endpoint_me_dengan_bearer_token(klien):
    _, token = dapatkan_token(klien, "staff", "staff123")
    hasil = klien.get("/api/v1/auth/me", headers=header_bearer(token))
    assert hasil.status_code == 200
    user = hasil.get_json()["user"]
    assert user["username"] == "staff"
    assert user["role"] == "staff"


def test_endpoint_token_dipalsukan_401(klien):
    # Token dengan tanda tangan asal-asalan (kunci berbeda)
    token_palsu = pyjwt.encode(
        {"sub": "1", "role": "admin", "typ": "akses", "exp": int(time.time()) + 300},
        "kunci-yang-salah-tapi-panjangnya-32-byte",
        algorithm="HS256",
    )
    hasil = klien.get("/api/v1/barang", headers=header_bearer(token_palsu))
    assert hasil.status_code == 401


def test_endpoint_token_korup_401(klien):
    hasil = klien.get("/api/v1/barang", headers=header_bearer("ini.bukan.token"))
    assert hasil.status_code == 401


def test_endpoint_token_tipe_salah_401(klien):
    # Token sah tapi tipe bukan "akses" (misal token jenis lain) harus ditolak
    from inventaris.jwt_auth import kunci_jwt

    dari_app = klien.application
    with dari_app.app_context():
        token_tipe_lain = pyjwt.encode(
            {
                "sub": "1",
                "role": "admin",
                "typ": "refresh",
                "exp": int(time.time()) + 300,
            },
            kunci_jwt(dari_app.config),
            algorithm="HS256",
        )
    hasil = klien.get("/api/v1/barang", headers=header_bearer(token_tipe_lain))
    assert hasil.status_code == 401


def test_token_kedaluwarsa_ditolak_401(app, klien):
    # Buat token yang sudah kedaluwarsa (exp di masa lalu)
    from inventaris.jwt_auth import kunci_jwt

    token_kadaluarsa = pyjwt.encode(
        {
            "sub": "1",
            "username": "admin",
            "role": "admin",
            "typ": "akses",
            "iat": int(time.time()) - 7200,
            "exp": int(time.time()) - 3600,
            "jti": "uji-kedaluwarsa",
        },
        kunci_jwt(app.config),
        algorithm="HS256",
    )
    assert verifikasi_token(token_kadaluarsa) is None

    hasil = klien.get("/api/v1/barang", headers=header_bearer(token_kadaluarsa))
    assert hasil.status_code == 401


def test_token_akun_dinonaktifkan_ditolak_401(klien, db):
    # Token diterbitkan saat akun masih aktif, lalu akun dinonaktifkan:
    # verifikasi ulang ke database membuat token langsung tidak berlaku.
    _, token = dapatkan_token(klien, "staff", "staff123")
    db.execute("UPDATE pengguna SET aktif = 0 WHERE username = 'staff'")
    db.commit()

    hasil = klien.get("/api/v1/barang", headers=header_bearer(token))
    assert hasil.status_code == 401


def test_token_akun_dihapus_ditolak_401(klien, db):
    _, token = dapatkan_token(klien, "staff", "staff123")
    db.execute("DELETE FROM pengguna WHERE username = 'staff'")
    db.commit()

    hasil = klien.get("/api/v1/barang", headers=header_bearer(token))
    assert hasil.status_code == 401


# 
# RBAC melalui JWT (role-based authorization)
# 
def test_rbac_staff_token_ditolak_di_endpoint_admin_403(klien):
    _, token_staff = dapatkan_token(klien, "staff", "staff123")

    # POST barang = endpoint admin
    hasil = klien.post(
        "/api/v1/barang",
        headers=header_bearer(token_staff),
        json={
            "kode_barang": "INV-999",
            "nama_barang": "Barang Uji",
            "kategori": "Elektronik",
            "lokasi": "Gudang",
            "jumlah_stok": 5,
            "kondisi": "Baik",
        },
    )
    assert hasil.status_code == 403

    # DELETE transaksi juga endpoint admin
    hasil = klien.delete("/api/v1/transaksi/1", headers=header_bearer(token_staff))
    assert hasil.status_code == 403


def test_rbac_admin_token_boleh_crud_lengkap(klien):
    _, token_admin = dapatkan_token(klien, "admin", "admin123")
    h = header_bearer(token_admin)

    # POST -> 201
    tambah = klien.post(
        "/api/v1/barang",
        headers=h,
        json={
            "kode_barang": "INV-JWT-1",
            "nama_barang": "Monitor Uji JWT",
            "kategori": "Elektronik",
            "lokasi": "Ruang Uji",
            "jumlah_stok": 7,
            "kondisi": "Baik",
        },
    )
    assert tambah.status_code == 201
    barang_id = tambah.get_json()["data"]["id"]

    # PUT -> 200
    ubah = klien.put(
        f"/api/v1/barang/{barang_id}",
        headers=h,
        json={
            "kode_barang": "INV-JWT-1",
            "nama_barang": "Monitor Uji JWT (diedit)",
            "kategori": "Elektronik",
            "lokasi": "Ruang Uji",
            "jumlah_stok": 9,
            "kondisi": "Baik",
        },
    )
    assert ubah.status_code == 200

    # POST transaksi keluar (staff boleh) dengan token admin -> 201, stok 9-2=7
    transaksi = klien.post(
        "/api/v1/transaksi",
        headers=h,
        json={"barang_id": barang_id, "jenis": "keluar", "jumlah": 2, "keterangan": "Uji"},
    )
    assert transaksi.status_code == 201
    assert transaksi.get_json()["stok_terbaru"] == 7

    # DELETE -> 200
    hapus = klien.delete(f"/api/v1/barang/{barang_id}", headers=h)
    assert hapus.status_code == 200


def test_rbac_staff_token_boleh_transaksi_tapi_tidak_crud(klien):
    _, token_staff = dapatkan_token(klien, "staff", "staff123")
    h = header_bearer(token_staff)

    # Staff boleh mencatat transaksi masuk pada barang yang ada
    hasil = klien.post(
        "/api/v1/transaksi",
        headers=h,
        json={"barang_id": 1, "jenis": "masuk", "jumlah": 3, "keterangan": "Masuk uji staff"},
    )
    assert hasil.status_code == 201

    # Staff tidak boleh menambah barang
    hasil = klien.post(
        "/api/v1/barang",
        headers=h,
        json={
            "kode_barang": "INV-777",
            "nama_barang": "Barang Staff",
            "kategori": "Lainnya",
            "lokasi": "Gudang",
            "jumlah_stok": 1,
            "kondisi": "Baik",
        },
    )
    assert hasil.status_code == 403


# 
# Kompatibilitas: mode session lama tetap berfungsi berdampingan dengan JWT
# 
def test_session_mode_masih_berfungsi(api_admin):
    """Klien lama yang memakai session cookie tidak boleh rusak."""
    hasil = api_admin.get("/api/v1/barang")
    assert hasil.status_code == 200


def test_header_authorization_mengabaikan_session(api_admin, klien):
    """Bila Authorization header dikirim, token yang menentukan (bukan session)."""
    _, token_staff = dapatkan_token(klien, "staff", "staff123")

    # api_admin sudah login admin via session, tetapi header membawa token staff:
    # endpoint admin harus tetap ditolak karena token staff yang dipakai.
    hasil = api_admin.post(
        "/api/v1/barang",
        headers=header_bearer(token_staff),
        json={
            "kode_barang": "INV-888",
            "nama_barang": "Barang",
            "kategori": "Lainnya",
            "lokasi": "Gudang",
            "jumlah_stok": 1,
            "kondisi": "Baik",
        },
    )
    assert hasil.status_code == 403


def test_authorization_header_bukan_bearer_diperlakukan_sebagai_tidak_login(klien):
    hasil = klien.get("/api/v1/barang", headers={"Authorization": "Basic abcdef"})
    assert hasil.status_code == 401
