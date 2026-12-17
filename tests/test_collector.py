import csv
import gzip
import io
import json
import struct
import zipfile
from datetime import date

import pytest

from collector import config as cfg
from collector import inbox, state as st
from collector.drive import get_drive
from collector.sources import harga, idx_web, idxdata3, jisdor, transparansi
from collector.store import Writer, fmt, to_csv

D = cfg.FOLDERS


def read_csv(drive, folder, name):
    f = drive.find(folder, name)
    assert f, f"{name} tidak ada"
    return list(csv.DictReader(io.StringIO(drive.read(f["id"]).decode())))


def make_dbf(rows):
    fields = [("STK_DATE", "D", 8), ("STK_CODE", "C", 10), ("STK_NAME", "C", 40), ("STK_PREV", "N", 12),
              ("STK_HIGH", "N", 12), ("STK_LOW", "N", 12), ("STK_CLOS", "N", 12), ("STK_VOLM", "N", 16),
              ("STK_AMNT", "N", 18), ("STK_OPEN", "N", 12)]
    rlen = 1 + sum(f[2] for f in fields)
    hlen = 32 + 32 * len(fields) + 1
    out = bytearray(struct.pack("<BBBBIHH20x", 3, 126, 12, 16, len(rows), hlen, rlen))
    for n, t, ln in fields:
        out += n.encode().ljust(11, b"\0") + t.encode() + b"\0" * 4 + bytes([ln, 0]) + b"\0" * 14
    out += b"\r"
    for r in rows:
        out += b" "
        for n, t, ln in fields:
            v = str(r.get(n, "") if r.get(n) is not None else "")
            out += (v.rjust(ln) if t == "N" else v.ljust(ln)).encode()[:ln]
    return bytes(out + b"\x1a")


def test_fmt_and_csv():
    assert fmt(6500.0) == "6500" and fmt(None) == "" and fmt(7250.31) == "7250.31" and fmt(float("nan")) == ""
    assert to_csv([{"a": 1, "b": None}], ["a", "b"]) == b"a,b\n1,\n"


def test_dbf_parse():
    data = make_dbf([{"STK_DATE": "20261216", "STK_CODE": "INKP", "STK_NAME": "Indah Kiat", "STK_PREV": 6400,
                      "STK_HIGH": 6600, "STK_LOW": 6450, "STK_CLOS": 6575, "STK_VOLM": 4521300, "STK_AMNT": 29600000000,
                      "STK_OPEN": 6500}])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SS261216.DBF", data)
    recs = idxdata3.read_dbf(idxdata3.unzip_dbf(buf.getvalue()))
    assert recs[0]["STK_CODE"] == "INKP" and recs[0]["STK_CLOS"] == 6575 and recs[0]["STK_VOLM"] == 4521300
    rows = idxdata3.to_rows(recs, date(2026, 12, 16))
    assert rows[0]["close"] == 6575 and rows[0]["open"] == 6500


def test_jisdor_parse():
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(["Informasi Kurs JISDOR"]); ws.append([]); ws.append([]); ws.append([])
    ws.append(["NO", "Tanggal", "Kurs"])
    ws.append([1, "12/16/2026 12:00:00 AM", "16.250,00"])
    ws.append([2, "1/4/2021 12:00:00 AM", "13.903,00"])
    b = io.BytesIO(); wb.save(b)
    rows = jisdor.parse(b.getvalue())
    assert rows == [{"tanggal": "2021-01-04", "mata_uang": "USD", "kurs": 13903.0},
                    {"tanggal": "2026-12-16", "mata_uang": "USD", "kurs": 16250.0}]
    assert jisdor.validate([{"tanggal": "a", "kurs": 100.0}, {"tanggal": "b", "kurs": 110.0}], {})


def stock(code, o, h, l, c, v, listed, prev=None):
    return {"StockCode": code, "OpenPrice": o, "High": h, "Low": l, "Close": c, "Previous": prev or c, "Volume": v,
            "Value": v * c, "ListedShares": listed}


def bundle(items, host="www.idx.co.id"):
    return gzip.compress(json.dumps({"format": "mdc-bundle", "versi": 1, "host": host,
                                     "dibuat": "2026-12-17T10:00:00Z", "items": items}).encode())


