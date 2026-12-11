"""Uji modul Notifikasi & Peringatan Stok (pengganti modul Laporan).

Menguji sesuai spesifikasi pengembangan:
- Notifikasi dibuat otomatis dari data transaksi/stok yang BENAR-BENAR terjadi.
- Peringatan stok menipis & stok habis dengan batas minimum per barang.
- Notifikasi kondisi barang (rusak ringan / rusak berat / teratasi).
- Idempotensi: tidak ada duplikat notifikasi untuk kondisi yang sama.
- Dashboard notifikasi, filter kategori, pencarian, status baca.
- Pengelolaan: tandai dibaca, tandai semua dibaca, hapus (hanya admin).
- Hak akses admin/staff pada seluruh endpoint web dan REST API.
"""

import sqlite3


def stok_barang(db, barang_id):
    return db.execute(
        "SELECT jumlah_stok FROM barang WHERE id = ?", (barang_id,)
    ).fetchone()[0]


def notifikasi_db(db, jenis=None, belum_saja=False):
    sql = "SELECT * FROM notifikasi"
    syarat, parameter = [], []
    if jenis:
        syarat.append("jenis = ?")
        parameter.append(jenis)
    if belum_saja:
        syarat.append("status_baca = 0")
    if syarat:
        sql += " WHERE " + " AND ".join(syarat)
    return db.execute(sql + " ORDER BY id", parameter).fetchall()


def jalankan_pemeriksaan(klien_admin):
    """Menjalankan tombol 'Periksa Sekarang' (pemindaian seluruh barang)."""
    return klien_admin.post("/notifikasi/periksa-sekarang", follow_redirects=True)


# 
# A+B. Pembuatan notifikasi otomatis dari data nyata
# 
def test_pemeriksaan_membuat_notifikasi_dari_data_aktual(klien_admin, db):
    """Tombol Periksa Sekarang membuat notifikasi dari stok/kondisi aktual."""
    jalankan_pemeriksaan(klien_admin)

    jenis = [n["jenis"] for n in notifikasi_db(db, belum_saja=True)]
    # Data contoh: INV-002 (stok 3, Rusak Ringan), INV-005 (stok 4), INV-006 (stok 2, Rusak Berat)
    assert jenis.count("stok_menipis") == 3      # INV-002, INV-005, INV-006
    assert jenis.count("kondisi_ringan") == 1    # INV-002 Printer Epson
    assert jenis.count("kondisi_berat") == 1     # INV-006 Proyektor
    assert "stok_habis" not in jenis             # belum ada yang habis

    # Pesan memuat nama & kode barang aktual
    baris_005 = [n for n in notifikasi_db(db, jenis="stok_menipis") if n["kode_barang"] == "INV-005"]
    assert len(baris_005) == 1
    assert baris_005[0]["stok"] == 4
    assert baris_005[0]["stok_minimum"] == 5
    assert "menipis" in baris_005[0]["pesan"]
    assert "Speaker Bluetooth JBL" in baris_005[0]["pesan"]


def test_transaksi_keluar_memunculkan_menipis_lalu_habis(klien_admin, db):
    """Keluar sampai batas minimum -> menipis; sampai nol -> habis + menipis teratasi."""
    # INV-001: stok 8, batas minimum 5
    klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 3, "tanggal": "2026-02-01", "keterangan": ""},
        follow_redirects=True,
    )
    assert stok_barang(db, 1) == 5
    menipis = notifikasi_db(db, jenis="stok_menipis", belum_saja=True)
    assert len(menipis) == 1 and menipis[0]["barang_id"] == 1

    # Keluar lagi 5 -> stok 0: notif habis dibuat, menipis otomatis teratasi
    klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 5, "tanggal": "2026-02-02", "keterangan": ""},
        follow_redirects=True,
    )
    assert stok_barang(db, 1) == 0
    habis = notifikasi_db(db, jenis="stok_habis", belum_saja=True)
    assert len(habis) == 1 and habis[0]["barang_id"] == 1
    menipis_setelah = notifikasi_db(db, jenis="stok_menipis")
    assert all(n["status_baca"] == 1 for n in menipis_setelah if n["barang_id"] == 1)


def test_transaksi_masuk_mengatasi_peringatan(klien_admin, db):
    """Masuk stok kembali -> notifikasi menipis otomatis ditandai dibaca."""
    klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 4, "tanggal": "2026-02-03", "keterangan": ""},
        follow_redirects=True,
    )
    assert len(notifikasi_db(db, jenis="stok_menipis", belum_saja=True)) == 1

    klien_admin.post(
        "/barang-masuk",
        data={"barang_id": 1, "jumlah": 10, "tanggal": "2026-02-04", "keterangan": ""},
        follow_redirects=True,
    )
    assert stok_barang(db, 1) == 14
    menipis = notifikasi_db(db, jenis="stok_menipis")
    assert len(menipis) == 1                     # tidak duplikat
    assert menipis[0]["status_baca"] == 1        # otomatis teratasi
    assert menipis[0]["dibaca_pada"] is not None


