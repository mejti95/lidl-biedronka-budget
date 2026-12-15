from __future__ import annotations

import base64
import hashlib
import html as html_lib
import json
import re
import sqlite3
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

PRODUCT_CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "Nabiał i Jaja",
        (
            "mleko", "ser ", "ser,", "ser.", "twarog", "twaróg", "jogurt", "kefir",
            "maslo", "masło", "smietana", "śmietana", "jaja", "jajka", "mozzarella",
            "gouda", "cheddar", "skyr", "alpskyr", "serek", "maślanka", "maslanka", "camembert",
            "parmezan", "feta", "margaryna", "kasia", "almette", "danone", "actimel",
            "tofu", "alpro", "napój owsiany", "napoj owsiany", "owsia", "sojow", "migdałow",
            "budyń", "budyn", "deser mlecz", "ricotta", "mascarpone", "halloumi", "burrata",
            "łaciate", "laciate", "pilos", "mleczna dolina", "mlekpol", "piątnica", "piatnica",
        ),
    ),
    (
        "Pieczywo i Wypieki",
        (
            "chleb", "bulka", "bułka", "bagietk", "kajzerk", "croissant", "rogal",
            "paczek", "pączek", "drożdżówk", "drozdzowk", "tortilla", "tost", "grahamk",
            "ciabatta", "focaccia", "chałka", "chalka", "pieczywo", "bułecz", "bulecz",
            "pita", "precel", "bajgiel", "grzank", "wafli ryż", "wafle ryż", "pieczyw",
        ),
    ),
    (
        "Owoce i Warzywa",
        (
            "banan", "jablk", "jabłk", "pomidor", "ogorek", "ogórk", "ogórek", "ziemniak",
            "marchew", "cebula", "cebul", "czosnek", "papryk", "salat", "sałat", "brokul", "brokuł",
            "kalafior", "cukinia", "cukini", "awokado", "cytryn", "pomarancz", "pomarańcz",
            "mandarynk", "winogron", "truskawk", "borowk", "borówk", "malin", "gruszk",
            "sliwk", "śliwk", "pieczark", "szpinak", "rukola", "kapust", "burak",
            "pietruszk", "seler", "por ", "rzodkiewk", "kiwi", "mango", "arbuz", "melon",
            "natka", "koperek", "szczypior", "warzyw", "owoc", "fasolk", "groch", "kukurydz",
            "batat", "bakłażan", "dyni", "granat", "nektarynk", "brzoskw", "czereśn", "wiśni",
            "limonk", "imbir", "bazyli", "mięta", "kolendr", "włoszczyzn",
        ),
    ),
    (
        "Mięso, Wędliny i Ryby",
        (
            "kurczak", "indyk", "wieprz", "wolow", "wołow", "schab", "szynk", "kielbas",
            "kiełbas", "parowk", "parówk", "kabanos", "boczek", "salami", "polędwic",
            "poledwic", "mielone", "filet", "piers", "pierś", "losos", "łosoś",
            "tunczyk", "tuńczyk", "dorsz", "makrela", "sledz", "śledź", "krewetk",
            "pasztet", "wedlin", "wędlin", "mieso", "mięso", "ryba", "karkowk", "karkówk",
            "żeberk", "stek", "udo ", "skrzydełk", "pstrąg", "halibut", "mintaj", "sandacz",
            "szprot", "sardynk", "chorizo", "prosciutto", "bresaola",
        ),
    ),
    (
        "Napoje",
        (
            "woda", "sok ", "nektar", "cola", "pepsi", "mirinda", "sprite", "fanta", "napoj", "napój",
            "kawa", "herbata", "piwo", "wino", "energetyk", "red bull", "monster",
            "oshee", "izotonik", "tymbark", "kubus", "kubuś", "lemoniada", "tonic",
            "schweppes", "muszynianka", "muszyńskie", "zywiec", "żywiec", "cisowianka",
            "naleczowianka", "nałęczowianka", "swigo", "smoothie", "kombucha", "matcha",
            "coca-cola", "7up", "lipton", "fuze", "cydr", "prosecco",
        ),
    ),
    (
        "Słodycze i Przekąski",
        (
            "czekolad", "baton", "ciastk", "wafel", "chipsy", "chrupki", "paluszki",
            "orzeszk", "orzech", "migdal", "migdał", "pistacj", "nerkowc", "zelki", "żelki",
            "cukierk", "lody", "kinder", "milka", "wedel", "oreo", "lays", "pringles",
            "krakersy", "popcorn", "nutella", "dżem", "dzem", "miód", "miod", "krówki",
            "ptasie mleczko", "gumy ", "orbit", "żyrafki", "kukury", "gryc", "haagen",
            "ben&jerry", "haribo", "snickers", "twix", "mars", "bounty", "raffaello", "ferrero",
            "chałwa", "sezamk", "bakalie", "rodzynk", "daktyl", "żurawin",
        ),
    ),
    (
        "Podstawowe i Spiżarnia",
        (
            "makaron", "ryz", "ryż", "kasza", "maka", "mąka", "cukier", "sol ", "sól",
            "olej", "oliwa", "ocet", "ketchup", "musztard", "majonez", "sos ", "passata",
            "koncentrat", "fasola", "groszek", "ciecierzyc", "soczewic", "platki", "płatki",
            "musli", "granola", "owsiane", "przypraw", "pieprz", "bulion", "drozdze", "drożdże",
            "pesto", "tahini", "masło orzech", "syrop", "kakao", "budyń", "galaretk",
            "tortellini", "gnocchi", "kuskus", "quinoa", "komosa", "oliwki", "kapary",
        ),
    ),
    (
        "Mrożonki i Dania gotowe",
        (
            "pierogi", "pizza", "frytki", "mrozon", "mrożon", "mroź", "zupa", "hummus",
            "klusk", "kopytk", "nalesnik", "naleśnik", "lasagne", "sushi", "poke", "kanapk",
            "wrap", "salatka", "sałatka", "krokiet", "gołąbk", "pyzy", "knedle", "gyoza",
            "falafel", "kotlet", "nuggets", "zapiekank",
        ),
    ),
    (
        "Chemia, Higiena i Dom",
        (
            "papier toalet", "recznik", "ręcznik", "chusteczk", "plyn do", "płyn do",
            "proszek", "kapsulki", "kapsułki", "mydlo", "mydło", "szampon", "odżywka", "odzywka",
            "zel pod", "żel pod", "żel p.prysz", "pasta do zeb", "pasta do zęb", "szczoteczk",
            "dezodorant", "antyperspir", "krem ", "balsam", "pieluch", "pampers",
            "worki na", "folia", "ściereczk", "sciereczk", "gąbki", "gabki", "zmywak",
            "domestos", "cif", "fairy", "finish", "persil", "ariel", "lenor", "garnier",
            "nivea", "elseve", "dove", "colgate", "oral-b", "baterie", "karma", "zwirek", "żwirek",
            "wkrętak", "taśma", "świecz", "zapach", "odśwież", "tabletk", "sól do zmyw",
        ),
    ),
]


