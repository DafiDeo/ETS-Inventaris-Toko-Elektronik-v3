"""Modul validasi input — dipakai bersama oleh halaman web dan REST API.

Setiap fungsi validasi mengembalikan tuple (data, daftar_error) di mana
`data` adalah nilai yang sudah dibersihkan (strip, tipe benar) dan
`daftar_error` adalah list pesan berbahasa Indonesia yang siap ditampilkan.

Validasi utama selalu dilakukan di sisi server; validasi di sisi klien
(Bootstrap) hanya untuk kenyamanan pengguna.
"""

from datetime import date, datetime

from .config import Config


def bersihkan_teks(nilai):
    """Mengubah nilai menjadi string bersih (strip); None menjadi string kosong."""
    return (str(nilai) if nilai is not None else "").strip()


def validasi_form_barang(form):
    """Memvalidasi input tambah/edit barang (form HTML atau dict JSON).

    Kolom stok_minimum (batas minimum stok untuk peringatan) opsional:
    - kosong  -> None (pemanggil memutuskan: barang baru memakai nilai bawaan
                 konfigurasi, barang lama tetap memakai nilai lama);
    - diisi   -> wajib angka bulat >= 0.

    Mengembalikan tuple (data, daftar_error).
    """
    daftar_error = []

    data = {
        "kode_barang": bersihkan_teks(form.get("kode_barang")),
        "nama_barang": bersihkan_teks(form.get("nama_barang")),
        "kategori": bersihkan_teks(form.get("kategori")),
        "lokasi": bersihkan_teks(form.get("lokasi")),
        "jumlah_stok": bersihkan_teks(form.get("jumlah_stok")),
        "kondisi": bersihkan_teks(form.get("kondisi")),
        "tanggal_pencatatan": bersihkan_teks(form.get("tanggal_pencatatan")),
        "stok_minimum": bersihkan_teks(form.get("stok_minimum")),
    }

    # Jika tanggal kosong, otomatis memakai tanggal hari ini
    if not data["tanggal_pencatatan"]:
        data["tanggal_pencatatan"] = date.today().strftime("%Y-%m-%d")

    # a. Kolom teks wajib tidak boleh kosong
    for kolom, label in Config.LABEL_KOLOM.items():
        if not data[kolom]:
            daftar_error.append(f"Kolom {label} wajib diisi.")

    # b. Panjang kolom teks wajar (mencegah input tidak masuk akal)
    for kolom, label in Config.LABEL_KOLOM.items():
        if data[kolom] and len(data[kolom]) > 100:
            daftar_error.append(f"Kolom {label} maksimal 100 karakter.")

    # c. Jumlah stok harus angka bulat >= 0 (tidak boleh negatif)
    if not data["jumlah_stok"]:
        daftar_error.append("Kolom Jumlah Stok wajib diisi.")
    else:
        try:
            stok = int(data["jumlah_stok"])
            if stok < 0:
                daftar_error.append("Jumlah stok tidak boleh bernilai negatif.")
            else:
                data["jumlah_stok"] = stok
        except ValueError:
            daftar_error.append("Jumlah stok harus berupa angka bulat yang valid.")

    # c2. Stok minimum (opsional) harus angka bulat >= 0 bila diisi
    if data["stok_minimum"]:
        try:
            stok_min = int(data["stok_minimum"])
            if stok_min < 0:
                daftar_error.append("Stok minimum tidak boleh bernilai negatif.")
            else:
                data["stok_minimum"] = stok_min
        except ValueError:
            daftar_error.append("Stok minimum harus berupa angka bulat yang valid.")
    else:
        data["stok_minimum"] = None

    # d. Kondisi harus salah satu dari pilihan yang tersedia
    if data["kondisi"] and data["kondisi"] not in Config.KONDISI_BARANG:
        daftar_error.append("Kondisi barang tidak valid.")

    # e. Format tanggal harus YYYY-MM-DD
    try:
        datetime.strptime(data["tanggal_pencatatan"], "%Y-%m-%d")
    except ValueError:
        daftar_error.append("Format tanggal pencatatan tidak valid.")

    return data, daftar_error