def test_tidak_ada_duplikat_notifikasi(klien_admin, db):
    """Transaksi berulang pada kondisi sama TIDAK membuat notifikasi kembar."""
    # INV-001 stok 8 -> keluar 1 (stok 7, aman) lalu keluar 3 (stok 4, menipis)
    klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 1, "tanggal": "2026-02-05", "keterangan": ""},
        follow_redirects=True,
    )
    klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 3, "tanggal": "2026-02-06", "keterangan": ""},
        follow_redirects=True,
    )
    # Transaksi lain pada kondisi menipis yang sama (stok 4 -> 3)
    klien_admin.post(
        "/barang-keluar",
        data={"barang_id": 1, "jumlah": 1, "tanggal": "2026-02-07", "keterangan": ""},
        follow_redirects=True,
    )
    menipis_unread = notifikasi_db(db, jenis="stok_menipis", belum_saja=True)
    assert len(menipis_unread) == 1
    # Isi notifikasi diperbarui mengikuti stok terbaru (3 unit)
    assert menipis_unread[0]["stok"] == 3


def test_barang_baru_stok_nol_langsung_diberi_notifikasi(klien_admin, db):
    """Barang baru dicatat dengan stok 0 -> notifikasi stok habis otomatis."""
    klien_admin.post(
        "/barang/tambah",
        data={
            "kode_barang": "INV-900",
            "nama_barang": "Scanner Barcode",
            "kategori": "Elektronik",
            "lokasi": "Gudang Utama",
            "jumlah_stok": "0",
            "stok_minimum": "2",
            "kondisi": "Baik",
            "tanggal_pencatatan": "2026-02-08",
        },
        follow_redirects=True,
    )
    habis = notifikasi_db(db, jenis="stok_habis", belum_saja=True)
    assert len(habis) == 1
    assert habis[0]["kode_barang"] == "INV-900"
    assert habis[0]["stok_minimum"] == 2


def test_edit_kondisi_barang_memicu_dan_mengatasi_notifikasi(klien_admin, db):
    """Kondisi berubah Rusak Berat -> notif baru; kembali Baik -> otomatis teratasi."""
    klien_admin.post(
        "/barang/edit/3",  # INV-003 kondisi awal Baik
        data={
            "kode_barang": "INV-003",
            "nama_barang": "Meja Kerja Kayu",
            "kategori": "Perabot Kantor",
            "lokasi": "Ruang Kelas A",
            "jumlah_stok": "20",
            "stok_minimum": "5",
            "kondisi": "Rusak Berat",
            "tanggal_pencatatan": "2025-01-15",
        },
        follow_redirects=True,
    )
    berat = notifikasi_db(db, jenis="kondisi_berat", belum_saja=True)
    assert len(berat) == 1 and berat[0]["barang_id"] == 3

    # Kembali ke Baik: notifikasi rusak berat otomatis ditandai dibaca
    klien_admin.post(
        "/barang/edit/3",
        data={
            "kode_barang": "INV-003",
            "nama_barang": "Meja Kerja Kayu",
            "kategori": "Perabot Kantor",
            "lokasi": "Ruang Kelas A",
            "jumlah_stok": "20",
            "stok_minimum": "5",
            "kondisi": "Baik",
            "tanggal_pencatatan": "2025-01-15",
        },
        follow_redirects=True,
    )
    berat_semua = notifikasi_db(db, jenis="kondisi_berat")
    assert len(berat_semua) == 1 and berat_semua[0]["status_baca"] == 1


def test_stok_minimum_diambil_dari_data_barang(klien_admin, db):
    """Batas minimum per barang dipakai, bukan selalu batas global."""
    # INV-004 stok 15, minimum default 5 -> aman
    assert stok_barang(db, 4) == 15
    klien_admin.post(
        "/barang/edit/4",
        data={
            "kode_barang": "INV-004",
            "nama_barang": "Kursi Putar Kantor",
            "kategori": "Perabot Kantor",
            "lokasi": "Ruang Kelas B",
            "jumlah_stok": "15",
            "stok_minimum": "16",  # minimum dinaikkan di atas stok saat ini
            "kondisi": "Baik",
            "tanggal_pencatatan": "2025-01-18",
        },
        follow_redirects=True,
    )
    jalankan_pemeriksaan(klien_admin)
    menipis = [n for n in notifikasi_db(db, jenis="stok_menipis", belum_saja=True)
               if n["barang_id"] == 4]
    assert len(menipis) == 1 and menipis[0]["stok_minimum"] == 16