def test_inbox_end_to_end():
    drive = get_drive()
    inbox_id = drive.folder(cfg.DRIVE["inbox"])
    d1, d2 = "2026-12-15", "2026-12-16"
    b = bundle([
        {"jenis": "saham", "tanggal": d1, "data": {"data": [stock("INKP", 6500, 6600, 6450, 6575, 100, 5470982941),
                                                            stock("BBCA", 0, 0, 0, 0, 0, 123000000000, prev=9000),
                                                            stock("INKP-W", 1, 1, 1, 1, 1, 1)]}},
        {"jenis": "saham", "tanggal": d2, "data": {"data": [stock("INKP", 6500, 6600, 6450, 6575, 100, 5600000000)]}},
        {"jenis": "saham", "tanggal": "2026-12-14", "data": {"data": []}},
        {"jenis": "indeks", "tanggal": d2, "data": {"data": [{"IndexCode": "COMPOSITE", "Close": 7250.31,
                                                              "Highest": 7260, "Lowest": 7200}]}},
        {"jenis": "profil_list", "tanggal": d2, "data": {"data": [
            {"KodeEmiten": "INKP", "NamaEmiten": "PT Indah Kiat Pulp & Paper Tbk", "KegiatanUsahaUtama": "Industri kertas"}]}},
        {"jenis": "profil_detail", "kode": "INKP", "tanggal": d2, "data": {"Profiles": [
            {"KodeEmiten": "INKP", "Sektor": "Basic Materials", "Industri": "Forestry & Paper",
             "KegiatanUsahaUtama": "Pulp and Paper"}]}},
        {"jenis": "aksi", "data": {"data": [
            {"KodeEmiten": "BBCA", "TanggalPencatatan": "2021-10-13T00:00:00", "JenisTindakan": "Stock Split",
             "JumlahSaham": 98620430400, "JumlahSahamSetelahTindakan": 123275538000},
            {"KodeEmiten": "XXXX", "TanggalPencatatan": "2025-01-02T00:00:00", "JenisTindakan": "Waran",
             "JumlahSaham": 1, "JumlahSahamSetelahTindakan": 2}]}},
    ])
    drive.write_many([{"folder_id": inbox_id, "name": "mdc_harian_tes.json.gz", "data": b}])
    assert inbox.run() == 0
    s1 = read_csv(drive, D["harga_harian"], f"saham_{d1}.csv")
    assert [r["kode"] for r in s1] == ["INKP", "BBCA"]                       # waran dibuang
    bbca = s1[1]
    assert bbca["open"] == "" and bbca["close"] == "9000" and bbca["volume"] == "0"   # tanpa transaksi
    assert s1[0]["saham_tercatat"] == "5470982941"
    assert drive.find(drive.folder("_JSON", parent_id=D["harga_harian"]), f"saham_{d1}.json")
    assert drive.find(drive.folder("_Asli", parent_id=D["harga_harian"]), f"saham_{d1}.json")
    idx = read_csv(drive, D["harga_harian"], f"indeks_{d2}.csv")
    assert idx[0]["kode_indeks"] == "COMPOSITE" and idx[0]["open"] == ""
    p = read_csv(drive, D["profil_emiten"], "profil_emiten.csv")[0]
    assert p["sektor"] == "Basic Materials" and p["sub_sektor"] == "Forestry & Paper" and p["bidang_usaha_en"] == "Pulp and Paper"
    a = read_csv(drive, D["aksi_korporasi"], "aksi_korporasi.csv")
    assert a == [{"kode": "BBCA", "jenis": "stock_split", "tanggal_efektif": "2021-10-13", "rasio_lama": "1",
                  "rasio_baru": "5", "harga_pelaksanaan": "", "dividen_per_saham": ""}]
    s = st.load(drive)
    assert s["harga"]["2026-12-14"]["status"] == "libur"
    assert any("saham tercatat berubah" in m["pesan"] for m in s["masalah"])     # 5.47 -> 5.6 mlr tanpa aksi
    assert drive.find(drive.folder("_Selesai", parent_id=inbox_id), "mdc_harian_tes.json.gz")
    assert drive.sheet_read(cfg.DRIVE["root_id"], cfg.DRIVE["monitoring"], "Ringkasan")

    # Bot C + notasi setelah harga -> status ditulis ulang
    b2 = bundle([
        {"jenis": "free_float", "data": [{"period": "2026-11", "ticker": "INKP", "freeFloatRatio": 0.395, "shareholderCount": 12000}]},
        {"jenis": "notasi", "tanggal": d1, "data": {"Results": [{"EmitenCode": "BBCA", "Notation": "X"}]}},
        {"jenis": "investors", "tanggal": "2026-11-30", "dates": ["2026-10-31", "2026-11-30"], "pages": [
            {"total": 2, "items": [{"date": "2026-11-30", "shareCode": "INKP", "investorName": "PT Purinusa Ekapersada",
                                    "totalHoldingShares": 2884000000, "percentage": 52.72},
                                   {"date": "2026-11-30", "shareCode": "INKP", "investorName": "X", "totalHoldingShares": 1,
                                    "percentage": 50}]}]},
    ], host="transparency.idx.co.id")
    drive.write_many([{"folder_id": inbox_id, "name": "mdc_bulanan_tes.json.gz", "data": b2}])
    assert inbox.run() == 0
    ff = read_csv(drive, D["pemegang_saham"], "free_float_2026-11.csv")[0]
    assert ff == {"tanggal_data": "2026-11-30", "kode": "INKP", "free_float_persen": "39.5",
                  "jumlah_pemegang_saham": "12000", "saham_treasuri": ""}
    kp = read_csv(drive, D["pemegang_saham"], "kepemilikan_2026-11.csv")
    assert kp[0]["pemegang"] == "PT Purinusa Ekapersada" and kp[0]["persen"] == "52.72"
    s1 = read_csv(drive, D["harga_harian"], f"saham_{d1}.csv")
    assert s1[1]["status"] == "notasi_khusus" and s1[1]["notasi"] == "X" and s1[0]["status"] == ""
    s = st.load(drive)
    assert any("> 100" in m["pesan"] for m in s["masalah"])


