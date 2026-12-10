"""
inti.py — logika UAS Algoritma 2026, lepas dari antarmuka.

Dipindahkan dari UAS_Algoritma_2026_rev.py. Isi penilaian AES, pembacaan
worksheet, dan aritmetika kolom 'Hasil' dipertahankan apa adanya supaya
spreadsheet yang sudah berjalan tetap terpakai. Yang dibuang hanya
tkinter/messagebox: kesalahan dilaporkan lewat exception GagalSheets,
supaya lapisan tampilan yang memutuskan cara menampilkannya.
"""

from __future__ import annotations

import random
import re
import time

import gspread
import pandas as pd
from google.oauth2.service_account import Credentials
from gspread.utils import rowcol_to_a1

# =========================================================
# KONFIGURASI
# =========================================================
SPREADSHEET_IDENTIFIER = "UAS_Algoritma_2026"

OPSI_KOLOM = ["opsi1", "opsi2", "opsi3", "opsi4", "opsi5"]
OPSI_HURUF = ["A", "B", "C", "D", "E"]
KOLOM_WAJIB = ["pertanyaan", "opsi1", "opsi2", "opsi3", "opsi4", "opsi5", "jawaban"]

SKOR_URAIAN_MAKS = 100
BOBOT_PG_BAWAAN = 0.8
BOBOT_URAIAN_BAWAAN = 0.2

# Pemisah argumen rumus Google Sheets: ';' untuk spreadsheet berlokal
# Indonesia, ',' untuk lokal Amerika. Samakan dengan spreadsheet Anda.
PEMISAH_ARGUMEN = ";"

SIM_PENUH_TFIDF = 0.45
STOPWORD_ID = set((
    "yang dan di ke dari untuk adalah ini itu dengan pada atau sebuah suatu "
    "akan juga agar bisa dapat sudah telah dalam saya kita kami mereka ada "
    "tidak bukan karena jika maka oleh sebagai seperti antara lain"
).split())

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


class GagalSheets(Exception):
    """Kesalahan yang perlu ditampilkan kepada pengguna."""


# -------- DAFTAR SOAL URAIAN (BAWAAN, dipakai bila worksheet 'Uraian' kosong)
URAIAN_BAWAAN = [
    {
        "id": "uraian1",
        "tipe": "teks",
        "soal": (
            "Dalam kehidupan sehari-hari, membuat secangkir kopi dapat "
            "diibaratkan sebagai kegiatan pemrograman. Jelaskan dengan "
            "kalimat Anda sendiri perbedaan antara algoritma, program, dan "
            "pemrograman, lalu kaitkan ketiganya dengan analogi membuat kopi "
            "tersebut.\n\nTuliskan jawaban dalam bentuk uraian (deskripsi), "
            "bukan dalam bentuk kode program."
        ),
        "rubrik": {
            "algoritma": {
                "acuan": ("Algoritma adalah urutan langkah logis dan sistematis "
                          "untuk menyelesaikan masalah, belum terikat bahasa "
                          "pemrograman, seperti resep membuat kopi."),
                "bobot": 40,
            },
            "program": {
                "acuan": ("Program adalah algoritma yang sudah ditulis dalam "
                          "bahasa pemrograman sehingga dapat dijalankan "
                          "komputer, ibarat kopi yang sudah benar-benar diseduh."),
                "bobot": 35,
            },
            "pemrograman": {
                "acuan": ("Pemrograman adalah keseluruhan proses merancang "
                          "algoritma, menuliskannya menjadi program, menguji, "
                          "dan memperbaikinya, seperti seluruh kegiatan meracik kopi."),
                "bobot": 25,
            },
        },
    },
    {
        "id": "uraian2",
        "tipe": "kode",
        "soal": (
            "Buatlah sebuah program Python yang menggunakan fungsi untuk "
            "menghitung luas persegi panjang. Program harus: (1) mendefinisikan "
            "fungsi dengan dua parameter (panjang dan lebar) yang mengembalikan "
            "nilai luas, (2) memanggil fungsi tersebut dengan nilai tertentu, "
            "lalu (3) menampilkan hasilnya. Jelaskan singkat peran def dan "
            "return pada program Anda."
        ),
        "rubrik": [
            {"nama": "Definisi fungsi (def)", "pola": r"def\s*\w*\s*\(", "bobot": 25},
            {"nama": "Dua parameter", "pola": r"def\s*\w*\s*\([^)]*,[^)]*\)", "bobot": 20},
            {"nama": "Penggunaan return", "pola": r"return", "bobot": 25},
            {"nama": "Operasi perkalian", "pola": r"\*", "bobot": 15},
            {"nama": "Menampilkan hasil (print)", "pola": r"print", "bobot": 15},
        ],
    },
]