def normalize_product_name(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"\s+", " ", s)
    # Remove common trailing weight/pack tokens for grouping same product across receipts
    s_clean = re.sub(r"\b\d+[.,]?\d*\s*(g|kg|ml|l|szt|op)\b", "", s).strip()
    s_clean = re.sub(r"\s+", " ", s_clean).strip(" ,.-")
    return s_clean or s


def classify_product(name: str) -> str:
    low = f" {name.lower()} "
    for cat, keywords in PRODUCT_CATEGORY_RULES:
        for kw in keywords:
            if kw in low:
                return cat
    return "Inne"


def _parse_num(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("\xa0", "").replace(" ", "").replace("zł", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return default


def parse_lidl_html_receipt(html_doc: str) -> tuple[list[dict], float]:
    """Parse Lidl Poland `htmlPrintedReceipt` HTML into structured items and total discount."""
    h = re.sub(r"<style[^>]*>.*?</style>", "", html_doc, flags=re.S | re.I)
    h = re.sub(r"<br\s*/?>|</tr>|</p>|</div>|</pre>", "\n", h, flags=re.I)
    txt = html_lib.unescape(re.sub(r"<[^>]+>", "", h))

    single_line_re = re.compile(
        r"^\s*(.+?)\s+(\d+(?:[.,]\d+)?)\s*(kg|g|l|ml|szt\.?)?\s*[*xX×]\s*(-?\d+(?:[.,]\d+)?)\s+(-?\d+(?:[.,]\d+)?)\s*[A-G]?\s*$"
    )
    qty_only_re = re.compile(
        r"^\s*(\d+(?:[.,]\d+)?)\s*(kg|g|l|ml|szt\.?)?\s*[*xX×]\s*(-?\d+(?:[.,]\d+)?)\s+(-?\d+(?:[.,]\d+)?)\s*[A-G]?\s*$"
    )
    discount_re = re.compile(
        r"^\s*(?:lidl plus|rabat|opust|upust|kupon|promocj|voucher|zniżk|znizk).*?(-\d+[.,]\d{1,2})\s*$",
        flags=re.I,
    )
    date_line_re = re.compile(r"^\s*20\d{2}-\d{2}-\d{2}\s*$")

    items: list[dict] = []
    total_discount = 0.0
    started = False
    in_deposits = False
    prev_name = ""

    skip_prefixes = (
        "ptu ", "kwota ", "suma ", "razem", "płatność", "platnosc", "karta ",
        "gotówka", "gotowka", "reszta", "nr:", "opakowania zwrotne suma",
        "paragon fiskalny", "nip ", "bdo ", "adres ", "lidl ", "---",
    )

    for raw_line in txt.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()

        if not started:
            if date_line_re.match(line):
                started = True
            continue

        if low.startswith("opakowania zwrotne wydania") or low.startswith("opakowania zwrotne przyjęcia"):
            in_deposits = True
            prev_name = ""
            continue

        if low.startswith("opakowania zwrotne suma") or low.startswith("płatność") or low.startswith("platnosc"):
            in_deposits = False
            prev_name = ""
            continue

        m_disc = discount_re.match(line)
        if m_disc:
            disc_val = abs(_parse_num(m_disc.group(1)))
            total_discount = round(total_discount + disc_val, 2)
            if items:
                items[-1]["discount"] = round(items[-1]["discount"] + disc_val, 2)
                items[-1]["total_price"] = round(items[-1]["total_price"] - disc_val, 2)
            prev_name = ""
            continue

        if any(low.startswith(sp) for sp in skip_prefixes) or set(line) <= {"-", "=", " "}:
            prev_name = ""
            continue

        m_q = qty_only_re.match(line)
        if m_q and prev_name:
            qty = _parse_num(m_q.group(1), 1.0)
            unit = (m_q.group(2) or ("kg" if qty != int(qty) else "szt")).rstrip(".")
            unit_p = _parse_num(m_q.group(3), 0.0)
            tot_p = _parse_num(m_q.group(4), qty * unit_p)
            name = re.sub(r"\s+", " ", prev_name).strip()
            cat = "Kaucja i Opakowania" if in_deposits or "kaucj" in name.lower() else classify_product(name)
            items.append(
                {
                    "name": name,
                    "normalized_name": normalize_product_name(name),
                    "quantity": qty if qty > 0 else 1.0,
                    "unit": unit,
                    "unit_price": round(unit_p, 2),
                    "total_price": round(tot_p, 2),
                    "discount": 0.0,
                    "product_category": cat,
                }
            )
            prev_name = ""
            continue

        m_s = single_line_re.match(line)
        if m_s:
            name = re.sub(r"\s+", " ", m_s.group(1)).strip()
            qty = _parse_num(m_s.group(2), 1.0)
            unit = (m_s.group(3) or ("kg" if qty != int(qty) else "szt")).rstrip(".")
            unit_p = _parse_num(m_s.group(4), 0.0)
            tot_p = _parse_num(m_s.group(5), qty * unit_p)
            cat = "Kaucja i Opakowania" if in_deposits or "kaucj" in name.lower() else classify_product(name)
            items.append(
                {
                    "name": name,
                    "normalized_name": normalize_product_name(name),
                    "quantity": qty if qty > 0 else 1.0,
                    "unit": unit,
                    "unit_price": round(unit_p, 2),
                    "total_price": round(tot_p, 2),
                    "discount": 0.0,
                    "product_category": cat,
                }
            )
            prev_name = ""
            continue

        # Potential 2-line product name header
        if not re.match(r"^\d{2}\s+\d{4}\s+nr:", low):
            prev_name = line

    return items, round(total_discount, 2)


def parse_lidl_ticket_json(data: dict) -> dict:
    """Parse ticket payload from Lidl Plus API (supports structured itemsLine AND Polish htmlPrintedReceipt)."""
    ticket_id = str(
        data.get("id")
        or data.get("ticketId")
        or data.get("barCode")
        or hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:24]
    )
    raw_date = str(data.get("date") or data.get("purchaseDate") or "")
    receipt_date = raw_date[:10] if len(raw_date) >= 10 else datetime.now().strftime("%Y-%m-%d")
    receipt_time = raw_date[11:19] if len(raw_date) >= 19 else None

    store_info = data.get("store") or {}
    store_name = (
        store_info.get("name")
        or store_info.get("address")
        or data.get("storeCode")
        or "Lidl"
    )
    if store_name and "lidl" not in store_name.lower():
        store_name = f"Lidl {store_name}"

    total_amount = _parse_num(data.get("totalAmount") or data.get("total") or 0.0)
    total_discount = abs(_parse_num(data.get("totalDiscount") or data.get("totalTaxesDiscount") or 0.0))

    items_raw = data.get("itemsLine") or data.get("items") or []
    items = []
    computed_discount = 0.0
    if items_raw:
        for it in items_raw:
            name = str(it.get("name") or it.get("description") or "").strip()
            if not name:
                continue
            qty = _parse_num(it.get("quantity"), 1.0)
            unit = "kg" if it.get("isWeight") else str(it.get("unit") or "szt")
            unit_price = _parse_num(it.get("currentUnitPrice") or it.get("unitPrice") or 0.0)
            extended = _parse_num(it.get("originalAmount") or it.get("extendedAmount") or (qty * unit_price))
            disc = 0.0
            for d in it.get("discounts") or []:
                disc += abs(_parse_num(d.get("amount") or d.get("discount") or 0.0))
            if not disc and it.get("discount"):
                disc = abs(_parse_num(it.get("discount")))
            computed_discount += disc
            final_price = round(extended - disc, 2) if disc and extended >= disc else round(extended, 2)
            if unit_price == 0.0 and qty > 0:
                unit_price = round(extended / qty, 2)
            items.append(
                {
                    "name": name,
                    "normalized_name": normalize_product_name(name),
                    "quantity": qty if qty > 0 else 1.0,
                    "unit": unit,
                    "unit_price": round(unit_price, 2),
                    "total_price": final_price,
                    "discount": round(disc, 2),
                    "product_category": classify_product(name),
                }
            )
    elif data.get("htmlPrintedReceipt"):
        items, computed_discount = parse_lidl_html_receipt(str(data["htmlPrintedReceipt"]))

    if total_discount == 0.0 and computed_discount > 0:
        total_discount = round(computed_discount, 2)
    if total_amount == 0.0 and items:
        total_amount = round(sum(i["total_price"] for i in items), 2)

    payments = data.get("payments") or []
    payment_method = payments[0].get("description") if payments and isinstance(payments[0], dict) else "Karta"

    return {
        "store": "lidl",
        "external_id": f"lidl:{ticket_id}",
        "store_name": str(store_name),
        "receipt_date": receipt_date,
        "receipt_time": receipt_time,
        "total_amount": round(total_amount, 2),
        "total_discount": round(total_discount, 2),
        "payment_method": str(payment_method or "Karta"),
        "items": items,
    }


def _decode_jpk_jws_if_present(data: dict) -> Optional[dict]:
    """Decode Polish Ministry of Finance signed e-paragon JWS wrapper (from moja.biedronka.pl/panel/download/json/{id})."""
    if "dokument" in data and isinstance(data["dokument"], dict):
        return data
    jws = data.get("data")
    if isinstance(jws, str) and jws.count(".") == 2 and jws.startswith("eyJ"):
        try:
            payload_b64 = jws.split(".")[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            decoded = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
            if isinstance(decoded, dict) and "dokument" in decoded:
                return decoded
        except Exception:
            return None
    return None


def parse_biedronka_json(data: dict, meta: Optional[dict] = None) -> dict:
    """Parse e-paragon JSON from moja.biedronka.pl (supports signed JPK_KASA_PARAGON_v2-0 JWS and generic JSON)."""
    meta = meta or {}
    jpk = _decode_jpk_jws_if_present(data)
    if jpk and isinstance(jpk.get("dokument"), dict):
        dok = jpk["dokument"]
        nag = dok.get("naglowek") or {}
        pod1 = dok.get("podmiot1") or {}
        par = dok.get("paragon") or {}
        podsum = par.get("podsum") or {}

        raw_date = str(meta.get("DateTime") or nag.get("dataJPK") or "")
        receipt_date = raw_date[:10] if len(raw_date) >= 10 else datetime.now().strftime("%Y-%m-%d")
        m_time = re.search(r"T(\d{2}:\d{2}:\d{2})", raw_date)
        receipt_time = m_time.group(1) if m_time else None

        adres = pod1.get("adresPod") or {}
        store_num = meta.get("Store") or ""
        street = adres.get("ulica") or ""
        city = adres.get("miejsc") or ""
        if store_num and street:
            store_name = f"Biedronka {store_num} ({city.title()}, {street.title()})"
        elif street:
            store_name = f"Biedronka {city.title()}, {street.title()}"
        elif store_num:
            store_name = f"Biedronka {store_num}"
        else:
            store_name = "Biedronka"

        ext_id = str(
            meta.get("Id")
            or data.get("IDZ")
            or f"{receipt_date}:{par.get('nrDok')}:{podsum.get('sumaBrutto')}"
        )

        items: list[dict] = []
        for poz in par.get("pozycja") or []:
            if not isinstance(poz, dict):
                continue
            towar = poz.get("towar")
            opak = poz.get("opak")
            if isinstance(towar, dict):
                raw_name = str(towar.get("nazwa") or "").strip()
                # Strip trailing single VAT tax letter like "     C"
                name = re.sub(r"\s+[A-G]$", "", raw_name).strip() or raw_name
                qty = _parse_num(towar.get("ilosc"), 1.0)
                unit = "kg" if qty != int(qty) else "szt"
                unit_price = round(_parse_num(towar.get("cena"), 0.0) / 100.0, 2)
                brutto = round(_parse_num(towar.get("brutto"), 0.0) / 100.0, 2)
                rabat_obj = towar.get("rabat")
                disc = 0.0
                if isinstance(rabat_obj, dict):
                    disc = round(abs(_parse_num(rabat_obj.get("wart"), 0.0)) / 100.0, 2)
                elif isinstance(rabat_obj, list):
                    for rb in rabat_obj:
                        if isinstance(rb, dict):
                            disc = round(disc + abs(_parse_num(rb.get("wart"), 0.0)) / 100.0, 2)
                if unit_price == 0.0 and qty > 0:
                    unit_price = round((brutto + disc) / qty, 2)
                items.append(
                    {
                        "name": name,
                        "normalized_name": normalize_product_name(name),
                        "quantity": qty if qty > 0 else 1.0,
                        "unit": unit,
                        "unit_price": unit_price,
                        "total_price": brutto,
                        "discount": disc,
                        "product_category": classify_product(name),
                    }
                )
            elif isinstance(opak, dict):
                name = str(opak.get("nazwa") or "Opakowanie zwrotne").strip()
                qty = _parse_num(opak.get("ilosc"), 1.0)
                unit_price = round(_parse_num(opak.get("cena"), 0.0) / 100.0, 2)
                wart = round(_parse_num(opak.get("wart"), 0.0) / 100.0, 2)
                items.append(
                    {
                        "name": name,
                        "normalized_name": normalize_product_name(name),
                        "quantity": qty if qty > 0 else 1.0,
                        "unit": "szt",
                        "unit_price": unit_price,
                        "total_price": wart,
                        "discount": 0.0,
                        "product_category": "Kaucja i Opakowania",
                    }
                )

        total_amount = round(_parse_num(podsum.get("sumaBrutto"), 0.0) / 100.0, 2)
        if total_amount == 0.0 and meta.get("TotalValue"):
            total_amount = round(_parse_num(meta.get("TotalValue"), 0.0), 2)
        total_discount = round(abs(_parse_num(podsum.get("sumaOpust"), 0.0)) / 100.0, 2)
        if total_discount == 0.0 and meta.get("Discount"):
            total_discount = round(abs(_parse_num(meta.get("Discount"), 0.0)), 2)

        return {
            "store": "biedronka",
            "external_id": f"biedronka:{ext_id}",
            "store_name": store_name,
            "receipt_date": receipt_date,
            "receipt_time": receipt_time,
            "total_amount": total_amount,
            "total_discount": total_discount,
            "payment_method": "Karta",
            "items": items,
        }

    # Fallback for generic Biedronka JSON structures
    header = data.get("header") or data.get("Header") or {}
    body = data.get("body") or data.get("Body") or {}

    ext_id = str(
        data.get("id")
        or data.get("receiptId")
        or data.get("transactionId")
        or data.get("documentId")
        or header.get("receiptNumber")
        or hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:24]
    )

    raw_date = str(
        data.get("date")
        or data.get("transactionDate")
        or data.get("purchaseDate")
        or data.get("issueDate")
        or header.get("date")
        or ""
    )
    m_date = re.search(r"(\d{4}-\d{2}-\d{2})", raw_date)
    if m_date:
        receipt_date = m_date.group(1)
    else:
        m_pl = re.search(r"(\d{2})[.\-/](\d{2})[.\-/](\d{4})", raw_date)
        receipt_date = f"{m_pl.group(3)}-{m_pl.group(2)}-{m_pl.group(1)}" if m_pl else datetime.now().strftime("%Y-%m-%d")

    m_time = re.search(r"(\d{2}:\d{2}(?::\d{2})?)", raw_date)
    receipt_time = m_time.group(1) if m_time else None

    store_name = (
        data.get("storeName")
        or data.get("shopName")
        or (data.get("store") or {}).get("name") if isinstance(data.get("store"), dict) else data.get("store")
    ) or header.get("sellerName") or "Biedronka"
    if "biedronka" not in str(store_name).lower():
        store_name = f"Biedronka {store_name}"

    items_raw = (
        data.get("items")
        or data.get("products")
        or data.get("lines")
        or data.get("positions")
        or body.get("items")
        or []
    )
    items = []
    computed_discount = 0.0
    for it in items_raw:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or it.get("productName") or it.get("description") or it.get("na") or "").strip()
        if not name:
            continue
        qty = _parse_num(it.get("quantity") or it.get("qty") or it.get("il"), 1.0)
        unit = str(it.get("unit") or it.get("jm") or "szt")
        # MF e-paragon sometimes stores prices in grosze (integers >= 100) or PLN floats; handle standard PLN first
        unit_price = _parse_num(it.get("unitPrice") or it.get("price") or it.get("cj"), 0.0)
        total_price = _parse_num(it.get("totalPrice") or it.get("amount") or it.get("value") or it.get("wa"), qty * unit_price)
        disc = abs(_parse_num(it.get("discount") or it.get("rabat") or it.get("discountAmount"), 0.0))
        computed_discount += disc
        if unit_price == 0.0 and qty > 0:
            unit_price = round(total_price / qty, 2)
        items.append(
            {
                "name": name,
                "normalized_name": normalize_product_name(name),
                "quantity": qty if qty > 0 else 1.0,
                "unit": unit,
                "unit_price": round(unit_price, 2),
                "total_price": round(total_price, 2),
                "discount": round(disc, 2),
                "product_category": classify_product(name),
            }
        )

    total_amount = _parse_num(
        data.get("totalAmount")
        or data.get("total")
        or data.get("amount")
        or data.get("sum")
        or body.get("total"),
        0.0,
    )
    total_discount = abs(
        _parse_num(data.get("totalDiscount") or data.get("savings") or data.get("rabat"), computed_discount)
    )
    if total_amount == 0.0 and items:
        total_amount = round(sum(i["total_price"] for i in items), 2)

    return {
        "store": "biedronka",
        "external_id": f"biedronka:{ext_id}",
        "store_name": str(store_name),
        "receipt_date": receipt_date,
        "receipt_time": receipt_time,
        "total_amount": round(total_amount, 2),
        "total_discount": round(total_discount, 2),
        "payment_method": str(data.get("paymentMethod") or "Karta"),
        "items": items,
    }


