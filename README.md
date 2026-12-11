# Sistem Informasi Inventaris Toko Elektronik Berbasis Web

Aplikasi web **fullstack** untuk mengelola data inventaris barang: master data
barang, transaksi barang masuk/keluar, **notifikasi & peringatan stok otomatis**,
autentikasi pengguna, dan hak akses berbasis role (Admin & Staff). Berjalan di
atas **PostgreSQL** (mis. Supabase) dan siap di-deploy ke **Render** dengan
**Gunicorn**.

Proyek ini merupakan **pengembangan lanjutan dari proyek ETS** menjadi
aplikasi yang benar-benar berfungsi: backend Flask modular, database
PostgreSQL/SQLite terintegrasi, REST API yang dapat diuji dengan Postman,
authentication & authorization, proteksi keamanan (CSRF, password hash,
session aman), testing otomatis, serta konfigurasi deployment production.

> **Perubahan utama versi ini** (lihat `CHANGELOG.md` untuk rincian per file):
> database utama dipindah dari SQLite ke **PostgreSQL (Supabase)** dengan
> koneksi terpusat + pool aman, sistem **migrasi skema terlacak**, modul
> **Laporan diganti modul Notifikasi & Peringatan Stok**, dan petunjuk
> deployment **Render + Supabase** (dokumen `DEPLOYMENT.md`).

---

## Fitur Utama

### Dipertahankan dari Versi Sebelumnya

| Fitur | Keterangan |
| --- | --- |
| Dashboard | Ringkasan jenis/unit barang, kondisi barang, masuk/keluar, stok rendah, barang terbaru **+ ringkasan notifikasi** |
| Manajemen Data Barang | Tambah, edit, hapus (modal konfirmasi), cari, filter kategori & kondisi **+ batas minimum stok per barang** |
| Transaksi Barang Masuk | Stok bertambah otomatis, riwayat 15 transaksi terakhir |
| Transaksi Barang Keluar | Stok berkurang otomatis, **ditolak** bila melebihi stok |
| Riwayat Transaksi | Halaman riwayat lengkap + filter + nama petugas pencatat |
| Pengelolaan Transaksi | Admin dapat menghapus transaksi salah catat — **stok dikoreksi otomatis** (atomik) |
| Profil & Bantuan | Informasi sistem, akun login, panduan langkah demi langkah |

### Modul Notifikasi & Peringatan Stok (pengganti modul Laporan)

| Fitur | Keterangan |
| --- | --- |
| **Dashboard Notifikasi** | Kartu ringkasan: total belum dibaca, stok menipis, stok habis, barang perlu pemeriksaan kondisi; daftar notifikasi terbaru |
| **Peringatan Stok Minimum** | Batas minimum diatur **per barang** (`barang.stok_minimum`); peringatan otomatis saat stok ≤ batas (menipis) dan saat stok 0 (habis); indikator warna; diperbarui otomatis setelah transaksi masuk/keluar |
| **Notifikasi Kondisi Barang** | Rusak Ringan → "perlu diperiksa"; Rusak Berat → "perlu diperbaiki"; otomatis teratasi saat kondisi kembali Baik |
| **Riwayat Notifikasi** | Waktu (termasuk tampilan "x menit lalu"), nama & kode barang, jenis peringatan, keterangan, status sudah/belum dibaca |
| **Pengelolaan Notifikasi** | Tandai dibaca, tandai semua dibaca (per kategori), filter kategori, pencarian nama/kode barang, hapus **hanya admin**, tombol **Periksa Sekarang** (admin) untuk memindai seluruh barang |
| **Badge & Submenu Sidebar** | Menu **Notifikasi** (Semua / Stok Menipis / Stok Habis / Kondisi Barang) dengan badge jumlah belum dibaca; ikon lonceng di navbar |
| **Notifikasi dari data nyata** | Notifikasi dibuat dari transaksi & perubahan stok yang benar-benar terjadi (web maupun REST API); tanpa data dummy |

### Autentikasi, API, dan Keamanan (dipertahankan & dikembangkan)

