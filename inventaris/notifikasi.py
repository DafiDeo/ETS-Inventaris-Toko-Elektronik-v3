"""Blueprint Notifikasi & Peringatan Stok — pengganti modul Laporan.

Modul ini memantau kondisi STOK dan KONDISI barang berdasarkan data yang
benar-benar terjadi di database (tanpa data dummy):

A. Dashboard notifikasi (GET /notifikasi)
   - total notifikasi belum dibaca,
   - barang stok menipis, stok habis, dan yang perlu pemeriksaan kondisi,
   - riwayat notifikasi terbaru.

B. Peringatan stok minimum
   - batas minimum stok diatur per barang (kolom barang.stok_minimum);
   - notifikasi STOK MENIPIS otomatis saat stok <= batas minimum (stok > 0);
   - notifikasi STOK HABIS otomatis saat stok = 0;
   - indikator warna (badge) untuk setiap status;
   - diperbarui otomatis setelah setiap transaksi barang masuk/keluar,
     penambahan/perubahan/penghapusan barang, maupun penghapusan transaksi.

C. Notifikasi kondisi barang
   - kondisi Baik  : tidak ada peringatan;
   - Rusak Ringan  : notifikasi "perlu diperiksa";
   - Rusak Berat   : notifikasi "perlu diperbaiki".

D. Riwayat notifikasi: waktu, nama & kode barang, jenis peringatan, keterangan,
   serta status sudah/belum dibaca.

E. Pengelolaan notifikasi
   - tandai satu notifikasi dibaca (semua pengguna login),
   - tandai semua dibaca (semua pengguna login),
   - filter kategori + pencarian nama/kode barang,
   - hapus notifikasi: hanya ADMIN.

Jenis notifikasi (kolom notifikasi.jenis):
- stok_menipis   : stok <= stok_minimum dan stok > 0
- stok_habis     : stok == 0
- kondisi_ringan : kondisi barang "Rusak Ringan"
- kondisi_berat  : kondisi barang "Rusak Berat"

Sinkronisasi bersifat IDEMPOTEN: notifikasi belum-dibaca yang sama tidak
diduplikasi (isi pesan/stok diperbarui), dan notifikasi belum-dibaca yang
kondisinya sudah tidak berlaku otomatis ditandai "sudah dibaca" (teratasi),
sehingga riwayat tetap jujur dan badge selalu akurat.
"""

from datetime import datetime

from flask import (
    Blueprint, flash, redirect, render_template, request, url_for,
)
from flask_login import login_required

from .db import get_db, query_banyak, query_satu
from .decorators import admin_required

notifikasi_bp = Blueprint("notifikasi", __name__)

# 
# Konstanta jenis notifikasi
# 
JENIS_STOK_MENIPIS = "stok_menipis"
JENIS_STOK_HABIS = "stok_habis"
JENIS_KONDISI_RINGAN = "kondisi_ringan"
JENIS_KONDISI_BERAT = "kondisi_berat"

SEMUA_JENIS = (
    JENIS_STOK_MENIPIS,
    JENIS_STOK_HABIS,
    JENIS_KONDISI_RINGAN,
    JENIS_KONDISI_BERAT,
)

# Kelompok kategori untuk menu sidebar dan filter (kategori -> tuple jenis)
KELOMPOK_KATEGORI = {
    "semua": SEMUA_JENIS,
    "stok_menipis": (JENIS_STOK_MENIPIS,),
    "stok_habis": (JENIS_STOK_HABIS,),
    "kondisi": (JENIS_KONDISI_RINGAN, JENIS_KONDISI_BERAT),
}

LABEL_JENIS = {
    JENIS_STOK_MENIPIS: "Stok Menipis",
    JENIS_STOK_HABIS: "Stok Habis",
    JENIS_KONDISI_RINGAN: "Rusak Ringan",
    JENIS_KONDISI_BERAT: "Rusak Berat",
}

# Kelas warna Bootstrap untuk badge tiap jenis (indikator warna status)
KELAS_BADGE_JENIS = {
    JENIS_STOK_MENIPIS: "warning",
    JENIS_STOK_HABIS: "danger",
    JENIS_KONDISI_RINGAN: "warning",
    JENIS_KONDISI_BERAT: "danger",
}


