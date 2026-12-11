"""Konfigurasi Gunicorn untuk production.

Menjalankan: gunicorn -c gunicorn.conf.py wsgi:app
Nilai bind dibaca dari file .env (HOST/PORT) atau environment variables,
agar konfigurasi aplikasi dan server konsisten dari satu sumber.
"""

import os

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass  # python-dotenv tidak terpasang: andalkan environment variables saja


bind = f"{os.environ.get('HOST', '0.0.0.0')}:{os.environ.get('PORT', '8000')}"

# Dengan PostgreSQL (Supabase), koneksi database dikelola melalui
# ThreadedConnectionPool per worker; beberapa worker aman digunakan bersamaan.
# Untuk menaikkan/menurunkan kapasitas: set WEB_CONCURRENCY dan WEB_THREADS.
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
worker_class = "gthread"
threads = int(os.environ.get("WEB_THREADS", "4"))
timeout = 60
accesslog = "-"
errorlog = "-"
max_requests = 1000
max_requests_jitter = 50