| Fitur | Keterangan |
| --- | --- |
| **Authentication** | Login/logout, password ter-hash (Werkzeug scrypt), session Flask-Login, akun nonaktif tidak bisa login |
| **Authorization (RBAC)** | Role **Admin** (akses penuh) dan **Staff** (transaksi + lihat inventaris + notifikasi); menu & tombol menyesuaikan role |
| **Kelola Pengguna** | Registrasi/edit/hapus akun oleh admin, proteksi admin terakhir & hapus-diri |
| **REST API** | Endpoint JSON `/api/v1/*` lengkap dengan status code yang benar, termasuk endpoint notifikasi baru |
| **Keamanan** | CSRF protection, parameter binding (anti SQL Injection), cookie HttpOnly/SameSite, env variables, validasi server-side |
| **Testing** | 106 pengujian pytest: CRUD, auth, RBAC, API, JWT, konsistensi stok, notifikasi, **dan PostgreSQL sungguhan** |
| **Deployment** | Gunicorn (WSGI), Dockerfile + health check, `render.yaml`, panduan Render + Supabase (`DEPLOYMENT.md`) |

### Pembagian Hak Akses

| Fitur | Admin | Staff |
| --- | :---: | :---: |
| Dashboard, Profil, Bantuan | ✅ | ✅ |
| Lihat & cari data barang | ✅ | ✅ |
| Notifikasi (lihat, tandai dibaca, cari, filter) | ✅ | ✅ |
| Riwayat transaksi | ✅ | ✅ |
| Transaksi barang masuk/keluar | ✅ | ✅ |
| Tambah / edit / hapus barang | ✅ | ❌ |
| Hapus transaksi (koreksi stok) | ✅ | ❌ |
| Hapus notifikasi & Periksa Sekarang | ✅ | ❌ |
| Kelola pengguna (registrasi, role, nonaktifkan) | ✅ | ❌ |
| API: tulis data barang | ✅ | ❌ |

---

## Teknologi

| Bagian | Teknologi |
| --- | --- |
| Backend | Python 3.10+ dengan Flask 3 (application factory + blueprints) |
| Database (utama) | **PostgreSQL** — Supabase (via `DATABASE_URL`, driver `psycopg2` + connection pool) |
| Database (dev/uji) | SQLite (file `inventaris.db`, dibuat + dimigrasi otomatis) |
| Migrasi skema | Runner migrasi terlacak (`schema_migrations`) — `inventaris/migrasi.py` |
| Authentication | Flask-Login + Werkzeug password hash |
| Keamanan form | Flask-WTF (CSRFProtect) |
| Frontend | Jinja2, HTML5, CSS3, JavaScript, Bootstrap 5 + Bootstrap Icons (aset lokal/offline) |
| Testing | pytest (106 kasus uji, termasuk PostgreSQL embedded) |
| Production server | Gunicorn (WSGI) |
| Konfigurasi | python-dotenv (file `.env`) |

## Struktur Proyek