def _waktu_sekarang():
    """Stempel waktu tekstual konsisten untuk kedua dialect database."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ======================================================================
# INTI LOGIKA NOTIFIKASI (dipakai web, transaksi, barang, dashboard, API)
# ======================================================================
def evaluasi_jenis_aktif(barang):
    """Menghitung jenis notifikasi yang SEHARUSNYA aktif untuk satu barang.

    :param barang: baris tabel barang (memiliki jumlah_stok, stok_minimum,
                   kondisi, kode_barang, nama_barang).
    :returns: list jenis notifikasi aktif (bisa kosong = kondisi aman).
    """
    jenis_aktif = []
    stok = int(barang["jumlah_stok"])
    batas = int(barang["stok_minimum"])

    if stok <= 0:
        jenis_aktif.append(JENIS_STOK_HABIS)
    elif stok <= batas:
        jenis_aktif.append(JENIS_STOK_MENIPIS)

    if barang["kondisi"] == "Rusak Ringan":
        jenis_aktif.append(JENIS_KONDISI_RINGAN)
    elif barang["kondisi"] == "Rusak Berat":
        jenis_aktif.append(JENIS_KONDISI_BERAT)

    return jenis_aktif


def buat_pesan(jenis, barang):
    """Menyusun teks keterangan notifikasi dari data barang aktual."""
    nama = barang["nama_barang"]
    kode = barang["kode_barang"]
    stok = int(barang["jumlah_stok"])
    batas = int(barang["stok_minimum"])

    if jenis == JENIS_STOK_HABIS:
        return (
            f'Stok "{nama}" ({kode}) HABIS. '
            "Segera catat transaksi barang masuk atau lakukan pengadaan."
        )
    if jenis == JENIS_STOK_MENIPIS:
        return (
            f'Stok "{nama}" ({kode}) menipis: tersisa {stok} unit '
            f"(batas minimum {batas} unit)."
        )
    if jenis == JENIS_KONDISI_RINGAN:
        return f'"{nama}" ({kode}) dalam kondisi Rusak Ringan dan perlu diperiksa.'
    if jenis == JENIS_KONDISI_BERAT:
        return f'"{nama}" ({kode}) dalam kondisi Rusak Berat dan perlu segera diperbaiki.'
    return f'"{nama}" ({kode}) memerlukan perhatian.'


def sinkronkan_notifikasi_barang(barang_id, koneksi=None, commit=True):
    """Menyinkronkan notifikasi satu barang dengan data AKTUAL di database.

    Dipanggil otomatis setelah transaksi masuk/keluar, penambahan/penyuntingan
    barang, dan penghapusan transaksi (koreksi stok). Perilaku:
    - jenis notifikasi dihitung ulang dari stok & kondisi saat ini;
    - notifikasi belum-dibaca yang sama TIDAK diduplikasi (pesan & stok pada
      notifikasi diperbarui);
    - notifikasi belum-dibaca yang tidak lagi berlaku otomatis ditandai
      sudah dibaca (teratasi) sehingga riwayat tetap tersimpan.

    :param barang_id: id barang yang diperiksa.
    :param koneksi: koneksi DB yang sudah ada (opsional; default get_db()).
    :param commit: commit dijalankan di sini (False bila pemanggil yang
                   mengelola transaksi, mis. sinkronkan_semua_notifikasi).
    :returns: jumlah notifikasi BARU yang dibuat.
    """
    k = koneksi if koneksi is not None else get_db()

    barang = k.execute(
        "SELECT * FROM barang WHERE id = ?", (barang_id,)
    ).fetchone()
    if barang is None:
        return 0

    jenis_aktif = evaluasi_jenis_aktif(barang)
    jumlah_dibuat = 0
    waktu = _waktu_sekarang()

    for jenis in jenis_aktif:
        pesan = buat_pesan(jenis, barang)
        lama = k.execute(
            """
            SELECT id FROM notifikasi
            WHERE jenis = ? AND barang_id = ? AND status_baca = 0
            LIMIT 1
            """,
            (jenis, barang_id),
        ).fetchone()

        if lama is not None:
            # Perbarui isi notifikasi yang sudah ada (tanpa duplikat/spam)
            k.execute(
                """
                UPDATE notifikasi
                SET pesan = ?, stok = ?, stok_minimum = ?,
                    kode_barang = ?, nama_barang = ?
                WHERE id = ?
                """,
                (
                    pesan,
                    int(barang["jumlah_stok"]),
                    int(barang["stok_minimum"]),
                    barang["kode_barang"],
                    barang["nama_barang"],
                    lama["id"],
                ),
            )
        else:
            k.execute(
                """
                INSERT INTO notifikasi
                    (jenis, barang_id, kode_barang, nama_barang, pesan,
                     stok, stok_minimum, status_baca, dibuat_pada)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    jenis,
                    barang_id,
                    barang["kode_barang"],
                    barang["nama_barang"],
                    pesan,
                    int(barang["jumlah_stok"]),
                    int(barang["stok_minimum"]),
                    waktu,
                ),
            )
            jumlah_dibuat += 1

    # Notifikasi belum-dibaca yang tidak lagi berlaku -> tandai dibaca
    if jenis_aktif:
        penanda = ", ".join("?" for _ in jenis_aktif)
        k.execute(
            "UPDATE notifikasi SET status_baca = 1, dibaca_pada = ? "
            f"WHERE barang_id = ? AND status_baca = 0 AND jenis NOT IN ({penanda})",
            [waktu, barang_id, *jenis_aktif],
        )
    else:
        k.execute(
            "UPDATE notifikasi SET status_baca = 1, dibaca_pada = ? "
            "WHERE barang_id = ? AND status_baca = 0",
            (waktu, barang_id),
        )

    if commit:
        k.commit()
    return jumlah_dibuat


