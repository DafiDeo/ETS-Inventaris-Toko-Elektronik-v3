# CHANGELOG — Pengembangan Versi PostgreSQL & Notifikasi Stok

Dokumen ini mencatat **setiap perubahan file** beserta penjelasannya, sesuai
ketentuan pengerjaan (perubahan bertahap dan terdokumentasi). Versi awal aplikasi
(Flask + SQLite + modul Laporan + 77 pengujian) dipertahankan sebagai baseline;
seluruh fitur lama yang masih berfungsi tetap tersedia.

Hasil akhir: **106 pengujian lulus** (77 lama + 20 modul notifikasi + 9
PostgreSQL sungguhan), aplikasi siap deploy ke Render + Supabase.

---

## Tahap 1 — Integrasi PostgreSQL (Supabase) sebagai Database Utama

| File | Perubahan | Penjelasan |
| --- | --- | --- |
| `inventaris/config.py` | **Diubah** | Menambah `DATABASE_URL` (normalisasi `postgres://` → `postgresql://`, nilai bukan-PostgreSQL diabaikan dengan peringatan log), pengaturan koneksi aman `DB_SSLMODE` (bawaan `require`), `DB_CONNECT_TIMEOUT`, `DB_POOL_MIN/MAX`; `DEBUG` bawaan berubah **0** (produksi) dengan dokumentasi; menambah `SEED_DATA` (kontrol data contoh); SQLite (`INVENTARIS_DB`) tetap dipakai bila `DATABASE_URL` kosong. Tidak ada kredensial di source code. |
| `inventaris/db.py` | **Ditulis ulang** | Lapisan akses database terpusat: satu antarmuka untuk PostgreSQL & SQLite. `get_db()`/`close_db()` memakai `ThreadedConnectionPool` psycopg2 (koneksi dilepas ke pool, bukan ditutup) atau koneksi SQLite per-request. `KoneksiDB.execute()` mengonversi placeholder `?` → `%s` dan `LIKE` → `ILIKE` pada PostgreSQL sehingga seluruh modul lama berjalan tanpa mengubah query-nya. `Baris` meniru `sqlite3.Row` (akses nama kolom **dan** indeks). `init_db()` menjalankan migrasi terlacak + data awal untuk kedua dialect. Menambah `uji_koneksi()` untuk `/health`. |
| `inventaris/migrasi.py` | **Baru** | Sistem migrasi skema **terlacak** pada tabel `schema_migrations`: `0001_skema_awal` (pengguna, barang, transaksi + indeks; DDL per dialect — `AUTOINCREMENT` vs `BIGSERIAL`), `0002_kolom_user_id_transaksi`, `0003_kolom_stok_minimum_barang` (batas minimum per barang, nilai lama otomatis terisi), `0004_tabel_notifikasi` (dengan `ON DELETE CASCADE` + indeks). Semua migrasi idempoten (aman untuk database lama ETS/versi sebelumnya). Berisi `isi_data_awal()`: akun admin/staff selalu dibuat bila kosong; **data contoh hanya diisi pada SQLite (dev) atau bila `SEED_DATA=1`** — PostgreSQL produksi bebas data dummy. |
| `inventaris/__init__.py` | **Diubah** | `create_app()` memanggil `init_db()` sesuai konfigurasi (PostgreSQL bila `DATABASE_URL` terisi, SQLite selainnya); blueprint `laporan` diganti `notifikasi`; context processor menambah `label_jenis_notifikasi`, `badge_jenis_notifikasi`, `jumlah_notifikasi_belum_dibaca` (badge sidebar/navbar), `waktu_relatif`; peringatan log bila `SECRET_KEY` masih bawaan saat debug mati. |
| `requirements.txt` | **Diubah** | Menambah `psycopg2-binary==2.9.10` (driver PostgreSQL). |
| `scripts/migrasi_sqlite_ke_postgres.py` (+ `scripts/__init__.py`) | **Baru** | Mekanisme migrasi **data** dari SQLite lama ke PostgreSQL: memvalidasi URL, menyiapkan skema lewat migrasi terlacak, menyalin pengguna → barang → transaksi → notifikasi **dengan ID terjaga**, menyesuaikan sequence (`setval`), memverifikasi jumlah baris sumber vs target, mendukung `--hanya-uji` (dry-run), `--tanpa-hapus`, `--lanjut`. Kolom yang belum ada di SQLite lama (mis. `stok_minimum`) dibiarkan memakai default skema. |
| `.env.example` | **Diubah** | Dokumentasi seluruh environment variable baru: `DATABASE_URL` (contoh koneksi Supabase pooler 6543 & langsung 5432), `DB_SSLMODE`, `DB_CONNECT_TIMEOUT`, `DB_POOL_MIN/MAX`, `SEED_DATA`, `DEBUG=0`, `WEB_CONCURRENCY/WEB_THREADS`. |