# =========================================================
# PENILAIAN AES — dipindahkan utuh
# =========================================================
def _nilai_teks_tfidf(jawaban, rubrik, skor_maks=SKOR_URAIAN_MAKS):
    """Soal deskripsi: TF-IDF + cosine terhadap acuan tiap komponen."""
    if not (jawaban or "").strip():
        return 0.0
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
    except Exception:
        t = jawaban.lower()
        total_b = sum(k["bobot"] for k in rubrik.values())
        dapat = sum(k["bobot"] for nama, k in rubrik.items() if nama.lower() in t)
        return round(dapat / total_b * skor_maks, 1) if total_b else 0.0

    jwb = jawaban.lower()
    total = 0.0
    for komp, info in rubrik.items():
        acuan = str(info.get("acuan", "")).lower()
        bobot = info.get("bobot", 0)
        try:
            vec = TfidfVectorizer(stop_words=list(STOPWORD_ID))
            m = vec.fit_transform([acuan, jwb])
            sim = float(cosine_similarity(m[0:1], m[1:2])[0][0])
        except Exception:
            sim = 0.0
        rasio = min(1.0, sim / SIM_PENUH_TFIDF) if SIM_PENUH_TFIDF else 0.0
        total += rasio * bobot
    return round(total / 100 * skor_maks, 1)


def _nilai_kode(jawaban, rubrik, skor_maks=SKOR_URAIAN_MAKS):
    """Soal kode: cek kemunculan elemen kunci (regex) pada jawaban."""
    if not (jawaban or "").strip():
        return 0.0
    t = jawaban.lower()
    total = 0.0
    for aturan in rubrik:
        pola = aturan.get("pola", "")
        bobot = aturan.get("bobot", 0)
        try:
            if pola and re.search(pola, t):
                total += bobot
        except re.error:
            if pola and pola.lower() in t:
                total += bobot
    return round(total / 100 * skor_maks, 1)


def nilai_satu_uraian(soal, jawaban, skor_maks=SKOR_URAIAN_MAKS):
    """Menilai satu jawaban uraian sesuai tipe soalnya."""
    if soal["tipe"] == "kode":
        return _nilai_kode(jawaban, soal["rubrik"], skor_maks)
    return _nilai_teks_tfidf(jawaban, soal["rubrik"], skor_maks)


def pilih_uraian_acak(bank, jumlah_teks=1, jumlah_kode=1, benih=None):
    """
    Memilih soal uraian secara acak: 'jumlah_teks' bertipe teks lalu
    'jumlah_kode' bertipe kode. Urutan tetap — teks dulu, baru kode.

    'benih' ditambahkan di versi web: bila diisi (mis. NIM), tiap peserta
    mendapat kombinasi tetap miliknya sendiri, sehingga memuat ulang
    halaman tidak mengganti soal.
    """
    acak = random.Random(benih) if benih is not None else random
    teks = [s for s in bank if s.get("tipe") == "teks"]
    kode = [s for s in bank if s.get("tipe") == "kode"]

    pilih = (acak.sample(teks, min(jumlah_teks, len(teks)))
             + acak.sample(kode, min(jumlah_kode, len(kode))))

    target = jumlah_teks + jumlah_kode
    if len(pilih) < target:
        sisa = [s for s in bank if s not in pilih]
        pilih += acak.sample(sisa, min(target - len(pilih), len(sisa)))

    terpilih = []
    for i, s in enumerate(pilih, start=1):
        s2 = dict(s)
        s2["id_asli"] = s.get("id")
        s2["id"] = f"uraian{i}"
        terpilih.append(s2)
    return terpilih


