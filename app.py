

from inventaris import create_app
from inventaris.config import Config

app = create_app()

if __name__ == "__main__":
    init_db_note = (
        "Database otomatis dibuat/memigrasi saat pertama dijalankan "
        "(PostgreSQL bila DATABASE_URL diisi, selain itu SQLite lokal)."
    )
    print(f"* {Config.NAMA_SISTEM}")
    print(f"* {init_db_note}")
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
