

document.addEventListener("DOMContentLoaded", function () {
    var body = document.body;

    /*  1. TOGGLE SIDEBAR  */
    var tombolSidebar = document.getElementById("tombol-sidebar");
    var backdrop = document.getElementById("sidebar-backdrop");

    if (tombolSidebar) {
        tombolSidebar.addEventListener("click", function () {
            if (window.innerWidth < 992) {
                // Tampilan ponsel/tablet: sidebar muncul di atas konten
                body.classList.toggle("sidebar-open");
            } else {
                // Tampilan desktop: sidebar disembunyikan ke kiri
                body.classList.toggle("sidebar-collapsed");
            }
        });
    }

    if (backdrop) {
        backdrop.addEventListener("click", function () {
            body.classList.remove("sidebar-open");
        });
    }

    window.addEventListener("resize", function () {
        if (window.innerWidth >= 992) {
            body.classList.remove("sidebar-open");
        } else {
            body.classList.remove("sidebar-collapsed");
        }
    });

    /*  2. NOTIFIKASI HILANG OTOMATIS  */
    var daftarAlert = document.querySelectorAll(".alert-dismissible");
    daftarAlert.forEach(function (elemenAlert) {
        setTimeout(function () {
            // Gunakan komponen Alert milik Bootstrap agar animasinya halus
            if (window.bootstrap && window.bootstrap.Alert) {
                var objekAlert = window.bootstrap.Alert.getOrCreateInstance(elemenAlert);
                objekAlert.close();
            }
        }, 5000);
    });

    /*  3. MODAL KONFIRMASI HAPUS  */
    // Mendukung semua modal hapus: barang, pengguna, transaksi, notifikasi.
    var daftarModalHapus = [
        { modal: "modal-hapus", nama: "nama-barang-hapus", form: "form-hapus" },
        { modal: "modal-hapus-notifikasi", nama: "nama-notifikasi-hapus", form: "form-hapus-notifikasi" },
    ];
    daftarModalHapus.forEach(function (pengaturan) {
        var elemenModal = document.getElementById(pengaturan.modal);
        if (!elemenModal) {
            return;
        }
        elemenModal.addEventListener("show.bs.modal", function (event) {
            var tombol = event.relatedTarget;
            if (!tombol) {
                return;
            }
            var namaBarang = tombol.getAttribute("data-nama") || "";
            var urlHapus = tombol.getAttribute("data-url") || "";
            var teksNama = document.getElementById(pengaturan.nama);
            var formHapus = document.getElementById(pengaturan.form);
            if (teksNama) {
                teksNama.textContent = namaBarang;
            }
            if (formHapus) {
                formHapus.setAttribute("action", urlHapus);
            }
        });
    });

    /*  4. VALIDASI FORMULIR (SISI KLIEN)  */
    // Formulir diberi class "form-validasi" dan atribut novalidate;
    // pesan error tampil sesuai gaya Bootstrap, validasi utama tetap di server.
    var daftarForm = document.querySelectorAll(".form-validasi");
    daftarForm.forEach(function (form) {
        form.addEventListener("submit", function (event) {
            if (!form.checkValidity()) {
                event.preventDefault();
                event.stopPropagation();
            }
            form.classList.add("was-validated");
        });
    });

    /*  5. INFO STOK PADA FORMULIR TRANSAKSI  */
    var pilihBarang = document.getElementById("pilih-barang");
    var inputJumlah = document.getElementById("input-jumlah");
    var infoStok = document.getElementById("info-stok");
    // Endpoint kini memakai prefiks blueprint: transaksi.barang_keluar
    var modeKeluar = (body.getAttribute("data-halaman") || "").endsWith(".barang_keluar");

    function perbaruiInfoStok() {
        if (!pilihBarang || !infoStok) {
            return;
        }
        var opsi = pilihBarang.options[pilihBarang.selectedIndex];
        if (!opsi || !opsi.value) {
            infoStok.textContent = "";
            if (inputJumlah) {
                inputJumlah.removeAttribute("max");
            }
            return;
        }
        var stok = parseInt(opsi.getAttribute("data-stok"), 10) || 0;
        if (modeKeluar && inputJumlah) {
            // Batasi jumlah keluar agar tidak melebihi stok (pengecekan utama di server)
            inputJumlah.setAttribute("max", String(stok));
            infoStok.textContent = "Stok tersedia: " + stok + " unit. Transaksi ditolak bila jumlah melebihi stok.";
            infoStok.classList.add("text-danger");
            infoStok.classList.remove("text-secondary");
        } else {
            if (inputJumlah) {
                inputJumlah.removeAttribute("max");
            }
            infoStok.textContent = "Stok saat ini: " + stok + " unit.";
            infoStok.classList.remove("text-danger");
            infoStok.classList.add("text-secondary");
        }
    }

    if (pilihBarang) {
        pilihBarang.addEventListener("change", perbaruiInfoStok);
        perbaruiInfoStok();
    }

    /*  6. TAMPIL/SEMBUNYI PASSWORD (HALAMAN LOGIN)  */
    var tombolLihat = document.getElementById("tombol-lihat-password");
    var kolomPassword = document.getElementById("password");
    if (tombolLihat && kolomPassword) {
        tombolLihat.addEventListener("click", function () {
            var sembunyi = kolomPassword.type === "password";
            kolomPassword.type = sembunyi ? "text" : "password";
            // Ganti ikon mata (tertutup/terbuka)
            var ikon = tombolLihat.querySelector("i");
            if (ikon) {
                ikon.className = sembunyi ? "bi bi-eye-slash" : "bi bi-eye";
            }
        });
    }
});
