"""
app.py — UAS Algoritma dan Pemrograman 2026, versi web.

Menggantikan lapisan tkinter. Seluruh logika penilaian dan penyimpanan
ada di inti.py. Mahasiswa cukup membuka tautan; tidak ada exe yang
disebar dan kredensial tidak pernah meninggalkan server.
"""

import time

import streamlit as st

import inti

JUDUL = "UAS Algoritma dan Pemrograman 2026"

# Berapa detik paling cepat dua penyimpanan berturut-turut ke Google Sheets.
# Kuota Sheets 60 tulis per menit untuk SELURUH peserta (satu service
# account dihitung satu pengguna), jadi angka ini menentukan berapa
# peserta yang sanggup ditampung serentak:
#     peserta_maksimum ≈ JEDA_SIMPAN × 60 / 60 = JEDA_SIMPAN
# 45 detik berarti aman sampai sekitar 45 peserta serentak.
JEDA_SIMPAN = 45
DETIK_TIMER = 2          # seberapa sering jam di layar diperbarui

# Apakah peserta boleh melihat skornya sendiri di halaman penutup.
# False untuk ujian: skor uraian berasal dari penilaian otomatis dan masih
# perlu ditinjau dosen, jadi tidak layak ditampilkan sebagai nilai jadi.
# True untuk latihan mandiri. Mode demo selalu menampilkannya, supaya
# penilaian otomatis tetap dapat diperiksa sebelum ujian.
TAMPILKAN_SKOR = False

st.set_page_config(page_title=JUDUL, page_icon="📝", layout="wide")
S = st.session_state


# =========================================================
# SUMBER DAYA BERSAMA — dibaca sekali untuk semua peserta
# =========================================================
def rahasia(nama, bawaan=None):
    """
    Membaca Secrets dengan aman. st.secrets melempar galat bila berkas
    rahasia belum ada sama sekali — itu keadaan yang wajar sebelum
    Secrets diisi di dasbor, jadi tidak boleh membuat aplikasi hancur.
    """
    try:
        return st.secrets[nama]
    except Exception:                                    # noqa: BLE001
        return bawaan


@st.cache_resource(show_spinner=False)
def sambungkan():
    info = rahasia("gcp_service_account")
    if not info:
        raise inti.GagalSheets(
            "Kredensial belum diatur. Buka Settings → Secrets pada aplikasi, "
            "lalu tempelkan isi berkas service-account JSON di bawah judul "
            "[gcp_service_account]. Lihat PETUNJUK.md langkah 3."
        )
    client = inti.buat_client(dict(info))
    return inti.get_spreadsheet(
        client, rahasia("spreadsheet", inti.SPREADSHEET_IDENTIFIER))


@st.cache_data(ttl=600, show_spinner=False)
def konfigurasi():
    """Soal, durasi, bobot, kode akses, bank uraian — satu kali untuk semua."""
    sp = sambungkan()
    df = inti.baca_soal(sp)
    durasi = inti.baca_durasi(sp)
    bobot_pg, bobot_uraian = inti.baca_bobot_akhir(sp)
    kode = inti.baca_kode_akses(sp)
    bank = inti.baca_bank_uraian(sp)
    return df, durasi, bobot_pg, bobot_uraian, kode, bank


def lembar_hasil(jumlah_soal, jumlah_uraian):
    if "_ws" not in S:
        S._ws = inti.ws_hasil(sambungkan(), jumlah_soal, jumlah_uraian)
    return S._ws


def lembar_sesi():
    if "_ws_sesi" not in S:
        S._ws_sesi = inti.ws_sesi(sambungkan())
    return S._ws_sesi


try:
    DF, DURASI, BOBOT_PG, BOBOT_URAIAN, KODE_AKSES, BANK_URAIAN = konfigurasi()
except inti.GagalSheets as e:
    st.error(str(e))
    st.stop()