```
inventaris-barang/
├── app.py                  # Entrypoint pengembangan (python app.py)
├── wsgi.py                 # Entrypoint production (gunicorn wsgi:app)
├── gunicorn.conf.py        # Konfigurasi server production
├── requirements.txt        # Dependensi Python (termasuk psycopg2-binary)
├── Dockerfile              # Image produksi + HEALTHCHECK /health
├── render.yaml             # Blueprint deployment Render
├── DEPLOYMENT.md           # Panduan deploy Render + Supabase + migrasi data
├── CHANGELOG.md            # Daftar perubahan file per tahap pengembangan
├── .env.example            # Contoh konfigurasi environment (salin -> .env)
├── .gitignore
├── inventaris/             # PAKET APLIKASI (modular)
│   ├── __init__.py         # Application factory: create_app()
│   ├── config.py           # Konfigurasi dari environment variables (DATABASE_URL)
│   ├── db.py               # Koneksi terpusat PostgreSQL/SQLite + pool + helper query
│   ├── migrasi.py          # Migrasi skema terlacak + data awal
│   ├── validators.py       # Validasi input (web + API)
│   ├── decorators.py       # admin_required (otorisasi role)
│   ├── auth.py             # Blueprint: login/logout + kelola pengguna
│   ├── main.py             # Blueprint: dashboard, profil, bantuan, /health
│   ├── barang.py           # Blueprint: CRUD data barang (+ stok_minimum)
│   ├── transaksi.py        # Blueprint: masuk/keluar + riwayat (+ sinkron notifikasi)
│   ├── notifikasi.py       # Blueprint: NOTIFIKASI & PERINGATAN STOK (pengganti laporan)
│   ├── api.py              # Blueprint: REST API /api/v1 (JSON, JWT + session)
│   ├── jwt_auth.py         # Pembuatan/verifikasi JWT (HS256) untuk API
│   ├── templates/          # Template Jinja2 (+ notifikasi.html, tanpa laporan.html)
│   └── static/             # CSS/JS kustom + vendor Bootstrap lokal
├── scripts/
│   └── migrasi_sqlite_ke_postgres.py   # Migrasi DATA dari SQLite lama ke PostgreSQL
├── tests/                  # Pengujian pytest
│   ├── conftest.py
│   ├── test_db.py          # Skema, migrasi, foreign key, data awal (SQLite)
│   ├── test_auth.py        # Login/logout, RBAC, kelola pengguna
│   ├── test_crud_barang.py # CRUD barang + validasi + filter
│   ├── test_transaksi.py   # Konsistensi stok, koreksi otomatis
│   ├── test_api.py         # REST API end-to-end
│   ├── test_jwt.py         # JWT: penerbitan, proteksi endpoint, RBAC, revokasi
│   ├── test_notifikasi.py  # Modul notifikasi (pembuatan, filter, RBAC, API)
│   └── test_db_postgres.py # Pengujian di atas PostgreSQL sungguhan (pgserver)
└── inventaris.db           # SQLite lokal (hanya bila DATABASE_URL kosong)
```

Skema database (dibuat lewat migrasi terlacak, aman untuk database lama):

- **pengguna** — `id`, `username` (unik), `nama_lengkap`, `email`,
  `password_hash`, `role` (admin/staff), `aktif`, `dibuat_pada`.
- **barang** — `id`, `kode_barang` (unik), `nama_barang`, `kategori`,
  `lokasi`, `jumlah_stok` (≥ 0), `kondisi` (Baik/Rusak Ringan/Rusak Berat),
  `tanggal_pencatatan`, `stok_minimum` (batas minimum per barang, **migrasi 0003**).
- **transaksi** — `id`, `barang_id` (FK → barang), `jenis` (masuk/keluar),
  `jumlah` (> 0), `tanggal`, `keterangan`, `user_id` (FK → pengguna).
- **notifikasi** — `id`, `jenis` (stok_menipis/stok_habis/kondisi_ringan/kondisi_berat),
  `barang_id` (FK → barang, **ON DELETE CASCADE**), `kode_barang`, `nama_barang`,
  `pesan`, `stok`, `stok_minimum`, `status_baca`, `dibuat_pada`, `dibaca_pada`
  (**migrasi 0004**), dengan indeks pendukung.
- **schema_migrations** — catatan migrasi yang sudah dijalankan.

Database lama (SQLite proyek ETS maupun versi sebelumnya) otomatis dimigrasi
**tanpa menghilangkan data lama** saat aplikasi dijalankan. Untuk memindahkan
ISI database SQLite ke PostgreSQL/Supabase gunakan
`scripts/migrasi_sqlite_ke_postgres.py` (panduan di `DEPLOYMENT.md`).

---

## Instalasi & Menjalankan (Lokal)

Pastikan Python 3.10+ terpasang (`python --version`).

```bash
# 1. Masuk folder proyek, buat virtual environment
cd inventaris-barang
python -m venv venv
venv\Scripts\activate            # Windows
source venv/bin/activate         # Linux/Mac

# 2. Instal dependensi
pip install -r requirements.txt

# 3. Siapkan konfigurasi
copy .env.example .env           # Windows
cp .env.example .env             # Linux/Mac
```

**Pilihan A — SQLite (tanpa server database, paling cepat untuk mencoba):**
biarkan `DATABASE_URL` kosong pada `.env`, lalu jalankan `python app.py`.

**Pilihan B — PostgreSQL/Supabase (menyerupai produksi):** isi `DATABASE_URL`
pada `.env` dengan connection string PostgreSQL Anda, mis.:

