"""Uji REST API /api/v1: autentikasi, CRUD, status code, dan otorisasi."""


def test_api_tanpa_login_401(klien):
    hasil = klien.get("/api/v1/barang")
    assert hasil.status_code == 401
    isi = hasil.get_json()
    assert isi["sukses"] is False


def test_api_login_kredensial_salah_401(klien):
    hasil = klien.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "salah"},
    )
    assert hasil.status_code == 401


def test_api_login_body_rusak_400(klien):
    hasil = klien.post(
        "/api/v1/auth/login",
        data="bukan-json",
        content_type="text/plain",
    )
    assert hasil.status_code == 400


def test_api_login_logout_me(api_admin):
    hasil = api_admin.get("/api/v1/auth/me")
    assert hasil.status_code == 200
    assert hasil.get_json()["user"]["role"] == "admin"

    hasil = api_admin.post("/api/v1/auth/logout")
    assert hasil.status_code == 200
    hasil = api_admin.get("/api/v1/auth/me")
    assert hasil.status_code == 401


# 
# CRUD Barang
# 
def test_api_list_barang(api_admin):
    hasil = api_admin.get("/api/v1/barang")
    assert hasil.status_code == 200
    isi = hasil.get_json()
    assert isi["sukses"] is True
    assert len(isi["data"]) == 8          # data contoh ETS
    assert isi["meta"]["total"] == 8
    kolom = set(isi["data"][0].keys())
    assert {"id", "kode_barang", "nama_barang", "jumlah_stok", "kondisi"} <= kolom


def test_api_list_barang_filter_dan_pagination(api_admin):
    hasil = api_admin.get("/api/v1/barang?kategori=Laptop+%26+Komputer&per_page=2&page=1")
    isi = hasil.get_json()
    assert len(isi["data"]) == 2
    assert all(b["kategori"] == "Laptop & Komputer" for b in isi["data"])

    hasil = api_admin.get("/api/v1/barang?q=laptop")
    isi = hasil.get_json()
    assert isi["meta"]["total"] == 1
    assert isi["data"][0]["nama_barang"] == "Laptop Lenovo ThinkPad"

    # Parameter bukan angka -> 400
    hasil = api_admin.get("/api/v1/barang?page=abc")
    assert hasil.status_code == 400


def test_api_detail_barang_404(api_admin):
    hasil = api_admin.get("/api/v1/barang/9999")
    assert hasil.status_code == 404


def test_api_tambah_barang_201_dan_kembar_409(api_admin, db):
    data_baru = {
        "kode_barang": "INV-200",
        "nama_barang": "Mic Wireless",
        "kategori": "Elektronik",
        "lokasi": "Ruang Laboratorium 1",
        "jumlah_stok": 6,
        "kondisi": "Baik",
    }
    hasil = api_admin.post("/api/v1/barang", json=data_baru)
    assert hasil.status_code == 201
    isi = hasil.get_json()
    assert isi["data"]["kode_barang"] == "INV-200"

    # Kode kembar -> 409 Conflict
    hasil = api_admin.post("/api/v1/barang", json=data_baru)
    assert hasil.status_code == 409

    # Validasi gagal -> 400 dengan detail
    hasil = api_admin.post(
        "/api/v1/barang", json={"kode_barang": "INV-201", "nama_barang": ""}
    )
    assert hasil.status_code == 400
    assert isinstance(hasil.get_json()["detail"], list)


def test_api_tambah_barang_staff_403(api_staff):
    hasil = api_staff.post(
        "/api/v1/barang",
        json={
            "kode_barang": "INV-300",
            "nama_barang": "X",
            "kategori": "X",
            "lokasi": "X",
            "jumlah_stok": 1,
            "kondisi": "Baik",
        },
    )
    assert hasil.status_code == 403
    assert b"admin" in hasil.data


def test_api_edit_barang_put(api_admin, db):
    hasil = api_admin.put(
        "/api/v1/barang/1",
        json={
            "kode_barang": "INV-001",
            "nama_barang": "Laptop Lenovo ThinkPad",
            "kategori": "Elektronik",
            "lokasi": "Ruang Kelas A",
            "jumlah_stok": 10,
            "kondisi": "Baik",
            "tanggal_pencatatan": "2025-01-10",
        },
    )
    assert hasil.status_code == 200
    assert hasil.get_json()["data"]["lokasi"] == "Ruang Kelas A"
    baris = db.execute("SELECT jumlah_stok FROM barang WHERE id = 1").fetchone()
    assert baris["jumlah_stok"] == 10

    # Method tidak didukung pada endpoint detail
    hasil = api_admin.post("/api/v1/barang/1", json={})
    assert hasil.status_code == 405


