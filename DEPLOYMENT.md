# Panduan Deployment — Render + Supabase PostgreSQL

Dokumen ini menjelaskan langkah lengkap membawa aplikasi online dengan:

- **GitHub** — penyimpanan repository kode,
- **Supabase** — database PostgreSQL permanen,
- **Render** — hosting backend Flask (Gunicorn),
- **Gunicorn** — production WSGI server.

Endpoint health check: **`GET /health`** → JSON `{"status": "ok", "database": "terhubung"}`.

---

## 1. Environment Variables yang Diperlukan

| Variabel | Wajib? | Nilai & keterangan |
| --- | --- | --- |
| `DATABASE_URL` | **Ya (produksi)** | URL PostgreSQL Supabase. Gunakan **Transaction Pooler** (port `6543`) untuk Render: `postgresql://postgres.<ref>:<PASSWORD>@aws-0-<region>.pooler.supabase.com:6543/postgres`. Koneksi langsung (port `5432`) dipakai untuk skrip migrasi data. Prefix `postgres://` juga diterima. |
| `SECRET_KEY` | **Ya** | Kunci acak (≥ 32 byte). Contoh: `python -c "import secrets; print(secrets.token_hex(32))"`. |
| `JWT_SECRET_KEY` | Opsional | Kunci khusus token API; kosong = memakai `SECRET_KEY`. Rotasi membuat token lama tidak valid. |
| `DEBUG` | Ya | **`0` di produksi.** `1` hanya untuk pengembangan lokal. |
| `DB_SSLMODE` | Opsional | Bawaan `require` (terenkripsi; cocok untuk Supabase). `disable` hanya untuk PostgreSQL lokal. |
| `DB_CONNECT_TIMEOUT` | Opsional | Bawaan `10` detik. |
| `DB_POOL_MIN` / `DB_POOL_MAX` | Opsional | Ukuran pool koneksi per worker (bawaan 1 / 8). |
| `SESSION_COOKIE_SECURE` | Ya (HTTPS) | Set `1` di Render (HTTPS otomatis). |
| `SESSION_LIFETIME_JAM` | Opsional | Masa berlaku sesi login (bawaan 8 jam). |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` / `ADMIN_NAMA` | Opsional | Akun admin awal (dibuat hanya saat database pertama kali diinisialisasi). **Ganti password sebelum deploy pertama.** |
| `STAFF_USERNAME` / `STAFF_PASSWORD` / `STAFF_NAMA` | Opsional | Akun staff awal. |
| `SEED_DATA` | Opsional | Kosong/0 = tidak ada data contoh di produksi. `1` = paksa isi data contoh (latihan saja). |
| `SHOW_DEMO_HINT` | Opsional | `0` di produksi (menyembunyikan petunjuk akun demo di halaman login). |
| `BATAS_STOK_RENDAH` | Opsional | Nilai awal batas minimum stok barang baru (bawaan 5). |
| `WEB_CONCURRENCY` / `WEB_THREADS` | Opsional | Jumlah worker/thread Gunicorn (bawaan 2 / 4). |

> Kredensial **tidak pernah ditulis di source code** — semuanya melalui
> environment variables (`.env` lokal, dashboard Render di hosting).

---

## 2. Membuat Database PostgreSQL di Supabase

1. Buka [supabase.com](https://supabase.com) → **New project**.
2. Isi nama proyek (mis. `inventaris-barang`) dan **database password** —
   simpan password ini dengan aman (digunakan pada `DATABASE_URL`).
3. Pilih region terdekat (mis. Singapore) lalu tunggu proyek siap.
4. Ambil connection string:
   - **Project Settings → Database → Connection string → URI**.
   - Untuk aplikasi di Render, pilih tab **Transaction pooler** (port 6543):
     ```
     postgresql://postgres.<ref>:<PASSWORD>@aws-0-<region>.pooler.supabase.com:6543/postgres
     ```
   - Untuk menjalankan skrip migrasi data dari komputer Anda, pakai koneksi
     langsung (port 5432):
     ```
     postgresql://postgres:<PASSWORD>@db.<ref>.supabase.co:5432/postgres
     ```
5. (Disarankan) Buat password khusus lewat **Database → Roles → postgres →
   Reset password** agar tidak memakai password akun Supabase Anda.

> Skema (tabel `pengguna`, `barang`, `transaksi`, `notifikasi`,
> `schema_migrations`) dibuat **otomatis** saat aplikasi pertama dijalankan —
> tidak perlu menjalankan SQL manual.

---

## 3. Deploy ke Render

1. **Push repository** ke GitHub (branch `main`).
2. Buka [render.com](https://render.com) → **New → Web Service** → hubungkan
   repository GitHub.
3. Isi konfigurasi:
   - **Runtime**: Python 3.12 (atau gunakan Blueprint: file `render.yaml` sudah
     disiapkan di repository).
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn -c gunicorn.conf.py wsgi:app`
   - **Health Check Path**: `/health`
   - **Plan**: Free (atau lebih besar bila perlu).