```env
DATABASE_URL=postgresql://postgres:<PASSWORD>@db.<ref>.supabase.co:5432/postgres
DB_SSLMODE=require
```

Kemudian:

```bash
python app.py
```

Buka `http://127.0.0.1:5000`. Skema database (via migrasi), akun awal, dan
data contoh ETS (hanya SQLite/dev) dibuat **otomatis** saat pertama dijalankan.

### Akun Bawaan

| Username | Password | Role | Hak akses |
| --- | --- | --- | --- |
| `admin` | `admin123` | ADMIN | Seluruh fitur |
| `staff` | `staff123` | STAFF | Transaksi + lihat inventaris + notifikasi |

> **Penting:** ganti password kedua akun melalui menu **Kelola Pengguna**
> sebelum digunakan secara nyata, atau atur `ADMIN_PASSWORD`/`STAFF_PASSWORD`
> pada `.env` **sebelum** database pertama kali dibuat.

---

## REST API (`/api/v1`)

Format: JSON. Autentikasi **dua mode** — endpoint yang sama terlindungi
keduanya:

1. **JWT (utama, stateless)** — `POST /api/v1/auth/token` dengan body
   `{"username","password"}` mengembalikan access token HS256. Sertakan
   header `Authorization: Bearer <token>` pada setiap request. Token berlaku
   `JWT_EXPIRE_MENIT` menit (default 60).
2. **Session cookie (kompatibilitas)** — `POST /api/v1/auth/login`; Postman
   otomatis menyimpan cookie. Bila header `Authorization` dikirim, session
   diabaikan.

| Metode | Endpoint | Role | Keterangan | Status code |
| --- | --- | --- | --- | --- |
| POST | `/api/v1/auth/token` | — | Login API, **JWT access token** | 200 / 401 / 400 / 403 |
| POST | `/api/v1/auth/login` | — | Login session (kompatibilitas) | 200 / 401 / 400 |
| POST | `/api/v1/auth/logout` | login | Logout | 200 / 401 |
| GET | `/api/v1/auth/me` | login | Info pengguna login | 200 / 401 |
| GET | `/api/v1/barang` | login | Daftar barang; filter `q`, `kategori`, `kondisi`; pagination | 200 |
| POST | `/api/v1/barang` | admin | Tambah barang (opsional `stok_minimum`) | 201 / 400 / 409 |
| GET | `/api/v1/barang/<id>` | login | Detail barang (`stok_minimum`, `status_stok`) | 200 / 404 |
| PUT | `/api/v1/barang/<id>` | admin | Ubah barang | 200 / 400 / 404 / 409 |
| DELETE | `/api/v1/barang/<id>` | admin | Hapus barang + riwayat + notifikasinya | 200 / 404 |
| GET | `/api/v1/transaksi` | login | Daftar transaksi; filter lengkap | 200 |
| POST | `/api/v1/transaksi` | login | Catat transaksi (stok atomik + notifikasi otomatis) | 201 / 400 / **409** (stok kurang) |
| DELETE | `/api/v1/transaksi/<id>` | admin | Hapus transaksi + koreksi stok otomatis | 200 / 400 |
| GET | `/api/v1/laporan/ringkasan` | login | Ringkasan inventaris (kompatibilitas lama) | 200 |
| GET | `/api/v1/notifikasi` | login | Daftar notifikasi; filter `kategori` (semua/stok_menipis/stok_habis/kondisi), `status` (belum/sudah), `q`, pagination | 200 |
| GET | `/api/v1/notifikasi/ringkasan` | login | Jumlah belum dibaca per kategori + daftar barang bermasalah | 200 |
| POST | `/api/v1/notifikasi/<id>/tandai-dibaca` | login | Tandai satu notifikasi dibaca | 200 / 404 |
| POST | `/api/v1/notifikasi/tandai-semua-dibaca` | login | Tandai semua dibaca (opsional `?kategori=`) | 200 |
| DELETE | `/api/v1/notifikasi/<id>` | admin | Hapus notifikasi | 200 / 404 |
| POST | `/api/v1/notifikasi/periksa` | admin | Pindai seluruh barang → buat notifikasi dari data aktual | 200 |

Contoh alur di Postman (mode JWT):