def test_api_hapus_barang(api_admin, db):
    hasil = api_admin.delete("/api/v1/barang/8")
    assert hasil.status_code == 200
    assert db.execute("SELECT COUNT(*) FROM barang WHERE id = 8").fetchone()[0] == 0
    # Riwayat transaksi ikut terhapus (konsistensi)
    assert db.execute(
        "SELECT COUNT(*) FROM transaksi WHERE barang_id = 8"
    ).fetchone()[0] == 0

    hasil = api_admin.delete("/api/v1/barang/8")
    assert hasil.status_code == 404


# 
# Transaksi
# 
def test_api_transaksi_masuk_keluar(api_staff, db):
    stok_awal = db.execute(
        "SELECT jumlah_stok FROM barang WHERE id = 1"
    ).fetchone()[0]

    hasil = api_staff.post(
        "/api/v1/transaksi",
        json={"barang_id": 1, "jenis": "masuk", "jumlah": 4, "keterangan": "API masuk"},
    )
    assert hasil.status_code == 201
    isi = hasil.get_json()
    assert isi["stok_terbaru"] == stok_awal + 4
    id_masuk = isi["data"]["id"]

    hasil = api_staff.post(
        "/api/v1/transaksi",
        json={"barang_id": 1, "jenis": "keluar", "jumlah": 2, "keterangan": "API keluar"},
    )
    assert hasil.status_code == 201
    assert hasil.get_json()["stok_terbaru"] == stok_awal + 4 - 2

    # Pencatat tercatat
    baris = db.execute(
        "SELECT p.username FROM transaksi t JOIN pengguna p ON t.user_id = p.id"
        " WHERE t.id = ?", (id_masuk,)
    ).fetchone()
    assert baris["username"] == "staff"


def test_api_transaksi_keluar_stok_kurang_409(api_staff):
    hasil = api_staff.post(
        "/api/v1/transaksi",
        json={"barang_id": 6, "jenis": "keluar", "jumlah": 999},
    )
    assert hasil.status_code == 409
    assert b"melebihi stok" in hasil.data


def test_api_transaksi_jenis_tidak_valid_400(api_staff):
    hasil = api_staff.post(
        "/api/v1/transaksi",
        json={"barang_id": 1, "jenis": "hilang", "jumlah": 1},
    )
    assert hasil.status_code == 400


def test_api_hapus_transaksi_koreksi_stok(api_admin, db):
    stok_awal = db.execute(
        "SELECT jumlah_stok FROM barang WHERE id = 3"
    ).fetchone()[0]

    hasil = api_admin.post(
        "/api/v1/transaksi",
        json={"barang_id": 3, "jenis": "keluar", "jumlah": 5},
    )
    assert hasil.get_json()["stok_terbaru"] == stok_awal - 5
    id_transaksi = hasil.get_json()["data"]["id"]

    hasil = api_admin.delete(f"/api/v1/transaksi/{id_transaksi}")
    assert hasil.status_code == 200
    assert b"dikembalikan" in hasil.data

    stok_akhir = db.execute(
        "SELECT jumlah_stok FROM barang WHERE id = 3"
    ).fetchone()[0]
    assert stok_akhir == stok_awal

    hasil = api_admin.delete(f"/api/v1/transaksi/{id_transaksi}")
    assert hasil.status_code == 400  # sudah tidak ada


# 
# Laporan
# 
def test_api_ringkasan_laporan(api_admin):
    hasil = api_admin.get("/api/v1/laporan/ringkasan")
    assert hasil.status_code == 200
    data = hasil.get_json()["data"]
    assert data["total_jenis_barang"] == 8
    assert data["total_unit_barang"] == 83
    assert len(data["ringkasan_kondisi"]) == 3
    assert data["total_barang_masuk"] == 55
    assert data["total_barang_keluar"] == 17
    assert isinstance(data["barang_stok_rendah"], list)