4. **Environment** → tambahkan variabel (minimal):
   - `DATABASE_URL` = connection string Supabase (Transaction pooler, langkah 2.4)
   - `SECRET_KEY` = kunci acak baru
   - `JWT_SECRET_KEY` = kunci acak baru (opsional)
   - `DEBUG=0`, `SESSION_COOKIE_SECURE=1`, `DB_SSLMODE=require`
   - `ADMIN_PASSWORD` / `STAFF_PASSWORD` = password awal yang kuat
   - `SEED_DATA=0`, `SHOW_DEMO_HINT=0`
5. Klik **Create Web Service**. Render akan melakukan build, menjalankan
   Gunicorn, dan memantau `/health`.
6. Cek log deployment: aplikasi otomatis menjalankan **migrasi skema** pada
   database Supabase saat pertama kali start, lalu membuat akun admin/staff awal.
7. Buka URL Render (mis. `https://inventaris-barang.onrender.com`) → halaman
   login tampil → login dengan akun admin → **segera ganti password** melalui
   menu **Kelola Pengguna**.

### Checklist pasca-deploy

- [ ] `https://<service>.onrender.com/health` mengembalikan `{"status":"ok","database":"terhubung"}`
- [ ] Login admin berfungsi, password awal sudah diganti
- [ ] Catat transaksi barang masuk/keluar → notifikasi stok muncul otomatis
- [ ] Badge notifikasi di sidebar menampilkan jumlah belum dibaca
- [ ] `DEBUG=0` (halaman error tidak menampilkan traceback)

---

## 4. Migrasi Data dari SQLite Lama ke PostgreSQL

Jika Anda sudah memakai versi lama (SQLite) dan ingin memindahkan isinya:

1. Pastikan dependensi terpasang: `pip install -r requirements.txt`
2. Ambil **connection string langsung** Supabase (port 5432).
3. Lihat dulu statistik tanpa menulis (dry-run):

   ```bash
   python -m scripts.migrasi_sqlite_ke_postgres \
       --file-sqlite inventaris.db \
       --database-url "postgresql://postgres:<PASSWORD>@db.<ref>.supabase.co:5432/postgres" \
       --hanya-uji
   ```

4. Jalankan migrasi sebenarnya (skrip menanyakan konfirmasi):

   ```bash
   python -m scripts.migrasi_sqlite_ke_postgres \
       --file-sqlite inventaris.db \
       --database-url "postgresql://postgres:<PASSWORD>@db.<ref>.supabase.co:5432/postgres" \
       --lanjut
   ```

   Perilaku skrip:
   - menyiapkan skema target lewat sistem migrasi terlacak,
   - mengganti isi tabel target dengan data SQLite (ID baris **dipertahankan**),
   - menyesuaikan sequence ID agar tidak bentrok,
   - memverifikasi jumlah baris per tabel; keluar dengan status gagal bila
     tidak cocok.
5. (Opsional) Jalankan lagi dengan `--hanya-uji` untuk memastikan jumlah baris
   sumber = target.
6. Data lama tidak hilang dari file SQLite — file sumber hanya dibaca (read-only).

> Alternatif tanpa skrip: cukup jalankan aplikasi baru di Render dengan
> `DATABASE_URL` Supabase — database mulai kosong; akun admin/staff dibuat
> otomatis. Gunakan skrip di atas **hanya** bila ingin memindahkan data lama.

---

## 5. Menjalankan dengan Docker (opsional)

```bash
cp .env.example .env     # isi DATABASE_URL, SECRET_KEY, dll.
docker build -t inventaris-barang .
docker run -d --name inventaris -p 8000:8000 --env-file .env inventaris-barang
curl http://127.0.0.1:8000/health   # {"status":"ok","database":"terhubung"}
```

Data tersimpan di PostgreSQL (tidak bergantung filesystem sementara), sehingga
container dapat dihapus/di-restart tanpa kehilangan data. Image memiliki
`HEALTHCHECK` bawaan yang memakai `/health`.

---

## 6. Pemecahan Masalah (Troubleshooting)

| Gejala | Penyebab umum | Solusi |
| --- | --- | --- |
| `/health` → `{"database":"terputus"}` (503) | `DATABASE_URL` salah / Supabase paused | Cek URL & password; pastikan proyek Supabase aktif (bukan paused pada plan free) |
| Log: `DATABASE_URL tidak diawali 'postgresql://'` | Variabel env berisi nilai lain | Isi URL PostgreSQL yang benar |
| `RuntimeError: DATABASE_URL PostgreSQL diatur tetapi driver psycopg2 belum terpasang` | `psycopg2-binary` tidak terinstal | `pip install -r requirements.txt` |
| `self signed certificate` / SSL error | TLS pada koneksi | Biarkan `DB_SSLMODE=require` (bukan `disable`) — Supabase memakai sertifikat valid |
| Badge notifikasi tidak muncul | Semua notifikasi sudah dibaca (normal), atau DB kosong | Jalankan **Periksa Sekarang** (admin) atau catat transaksi |
| Log: peringatan `SECRET_KEY masih memakai nilai bawaan` | `SECRET_KEY` belum di-set di environment | Set kunci acak baru lalu redeploy |
| Login gagal setelah deploy pertama | Akun awal dibuat hanya sekali | Gunakan `ADMIN_USERNAME`/`ADMIN_PASSWORD` yang di-set sebelum start pertama; reset password lewat SQL bila perlu |
| Render free service "sleep" | Batas plan free | Service otomatis bangun pada request berikutnya; upgrade plan untuk selalu aktif |