# =========================================================
# GOOGLE SHEETS
# =========================================================
def buat_client(info_kredensial: dict):
    """Membuat client gspread dari isi service-account JSON (dict)."""
    try:
        creds = Credentials.from_service_account_info(info_kredensial, scopes=SCOPES)
        return gspread.authorize(creds)
    except Exception as e:
        raise GagalSheets(f"Kredensial tidak dapat dipakai: {e}") from e


def extract_spreadsheet_id(identifier):
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", identifier)
    return match.group(1) if match else identifier


def get_spreadsheet(client, identifier):
    """Buka spreadsheet berdasarkan URL/ID atau NAMA."""
    try:
        if "/spreadsheets/d/" in identifier:
            return client.open_by_key(extract_spreadsheet_id(identifier))
        if re.fullmatch(r"[a-zA-Z0-9-_]{40,50}", identifier):
            try:
                return client.open_by_key(identifier)
            except Exception:
                pass
        return client.open(identifier)
    except Exception as e:
        raise GagalSheets(
            f"Spreadsheet '{identifier}' tidak dapat dibuka. "
            f"Pastikan sudah di-share ke email service account.\n\nDetail: {e}"
        ) from e


def coba_ulang(fungsi, percobaan=4, jeda_awal=1.0):
    """
    Menjalankan ulang sebuah panggilan Sheets bila kena 429 (kuota penuh),
    dengan jeda yang berlipat: 1, 2, 4 detik. Ini tambahan versi web —
    pada versi desktop satu peserta tak pernah menyentuh batas kuota,
    tetapi puluhan peserta serentak pasti menyentuhnya.
    """
    jeda = jeda_awal
    for ke in range(percobaan):
        try:
            return fungsi()
        except gspread.exceptions.APIError as e:
            kode = getattr(getattr(e, "response", None), "status_code", None)
            if kode not in (429, 500, 503) or ke == percobaan - 1:
                raise
            time.sleep(jeda + random.random() * 0.4)
            jeda *= 2
    return None


# ---------------------------------------------------- pembacaan konfigurasi
def baca_kode_akses(spreadsheet):
    """Password dari kolom 'password' pada worksheet 'Soal'."""
    try:
        records = coba_ulang(lambda: spreadsheet.worksheet("Soal").get_all_records())
        for rec in records:
            nilai = rec.get("password", "")
            if nilai is not None and str(nilai).strip() != "":
                teks = str(nilai).strip()
                if re.fullmatch(r"\d+\.0", teks):
                    teks = teks[:-2]
                return teks
        return None
    except Exception:
        return None


def baca_soal(spreadsheet):
    """Worksheet 'Soal' -> DataFrame berisi kolom wajib saja."""
    worksheet = coba_ulang(lambda: spreadsheet.worksheet("Soal"))
    data = coba_ulang(worksheet.get_all_records)

    df = pd.DataFrame(data)
    if df.empty:
        raise GagalSheets("Worksheet 'Soal' kosong.")
    df.columns = df.columns.str.strip()

    if not set(KOLOM_WAJIB).issubset(df.columns):
        raise GagalSheets(
            "Worksheet 'Soal' harus memiliki kolom: "
            + ", ".join(KOLOM_WAJIB)
            + f".\n\nKolom ditemukan: {list(df.columns)}"
        )

    df = df[KOLOM_WAJIB].copy()
    df["pertanyaan"] = df["pertanyaan"].astype(str).str.strip()
    df["jawaban"] = df["jawaban"].astype(str).str.strip().str.upper()
    df = df[df["jawaban"].isin(OPSI_HURUF)]
    df = df[df["pertanyaan"] != ""]
    df = df.drop_duplicates(subset=["pertanyaan"]).reset_index(drop=True)

    if df.empty:
        raise GagalSheets("Tidak ada soal yang sah pada worksheet 'Soal'.")
    return df