def parse_polish_receipt_pdf(pdf_path: Path, store_hint: Optional[str] = None) -> dict:
    """Parse a Polish fiscal e-paragon PDF (Biedronka or Lidl)."""
    text = subprocess.check_output(["pdftotext", "-layout", str(pdf_path), "-"]).decode(
        "utf-8", errors="replace"
    )
    low = text.lower()
    if store_hint in ("lidl", "biedronka"):
        store = store_hint
    elif "biedronka" in low or "jeronimo martins" in low or "jmp s.a" in low:
        store = "biedronka"
    elif "lidl" in low:
        store = "lidl"
    else:
        store = "other"

    # Extract date
    receipt_date = datetime.now().strftime("%Y-%m-%d")
    receipt_time = None
    m_iso = re.search(r"(20\d{2})[-./](\d{2})[-./](\d{2})(?:\s+(\d{2}:\d{2}(?::\d{2})?))?", text)
    m_pl = re.search(r"(\d{2})[-./](\d{2})[-./](20\d{2})(?:\s+(\d{2}:\d{2}(?::\d{2})?))?", text)
    if m_iso:
        receipt_date = f"{m_iso.group(1)}-{m_iso.group(2)}-{m_iso.group(3)}"
        receipt_time = m_iso.group(4)
    elif m_pl:
        receipt_date = f"{m_pl.group(3)}-{m_pl.group(2)}-{m_pl.group(1)}"
        receipt_time = m_pl.group(4)

    # Extract store name / number
    store_name = "Biedronka" if store == "biedronka" else ("Lidl" if store == "lidl" else "Sklep")
    m_shop = re.search(r"(?:Sklep|BIEDRONKA|LIDL)\s*(?:nr\s*)?(\d{2,5})", text, flags=re.IGNORECASE)
    if m_shop:
        store_name = f"{store_name} {m_shop.group(1)}"

    # Extract total SUMA PLN
    total_amount = 0.0
    m_sum = re.search(r"SUMA\s+PLN\s+(\d+[.,]\d{2})", text, flags=re.IGNORECASE)
    if not m_sum:
        m_sum = re.search(r"(?:RAZEM|DO ZAPŁATY|SUMA)\s*[:\s]+(\d+[.,]\d{2})", text, flags=re.IGNORECASE)
    if m_sum:
        total_amount = _parse_num(m_sum.group(1))

    # Extract item lines (standard Polish fiscal receipt formats):
    # Pattern A: "NAME   2 x 4,99   9,98 A" or "NAME  1,000 * 4,99  4,99 C"
    item_qty_re = re.compile(
        r"^\s*(.+?)\s+(\d+(?:[.,]\d+)?)\s*[xX\*×]\s*(\d+[.,]\d{2})\s+(\d+[.,]\d{2})\s*[A-G]?\s*$"
    )
    # Pattern B (2-line): line 1 = product name, line 2 = "2 szt x 4,99   9,98 A"
    qty_only_re = re.compile(
        r"^\s*(\d+(?:[.,]\d+)?)\s*(?:szt\.?|kg|op\.?)?\s*[xX\*×]\s*(\d+[.,]\d{2})\s+(\d+[.,]\d{2})\s*[A-G]?\s*$"
    )
    # Pattern C (discount line): "Rabat / Opust ... -2,50"
    rabat_re = re.compile(r"(?:rabat|opust|upust|oszczędzasz).*?(-\d+[.,]\d{2})", flags=re.IGNORECASE)

    items: list[dict] = []
    total_discount = 0.0
    prev_line = ""
    skip_words = (
        "suma", "sprzedaż opodatk", "sprzedaz opodatk", "ptu ", "karta", "gotówka", "gotowka",
        "reszta", "razem", "paragon fiskalny", "nip", "nr wydr", "kasjer", "rozliczenie",
    )

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low_l = line.lower()

        m_rab = rabat_re.search(line)
        if m_rab:
            disc_val = abs(_parse_num(m_rab.group(1)))
            total_discount += disc_val
            if items:
                items[-1]["discount"] = round(items[-1]["discount"] + disc_val, 2)
                items[-1]["total_price"] = round(max(0.0, items[-1]["total_price"] - disc_val), 2)
            prev_line = ""
            continue

        if any(sw in low_l for sw in skip_words):
            prev_line = ""
            continue

        m_a = item_qty_re.match(line)
        if m_a:
            name = re.sub(r"\s+", " ", m_a.group(1)).strip()
            qty = _parse_num(m_a.group(2), 1.0)
            unit_p = _parse_num(m_a.group(3), 0.0)
            tot_p = _parse_num(m_a.group(4), qty * unit_p)
            unit = "kg" if (qty != int(qty)) else "szt"
            items.append(
                {
                    "name": name,
                    "normalized_name": normalize_product_name(name),
                    "quantity": qty,
                    "unit": unit,
                    "unit_price": round(unit_p, 2),
                    "total_price": round(tot_p, 2),
                    "discount": 0.0,
                    "product_category": classify_product(name),
                }
            )
            prev_line = ""
            continue

        m_b = qty_only_re.match(line)
        if m_b and prev_line:
            name = re.sub(r"\s+", " ", prev_line).strip()
            qty = _parse_num(m_b.group(1), 1.0)
            unit_p = _parse_num(m_b.group(2), 0.0)
            tot_p = _parse_num(m_b.group(3), qty * unit_p)
            unit = "kg" if (qty != int(qty)) else "szt"
            items.append(
                {
                    "name": name,
                    "normalized_name": normalize_product_name(name),
                    "quantity": qty,
                    "unit": unit,
                    "unit_price": round(unit_p, 2),
                    "total_price": round(tot_p, 2),
                    "discount": 0.0,
                    "product_category": classify_product(name),
                }
            )
            prev_line = ""
            continue

        prev_line = line

    if total_amount == 0.0 and items:
        total_amount = round(sum(i["total_price"] for i in items), 2)

    ext_hash = hashlib.sha256(f"{store}|{receipt_date}|{total_amount:.2f}|{len(items)}|{pdf_path.name}".encode()).hexdigest()[:24]
    return {
        "store": store,
        "external_id": f"{store}:pdf:{ext_hash}",
        "store_name": store_name,
        "receipt_date": receipt_date,
        "receipt_time": receipt_time,
        "total_amount": round(total_amount, 2),
        "total_discount": round(total_discount, 2),
        "payment_method": "Karta",
        "items": items,
    }