# 
# D. Riwayat + filter halaman notifikasi
# 
def test_halaman_notifikasi_dan_filter(klien_admin, db):
    jalankan_pemeriksaan(klien_admin)

    # Halaman utama: kartu ringkasan + tabel riwayat
    hasil = klien_admin.get("/notifikasi")
    assert hasil.status_code == 200
    assert b"Notifikasi &amp; Peringatan Stok" in hasil.data
    assert b"Stok Menipis" in hasil.data

    # Filter kategori kondisi
    hasil = klien_admin.get("/notifikasi?kategori=kondisi")
    assert b"Rusak Ringan" in hasil.data or b"Rusak Berat" in hasil.data

    # Filter status belum dibaca
    hasil = klien_admin.get("/notifikasi?status=belum")
    assert b"Belum dibaca" in hasil.data

    # Pencarian nama/kode barang
    hasil = klien_admin.get("/notifikasi?q=printer")
    assert b"Printer Epson L3210" in hasil.data
    hasil = klien_admin.get("/notifikasi?q=INV-006")
    assert b"Proyektor Epson EB-X51" in hasil.data

    # Filter kombinasi tidak valid tetap ditangani (kategori tak dikenal)
    hasil = klien_admin.get("/notifikasi?kategori=ngawur")
    assert hasil.status_code == 200


def test_staff_dapat_mengakses_notifikasi(klien_staff):
    hasil = klien_staff.get("/notifikasi?kategori=semua")
    assert hasil.status_code == 200
    # Tombol "Periksa Sekarang" tidak tampil untuk staff
    assert b"Periksa Sekarang" not in hasil.data


# 
# E. Pengelolaan notifikasi
# 
def test_tandai_dibaca_dan_semua_dibaca(klien_admin, db):
    jalankan_pemeriksaan(klien_admin)
    unread = notifikasi_db(db, belum_saja=True)
    assert len(unread) == 5

    # Tandai satu dibaca
    klien_admin.post(
        f"/notifikasi/{unread[0]['id']}/tandai-dibaca", follow_redirects=True
    )
    sisa = notifikasi_db(db, belum_saja=True)
    assert len(sisa) == 4
    baris = db.execute(
        "SELECT * FROM notifikasi WHERE id = ?", (unread[0]["id"],)
    ).fetchone()
    assert baris["status_baca"] == 1 and baris["dibaca_pada"] is not None

    # Tandai semua dibaca
    klien_admin.post("/notifikasi/tandai-semua-dibaca", follow_redirects=True)
    assert len(notifikasi_db(db, belum_saja=True)) == 0

    # Riwayat tetap tersimpan (tidak dihapus)
    assert db.execute("SELECT COUNT(*) FROM notifikasi").fetchone()[0] == 5


def test_tandai_semua_dibaca_per_kategori(klien_admin, db):
    jalankan_pemeriksaan(klien_admin)
    klien_admin.post(
        "/notifikasi/tandai-semua-dibaca",
        data={"kategori": "kondisi"},
        follow_redirects=True,
    )
    sisa_unread = notifikasi_db(db, belum_saja=True)
    jenis_sisa = {n["jenis"] for n in sisa_unread}
    assert "kondisi_ringan" not in jenis_sisa
    assert "kondisi_berat" not in jenis_sisa
    assert "stok_menipis" in jenis_sisa  # kategori lain tetap belum dibaca


def test_hapus_notifikasi_hanya_admin(klien_admin, klien_staff, db):
    jalankan_pemeriksaan(klien_admin)
    target = notifikasi_db(db, belum_saja=True)[0]
    id_target = target["id"]

    # Staff ditolak 403
    hasil = klien_staff.post(f"/notifikasi/hapus/{id_target}")
    assert hasil.status_code == 403

    # Admin berhasil menghapus
    hasil = klien_admin.post(f"/notifikasi/hapus/{id_target}", follow_redirects=True)
    assert b"berhasil dihapus" in hasil.data
    baris = db.execute("SELECT * FROM notifikasi WHERE id = ?", (id_target,)).fetchone()
    assert baris is None


def test_periksa_sekarang_staff_ditolak(klien_staff):
    hasil = klien_staff.post("/notifikasi/periksa-sekarang")
    assert hasil.status_code == 403


def test_hapus_barang_menghapus_notifikasi(klien_admin, db):
    """Konsistensi: menghapus barang ikut menghapus notifikasinya (CASCADE)."""
    jalankan_pemeriksaan(klien_admin)
    jumlah_awal = db.execute("SELECT COUNT(*) FROM notifikasi").fetchone()[0]
    assert jumlah_awal > 0

    klien_admin.post("/barang/hapus/2", follow_redirects=True)  # INV-002
    sisa = db.execute(
        "SELECT COUNT(*) FROM notifikasi WHERE barang_id = 2"
    ).fetchone()[0]
    assert sisa == 0
    assert db.execute("SELECT COUNT(*) FROM notifikasi").fetchone()[0] < jumlah_awal


