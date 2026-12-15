from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sqlite3
import time
from typing import Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from parsers.receipts import parse_lidl_ticket_json, save_receipt

# Direct official Lidl endpoints — NO third-party servers involved.
LIDL_AUTH_URL = "https://accounts.lidl.com/connect/authorize"
LIDL_TOKEN_URL = "https://accounts.lidl.com/connect/token"
LIDL_TICKETS_BASE = "https://tickets.lidlplus.com/api"
LIDL_CLIENT_ID = "LidlPlusNativeClient"
LIDL_CLIENT_SECRET = "secret"
LIDL_BASIC_AUTH = base64.b64encode(f"{LIDL_CLIENT_ID}:{LIDL_CLIENT_SECRET}".encode("ascii")).decode("ascii")
LIDL_REDIRECT_URI = "com.lidlplus.app://callback"
LIDL_SCOPE = "openid profile offline_access lpprofile lpapis"

LIDL_HEADERS = {
    "App-Version": "16.45.0",
    "Operating-System": "Android",
    "App": "com.lidl.eci.lidl.plus",
    "Accept-Language": "pl",
    "Accept": "application/json",
}

LIDL_TOKEN_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded",
    "Authorization": f"Basic {LIDL_BASIC_AUTH}",
}


def _load_config(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT config_json FROM connector_configs WHERE provider = 'lidl'"
    ).fetchone()
    if not row:
        return {}
    try:
        return json.loads(row["config_json"])
    except json.JSONDecodeError:
        return {}


def _save_config(conn: sqlite3.Connection, cfg: dict) -> None:
    conn.execute(
        """
        INSERT INTO connector_configs (provider, config_json, updated_at)
        VALUES ('lidl', ?, datetime('now'))
        ON CONFLICT(provider) DO UPDATE SET
            config_json = excluded.config_json,
            updated_at = datetime('now')
        """,
        (json.dumps(cfg, ensure_ascii=False),),
    )


def get_status(conn: sqlite3.Connection) -> dict:
    cfg = _load_config(conn)
    has_refresh = bool(cfg.get("refresh_token"))
    has_access = bool(cfg.get("access_token"))
    return {
        "provider": "lidl",
        "connected": has_refresh or has_access,
        "session_expired": bool(cfg.get("session_expired", False)),
        "last_error": cfg.get("last_error"),
        "country": cfg.get("country", "PL"),
        "last_sync": cfg.get("last_sync"),
        "endpoints": [LIDL_AUTH_URL, LIDL_TOKEN_URL, LIDL_TICKETS_BASE],
        "has_pending_pkce": bool(cfg.get("pkce_verifier")),
    }