def sinkronkan_semua_notifikasi():
    """Menjalankan pemeriksaan menyeluruh atas SELURUH barang (admin).

    Digunakan tombol "Periksa Sekarang" dan dapat dipanggil dari maintenance.

    :returns: tuple (jumlah_notifikasi_baru, jumlah_barang_diperiksa).
    """
    k = get_db()
    id_barang = [
        baris["id"]
        for baris in k.execute("SELECT id FROM barang ORDER BY id").fetchall()
    ]

    total_dibuat = 0
    for barang_id in id_barang:
        total_dibuat += sinkronkan_notifikasi_barang(
            barang_id, koneksi=k, commit=False
        )
    k.commit()
    return total_dibuat, len(id_barang)


def hitung_belum_dibaca():
    """Ringkasan jumlah notifikasi BELUM DIBACA (untuk badge & dashboard).

    :returns: dict {"total", "stok_menipis", "stok_habis", "kondisi"}.
    """
    baris = query_satu(
        """
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(CASE WHEN jenis = ? THEN 1 ELSE 0 END), 0) AS stok_menipis,
            COALESCE(SUM(CASE WHEN jenis = ? THEN 1 ELSE 0 END), 0) AS stok_habis,
            COALESCE(SUM(CASE WHEN jenis IN (?, ?) THEN 1 ELSE 0 END), 0) AS kondisi
        FROM notifikasi
        WHERE status_baca = 0
        """,
        (JENIS_STOK_MENIPIS, JENIS_STOK_HABIS, JENIS_KONDISI_RINGAN, JENIS_KONDISI_BERAT),
    )
    return {
        "total": int(baris["total"]),
        "stok_menipis": int(baris["stok_menipis"]),
        "stok_habis": int(baris["stok_habis"]),
        "kondisi": int(baris["kondisi"]),
    }


def notifikasi_terbaru(jumlah=5, hanya_belum_dibaca=False):
    """Mengembalikan riwayat notifikasi terbaru (untuk dashboard)."""
    sql = "SELECT * FROM notifikasi"
    parameter = []
    if hanya_belum_dibaca:
        sql += " WHERE status_baca = 0"
    sql += " ORDER BY dibuat_pada DESC, id DESC LIMIT ?"
    parameter.append(int(jumlah))
    return query_banyak(sql, parameter)


def status_stok_barang(barang):
    """Status stok satu barang: 'habis' | 'menipis' | 'aman' (untuk badge)."""
    stok = int(barang["jumlah_stok"])
    batas = int(barang["stok_minimum"])
    if stok <= 0:
        return "habis"
    if stok <= batas:
        return "menipis"
    return "aman"