except Exception as e:                                   # noqa: BLE001
    st.error(f"Aplikasi gagal terhubung ke Google Sheets.\n\nDetail: {e}")
    st.stop()

JML_PG = len(DF)


# =========================================================
# PENYIMPANAN
# =========================================================
def simpan_pg(paksa=False):
    """Simpan jawaban pilihan ganda, dibatasi agar kuota Sheets tidak jebol."""
    if S.get("row_index") is None:
        return
    if not paksa and time.time() - S.get("simpan_terakhir", 0) < JEDA_SIMPAN:
        return
    try:
        hasil = inti.hitung_hasil(DF, S.jawaban)
        inti.simpan_jawaban_pg(lembar_hasil(JML_PG, len(S.uraian)),
                               S.row_index, S.jawaban, hasil)
        S.simpan_terakhir = time.time()
        S.status_simpan = ("ok", time.strftime("%H:%M:%S"))
    except Exception:                                    # noqa: BLE001
        S.status_simpan = ("gagal", time.strftime("%H:%M:%S"))


def sisa_detik():
    return int(DURASI * 60 - (time.time() - S.mulai))


# =========================================================
# HALAMAN 1 — LOGIN
# =========================================================
def halaman_login():
    st.title("Aplikasi CBT")
    st.caption(JUDUL)
    if S.get("_demo"):
        st.info(f"**Mode demo** — data tidak tersimpan ke mana pun. "
                f"Kode akses: `{KODE_AKSES}`. NIM, nama, dan email bebas diisi.")

    with st.form("login"):
        # Dua baris terpisah, bukan satu st.columns berisi empat isian:
        # dengan satu panggilan columns, urutan isian di halaman menjadi
        # NIM–Email–Nama–Kode, tidak sesuai urutan baca.
        b1 = st.columns(2)
        nim = b1[0].text_input("NIM")
        nama = b1[1].text_input("Nama")
        b2 = st.columns(2)
        email = b2[0].text_input("Email")
        kode = b2[1].text_input("Kode Akses", type="password")
        masuk = st.form_submit_button("Mulai Ujian", type="primary",
                                      use_container_width=True)

    if not masuk:
        return
    if not (nim.strip() and nama.strip() and email.strip() and kode.strip()):
        st.warning("NIM, nama, email, dan kode akses harus diisi.")
        return
    if not KODE_AKSES:
        st.error("Password belum diatur di kolom 'password' pada worksheet 'Soal'.")
        return
    if kode.strip() != KODE_AKSES:
        st.error("Kode akses yang Anda masukkan tidak valid.")
        # Petunjuk bagi pengelola: sebutkan asal password, bukan isinya.
        st.caption("Kode akses dibaca dari kolom `password` pada lembar "
                   f"`Soal` spreadsheet `{rahasia('spreadsheet', inti.SPREADSHEET_IDENTIFIER)}`"
                   + (" — bukan dari kata “rahasia”, yang hanya berlaku pada "
                      "demo.py." if not S.get("_demo") else "."))
        return

    nim = nim.strip()
    uraian = inti.pilih_uraian_acak(BANK_URAIAN, benih=nim)   # tetap untuk tiap NIM

    with st.spinner("Menyiapkan lembar jawaban…"):
        try:
            ws = lembar_hasil(JML_PG, len(uraian))
            baris, tersimpan = inti.cari_baris_nim(ws, nim)

            if baris is not None:
                # NIM sudah terdaftar: lanjutkan, jangan ditolak.
                mulai = inti.baca_mulai(lembar_sesi(), nim) or time.time()
                if DURASI * 60 - (time.time() - mulai) <= 0:
                    st.error(f"Waktu ujian untuk NIM {nim} sudah habis.")
                    return
                S.jawaban = (tersimpan + ["-"] * JML_PG)[:JML_PG]
                S.pesan_lanjut = True     # ditampilkan di halaman informasi
            else:
                mulai = time.time()
                baris = inti.buat_baris_peserta(
                    ws, {"nim": nim, "nama": nama.strip(), "email": email.strip()},
                    JML_PG, len(uraian), BOBOT_PG, BOBOT_URAIAN)
                inti.catat_mulai(lembar_sesi(), nim, mulai)
                S.jawaban = ["-"] * JML_PG
        except Exception as e:                           # noqa: BLE001
            st.error(f"Tidak dapat menyiapkan baris hasil peserta.\n\nDetail: {e}")
            return

    S.nim, S.nama, S.email = nim, nama.strip(), email.strip()
    S.uraian = uraian
    S.row_index, S.mulai = baris, mulai
    S.index, S.simpan_terakhir = 0, time.time()
    S.jawaban_uraian = [""] * len(uraian)
    S.idx_uraian, S.tahap = 0, "info"
    st.rerun()