---

## Tahap 2 — Modul Notifikasi & Peringatan Stok (Pengganti Laporan)

| File | Perubahan | Penjelasan |
| --- | --- | --- |
| `inventaris/laporan.py`, `inventaris/templates/laporan.html` | **Dihapus** | Menu **Laporan Inventaris** dan **Ringkasan Kondisi Barang** dinonaktifkan sebagai modul utama sesuai tujuan pengembangan. Data yang setara (ringkasan kondisi, stok rendah) tetap tersedia pada Dashboard dan endpoint kompatibilitas `/api/v1/laporan/ringkasan`. |
| `inventaris/notifikasi.py` | **Baru** | Blueprint modul Notifikasi & Peringatan Stok. Logika inti: `evaluasi_jenis_aktif()` (stok ≤ minimum → menipis; stok 0 → habis; kondisi rusak ringan/berat), `sinkronkan_notifikasi_barang()` (idempoten: tanpa duplikat; isi notifikasi diperbarui; notifikasi yang tidak lagi berlaku otomatis ditandai dibaca/teratasi), `sinkronkan_semua_notifikasi()` (pemindaian menyeluruh), `hitung_belum_dibaca()` (badge), `notifikasi_terbaru()` (dashboard). Route web: halaman `/notifikasi` (ringkasan + riwayat + filter kategori/status + pencarian + pagination), tandai dibaca, tandai semua dibaca, hapus (**admin**), periksa sekarang (**admin**). |
| `inventaris/templates/notifikasi.html` | **Baru** | Halaman utama modul: 4 kartu ringkasan berwarna (Belum Dibaca / Stok Menipis / Stok Habis / Kondisi Barang) yang sekaligus berfungsi sebagai filter, kartu filter (kategori, status baca, pencarian), tabel riwayat lengkap (waktu + waktu relatif, badge jenis berwarna, kode & nama barang, stok vs minimum, keterangan, status baca, aksi per role), pagination, modal konfirmasi hapus (admin). Gaya konsisten dengan aplikasi (kartu membulat, Bootstrap 5, ikon bootstrap-icons). |
| `inventaris/templates/base.html` | **Diubah** | Menu sidebar **Laporan diganti Notifikasi** dengan submenu *Semua Notifikasi / Stok Menipis / Stok Habis / Kondisi Barang* dan **badge jumlah belum dibaca**; ikon **lonceng di navbar** dengan badge; teks footer disesuaikan (PostgreSQL). Desain navy & layout responsif dipertahankan sepenuhnya. |
| `inventaris/templates/dashboard.html` | **Diubah** | Integrasi modul: baris 4 kartu ringkasan notifikasi (taut ke halaman terfilter), kartu **Notifikasi Terbaru** (badge, waktu relatif, tombol tandai dibaca per item); kartu "Barang Stok Rendah" kini memakai **batas minimum per barang**; tabel barang terbaru menambah kolom Batas Minimum + badge status stok berwarna (Habis/Menipis/Aman). |
| `inventaris/templates/data_barang.html` | **Diubah** | Kolom **Batas Min.** dan **Status Stok** berwarna (Habis = merah, Menipis = kuning, Aman = hijau) sesuai indikator warna setiap status. |
| `inventaris/templates/form_barang.html` | **Diubah** | Input **Batas Minimum Stok** (opsional; bawaan dari `BATAS_STOK_RENDAH`; saat edit dikosongkan = tetap nilai lama). |
| `inventaris/templates/transaksi.html` | **Diubah** | Tautan "Lihat Laporan" (endpoint lama yang dihapus) diganti "Riwayat Lengkap" → halaman riwayat transaksi. |
| `inventaris/templates/halaman_info.html` | **Diubah** | Profil & panduan diperbarui: deskripsi modul Notifikasi, cara mengatur batas minimum, submenu & badge, pembagian hak akses baru; badge teknologi memakai PostgreSQL (Supabase). |
| `inventaris/static/js/script.js` | **Diubah** | Modal konfirmasi hapus dibuat generik (mendukung modal hapus **notifikasi** selain barang/pengguna/transaksi); komentar disesuaikan; handler cetak laporan dihapus (halaman laporan sudah tidak ada). |
| `inventaris/transaksi.py` | **Diubah** | Setelah transaksi masuk/keluar tersimpan dan setelah penghapusan transaksi (koreksi stok) → `sinkronkan_notifikasi_barang()` dipanggil otomatis dengan koneksi transaksi yang sama; kegagalan sinkronisasi hanya dicatat di log dan **tidak membatalkan** transaksi yang sudah sukses. |
| `inventaris/barang.py` | **Diubah** | CRUD barang mendukung `stok_minimum`; penambahan barang (termasuk yang langsung berstatus peringatan, mis. stok 0) dan perubahan stok/kondisi otomatis menyinkronkan notifikasi; penghapusan barang menghapus notifikasinya melalui `ON DELETE CASCADE`. |
| `inventaris/validators.py` | **Diubah** | `validasi_form_barang()` memvalidasi `stok_minimum` (opsional; ≥ 0; angka valid). |
| `inventaris/api.py` | **Diubah** | JSON barang menambah `stok_minimum` + `status_stok`; endpoint baru: `GET /api/v1/notifikasi` (filter kategori/status/q + pagination), `GET /api/v1/notifikasi/ringkasan`, `POST /api/v1/notifikasi/<id>/tandai-dibaca`, `POST /api/v1/notifikasi/tandai-semua-dibaca`, `DELETE /api/v1/notifikasi/<id>` (admin), `POST /api/v1/notifikasi/periksa` (admin). `GET /api/v1/laporan/ringkasan` **dipertahankan sebagai kompatibilitas** (klien lama tidak rusak) dan query stok rendahnya memakai batas minimum per barang. |
| `inventaris/main.py` | **Diubah** | Dashboard mengambil ringkasan notifikasi + notifikasi terbaru; menambah **endpoint `/health`** (publik, JSON status + keterhubungan database — dipakai Render/Docker). |