def find_matching_transaction(
    conn: sqlite3.Connection, store: str, receipt_date: str, total_amount: float
) -> Optional[int]:
    """Match a Lidl/Biedronka receipt to an unmatched card transaction by store, date (±2 days), and amount."""
    try:
        dt = datetime.strptime(receipt_date, "%Y-%m-%d")
    except ValueError:
        return None
    d_from = (dt - timedelta(days=2)).strftime("%Y-%m-%d")
    d_to = (dt + timedelta(days=2)).strftime("%Y-%m-%d")

    store_like = "%LIDL%" if store == "lidl" else ("%BIEDRONKA%" if store == "biedronka" else "%")

    rows = conn.execute(
        """
        SELECT t.id, t.tx_date, t.amount
        FROM transactions t
        LEFT JOIN receipts r ON r.matched_transaction_id = t.id
        WHERE t.section = 'D'
          AND r.id IS NULL
          AND UPPER(t.description) LIKE ?
          AND t.tx_date BETWEEN ? AND ?
          AND ABS(t.amount - ?) <= 0.05
        ORDER BY ABS(julianday(t.tx_date) - julianday(?)) ASC, ABS(t.amount - ?) ASC
        LIMIT 1
        """,
        (store_like, d_from, d_to, total_amount, receipt_date, total_amount),
    ).fetchall()
    return rows[0]["id"] if rows else None


