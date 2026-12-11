"""Uji CRUD data barang (halaman web) dengan hak akses dan validasi."""

DATA_BARU = {
    "kode_barang": "INV-100",
    "nama_barang": "Whiteboard Kaca",
    "kategori": "Perabot Kantor",
    "lokasi": "Ruang Kelas A",
    "jumlah_stok": "4",
    "kondisi": "Baik",
    "tanggal_pencatatan": "2026-01-05",
}


def test_tambah_barang_admin_berhasil(klien_admin, db):
    hasil = klien_admin.post("/barang/tambah", data=DATA_BARU, follow_redirects=True)
    assert hasil.status_code == 200
    assert b"berhasil ditambahkan" in hasil.data
    baris = db.execute(
        "SELECT * FROM barang WHERE kode_barang = 'INV-100'"
    ).fetchone()
    assert baris["nama_barang"] == "Whiteboard Kaca"
    assert baris["jumlah_stok"] == 4


def test_tambah_barang_staff_ditolak(klien_staff):
    hasil = klien_staff.post("/barang/tambah", data=DATA_BARU)
    assert hasil.status_code == 403


def test_kode_barang_kembar_ditolak(klien_admin):
    data = dict(DATA_BARU)
    data["kode_barang"] = "INV-001"  # sudah dipakai data contoh
    hasil = klien_admin.post("/barang/tambah", data=data, follow_redirects=True)
    assert b"sudah digunakan" in hasil.data


def test_validasi_stok_negatif(klien_admin):
    data = dict(DATA_BARU)
    data["jumlah_stok"] = "-5"
    hasil = klien_admin.post("/barang/tambah", data=data, follow_redirects=True)
    assert b"tidak boleh bernilai negatif" in hasil.data


def test_validasi_kolom_kosong(klien_admin):
    data = dict(DATA_BARU)
    data["nama_barang"] = ""
    hasil = klien_admin.post("/barang/tambah", data=data, follow_redirects=True)
    assert b"wajib diisi" in hasil.data


def test_validasi_kondisi_tak_ada(klien_admin):
    data = dict(DATA_BARU)
    data["kondisi"] = "Rusak Total"
    hasil = klien_admin.post("/barang/tambah", data=data, follow_redirects=True)
    assert b"Kondisi barang tidak valid" in hasil.data


def test_edit_barang(klien_admin, db):
    hasil = klien_admin.post(
        "/barang/edit/2",
        data={
            "kode_barang": "INV-002",
            "nama_barang": "Printer Epson L3210",
            "kategori": "Elektronik",
            "lokasi": "Ruang Kelas B",
            "jumlah_stok": "5",
            "kondisi": "Baik",
            "tanggal_pencatatan": "2025-01-12",
        },
        follow_redirects=True,
    )
    assert b"berhasil diperbarui" in hasil.data
    baris = db.execute("SELECT * FROM barang WHERE id = 2").fetchone()
    assert baris["lokasi"] == "Ruang Kelas B"
    assert baris["jumlah_stok"] == 5


def test_edit_kode_kembar_dengan_barang_lain_ditolak(klien_admin):
    # Buat barang baru INV-100 terlebih dahulu
    klien_admin.post("/barang/tambah", data=DATA_BARU)
    # Lalu coba edit barang 2 dengan kode yang sudah dipakai INV-100
    data = dict(DATA_BARU)
    hasil = klien_admin.post("/barang/edit/2", data=data, follow_redirects=True)
    assert b"sudah dipakai oleh barang lain" in hasil.data


def test_hapus_barang_menghapus_juga_transaksi(klien_admin, db):
    """Konsistensi: menghapus barang juga menghapus riwayat transaksinya."""
    # Pastikan barang 8 punya transaksi (data contoh)
    sebelum = db.execute(
        "SELECT COUNT(*) FROM transaksi WHERE barang_id = 8"
    ).fetchone()[0]
    assert sebelum > 0

    hasil = klien_admin.post("/barang/hapus/8", follow_redirects=True)
    assert b"beserta riwayat transaksinya berhasil dihapus" in hasil.data
    assert db.execute("SELECT COUNT(*) FROM barang WHERE id = 8").fetchone()[0] == 0
    assert db.execute(
        "SELECT COUNT(*) FROM transaksi WHERE barang_id = 8"
    ).fetchone()[0] == 0


def test_hapus_barang_staff_ditolak(klien_staff):
    hasil = klien_staff.post("/barang/hapus/1")
    assert hasil.status_code == 403


def test_pencarian_dan_filter(klien_admin):
    hasil = klien_admin.get("/barang?q=laptop")
    assert b"Laptop Lenovo ThinkPad" in hasil.data
    assert b"Mouse Wireless Logitech" not in hasil.data

    hasil = klien_admin.get("/barang?kondisi=Rusak+Berat")
    assert b"Proyektor Epson EB-X51" in hasil.data
    assert b"Laptop Lenovo ThinkPad" not in hasil.data

    hasil = klien_admin.get("/barang?kategori=Printer+%26+Kamera&kondisi=Rusak+Ringan")
    assert b"Printer Epson L3210" in hasil.data


def test_halaman_tidak_ditemukan_404(klien_admin):
    hasil = klien_admin.get("/halaman-tidak-ada")
    assert hasil.status_code == 404
    assert b"404" in hasil.data