def baca_durasi(spreadsheet, bawaan=30):
    try:
        data = coba_ulang(lambda: spreadsheet.worksheet("Pengaturan").get_all_values())
        for row in data:
            if any("durasi" in str(sel).lower() for sel in row):
                for x in row:
                    m = re.search(r"\d+", str(x))
                    if m:
                        return int(m.group())
        for row in data:
            for sel in row:
                if str(sel).strip().isdigit():
                    return int(str(sel).strip())
        return bawaan
    except Exception:
        return bawaan


def baca_bobot_akhir(spreadsheet):
    """Kembalikan (bobot_pg, bobot_uraian) dari worksheet 'Pengaturan'."""
    bobot_pg, bobot_uraian = BOBOT_PG_BAWAAN, BOBOT_URAIAN_BAWAAN
    try:
        ws = spreadsheet.worksheet("Pengaturan")
    except Exception:
        return bobot_pg, bobot_uraian
    try:
        for row in coba_ulang(ws.get_all_values):
            if len(row) < 2:
                continue
            kunci = str(row[0]).strip().lower()
            m = re.search(r"\d+(\.\d+)?", str(row[1]))
            if not m:
                continue
            nilai = float(m.group())
            if kunci == "bobot_pg":
                bobot_pg = nilai
            elif kunci == "bobot_uraian":
                bobot_uraian = nilai
    except Exception:
        pass
    return bobot_pg, bobot_uraian


def baca_bank_uraian(spreadsheet, sheet_name="Uraian"):
    """
    Worksheet 'Uraian' (kolom: id | tipe | soal | komponen |
    acuan_atau_pola | bobot) -> daftar soal. Bila tidak ada, pakai bawaan.
    """
    try:
        ws = spreadsheet.worksheet(sheet_name)
    except gspread.exceptions.WorksheetNotFound:
        return list(URAIAN_BAWAAN)
    try:
        records = coba_ulang(ws.get_all_records)
    except Exception:
        return list(URAIAN_BAWAAN)
    if not records:
        return list(URAIAN_BAWAAN)

    soal_map, urutan = {}, []
    for rec in records:
        sid = str(rec.get("id", "")).strip()
        if not sid:
            continue
        if sid not in soal_map:
            soal_map[sid] = {"id": sid, "tipe": "teks", "soal": "", "rubrik": None}
            urutan.append(sid)
        s = soal_map[sid]

        tipe = str(rec.get("tipe", "")).strip().lower()
        if tipe in ("teks", "kode"):
            s["tipe"] = tipe
        soal_teks = str(rec.get("soal", "")).strip()
        if soal_teks:
            s["soal"] = soal_teks

        komp = str(rec.get("komponen", "")).strip()
        isi = str(rec.get("acuan_atau_pola", "")).strip()
        m = re.search(r"\d+(\.\d+)?", str(rec.get("bobot", "")).strip())
        bnum = float(m.group()) if m else 0.0

        if komp:
            if s["tipe"] == "teks":
                if not isinstance(s["rubrik"], dict):
                    s["rubrik"] = {}
                s["rubrik"][komp] = {"acuan": isi, "bobot": bnum}
            else:
                if not isinstance(s["rubrik"], list):
                    s["rubrik"] = []
                s["rubrik"].append({"nama": komp, "pola": isi, "bobot": bnum})

    hasil = [soal_map[i] for i in urutan if soal_map[i]["soal"] and soal_map[i]["rubrik"]]
    return hasil if hasil else list(URAIAN_BAWAAN)


# ------------------------------------------------- tata letak lembar Hasil
def buat_header_hasil(jumlah_soal, jumlah_uraian):
    header = ["NO", "NIM", "Nama Peserta", "Email", "Skor_Akhir"]
    header += [f"i{i}" for i in range(1, jumlah_soal + 1)]
    header += [f"Si{i}" for i in range(1, jumlah_soal + 1)]
    header.append("Jumlah Benar")
    header.append("Skor_Pilihan Ganda")
    for n in range(1, jumlah_uraian + 1):
        header.append(f"Jawaban_Uraian{n}")
        header.append(f"Skor_Uraian{n}")
    return header


def kolom_skor_pg(jumlah_soal):
    """Nomor kolom 'Skor_Pilihan Ganda' (1-based)."""
    return 5 + 2 * jumlah_soal + 2