---

## Tahap 3 — Keamanan & Kesiapan Produksi

| File | Perubahan | Penjelasan |
| --- | --- | --- |
| `inventaris/config.py` | (Tahap 1) | `DEBUG` bawaan 0; kunci/akun/kredensial seluruhnya via env; `SESSION_COOKIE_SECURE` via env (di Render di-set 1). |
| `inventaris/__init__.py` | (Tahap 1) | Peringatan log `SECRET_KEY` bawaan saat debug mati (tidak crash agar deployment tetap berjalan, tetapi tercatat jelas). |
| `Dockerfile` | **Diubah** | Komentar & dukungan PostgreSQL (psycopg2-binary tidak butuh paket sistem); `HEALTHCHECK` memakai `/health`; menyalin folder `scripts/`; tanpa volume database (data permanen di PostgreSQL). |
| `gunicorn.conf.py` | **Diubah** | Bawaan **2 worker × 4 thread** (`WEB_CONCURRENCY`/`WEB_THREADS` dapat diatur) — aman untuk PostgreSQL karena koneksi dikelola pool per worker. |
| `render.yaml` | **Baru** | Blueprint deployment Render: runtime Python 3.12, `buildCommand`, `startCommand` Gunicorn, `healthCheckPath: /health`, `SECRET_KEY`/`JWT_SECRET_KEY` dibuat otomatis, `DATABASE_URL` (`sync: false` — diisi di dashboard, tidak masuk repo), `DEBUG=0`, `SESSION_COOKIE_SECURE=1`, `DB_SSLMODE=require`, `SEED_DATA=0`. |
| `.gitignore` | (tetap) | Sudah mengecualikan `.env`, `*.db`, cache — kredensial tidak masuk repository. |
| `.dockerignore` | (tetap) | Sudah mengecualikan `.env` dan `*.db` dari image. |