```
1. POST /api/v1/auth/token            {"username":"admin","password":"admin123"}
                                      -> 200, salin nilai "token"
2. (Tab Authorization: pilih Bearer Token, tempel token di atas)
3. POST /api/v1/barang                {"kode_barang":"INV-010","nama_barang":"Ruler Baja",
                                       "kategori":"ATK","lokasi":"Gudang Utama",
                                       "jumlah_stok":12,"kondisi":"Baik"}        -> 201
4. POST /api/v1/transaksi             {"barang_id":1,"jenis":"keluar","jumlah":2} -> 201
5. POST /api/v1/transaksi             {"barang_id":1,"jenis":"keluar","jumlah":999}
                                                                              -> 409
6. POST /api/v1/notifikasi/periksa                                                 -> 200
7. GET  /api/v1/notifikasi?kategori=stok_menipis                                   -> 200
8. GET  /api/v1/laporan/ringkasan                                                  -> 200
```

Response gagal berformat `{"sukses": false, "pesan": "...", "detail": [...]}`.
Token yang salah/kedaluwarsa -> 401; token staff di endpoint admin -> 403.

---

## Keamanan

1. **Password hashing** — Werkzeug (scrypt), password tidak pernah disimpan teks asli.
2. **CSRF protection** — semua form HTML wajib token (`Flask-WTF`).
3. **SQL Injection** — seluruh query memakai parameter binding (`?` yang
   dikonversi otomatis ke `%s` untuk PostgreSQL); tidak ada penyambungan nilai
   input ke SQL.
4. **XSS** — Jinja2 auto-escape.
5. **Session security** — cookie `HttpOnly`, `SameSite=Lax`, `Secure` (saat HTTPS),
   masa berlaku 8 jam; logout hanya POST; `SESSION_COOKIE_SECURE=1` di Render.
6. **JWT** — token HS256, kedaluwarsa otomatis, pengguna dicek ulang ke database
   setiap request (revokasi efektif).
7. **Role-based access control** — di uji pada route **dan** API (session maupun
   JWT Bearer), termasuk penghapusan notifikasi yang hanya untuk admin.
8. **Validasi input** server-side untuk semua form (kolom wajib, angka, tanggal, panjang).
9. **Environment variables** — `DATABASE_URL`, `SECRET_KEY`, `JWT_SECRET_KEY`,
   akun awal, dsb. via `.env`/dashboard hosting; **tidak ada kredensial di
   source code** (`.env` dikecualikan di `.gitignore` dan `.dockerignore`).
10. **Koneksi database aman** — `sslmode=require` bawaan (terenkripsi),
    `connect_timeout`, `application_name`, dan pool koneksi per worker.
11. **Proteksi akun** — tidak bisa hapus diri sendiri; admin terakhir tidak bisa
    dihapus/dinonaktifkan; akun nonaktif tidak bisa login.
12. **Anti open-redirect** — parameter `next` hanya menerima path internal.
13. **Debug aman** — `DEBUG` bawaan 0; peringatan log bila `SECRET_KEY` masih
    nilai bawaan saat berjalan tanpa debug.

## Testing

```bash
python -m pytest tests/ -v
```

**106 kasus uji lulus**, mencakup: koneksi & migrasi database, foreign key,
login/logout, RBAC admin vs staff (web + API), CRUD barang + validasi,
konsistensi stok, REST API end-to-end, pencarian & filter, JWT (penerbitan,
proteksi, revokasi), **modul notifikasi** (pembuatan otomatis dari transaksi,
idempotensi tanpa duplikat, penyelesaian otomatis, filter, RBAC hapus notifikasi,
API notifikasi), serta **pengujian PostgreSQL sungguhan** (skema, migrasi
idempoten, CRUD/transaksi di atas PG, ILIKE, CASCADE, migrasi data SQLite → PG).
Pengujian PostgreSQL otomatis dilewati bila paket `pgserver` tidak terpasang.

---

## Deployment (Production)

Panduan lengkap **Render + Supabase** ada di [`DEPLOYMENT.md`](DEPLOYMENT.md).
Ringkasannya:

### A. Menjalankan dengan Gunicorn + PostgreSQL