def validasi_form_transaksi(form):
    """Memvalidasi input barang masuk/keluar (form HTML atau dict JSON).

    Mengembalikan tuple (barang_id, jumlah, tanggal, keterangan, daftar_error).
    """
    daftar_error = []

    # barang_id bisa datang sebagai string form ("3") atau angka JSON (3)
    try:
        barang_id = int(form.get("barang_id")) if form.get("barang_id") not in (None, "") else None
    except (TypeError, ValueError):
        barang_id = None

    try:
        jumlah = int(form.get("jumlah")) if form.get("jumlah") not in (None, "") else None
    except (TypeError, ValueError):
        jumlah = None

    tanggal = bersihkan_teks(form.get("tanggal"))
    keterangan = bersihkan_teks(form.get("keterangan"))

    # Jika tanggal kosong, otomatis memakai tanggal hari ini
    if not tanggal:
        tanggal = date.today().strftime("%Y-%m-%d")

    if barang_id is None:
        daftar_error.append("Silakan pilih barang terlebih dahulu.")

    if jumlah is None or jumlah <= 0:
        daftar_error.append("Jumlah barang harus berupa angka lebih besar dari 0.")

    try:
        datetime.strptime(tanggal, "%Y-%m-%d")
    except ValueError:
        daftar_error.append("Format tanggal transaksi tidak valid.")

    if len(keterangan) > 200:
        daftar_error.append("Keterangan maksimal 200 karakter.")

    return barang_id, jumlah, tanggal, keterangan, daftar_error


def validasi_form_pengguna(form, mode="tambah"):
    """Memvalidasi input tambah/edit pengguna.

    - mode "tambah": password wajib diisi.
    - mode "edit"  : password boleh dikosongkan (tidak diubah).

    Mengembalikan tuple (data, daftar_error).
    """
    daftar_error = []

    data = {
        "username": bersihkan_teks(form.get("username")).lower(),
        "nama_lengkap": bersihkan_teks(form.get("nama_lengkap")),
        "email": bersihkan_teks(form.get("email")),
        "role": bersihkan_teks(form.get("role")),
        "aktif": bersihkan_teks(form.get("aktif")) in ("1", "true", "on", "True"),
        "password": str(form.get("password") or ""),
        "konfirmasi_password": str(form.get("konfirmasi_password") or ""),
    }

    # Username: 3-30 karakter, hanya huruf kecil, angka, titik, garis bawah
    if not data["username"]:
        daftar_error.append("Kolom Username wajib diisi.")
    elif len(data["username"]) < 3 or len(data["username"]) > 30:
        daftar_error.append("Username harus terdiri dari 3 sampai 30 karakter.")
    elif not all(c.isalnum() or c in "._" for c in data["username"]):
        daftar_error.append("Username hanya boleh memuat huruf, angka, titik, dan garis bawah.")

    if not data["nama_lengkap"]:
        daftar_error.append("Kolom Nama Lengkap wajib diisi.")
    elif len(data["nama_lengkap"]) > 100:
        daftar_error.append("Nama lengkap maksimal 100 karakter.")

    # Email boleh kosong, tetapi bila diisi harus berformat valid sederhana
    if data["email"]:
        if "@" not in data["email"] or "." not in data["email"].split("@")[-1]:
            daftar_error.append("Format email tidak valid.")
        elif len(data["email"]) > 100:
            daftar_error.append("Email maksimal 100 karakter.")

    if data["role"] not in Config.ROLE_PENGGUNA:
        daftar_error.append("Role pengguna harus 'admin' atau 'staff'.")

    # Password
    if mode == "tambah":
        if len(data["password"]) < 8:
            daftar_error.append("Password minimal 8 karakter.")
        elif data["password"] != data["konfirmasi_password"]:
            daftar_error.append("Konfirmasi password tidak sama dengan password.")
    else:  # edit: password opsional
        if data["password"] and len(data["password"]) < 8:
            daftar_error.append("Password minimal 8 karakter.")
        elif data["password"] and data["password"] != data["konfirmasi_password"]:
            daftar_error.append("Konfirmasi password tidak sama dengan password.")

    return data, daftar_error


def validasi_login(form):
    """Memvalidasi input halaman login (username dan password diisi)."""
    daftar_error = []
    username = bersihkan_teks(form.get("username")).lower()
    password = str(form.get("password") or "")

    if not username:
        daftar_error.append("Kolom Username wajib diisi.")
    if not password:
        daftar_error.append("Kolom Password wajib diisi.")

    return username, password, daftar_error