def test_bad_bundle_goes_to_gagal():
    drive = get_drive()
    inbox_id = drive.folder(cfg.DRIVE["inbox"])
    drive.write_many([{"folder_id": inbox_id, "name": "rusak.json", "data": b"{}"}])
    assert inbox.run() == 1
    assert drive.find(drive.folder("_Gagal", parent_id=inbox_id), "rusak.json")


def test_fallback_a_uses_last_listed():
    drive = get_drive()
    s = st.load(drive)
    s["listed"]["INKP"] = ["2026-12-10", 5470982941]
    w = Writer(drive)
    harga.fallback_from_a(w, s, date(2026, 12, 11), [{"kode": "INKP", "open": 1, "high": 2, "low": 1, "close": 2,
                                                       "volume": 5, "value": 10, "previous": 1},
                                                      {"kode": "ABCD", "open": 0, "close": 0, "previous": 50, "volume": 0}])
    w.flush()
    rows = read_csv(drive, D["harga_harian"], "saham_2026-12-11.csv")
    assert rows[0]["saham_tercatat"] == "5470982941" and rows[1]["saham_tercatat"] == "" and rows[1]["close"] == "50"
    assert s["harga"]["2026-12-11"]["status"] == "cadangan_A"


def test_pengingat_text():
    from collector import pengingat
    drive = get_drive()
    text, level = pengingat.build(st.load(drive), 2)
    assert "Pengingat Collector" in text and "_Collector Inbox" in text


def test_logo_from_drive_emiten():
    import fitz
    from PIL import Image
    from collector.sources import logo
    drive = get_drive()
    root = "EMITEN_ROOT"
    dp = drive.folder("INKP/Dokumen Pendukung", parent_id=root)
    im = Image.new("RGB", (800, 300), "white")
    im.paste((200, 0, 0), (100, 50, 700, 250))
    b = io.BytesIO(); im.save(b, "PNG")
    doc = fitz.open(); pg = doc.new_page()
    pg.insert_image(fitz.Rect(50, 40, 250, 115), stream=b.getvalue())
    drive.write_many([{"folder_id": dp, "name": "INKP Annual Report 2025.pdf", "data": doc.tobytes()},
                      {"folder_id": dp, "name": "INKP Laporan Keuangan.xlsx", "data": b"x"}])
    docs = logo.source_docs(drive, root, "INKP")
    assert [d["name"] for d in docs] == ["INKP Annual Report 2025.pdf"]
    cands = logo.ar_candidates(drive.read(docs[0]["id"]))
    assert cands and cands[0][1] == 600 and cands[0][2] == 200          # latar putih dipotong, transparan