# =========================================================
# HALAMAN 2 — INFORMASI TES
# =========================================================
def halaman_info():
    st.title("Informasi Tes")
    st.caption(JUDUL)
    if S.pop("pesan_lanjut", False):
        terjawab = JML_PG - S.jawaban.count("-")
        st.info(f"Ujian Anda yang tertunda dilanjutkan. {terjawab} dari "
                f"{JML_PG} soal pilihan ganda sudah tersimpan, dan hitung "
                "mundur meneruskan waktu yang sudah berjalan.")
    st.write(f"**Selamat mengerjakan, {S.nama}.**")
    st.caption(f"NIM {S.nim}")
    st.write("Tes ini terdiri dari 2 (dua) bagian yang dikerjakan berurutan:")

    k1, k2 = st.columns(2)
    with k1.container(border=True):
        st.markdown("##### Bagian 1 — Soal Pilihan Ganda")
        st.write(f"Terdiri dari {JML_PG} soal. Pilih satu jawaban (A–E) pada "
                 "tiap soal. Anda dapat berpindah antar nomor melalui panel "
                 "di samping.")
    with k2.container(border=True):
        st.markdown("##### Bagian 2 — Soal Uraian")
        st.write(f"Terdiri dari {len(S.uraian)} soal. Dikerjakan setelah "
                 "seluruh soal pilihan ganda selesai. Jawaban diketik langsung.")

    st.caption(f"Waktu pengerjaan: {DURASI} menit untuk keseluruhan tes. "
               "Hitung mundur sudah berjalan sejak Anda masuk.")

    if st.button("Mulai Mengerjakan  →", key="mulai_kerja", type="primary",
                 use_container_width=True):
        S.tahap = "pg"
        st.rerun()


# =========================================================
# JAM HITUNG MUNDUR
# =========================================================
@st.fragment(run_every=DETIK_TIMER)
def jam():
    sisa = sisa_detik()
    if sisa <= 0:
        S.tahap = "uraian" if S.tahap == "pg" else "selesai"
        st.rerun(scope="app")
    st.metric("Sisa waktu", f"{sisa // 60:02d}:{sisa % 60:02d}")


def panel_samping():
    with st.sidebar:
        jam()
        st.caption(f"{S.nim} — {S.nama}")
        tanda = S.get("status_simpan")
        if tanda:
            ikon = "✔ tersimpan" if tanda[0] == "ok" else "⚠ gagal simpan"
            st.caption(f"{ikon} {tanda[1]}")
        st.divider()


# =========================================================
# HALAMAN 3 — PILIHAN GANDA
# =========================================================
KOLOM_NAV = 5          # tombol nomor per baris di panel samping