# 
# REST API notifikasi
# 
def test_api_notifikasi_periksa_admin_only(api_staff, api_admin):
    hasil = api_staff.post("/api/v1/notifikasi/periksa")
    assert hasil.status_code == 403

    hasil = api_admin.post("/api/v1/notifikasi/periksa")
    assert hasil.status_code == 200
    isi = hasil.get_json()
    assert isi["sukses"] is True
    assert isi["jumlah_barang"] == 8
    assert isi["jumlah_notifikasi_baru"] == 5


def test_api_notifikasi_list_dan_filter(api_admin, db):
    api_admin.post("/api/v1/notifikasi/periksa")

    hasil = api_admin.get("/api/v1/notifikasi")
    assert hasil.status_code == 200
    isi = hasil.get_json()
    assert isi["sukses"] is True and isi["meta"]["total"] == 5
    kolom = set(isi["data"][0].keys())
    assert {"id", "jenis", "kode_barang", "nama_barang", "pesan", "status_baca"} <= kolom

    hasil = api_admin.get("/api/v1/notifikasi?kategori=kondisi")
    assert hasil.get_json()["meta"]["total"] == 2

    # INV-006 punya 2 notifikasi belum dibaca (stok menipis + kondisi berat)
    hasil = api_admin.get("/api/v1/notifikasi?status=belum&q=INV-006")
    isi = hasil.get_json()
    assert isi["meta"]["total"] == 2
    assert all(d["kode_barang"] == "INV-006" for d in isi["data"])

    # INV-005 hanya stok menipis (kondisinya Baik) -> 1 hasil
    hasil = api_admin.get("/api/v1/notifikasi?status=belum&q=INV-005")
    isi = hasil.get_json()
    assert isi["meta"]["total"] == 1
    assert isi["data"][0]["jenis"] == "stok_menipis"


def test_api_notifikasi_ringkasan(api_admin):
    api_admin.post("/api/v1/notifikasi/periksa")
    hasil = api_admin.get("/api/v1/notifikasi/ringkasan")
    assert hasil.status_code == 200
    data = hasil.get_json()["data"]
    assert data["belum_dibaca"]["total"] == 5
    assert data["belum_dibaca"]["stok_menipis"] == 3
    assert data["belum_dibaca"]["stok_habis"] == 0
    assert data["belum_dibaca"]["kondisi"] == 2
    assert len(data["barang_stok_menipis"]) == 3


def test_api_notifikasi_tandai_dibaca_dan_hapus(api_staff, api_admin, db):
    api_admin.post("/api/v1/notifikasi/periksa")
    id_n = db.execute(
        "SELECT id FROM notifikasi WHERE jenis = 'stok_menipis' LIMIT 1"
    ).fetchone()[0]

    # Staff dapat menandai dibaca
    hasil = api_staff.post(f"/api/v1/notifikasi/{id_n}/tandai-dibaca")
    assert hasil.status_code == 200
    assert hasil.get_json()["data"]["status_baca"] is True

    # Staff TIDAK dapat menghapus
    hasil = api_staff.delete(f"/api/v1/notifikasi/{id_n}")
    assert hasil.status_code == 403

    # Admin dapat menghapus
    hasil = api_admin.delete(f"/api/v1/notifikasi/{id_n}")
    assert hasil.status_code == 200
    assert db.execute("SELECT * FROM notifikasi WHERE id = ?", (id_n,)).fetchone() is None

    # Tandai dibaca pada notifikasi yang sudah hilang -> 404
    hasil = api_staff.post(f"/api/v1/notifikasi/{id_n}/tandai-dibaca")
    assert hasil.status_code == 404


def test_api_notifikasi_tandai_semua_dibaca(api_admin, db):
    api_admin.post("/api/v1/notifikasi/periksa")
    hasil = api_admin.post("/api/v1/notifikasi/tandai-semua-dibaca")
    assert hasil.status_code == 200
    assert hasil.get_json()["jumlah"] == 5
    assert db.execute(
        "SELECT COUNT(*) FROM notifikasi WHERE status_baca = 0"
    ).fetchone()[0] == 0


def test_api_transaksi_membuat_notifikasi(api_staff, db):
    """Transaksi melalui REST API juga memicu notifikasi otomatis."""
    hasil = api_staff.post(
        "/api/v1/transaksi",
        json={"barang_id": 1, "jenis": "keluar", "jumlah": 4, "keterangan": "API"},
    )
    assert hasil.status_code == 201
    menipis = notifikasi_db(db, jenis="stok_menipis", belum_saja=True)
    assert len(menipis) == 1 and menipis[0]["barang_id"] == 1
