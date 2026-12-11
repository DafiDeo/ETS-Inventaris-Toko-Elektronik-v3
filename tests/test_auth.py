"""Uji authentication: login, logout, proteksi halaman, dan kelola pengguna."""


def test_halaman_utama_login_inline_dan_proteksi_halaman(klien):
    """Halaman utama menampilkan formulir login (200); halaman lain dialihkan."""
    hasil = klien.get("/")
    assert hasil.status_code == 200
    assert b"Masuk ke Sistem" in hasil.data

    # Halaman terlindungi dialihkan ke halaman utama dengan parameter next
    hasil = klien.get("/barang")
    assert hasil.status_code == 302
    assert "/?next=" in hasil.headers["Location"]

    # Setelah login lewat halaman utama, dashboard tampil
    hasil = klien.post(
        "/login", data={"username": "admin", "password": "admin123"}
    )
    assert hasil.status_code == 302
    hasil = klien.get("/")
    assert hasil.status_code == 200
    assert b"Dashboard" in hasil.data


def test_login_gagal_password_salah(klien):
    hasil = klien.post(
        "/login", data={"username": "admin", "password": "bukan-password"}
    )
    assert hasil.status_code == 200  # kembali ke halaman login
    assert b"Username atau password salah" in hasil.data


def test_login_gagal_username_tidak_ada(klien):
    hasil = klien.post(
        "/login", data={"username": "hantu", "password": "apapun123"}
    )
    assert b"Username atau password salah" in hasil.data


def test_login_admin_berhasil_lalu_logout(klien_admin):
    hasil = klien_admin.get("/")
    assert hasil.status_code == 200
    assert b"Administrator Sistem" in hasil.data

    # Logout (POST)
    hasil = klien_admin.post("/logout")
    assert hasil.status_code == 302
    # Setelah logout, dashboard tidak lagi bisa diakses: halaman utama
    # kembali menampilkan formulir login (200) tanpa data inventaris
    hasil = klien_admin.get("/")
    assert hasil.status_code == 200
    assert b"Masuk ke Sistem" in hasil.data
    assert b"Total Jenis Barang" not in hasil.data


def test_logout_hanya_post(klien_admin):
    """Logout lewat GET tidak diperbolehkan (405) agar tidak bisa dipicu link."""
    hasil = klien_admin.get("/logout")
    assert hasil.status_code == 405


def test_akun_nonaktif_tidak_bisa_login(app, klien, db):
    db.execute(
        "UPDATE pengguna SET aktif = 0 WHERE username = 'staff'"
    )
    db.commit()
    hasil = klien.post("/login", data={"username": "staff", "password": "staff123"})
    assert b"dinonaktifkan" in hasil.data


def test_rbac_staff_ditolak_di_menu_admin(klien_staff):
    """Staff ditolak 403 pada fitur khusus admin (penghapusan via POST)."""
    for url, metode in (
        ("/barang/tambah", "GET"),
        ("/barang/edit/1", "GET"),
        ("/pengguna", "GET"),
        ("/barang/hapus/1", "POST"),
        ("/transaksi/hapus/1", "POST"),
    ):
        hasil = klien_staff.post(url) if metode == "POST" else klien_staff.get(url)
        assert hasil.status_code == 403, f"URL {url} harus 403 untuk staff"


def test_rbac_staff_boleh_lihat_dan_transaksi(klien_staff):
    """Staff dapat melihat dashboard, barang, transaksi, dan modul notifikasi.

    Catatan: URL /laporan diganti modul Notifikasi & Peringatan Stok (/notifikasi)
    sesuai pengembangan versi ini; cakupan RBAC yang sama diuji pada halaman baru.
    """
    for url in ("/", "/barang", "/barang-masuk", "/barang-keluar", "/notifikasi", "/riwayat-transaksi"):
        hasil = klien_staff.get(url)
        assert hasil.status_code == 200, f"URL {url} harus 200 untuk staff"

    # Modul laporan lama dinonaktifkan: /laporan tidak lagi tersedia (404)
    assert klien_staff.get("/laporan").status_code == 404


def test_rbac_admin_boleh_semua(klien_admin):
    for url in ("/barang/tambah", "/barang/edit/1", "/pengguna", "/pengguna/tambah"):
        hasil = klien_admin.get(url)
        assert hasil.status_code == 200, f"URL {url} harus 200 untuk admin"


