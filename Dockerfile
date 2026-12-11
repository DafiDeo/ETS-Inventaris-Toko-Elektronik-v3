# ============================================================
# Dockerfile — Sistem Informasi Manajemen Inventaris Barang
#
# Build : docker build -t inventaris-barang .
# Run   : docker run -d --name inventaris \
#             -p 8000:8000 \
#             --env-file .env \
#             inventaris-barang
#
# Catatan database:
# - Produksi/dev menyambung: set DATABASE_URL=postgresql://... (mis. Supabase)
#   pada .env/environment. Tidak perlu volume untuk database karena data
#   tersimpan di PostgreSQL (tidak bergantung filesystem sementara).
# - Tanpa DATABASE_URL, aplikasi memakai SQLite lokal (hanya untuk coba-coba;
#   pasang volume /app/data dan INVENTARIS_DB=/app/data/inventaris.db bila
#   ingin data SQLite bertahan antar container).
# ============================================================

FROM python:3.12-slim

# Hindari file .pyc dan buffer output (log langsung tampil di docker logs)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependensi diunduh terpisah agar layer build memanfaatkan cache Docker.
# psycopg2-binary sudah berisi driver PostgreSQL (tidak butuh gcc/libpq-dev).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Salin kode aplikasi (application factory + blueprint + template + static)
COPY app.py wsgi.py gunicorn.conf.py ./
COPY inventaris/ inventaris/
COPY scripts/ scripts/

# Jalankan sebagai pengguna non-root (praktik keamanan produksi)
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Health check memakai endpoint /health (status database ikut diperiksa)
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1

# Gunicorn membaca HOST/PORT dari .env/environment (bawaan 0.0.0.0:8000)
CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