def gaya_panel():
    """
    Panel nomor soal: dilebarkan, dan teks tombolnya dilarang membungkus
    supaya angka dua digit seperti 16 tidak terpecah menjadi 1 di atas
    6 di bawah. Butir yang sudah dijawab ditandai warna hijau — bukan
    titik di sebelah angka, sebab titik itulah yang dahulu memaksa
    tombolnya melar ke baris ketiga.
    """
    terjawab = [f".st-key-nav{i} button"
                for i in range(JML_PG) if S.jawaban[i] != "-"]
    aturan_terjawab = (",\n".join(terjawab) + """ {
            background-color: #1b5e45 !important;
            border-color: #2e7d5b !important;
            color: #ffffff !important;
        }""") if terjawab else ""

    st.markdown(f"""<style>
        section[data-testid="stSidebar"] {{ width: 340px !important; }}
        section[data-testid="stSidebar"] .stButton button {{
            white-space: nowrap;
            padding: 0.25rem 0.1rem;
            min-height: 2.1rem;
            font-variant-numeric: tabular-nums;
        }}
        section[data-testid="stSidebar"] .stButton button p {{
            white-space: nowrap;
            font-size: 0.86rem;
            line-height: 1.1;
        }}
        section[data-testid="stSidebar"] div[data-testid="stHorizontalBlock"] {{
            gap: 0.3rem;
        }}
        {aturan_terjawab}
    </style>""", unsafe_allow_html=True)


def halaman_pg():
    panel_samping()
    with st.sidebar:
        gaya_panel()
        belum = S.jawaban.count("-")
        st.markdown(f"**Nomor Soal** — {JML_PG - belum}/{JML_PG} terjawab")
        for awal in range(0, JML_PG, KOLOM_NAV):
            kolom = st.columns(KOLOM_NAV)
            for k, i in enumerate(range(awal, min(awal + KOLOM_NAV, JML_PG))):
                tipe = "primary" if i == S.index else "secondary"
                if kolom[k].button(f"{i + 1}", key=f"nav{i}", type=tipe,
                                   use_container_width=True):
                    simpan_pg()
                    S.index = i
                    st.rerun()
        st.caption("Merah: soal yang sedang dibuka · Hijau: sudah dijawab")

    baris = DF.iloc[S.index]
    st.subheader(f"Soal {S.index + 1} dari {JML_PG}")
    st.write(baris["pertanyaan"])

    pilihan, label = [], {}
    for huruf, kolom in zip(inti.OPSI_HURUF, inti.OPSI_KOLOM):
        teks = str(baris.get(kolom, "")).strip()
        if teks and teks.lower() != "nan":
            pilihan.append(huruf)
            label[huruf] = f"{huruf}.  {teks}"

    sekarang = S.jawaban[S.index]
    awal = pilihan.index(sekarang) if sekarang in pilihan else None
    jawab = st.radio("Pilih jawaban:", pilihan, index=awal,
                     format_func=lambda h: label[h], key=f"opsi{S.index}")
    if jawab is not None and jawab != S.jawaban[S.index]:
        S.jawaban[S.index] = jawab

    st.divider()
    k1, k2, k3 = st.columns([1, 1, 2])
    if k1.button("← Sebelumnya", key="mundur", disabled=S.index == 0,
                 use_container_width=True):
        simpan_pg()
        S.index -= 1
        st.rerun()
    if k2.button("Berikutnya →", key="maju", disabled=S.index >= JML_PG - 1,
                 use_container_width=True):
        simpan_pg()
        S.index += 1
        st.rerun()

    belum = S.jawaban.count("-")
    with k3.popover("Selesai Bagian 1", use_container_width=True):
        if belum:
            st.warning(f"Masih ada {belum} soal yang belum dijawab.")
        st.write("Lanjut ke soal uraian? Jawaban pilihan ganda tidak dapat "
                 "diubah lagi setelah ini.")
        if st.button("Ya, lanjutkan", key="selesai_pg", type="primary"):
            simpan_pg(paksa=True)
            S.tahap = "uraian"
            st.rerun()