def save_receipt(
    conn: sqlite3.Connection, parsed: dict, raw_source: str, raw_payload: Optional[Any] = None
) -> dict:
    external_id = parsed["external_id"]
    existing = conn.execute(
        "SELECT id, matched_transaction_id FROM receipts WHERE external_id = ?", (external_id,)
    ).fetchone()

    matched_tx_id = (
        existing["matched_transaction_id"]
        if existing and existing["matched_transaction_id"]
        else find_matching_transaction(
            conn, parsed["store"], parsed["receipt_date"], parsed["total_amount"]
        )
    )

    raw_json_str = json.dumps(raw_payload, ensure_ascii=False) if raw_payload is not None else None

    if existing:
        receipt_id = existing["id"]
        conn.execute(
            """
            UPDATE receipts
            SET store=?, store_name=?, receipt_date=?, receipt_time=?,
                total_amount=?, total_discount=?, payment_method=?,
                matched_transaction_id=COALESCE(matched_transaction_id, ?),
                raw_source=?, raw_json=COALESCE(?, raw_json)
            WHERE id=?
            """,
            (
                parsed["store"],
                parsed["store_name"],
                parsed["receipt_date"],
                parsed["receipt_time"],
                parsed["total_amount"],
                parsed["total_discount"],
                parsed["payment_method"],
                matched_tx_id,
                raw_source,
                raw_json_str,
                receipt_id,
            ),
        )
        conn.execute("DELETE FROM receipt_items WHERE receipt_id = ?", (receipt_id,))
        status = "updated"
    else:
        cur = conn.execute(
            """
            INSERT INTO receipts (
                store, external_id, store_name, receipt_date, receipt_time,
                total_amount, total_discount, payment_method, matched_transaction_id,
                raw_source, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                parsed["store"],
                external_id,
                parsed["store_name"],
                parsed["receipt_date"],
                parsed["receipt_time"],
                parsed["total_amount"],
                parsed["total_discount"],
                parsed["payment_method"],
                matched_tx_id,
                raw_source,
                raw_json_str,
            ),
        )
        receipt_id = cur.lastrowid
        status = "inserted"

    for item in parsed.get("items") or []:
        conn.execute(
            """
            INSERT INTO receipt_items (
                receipt_id, name, normalized_name, quantity, unit,
                unit_price, total_price, discount, product_category
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                receipt_id,
                item["name"],
                item["normalized_name"],
                item["quantity"],
                item["unit"],
                item["unit_price"],
                item["total_price"],
                item["discount"],
                item["product_category"],
            ),
        )

    return {
        "receipt_id": receipt_id,
        "status": status,
        "store": parsed["store"],
        "receipt_date": parsed["receipt_date"],
        "total_amount": parsed["total_amount"],
        "items_count": len(parsed.get("items") or []),
        "matched_transaction_id": matched_tx_id,
    }


def rematch_all_receipts(conn: sqlite3.Connection) -> int:
    rows = conn.execute(
        "SELECT id, store, receipt_date, total_amount FROM receipts WHERE matched_transaction_id IS NULL"
    ).fetchall()
    matched = 0
    for r in rows:
        tx_id = find_matching_transaction(conn, r["store"], r["receipt_date"], r["total_amount"])
        if tx_id is not None:
            conn.execute("UPDATE receipts SET matched_transaction_id = ? WHERE id = ?", (tx_id, r["id"]))
            matched += 1
    return matched
