"""Uji transaksi barang masuk/keluar, konsistensi stok, dan pengelolaan transaksi."""


def stok_barang(db, barang_id):
    return db.execute(
        "SELECT jumlah_stok FROM barang WHERE id = ?", (barang_id,)
    ).fetchone()[0]


def test_barang_masuk_menambah_stok(klien_staff, db):
    stok_awal = stok_barang(db, 1)
    hasil = klien_staff.post(
        "/barang-masuk",
        data={
            "barang_id": 1,
            "jumlah": 5,
            "tanggal": "2026-01-10",
            "keterangan": "Pengadaan baru",
        },
        follow_redirects=True,
    )
    assert b"bertambah 5 unit" in hasil.data
    assert stok_barang(db, 1) == stok_awal + 5
    transaksi = db.execute(
        "SELECT * FROM transaksi WHERE barang_id = 1 AND jenis = 'masuk'"
        " ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert transaksi["jumlah"] == 5
    assert transaksi["user_id"] is not None  # petugas tercatat


def test_barang_keluar_mengurangi_stok(klien_admin, db):
    stok_awal = stok_barang(db, 3)
    hasil = klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 3, "jumlah": 2, "tanggal": "2026-01-11", "keterangan": ""},
        follow_redirects=True,
    )
    assert b"berkurang 2 unit" in hasil.data
    assert stok_barang(db, 3) == stok_awal - 2


def test_barang_keluar_melebihi_stok_ditolak(klien_admin, db):
    """Transaksi keluar melebihi stok ditolak dan stok TIDAK berubah (konsistensi)."""
    stok_awal = stok_barang(db, 1)
    hasil = klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 999, "tanggal": "2026-01-12", "keterangan": ""},
        follow_redirects=True,
    )
    assert b"melebihi stok" in hasil.data
    assert stok_barang(db, 1) == stok_awal  # stok tetap


def test_validasi_transaksi_jumlah_nol(klien_admin):
    hasil = klien_admin.post(
        "/barang-masuk",
        data={"barang_id": 1, "jumlah": 0, "tanggal": "2026-01-12", "keterangan": ""},
        follow_redirects=True,
    )
    assert b"lebih besar dari 0" in hasil.data


def test_validasi_transaksi_barang_tidak_dipilih(klien_admin):
    hasil = klien_admin.post(
        "/barang-masuk",
        data={"barang_id": "", "jumlah": 3, "tanggal": "2026-01-12", "keterangan": ""},
        follow_redirects=True,
    )
    assert b"pilih barang terlebih dahulu" in hasil.data


def test_hapus_transaksi_masuk_mengembalikan_stok(klien_admin, db):
    """Admin menghapus transaksi masuk -> stok dikurangi kembali."""
    stok_awal = stok_barang(db, 1)
    # Catat transaksi masuk 5
    klien_admin.post(
        "/barang-masuk",
        data={"barang_id": 1, "jumlah": 5, "tanggal": "2026-01-15", "keterangan": "salah catat"},
        follow_redirects=True,
    )
    id_transaksi = db.execute(
        "SELECT id FROM transaksi ORDER BY id DESC LIMIT 1"
    ).fetchone()[0]
    assert stok_barang(db, 1) == stok_awal + 5

    # Hapus transaksi -> stok kembali seperti awal
    hasil = klien_admin.post(
        f"/transaksi/hapus/{id_transaksi}", follow_redirects=True
    )
    assert b"dikurangi" in hasil.data
    assert stok_barang(db, 1) == stok_awal


def test_hapus_transaksi_keluar_mengembalikan_stok(klien_admin, db):
    """Admin menghapus transaksi keluar -> stok ditambah kembali."""
    stok_awal = stok_barang(db, 1)
    klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 3, "tanggal": "2026-01-16", "keterangan": "salah catat"},
        follow_redirects=True,
    )
    id_transaksi = db.execute(
        "SELECT id FROM transaksi ORDER BY id DESC LIMIT 1"
    ).fetchone()[0]
    assert stok_barang(db, 1) == stok_awal - 3

    hasil = klien_admin.post(
        f"/transaksi/hapus/{id_transaksi}", follow_redirects=True
    )
    assert b"dikembalikan" in hasil.data
    assert stok_barang(db, 1) == stok_awal


def test_hapus_transaksi_staff_ditolak(klien_admin, klien_staff, db):
    klien_admin.post(
        "/barang-masuk",
        data={"barang_id": 1, "jumlah": 1, "tanggal": "2026-01-17", "keterangan": ""},
        follow_redirects=True,
    )
    id_transaksi = db.execute(
        "SELECT id FROM transaksi ORDER BY id DESC LIMIT 1"
    ).fetchone()[0]
    hasil = klien_staff.post(f"/transaksi/hapus/{id_transaksi}")
    assert hasil.status_code == 403


def test_riwayat_transaksi_filter(klien_admin):
    hasil = klien_admin.get("/riwayat-transaksi?jenis=masuk")
    assert hasil.status_code == 200
    assert b"MASUK" in hasil.data
    hasil = klien_admin.get("/riwayat-transaksi?q=kabel")
    assert b"Kabel Data USB-C" in hasil.data