# =========================================================
# HALAMAN 4 — URAIAN
# =========================================================
def halaman_uraian():
    panel_samping()
    idx = S.idx_uraian
    soal = S.uraian[idx]
    total = len(S.uraian)

    st.subheader(f"Soal Uraian {idx + 1} dari {total}")
    st.write(soal["soal"])
    st.caption("Tuliskan jawaban Anda di kotak di bawah ini.")

    jwb = st.text_area("Jawaban", value=S.jawaban_uraian[idx], height=320,
                       key=f"uraian{idx}", label_visibility="collapsed")
    S.jawaban_uraian[idx] = jwb

    k1, k2 = st.columns([3, 1])
    k1.caption(f"{len(jwb.split())} kata")

    terakhir = idx == total - 1
    label = "Kirim Jawaban & Selesai" if terakhir else "Soal Uraian Berikutnya →"
    if k2.button(label, key=f"lanjut_uraian{idx}", type="primary",
                 use_container_width=True):
        if not jwb.strip():
            st.warning("Jawaban masih kosong. Tekan sekali lagi bila memang "
                       "ingin melanjutkan.")
            if not S.get(f"peringatan{idx}"):
                S[f"peringatan{idx}"] = True
                st.stop()
        if terakhir:
            S.tahap = "selesai"
        else:
            S.idx_uraian += 1
        st.rerun()


# =========================================================
# HALAMAN 5 — SELESAI
# =========================================================
def halaman_selesai():
    if not S.get("sudah_dikirim"):
        with st.spinner("Menilai dan menyimpan jawaban…"):
            try:
                ws = lembar_hasil(JML_PG, len(S.uraian))
                hasil = inti.hitung_hasil(DF, S.jawaban)
                skor_pg = inti.simpan_jawaban_pg(ws, S.row_index, S.jawaban, hasil)
                skor = [inti.nilai_satu_uraian(s, j)
                        for s, j in zip(S.uraian, S.jawaban_uraian)]
                inti.simpan_uraian(ws, S.row_index, JML_PG,
                                   S.jawaban_uraian, skor)
                S.ringkasan = (sum(hasil), skor_pg, skor)
                S.sudah_dikirim = True
            except Exception as e:                       # noqa: BLE001
                st.error("Peringatan: penyimpanan mungkin gagal. "
                         f"Hubungi pengawas.\n\nDetail: {e}")
                return

    benar, skor_pg, skor_uraian = S.ringkasan
    st.success("Jawaban Anda (pilihan ganda dan uraian) telah disimpan.")
    st.caption(f"{S.nim} — {S.nama}")

    if not (TAMPILKAN_SKOR or S.get("_demo")):
        terjawab = JML_PG - S.jawaban.count("-")
        st.write(f"Tercatat **{terjawab} dari {JML_PG}** soal pilihan ganda "
                 f"terjawab, dan **{len(S.uraian)}** jawaban uraian diterima.")
        st.info("Nilai diumumkan dosen setelah seluruh jawaban ditinjau. "
                "Anda sudah boleh meninggalkan ruangan.")
        st.caption("Jendela ini boleh ditutup.")
        return

    kolom = st.columns(2 + len(skor_uraian))
    kolom[0].metric("Benar (PG)", f"{benar}/{JML_PG}")
    kolom[1].metric("Skor PG", f"{skor_pg}")
    for n, nilai in enumerate(skor_uraian, start=1):
        kolom[1 + n].metric(f"Uraian {n}", f"{nilai}")

    akhir = BOBOT_PG * skor_pg + BOBOT_URAIAN * (
        sum(skor_uraian) / len(skor_uraian) if skor_uraian else 0)
    st.metric("Skor Akhir (sementara)", f"{akhir:.1f}")
    st.caption("Skor uraian berasal dari penilaian otomatis dan masih "
               "dapat ditinjau ulang oleh dosen.")


# =========================================================
# ALUR
# =========================================================
tahap = S.get("tahap", "login")
if tahap == "login":
    halaman_login()
elif tahap == "info":
    halaman_info()
elif tahap == "pg":
    halaman_pg()
elif tahap == "uraian":
    halaman_uraian()
else:
    halaman_selesai()