---

## Tahap 4 — Pengujian

| File | Perubahan | Penjelasan |
| --- | --- | --- |
| `tests/test_notifikasi.py` | **Baru** | 20 kasus uji modul notifikasi: pembuatan notifikasi dari **data aktual** (stok menipis/habis, kondisi rusak), penyelesaian otomatis saat stok kembali aman, tanpa duplikat, barang baru stok 0 langsung diberi peringatan, perubahan kondisi barang, batas minimum per barang, filter halaman (kategori/status/pencarian), RBAC (staff lihat; hapus & periksa hanya admin), tandai dibaca/semua dibaca per kategori, CASCADE saat barang dihapus, dan seluruh endpoint API notifikasi. |
| `tests/test_db_postgres.py` | **Baru** | 9 kasus uji di atas **PostgreSQL sungguhan** (embedded `pgserver`): skema + migrasi terlacak, idempotensi migrasi, FK ditegakkan, CRUD + pencarian tidak peka huruf (ILIKE) via API, transaksi atomik + notifikasi otomatis di PG, CASCADE, `/health`, serta **migrasi data SQLite lama → PostgreSQL** (ID terjaga, `stok_minimum` terisi default, sequence disesuaikan) dan dry-run yang tidak menulis. Otomatis skip bila `pgserver` tidak terpasang. |
| `tests/conftest.py` | **Diubah** | `KonfigUji` men-set `DATABASE_URL = ""` agar pengujian bawaan selalu memakai SQLite terisolasi meskipun environment berisi `DATABASE_URL`; env `SEED_DATA` dinetralkan. |
| `tests/test_auth.py` | **Diubah (1 uji)** | `test_rbac_staff_boleh_lihat_dan_transaksi`: URL `/laporan` yang telah dihapus diganti `/notifikasi` pada daftar halaman yang boleh diakses staff, ditambah asersi `/laporan` kini 404. Cakupan RBAC sama — perubahan mengikuti penggantian modul (bukan penyembunyian kegagalan). **Seluruh pengujian lain tidak diubah sama sekali.** |

Hasil akhir pengujian:

```
106 passed  (77 pengujian lama + 20 notifikasi + 9 PostgreSQL)
```

---

## Ringkasan Perilaku Baru yang Perlu Diketahui

1. **DATABASE_URL menentukan backend** — terisi → PostgreSQL (Supabase); kosong
   → SQLite (dev/uji). URL bukan-PostgreSQL diabaikan dengan peringatan log.
2. **Data contoh (dummy)** hanya diisi pada SQLite dev/uji; PostgreSQL produksi
   tidak pernah diisi kecuali `SEED_DATA=1` eksplisit.
3. **DEBUG bawaan 0** — pengembangan lokal mengaktifkan `DEBUG=1` di `.env`.
4. **Batas minimum stok** kini per barang (`stok_minimum`); kartu "Stok Rendah"
   dashboard dan API memakai nilai per barang, bukan batas global.
5. **Notifikasi otomatis** dibuat/diperbarui/diterbitkan (ditandai teratasi)
   setelah transaksi masuk/keluar, perubahan barang, dan penghapusan transaksi;
   tombol *Periksa Sekarang* (admin) memindai seluruh barang.
6. **`/laporan` tidak lagi tersedia** (404) — diganti `/notifikasi`;
   `/api/v1/laporan/ringkasan` tetap tersedia demi kompatibilitas klien API lama.