# ======================================================================
# HALAMAN DASHBOARD NOTIFIKASI (A) + RIWAYAT (D)
# ======================================================================
@notifikasi_bp.route("/notifikasi")
@login_required
def daftar_notifikasi():
    """Halaman utama modul Notifikasi: ringkasan + riwayat dengan filter."""
    kategori = (request.args.get("kategori") or "semua").strip()
    if kategori not in KELOMPOK_KATEGORI:
        kategori = "semua"
    status = (request.args.get("status") or "").strip()
    if status not in ("", "belum", "sudah"):
        status = ""
    q = (request.args.get("q") or "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    per_halaman = 15

    sql = "SELECT * FROM notifikasi WHERE 1=1"
    parameter = []

    # Filter kategori (Semua / Stok Menipis / Stok Habis / Kondisi Barang)
    if kategori != "semua":
        jenis_kelompok = KELOMPOK_KATEGORI[kategori]
        penanda = ", ".join("?" for _ in jenis_kelompok)
        sql += f" AND jenis IN ({penanda})"
        parameter.extend(jenis_kelompok)

    # Filter status baca
    if status == "belum":
        sql += " AND status_baca = 0"
    elif status == "sudah":
        sql += " AND status_baca = 1"

    # Pencarian berdasarkan nama atau kode barang
    if q:
        sql += " AND (nama_barang LIKE ? OR kode_barang LIKE ?)"
        parameter.extend(["%" + q + "%", "%" + q + "%"])

    total = int(
        query_satu(sql.replace("SELECT *", "SELECT COUNT(*)", 1), parameter)[0]
    )

    sql += " ORDER BY dibuat_pada DESC, id DESC LIMIT ? OFFSET ?"
    parameter.extend([per_halaman, (page - 1) * per_halaman])
    daftar = query_banyak(sql, parameter)

    return render_template(
        "notifikasi.html",
        daftar_notifikasi=daftar,
        ringkasan=hitung_belum_dibaca(),
        kategori=kategori,
        status=status,
        q=q,
        page=page,
        per_halaman=per_halaman,
        total=total,
        total_halaman=max(1, -(-total // per_halaman)),
    )


# ======================================================================
# PENGELOLAAN NOTIFIKASI (E)
# ======================================================================
@notifikasi_bp.post("/notifikasi/<int:notifikasi_id>/tandai-dibaca")
@login_required
def tandai_dibaca(notifikasi_id):
    """Menandai satu notifikasi sebagai sudah dibaca (semua pengguna)."""
    k = get_db()
    kursor = k.execute(
        "UPDATE notifikasi SET status_baca = 1, dibaca_pada = ? "
        "WHERE id = ? AND status_baca = 0",
        (_waktu_sekarang(), notifikasi_id),
    )
    k.commit()
    if kursor.rowcount:
        flash("Notifikasi ditandai sebagai sudah dibaca.", "success")
    else:
        flash("Notifikasi tidak ditemukan atau sudah dibaca sebelumnya.", "info")
    return redirect(request.referrer or url_for("notifikasi.daftar_notifikasi"))


@notifikasi_bp.post("/notifikasi/tandai-semua-dibaca")
@login_required
def tandai_semua_dibaca():
    """Menandai semua notifikasi (atau per kategori) sebagai sudah dibaca."""
    kategori = (
        request.form.get("kategori") or request.args.get("kategori") or "semua"
    ).strip()
    if kategori not in KELOMPOK_KATEGORI:
        kategori = "semua"

    k = get_db()
    sql = "UPDATE notifikasi SET status_baca = 1, dibaca_pada = ? WHERE status_baca = 0"
    parameter = [_waktu_sekarang()]

    jenis_kelompok = KELOMPOK_KATEGORI[kategori]
    if kategori != "semua":
        penanda = ", ".join("?" for _ in jenis_kelompok)
        sql += f" AND jenis IN ({penanda})"
        parameter.extend(jenis_kelompok)

    kursor = k.execute(sql, parameter)
    k.commit()
    jumlah = kursor.rowcount or 0
    if jumlah:
        flash(f"{jumlah} notifikasi ditandai sebagai sudah dibaca.", "success")
    else:
        flash("Tidak ada notifikasi yang belum dibaca.", "info")
    return redirect(
        request.referrer or url_for("notifikasi.daftar_notifikasi", kategori=kategori)
    )


@notifikasi_bp.post("/notifikasi/hapus/<int:notifikasi_id>")
@login_required
@admin_required
def hapus_notifikasi(notifikasi_id):
    """Menghapus satu notifikasi (HANYA admin — sesuai pengaturan role)."""
    k = get_db()
    kursor = k.execute(
        "DELETE FROM notifikasi WHERE id = ?", (notifikasi_id,)
    )
    k.commit()
    if kursor.rowcount:
        flash("Notifikasi berhasil dihapus.", "success")
    else:
        flash("Notifikasi yang ingin dihapus tidak ditemukan.", "danger")
    return redirect(request.referrer or url_for("notifikasi.daftar_notifikasi"))


@notifikasi_bp.post("/notifikasi/periksa-sekarang")
@login_required
@admin_required
def periksa_sekarang():
    """Menjalankan pemeriksaan menyeluruh stok & kondisi seluruh barang (admin).

    Notifikasi dibuat dari data transaksi/stok yang benar-benar terjadi,
    bukan data dummy. Pemeriksaan otomatis juga berjalan setiap transaksi.
    """
    jumlah_dibuat, jumlah_barang = sinkronkan_semua_notifikasi()
    flash(
        f"Pemeriksaan selesai untuk {jumlah_barang} barang: "
        f"{jumlah_dibuat} notifikasi baru dibuat.",
        "success",
    )
    return redirect(url_for("notifikasi.daftar_notifikasi"))