def test_stock_summary_bundle_makes_fallback():
    import base64
    drive = get_drive()
    inbox_id = drive.folder(cfg.DRIVE["inbox"])
    recs = [{"STK_CODE": f"A{i:03d}"[:4].replace("0", "B"), "STK_OPEN": 100, "STK_HIGH": 110, "STK_LOW": 90,
             "STK_CLOS": 105, "STK_VOLM": 10, "STK_AMNT": 1050, "STK_PREV": 100} for i in range(1)]
    recs = [dict(recs[0], STK_CODE="".join(chr(65 + (i // 26 ** k) % 26) for k in range(4))) for i in range(320)]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SS261210.DBF", make_dbf(recs))
    b = bundle([{"jenis": "stock_summary", "tanggal": "2026-12-10", "nama": "SS261210.zip",
                 "b64": base64.b64encode(buf.getvalue()).decode()},
                {"jenis": "stock_summary_libur", "tanggal": "2026-12-25"}], host="idxdata3.co.id")
    drive.write_many([{"folder_id": inbox_id, "name": "mdc_ss_tes.json.gz", "data": b}])
    assert inbox.run() == 0
    s = st.load(drive)
    assert s["stock_summary"]["2026-12-10"]["status"] == "ok" and s["stock_summary"]["2026-12-25"]["status"] == "libur"
    assert s["harga"]["2026-12-10"]["status"] == "cadangan_A"
    ss = read_csv(drive, drive.folder(cfg.DRIVE["stock_summary"]), "ss_2026-12-10.csv")
    assert len(ss) == 320 and ss[0]["close"] == "105"
    assert len(read_csv(drive, D["harga_harian"], "saham_2026-12-10.csv")) == 320


def test_logo_sheet_and_choice():
    import fitz
    from PIL import Image
    from collector.sources import logo
    drive = get_drive()
    s = st.load(drive)
    png = io.BytesIO(); Image.new("RGBA", (700, 200), (200, 0, 0, 255)).save(png, "PNG")
    s["logo"]["kandidat"] = {"INKP": {"k1": "700x200", "ar_cek": "2026-12-17", "catatan": "dari AR"}}
    uni = [("INKP", "Indah Kiat"), ("BBCA", "Bank Central Asia")]
    logo.update_sheet(drive, s, uni, {("INKP", "k1"): png.getvalue()})
    g = drive.sheet_read(cfg.FOLDERS["logo_emiten"], logo.SHEET, "Logo")
    assert g[0] == logo.HEADER and g[1][2] == "[gambar]" and g[2][7] == "menunggu pemindaian"
    # pengguna memilih k1 -> disalin jadi INKP.png; pilihan tetap ada setelah sheet diperbarui
    kand = drive.folder(logo.KAND, parent_id=cfg.FOLDERS["logo_emiten"])
    drive.write_many([{"folder_id": kand, "name": "INKP_k1.png", "data": png.getvalue()}])
    drive.sheet_upsert(cfg.FOLDERS["logo_emiten"], logo.SHEET, "Logo", "kode", logo.HEADER, [{"kode": "INKP", "pilih": "k1"}])
    assert logo.apply_choices(drive, s) == ["INKP (k1)"]
    assert drive.find(cfg.FOLDERS["logo_emiten"], "INKP.png")
    logo.update_sheet(drive, s, uni, {})
    g = drive.sheet_read(cfg.FOLDERS["logo_emiten"], logo.SHEET, "Logo")
    assert g[1][5] == "k1" and g[1][6] == "✅ k1"


def test_partial_bundle_and_reconcile():
    drive = get_drive()
    inbox_id = drive.folder(cfg.DRIVE["inbox"])
    full = {"total": 1, "items": [{"date": "2026-08-31", "shareCode": "INKP", "investorName": "A", "totalHoldingShares": 1, "percentage": 50}]}
    short = {"total": 500, "items": full["items"]}
    b = bundle([{"jenis": "investors", "tanggal": "2026-08-31", "pages": [full]},
                {"jenis": "investors", "tanggal": "2026-09-30", "pages": [short]}], host="transparency.idx.co.id")
    drive.write_many([{"folder_id": inbox_id, "name": "mdc_kepemilikan_tes.json.gz", "data": b}])
    assert inbox.run() == 0
    s = st.load(drive)
    assert "2026-08" in s["kepemilikan"] and "2026-09" not in s["kepemilikan"]
    assert drive.find(D["pemegang_saham"], "kepemilikan_2026-08.csv")
    # catatan tanpa file (bug lama) dihapus saat Inbox berjalan
    s["kepemilikan"]["2026-06"] = {"rows": 1, "tanggal_data": "2026-06-30"}
    st.save(drive, s)
    inbox.run()
    assert "2026-06" not in st.load(drive)["kepemilikan"]