```bash
pip install -r requirements.txt
cp .env.example .env
# WAJIB: isi DATABASE_URL (PostgreSQL/Supabase), SECRET_KEY baru, DEBUG=0,
# dan ganti password akun sebelum database pertama dibuat.
gunicorn -c gunicorn.conf.py wsgi:app
```

### B. Docker

```bash
docker build -t inventaris-barang .
docker run -d --name inventaris -p 8000:8000 --env-file .env inventaris-barang
```

Data tersimpan di PostgreSQL (tidak bergantung filesystem sementara); image
memiliki `HEALTHCHECK` yang memakai endpoint `/health`, dan proses berjalan
sebagai pengguna non-root.

### C. Render + Supabase

`render.yaml` sudah disiapkan (runtime Python, `healthCheckPath: /health`,
`DEBUG=0`, `SESSION_COOKIE_SECURE=1`, kunci rahasia dibuat otomatis oleh
Render, `DATABASE_URL` diisi manual di dashboard). Langkah detail — membuat
proyek Supabase, memilih connection string (Transaction Pooler port 6543),
migrasi data SQLite lama, dan checklist pasca-deploy — dibahas di
[`DEPLOYMENT.md`](DEPLOYMENT.md).

### D. Checklist produksi

- [ ] `DATABASE_URL` PostgreSQL (Supabase) terisi dan teruji (`/health`)
- [ ] `SECRET_KEY` dan `JWT_SECRET_KEY` baru (acak, panjang)
- [ ] Password admin/staff diubah atau `ADMIN_PASSWORD`/`STAFF_PASSWORD` di-set sebelum DB dibuat
- [ ] `DEBUG=0`, `SHOW_DEMO_HINT=0`, `SESSION_COOKIE_SECURE=1` (HTTPS)
- [ ] Data dummy tidak diisi (`SEED_DATA` kosong/0 di produksi)
- [ ] Backup rutin database (Supabase: Settings → Database → Backups)

---

## Dokumentasi Perubahan dari ETS

1. **Fase 1 — Audit**: struktur monolit `app.py` (740 baris) dipetakan; semua
   fitur dan URL ETS diidentifikasi agar tidak ada yang rusak.
2. **Fase 2 — Backend modular**: pemisahan menjadi application factory
   (`create_app`) + blueprints; konfigurasi pindah ke `config.py` + `.env`.
3. **Fase 3 — Database**: tabel `pengguna` baru, kolom `transaksi.user_id`,
   transaksi stok **atomik** (commit/rollback), migrasi otomatis non-destruktif.
4. **Fase 4 — Auth & otorisasi**: login/logout dengan hash password, session
   Flask-Login, decorator `admin_required`, halaman Kelola Pengguna.
5. **Fase 5 — REST API**: blueprint `api.py` dengan endpoint JSON dan status
   code sesuai standar HTTP.
6. **Fase 6 — Integrasi frontend**: navbar role-aware + dropdown akun, menu
   sesuai role, token CSRF di semua form — desain visual dipertahankan.
7. **Fase 7 — Security**: CSRF global, cookie aman, env variables, proteksi
   endpoint, anti open-redirect, batas ukuran request.
8. **Fase 8 — Testing**: pengujian pytest diperluas bertahap hingga 77 kasus.
9. **Fase 9 — Deployment**: Gunicorn + wsgi.py + `.env.example` + panduan
   Nginx/HTTPS/systemd.
10. **Fase 10 — JWT**: autentikasi Bearer untuk seluruh endpoint API.

**Fase versi ini (PostgreSQL + Notifikasi Stok)** — lihat `CHANGELOG.md`:

11. **Fase 11 — PostgreSQL/Supabase**: koneksi terpusat (`db.py`) mendukung
    PostgreSQL (pool `psycopg2`, sslmode require) dan SQLite; sistem migrasi
    skema terlacak (`schema_migrations`); skrip migrasi data
    SQLite → PostgreSQL; pengujian PostgreSQL sungguhan.
12. **Fase 12 — Notifikasi & Peringatan Stok**: modul Laporan diganti modul
    Notifikasi (stok menipis/habis/kondisi, riwayat, pengelolaan, badge,
    API notifikasi); integrasi otomatis dengan transaksi, CRUD barang,
    dashboard, dan RBAC; 20+ pengujian baru — **total 106 kasus uji lulus**.