def kolom_skor_uraian(jumlah_soal, n):
    """Nomor kolom 'Skor_UraianN' (1-based)."""
    return kolom_skor_pg(jumlah_soal) + 1 + 2 * (n - 1) + 1


def rumus_skor_akhir(row_index, jumlah_soal, jumlah_uraian, bobot_pg, bobot_uraian):
    """Rumus hidup untuk sel Skor_Akhir (kolom E) peserta."""
    sel_pg = rowcol_to_a1(row_index, kolom_skor_pg(jumlah_soal))
    if jumlah_uraian > 0:
        sel = [rowcol_to_a1(row_index, kolom_skor_uraian(jumlah_soal, n))
               for n in range(1, jumlah_uraian + 1)]
        rata = "AVERAGE(" + PEMISAH_ARGUMEN.join(sel) + ")"
        return f"={bobot_pg}*{sel_pg}+{bobot_uraian}*{rata}"
    return f"={bobot_pg}*{sel_pg}"


def pastikan_header_hasil(ws, jumlah_soal, jumlah_uraian):
    header = buat_header_hasil(jumlah_soal, jumlah_uraian)
    existing = coba_ulang(ws.get_all_values)

    if len(existing) == 0:
        coba_ulang(lambda: ws.append_row(header))
    elif existing[0] != header:
        a1 = rowcol_to_a1(1, len(header))
        coba_ulang(lambda: ws.update(range_name=f"A1:{a1}", values=[header],
                                     value_input_option="USER_ENTERED"))
    try:
        a1 = rowcol_to_a1(1, len(header))
        ws.format(f"A1:{a1}", {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.9, "green": 0.9, "blue": 0.9},
            "horizontalAlignment": "CENTER",
        })
    except Exception:
        pass


def ws_hasil(spreadsheet, jumlah_soal, jumlah_uraian):
    """Worksheet 'Hasil' (dibuat bila belum ada), header dipastikan sesuai."""
    try:
        ws = spreadsheet.worksheet("Hasil")
    except gspread.exceptions.WorksheetNotFound:
        n_kolom = 5 + 2 * jumlah_soal + 2 + 2 * jumlah_uraian
        ws = spreadsheet.add_worksheet(title="Hasil", rows=2000, cols=n_kolom)
    pastikan_header_hasil(ws, jumlah_soal, jumlah_uraian)
    return ws


def _baris_dari_tanggapan(tanggapan):
    """
    Ambil nomor baris sebenarnya dari tanggapan append_row, mis.
    "'Hasil'!A7:CD7" -> 7. Dipakai agar dua peserta yang mendaftar pada
    detik yang sama tidak menghitung nomor baris yang sama.
    """
    try:
        rentang = tanggapan["updates"]["updatedRange"]
        m = re.search(r"![A-Z]+(\d+):", rentang)
        if m:
            return int(m.group(1))
        m = re.search(r"![A-Z]+(\d+)$", rentang)
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return None


def cari_baris_nim(ws, nim):
    """Kembalikan (row_index, jawaban_tersimpan) bila NIM sudah ada."""
    data = coba_ulang(ws.get_all_values)
    if not data or len(data) < 2:
        return None, None
    header = data[0]
    if "NIM" not in header:
        return None, None
    idx = header.index("NIM")
    awal_i = 5                      # kolom i1 (0-based) = indeks 5
    for nomor, row in enumerate(data[1:], start=2):
        if len(row) > idx and str(row[idx]).strip() == str(nim).strip():
            jml = sum(1 for h in header if re.fullmatch(r"i\d+", h))
            tersimpan = [(row[awal_i + k] if len(row) > awal_i + k else "-") or "-"
                         for k in range(jml)]
            return nomor, tersimpan
    return None, None