def disconnect(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM connector_configs WHERE provider = 'lidl'")


def start_pkce_auth(conn: sqlite3.Connection, country: str = "PL") -> dict:
    """
    Generate a local OAuth2 PKCE challenge and official accounts.lidl.com login URL.
    The user logs in directly on accounts.lidl.com in their own browser — never on any third-party site.
    """
    code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    state = secrets.token_urlsafe(16)

    cfg = _load_config(conn)
    cfg["pkce_verifier"] = code_verifier
    cfg["pkce_state"] = state
    cfg["country"] = country.upper()
    _save_config(conn, cfg)

    params = {
        "client_id": LIDL_CLIENT_ID,
        "redirect_uri": LIDL_REDIRECT_URI,
        "response_type": "code",
        "scope": LIDL_SCOPE,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
        "country_code": country.upper(),
        "language": f"{country.lower()}-{country.upper()}",
    }
    return {
        "auth_url": f"{LIDL_AUTH_URL}?{urlencode(params)}",
        "redirect_uri": LIDL_REDIRECT_URI,
        "country": country.upper(),
    }


async def complete_pkce_auth(conn: sqlite3.Connection, callback_url_or_code: str) -> dict:
    """Exchange the authorization code (from com.lidlplus.app://callback?code=...) directly with accounts.lidl.com."""
    cfg = _load_config(conn)
    verifier = cfg.get("pkce_verifier")
    if not verifier:
        raise ValueError("Brak aktywnej sesji PKCE — najpierw wygeneruj link logowania Lidl Plus.")

    raw = callback_url_or_code.strip()
    if "code=" in raw:
        parsed = urlparse(raw)
        qs = parse_qs(parsed.query)
        code = (qs.get("code") or [""])[0]
    else:
        code = raw

    if not code:
        raise ValueError("Nie znaleziono parametru 'code' w wklejonym adresie.")

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            LIDL_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": LIDL_REDIRECT_URI,
                "code_verifier": verifier,
            },
            headers=LIDL_TOKEN_HEADERS,
        )
    if resp.status_code != 200:
        raise ValueError(f"Lidl zwrócił błąd {resp.status_code}: {resp.text[:300]}")

    tok = resp.json()
    cfg["access_token"] = tok.get("access_token")
    cfg["refresh_token"] = tok.get("refresh_token") or cfg.get("refresh_token")
    cfg["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    cfg.pop("pkce_verifier", None)
    cfg.pop("pkce_state", None)
    _save_config(conn, cfg)
    return get_status(conn)


def save_manual_token(
    conn: sqlite3.Connection,
    refresh_token: Optional[str] = None,
    access_token: Optional[str] = None,
    country: str = "PL",
) -> dict:
    cfg = _load_config(conn)
    if refresh_token:
        cfg["refresh_token"] = refresh_token.strip()
    if access_token:
        cfg["access_token"] = access_token.strip()
        cfg["expires_at"] = time.time() + 1800
    cfg["country"] = country.upper()
    _save_config(conn, cfg)
    return get_status(conn)


async def _ensure_access_token(conn: sqlite3.Connection, client: httpx.AsyncClient) -> tuple[str, str]:
    cfg = _load_config(conn)
    country = cfg.get("country", "PL")
    access_token = cfg.get("access_token")
    expires_at = cfg.get("expires_at", 0)

    if access_token and time.time() < expires_at:
        return access_token, country

    refresh_token = cfg.get("refresh_token")
    if not refresh_token:
        if access_token:
            return access_token, country
        raise ValueError("Konto Lidl Plus nie jest połączone. Skonfiguruj połączenie w zakładce Paragony.")

    resp = await client.post(
        LIDL_TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
        headers=LIDL_TOKEN_HEADERS,
    )
    if resp.status_code != 200:
        cfg["session_expired"] = True
        cfg["last_error"] = f"Odświeżanie tokena nie powiodło się (HTTP {resp.status_code})"
        _save_config(conn, cfg)
        raise ValueError(f"Nie udało się odświeżyć tokena Lidl ({resp.status_code}): {resp.text[:250]}")

    tok = resp.json()
    cfg["access_token"] = tok["access_token"]
    if tok.get("refresh_token"):
        cfg["refresh_token"] = tok["refresh_token"]
    cfg["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    cfg["session_expired"] = False
    cfg["last_error"] = None
    _save_config(conn, cfg)
    return cfg["access_token"], country


async def sync_receipts(
    conn: sqlite3.Connection,
    max_pages: int = 5,
    since_date: Optional[str] = None,
) -> dict:
    """Fetch Lidl Plus receipts directly from tickets.lidlplus.com (v2/v3) and save/match them locally."""
    existing_with_items = {
        r["external_id"]
        for r in conn.execute(
            """
            SELECT DISTINCT r.external_id
            FROM receipts r
            JOIN receipt_items ri ON ri.receipt_id = r.id
            WHERE r.store = 'lidl' AND r.external_id IS NOT NULL
            """
        ).fetchall()
    }

    async with httpx.AsyncClient(timeout=25.0) as client:
        token, country = await _ensure_access_token(conn, client)
        headers = {**LIDL_HEADERS, "Authorization": f"Bearer {token}", "Accept-Language": country.lower()}

        fetched_ids: list[str] = []
        total_available: Optional[int] = None
        reached_cutoff = False
        for page in range(1, max_pages + 1):
            list_url = f"{LIDL_TICKETS_BASE}/v2/{country}/tickets?pageNumber={page}"
            r = await client.get(list_url, headers=headers)
            if r.status_code == 401:
                raise ValueError("Token Lidl Plus wygasł — odśwież połączenie.")
            if r.status_code != 200:
                raise ValueError(f"Błąd pobierania listy paragonów Lidl ({r.status_code}): {r.text[:250]}")
            payload = r.json()
            if isinstance(payload, dict):
                total_available = payload.get("totalCount", total_available)
                records = payload.get("tickets") or payload.get("records") or []
            else:
                records = payload or []
            if not records:
                break
            for rec in records:
                tid = rec.get("id")
                rdate = str(rec.get("date") or "")[:10]
                if since_date and rdate and rdate < since_date:
                    reached_cutoff = True
                    continue
                if tid:
                    fetched_ids.append(str(tid))
            if reached_cutoff or len(records) < 25:
                break

        inserted = 0
        updated = 0
        skipped = 0
        matched = 0
        errors: list[str] = []

        for tid in fetched_ids:
            if f"lidl:{tid}" in existing_with_items:
                skipped += 1
                continue

            detail_json = None
            last_status = None
            for api_ver in ("v3", "v2", "v1"):
                detail_url = f"{LIDL_TICKETS_BASE}/{api_ver}/{country}/tickets/{tid}"
                dr = await client.get(detail_url, headers=headers)
                last_status = dr.status_code
                if dr.status_code == 200:
                    detail_json = dr.json()
                    break
            if detail_json is None:
                errors.append(f"{tid}: HTTP {last_status}")
                continue
            parsed = parse_lidl_ticket_json(detail_json)
            res = save_receipt(conn, parsed, raw_source="lidl_api", raw_payload=detail_json)
            if res["status"] == "inserted":
                inserted += 1
            else:
                updated += 1
            if res["matched_transaction_id"]:
                matched += 1

    cfg = _load_config(conn)
    cfg["last_sync"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _save_config(conn, cfg)

    return {
        "provider": "lidl",
        "since_date": since_date,
        "total_available": total_available,
        "tickets_seen": len(fetched_ids),
        "inserted": inserted,
        "updated": updated,
        "skipped_existing": skipped,
        "matched_to_card": matched,
        "errors": errors[:10],
    }