def test_admin_dapat_registrasi_pengguna_baru(klien_admin, db):
    """Registrasi akun baru oleh admin melalui Kelola Pengguna."""
    hasil = klien_admin.post(
        "/pengguna/tambah",
        data={
            "username": "budi",
            "nama_lengkap": "Budi Santoso",
            "email": "budi@kantor.id",
            "role": "staff",
            "aktif": "1",
            "password": "sandirahasia1",
            "konfirmasi_password": "sandirahasia1",
        },
        follow_redirects=True,
    )
    assert hasil.status_code == 200
    assert b"berhasil didaftarkan" in hasil.data
    baris = db.execute("SELECT * FROM pengguna WHERE username = 'budi'").fetchone()
    assert baris is not None
    assert baris["role"] == "staff"
    assert baris["password_hash"] != "sandirahasia1"  # tersimpan sebagai hash


def test_username_kembar_ditolak(klien_admin):
    data = {
        "username": "admin",  # sudah ada
        "nama_lengkap": "Duplikat",
        "email": "",
        "role": "staff",
        "aktif": "1",
        "password": "sandirahasia1",
        "konfirmasi_password": "sandirahasia1",
    }
    hasil = klien_admin.post("/pengguna/tambah", data=data, follow_redirects=True)
    assert b"sudah digunakan" in hasil.data


def test_password_minimal_8_karakter(klien_admin):
    hasil = klien_admin.post(
        "/pengguna/tambah",
        data={
            "username": "pendek",
            "nama_lengkap": "Pendek",
            "email": "",
            "role": "staff",
            "aktif": "1",
            "password": "123",
            "konfirmasi_password": "123",
        },
        follow_redirects=True,
    )
    assert b"minimal 8 karakter" in hasil.data


def test_tidak_bisa_hapus_diri_sendiri(klien_admin, db):
    id_admin = db.execute(
        "SELECT id FROM pengguna WHERE username = 'admin'"
    ).fetchone()[0]
    hasil = klien_admin.post(
        f"/pengguna/hapus/{id_admin}", follow_redirects=True
    )
    assert b"tidak dapat menghapus akun Anda sendiri" in hasil.data


def test_admin_terakhir_tidak_bisa_dihapus(app, klien, db):
    """Admin kedua bisa dihapus; admin terakhir (satu-satunya aktif) tidak bisa."""
    # Login sebagai admin pertama
    klien = app.test_client()
    assert klien.post("/login", data={"username": "admin", "password": "admin123"}).status_code == 302

    # Buat admin kedua lewat alur normal (password valid)
    klien.post(
        "/pengguna/tambah",
        data={
            "username": "admin2",
            "nama_lengkap": "Admin Dua",
            "email": "",
            "role": "admin",
            "aktif": "1",
            "password": "passworddua22",
            "konfirmasi_password": "passworddua22",
        },
    )
    id_admin2 = db.execute(
        "SELECT id FROM pengguna WHERE username = 'admin2'"
    ).fetchone()[0]
    id_admin1 = db.execute(
        "SELECT id FROM pengguna WHERE username = 'admin'"
    ).fetchone()[0]

    # Dua admin aktif: admin pertama boleh menghapus admin kedua
    hasil = klien.post(f"/pengguna/hapus/{id_admin2}", follow_redirects=True)
    assert b"berhasil dihapus" in hasil.data

    # Kini admin1 adalah satu-satunya admin aktif. Mencoba menghapus akun
    # sendiri tertangkap proteksi hapus-diri (aturan pertama), sehingga
    # admin terakhir tetap tidak bisa hilang lewat jalur mana pun.
    hasil = klien.post(f"/pengguna/hapus/{id_admin1}", follow_redirects=True)
    assert (
        b"tidak dapat menghapus akun Anda sendiri" in hasil.data
        or b"Admin terakhir tidak dapat dihapus" in hasil.data
    )
    assert db.execute("SELECT COUNT(*) FROM pengguna WHERE role = 'admin'").fetchone()[0] == 1

    # Proteksi admin terakhir pada route edit: tidak boleh menurunkan
    # role diri sendiri menjadi staff (akan menghilangkan admin terakhir)
    hasil = klien.post(
        f"/pengguna/edit/{id_admin1}",
        data={
            "username": "admin",
            "nama_lengkap": "Administrator Sistem",
            "email": "",
            "role": "staff",
            "aktif": "1",
            "password": "",
            "konfirmasi_password": "",
        },
        follow_redirects=True,
    )
    assert b"admin terakhir" in hasil.data
    baris = db.execute("SELECT role FROM pengguna WHERE id = ?", (id_admin1,)).fetchone()
    assert baris["role"] == "admin"  # role tidak berubah