def buat_baris_peserta(ws, peserta, jumlah_soal, jumlah_uraian,
                       bobot_pg, bobot_uraian):
    """
    Satu baris baru untuk peserta (jawaban masih '-'). Mengembalikan nomor
    baris sebenarnya, dibaca dari tanggapan Google, bukan dihitung sendiri.
    """
    row = [0, peserta["nim"], peserta["nama"], peserta["email"], ""]
    row += ["-"] * jumlah_soal + [0] * jumlah_soal + [0, 0]
    for _ in range(jumlah_uraian):
        row += ["", 0]

    tanggapan = coba_ulang(lambda: ws.append_row(row, value_input_option="USER_ENTERED",
                                                 include_values_in_response=False))
    row_index = _baris_dari_tanggapan(tanggapan)
    if row_index is None:
        row_index = len(coba_ulang(ws.get_all_values))

    # NO dan rumus Skor_Akhir ditulis setelah nomor baris pasti
    rumus = rumus_skor_akhir(row_index, jumlah_soal, jumlah_uraian,
                             bobot_pg, bobot_uraian)
    coba_ulang(lambda: ws.update(range_name=f"A{row_index}:E{row_index}",
                                 values=[[row_index - 1, peserta["nim"],
                                          peserta["nama"], peserta["email"], rumus]],
                                 value_input_option="USER_ENTERED"))
    return row_index


# ------------------------------------------------------- jam mulai peserta
def ws_sesi(spreadsheet):
    """
    Worksheet 'Sesi' (NIM | mulai) — lembar tambahan versi web, terpisah
    dari 'Hasil' supaya tata letak lembar hasil Bapak tidak berubah.
    Gunanya menyimpan jam mulai peserta, agar hitung mundur tetap benar
    bila perambannya tertutup lalu dibuka lagi.
    """
    try:
        return spreadsheet.worksheet("Sesi")
    except gspread.exceptions.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="Sesi", rows=2000, cols=3)
        coba_ulang(lambda: ws.append_row(["NIM", "mulai", "catatan"]))
        return ws


def catat_mulai(ws, nim, mulai_epoch):
    coba_ulang(lambda: ws.append_row([str(nim), str(int(mulai_epoch)), ""],
                                     value_input_option="USER_ENTERED"))


def baca_mulai(ws, nim):
    """Jam mulai peserta (epoch) bila sudah tercatat."""
    try:
        for row in coba_ulang(ws.get_all_values)[1:]:
            if len(row) >= 2 and str(row[0]).strip() == str(nim).strip():
                m = re.search(r"\d+", str(row[1]))
                if m:
                    return int(m.group())
    except Exception:
        pass
    return None


def hitung_hasil(df, jawaban):
    """Daftar 0/1 benar-salah untuk tiap soal pilihan ganda."""
    return [1 if jawaban[i] == str(row["jawaban"]).strip().upper() else 0
            for i, row in df.iterrows()]


def simpan_jawaban_pg(ws, row_index, jawaban, hasil):
    """Tulis jawaban + skor + total ke baris peserta (kolom F sampai Skor_PG)."""
    jumlah_soal = len(jawaban)
    total_benar = sum(hasil)
    skor_pg = round(total_benar / jumlah_soal * 100, 1) if jumlah_soal else 0
    nilai = list(jawaban) + [1 if h else 0 for h in hasil] + [total_benar, skor_pg]

    a1_awal = rowcol_to_a1(row_index, 6)
    a1_akhir = rowcol_to_a1(row_index, kolom_skor_pg(jumlah_soal))
    coba_ulang(lambda: ws.update(range_name=f"{a1_awal}:{a1_akhir}", values=[nilai],
                                 value_input_option="USER_ENTERED"))
    return skor_pg


def simpan_uraian(ws, row_index, jumlah_soal, daftar_jawaban, daftar_skor):
    """Tulis jawaban + skor uraian ke blok kolom esai baris peserta."""
    kol_awal = kolom_skor_pg(jumlah_soal) + 1
    nilai = []
    for jwb, skr in zip(daftar_jawaban, daftar_skor):
        nilai += [jwb, skr]
    a1_awal = rowcol_to_a1(row_index, kol_awal)
    a1_akhir = rowcol_to_a1(row_index, kol_awal + len(nilai) - 1)
    coba_ulang(lambda: ws.update(range_name=f"{a1_awal}:{a1_akhir}", values=[nilai],
                                 value_input_option="USER_ENTERED"))
