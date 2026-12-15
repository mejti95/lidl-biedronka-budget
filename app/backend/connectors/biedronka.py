from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

import httpx

from database import APP_DIR, BUDGET_DATA_DIR, DB_PATH, db_session
from parsers.receipts import (
    parse_biedronka_json,
    parse_polish_receipt_pdf,
    rematch_all_receipts,
    save_receipt,
)

# Direct official Biedronka endpoints — NO third-party servers involved.
BIEDRONKA_PORTAL_URL = "https://moja.biedronka.pl"
BIEDRONKA_LOGIN_URL = "https://moja.biedronka.pl/oauth/login"
BIEDRONKA_AUTH_REALM = "https://konto.biedronka.pl/realms/loyalty/protocol/openid-connect/auth"
BIEDRONKA_API_BASE = "https://api.prod.biedronka.cloud"
BIEDRONKA_PROFILE_DIR = DB_PATH.parent / ".biedronka_profile"
CHROMIUM_BIN = "/usr/bin/chromium"
REMOTE_VNC_ENABLED = os.environ.get("REMOTE_VNC_ENABLED", "false").lower() in ("1", "true", "yes")
REMOTE_VNC_PORT = int(os.environ.get("REMOTE_VNC_PORT", "6080"))
REMOTE_VNC_DISPLAY = ":99"

DEFAULT_RECEIPTS_PATHS = [
    "/api/v1/receipts",
    "/api/v2/receipts",
    "/loyalty/api/v1/receipts",
    "/ereceipt/api/v1/receipts",
]


# In-memory state for the local visible Chromium login helper
class _BrowserSessionState:
    def __init__(self) -> None:
        self.state: str = "idle"  # idle | launching | waiting_login | logged_in | syncing | done | error
        self.message: str = ""
        self.receipts_captured: int = 0
        self.matched_to_card: int = 0
        self.last_url: str = ""
        self.vnc_ready: bool = False
        self.task: Optional[asyncio.Task] = None
        self.stop_event: Optional[asyncio.Event] = None
        self.scan_event: Optional[asyncio.Event] = None
        self.action_queue: Optional[asyncio.Queue] = None

    def to_dict(self) -> dict:
        active = self.task is not None and not self.task.done()
        return {
            "state": self.state,
            "message": self.message,
            "receipts_captured": self.receipts_captured,
            "matched_to_card": self.matched_to_card,
            "last_url": self.last_url,
            "active": active,
            "remote_vnc": REMOTE_VNC_ENABLED,
            "vnc_ready": self.vnc_ready and active,
            "vnc_port": REMOTE_VNC_PORT,
        }


browser_state = _BrowserSessionState()


def _load_config(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT config_json FROM connector_configs WHERE provider = 'biedronka'"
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
        VALUES ('biedronka', ?, datetime('now'))
        ON CONFLICT(provider) DO UPDATE SET
            config_json = excluded.config_json,
            updated_at = datetime('now')
        """,
        (json.dumps(cfg, ensure_ascii=False),),
    )


def _merge_cookies(existing_cookie: str, response: httpx.Response) -> str:
    """Merge any Set-Cookie updates from moja.biedronka.pl into the stored Cookie header."""
    jar: dict[str, str] = {}
    for part in existing_cookie.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip()
            if k:
                jar[k] = v.strip()
    changed = False
    for k, v in response.cookies.items():
        if v and jar.get(k) != v:
            jar[k] = v
            changed = True
    if not changed:
        return existing_cookie
    return "; ".join(f"{k}={v}" for k, v in jar.items())


def get_status(conn: sqlite3.Connection) -> dict:
    cfg = _load_config(conn)
    has_cookie = bool(cfg.get("cookie") or cfg.get("bearer_token"))
    saved_user = str(cfg.get("saved_username") or "")
    return {
        "provider": "biedronka",
        "connected": has_cookie or BIEDRONKA_PROFILE_DIR.exists(),
        "has_cookie": has_cookie,
        "has_browser_profile": BIEDRONKA_PROFILE_DIR.exists(),
        "has_saved_credentials": bool(saved_user and cfg.get("saved_password")),
        "saved_username": saved_user,
        "session_expired": bool(cfg.get("session_expired", False)),
        "last_keepalive": cfg.get("last_keepalive"),
        "keepalive_error": cfg.get("keepalive_error"),
        "custom_endpoint": cfg.get("receipts_url") or "",
        "last_sync": cfg.get("last_sync"),
        "endpoints": [BIEDRONKA_PORTAL_URL, BIEDRONKA_AUTH_REALM, BIEDRONKA_API_BASE],
        "browser": browser_state.to_dict(),
    }


def save_credentials(conn: sqlite3.Connection, username: str, password: str) -> dict:
    """Optionally store Biedronka login credentials locally in SQLite (never returned in plaintext)."""
    cfg = _load_config(conn)
    cfg["saved_username"] = username.strip()
    cfg["saved_password"] = password
    _save_config(conn, cfg)
    return get_status(conn)


def clear_credentials(conn: sqlite3.Connection) -> dict:
    cfg = _load_config(conn)
    cfg.pop("saved_username", None)
    cfg.pop("saved_password", None)
    _save_config(conn, cfg)
    return get_status(conn)


def disconnect(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM connector_configs WHERE provider = 'biedronka'")


def save_session_config(
    conn: sqlite3.Connection,
    bearer_token: Optional[str] = None,
    cookie: Optional[str] = None,
    receipts_url: Optional[str] = None,
) -> dict:
    cfg = _load_config(conn)
    if bearer_token is not None:
        tok = bearer_token.strip()
        if tok.lower().startswith("bearer "):
            tok = tok[7:].strip()
        cfg["bearer_token"] = tok
    if cookie is not None:
        cfg["cookie"] = cookie.strip()
        cfg["session_expired"] = False
        cfg["keepalive_error"] = None
    if receipts_url is not None:
        cfg["receipts_url"] = receipts_url.strip()
    _save_config(conn, cfg)
    return get_status(conn)


async def keepalive_ping(conn: sqlite3.Connection) -> dict:
    """
    Lightweight keep-alive ping to moja.biedronka.pl/panel/paragons to keep PHPSESSID alive,
    rotate any Set-Cookie headers, and detect if the session has expired.
    """
    cfg = _load_config(conn)
    cookie = cfg.get("cookie")
    if not cookie:
        return {"skipped": "no_cookie", "session_expired": False}

    headers = {
        "Cookie": cookie,
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
        "Referer": "https://moja.biedronka.pl/panel/paragons",
    }
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            r = await client.get(f"{BIEDRONKA_PORTAL_URL}/panel/paragons", headers=headers)
            # Check redirect to login / konto.biedronka.pl
            loc = (r.headers.get("location") or "").lower()
            if r.status_code in (301, 302, 303, 307, 308) and ("login" in loc or "konto.biedronka" in loc or "oauth" in loc):
                cfg["session_expired"] = True
                cfg["last_keepalive"] = now_str
                cfg["keepalive_error"] = "Sesja Moja Biedronka wygasła (przekierowanie na logowanie)."
                _save_config(conn, cfg)
                return {"alive": False, "session_expired": True, "checked_at": now_str}
            if r.status_code in (401, 403):
                cfg["session_expired"] = True
                cfg["last_keepalive"] = now_str
                cfg["keepalive_error"] = f"Sesja odrzucona (HTTP {r.status_code})."
                _save_config(conn, cfg)
                return {"alive": False, "session_expired": True, "checked_at": now_str}
            if r.status_code == 200:
                new_cookie = _merge_cookies(cookie, r)
                cfg["cookie"] = new_cookie
                cfg["session_expired"] = False
                cfg["last_keepalive"] = now_str
                cfg["keepalive_error"] = None
                _save_config(conn, cfg)
                return {"alive": True, "session_expired": False, "checked_at": now_str, "cookie_rotated": new_cookie != cookie}
            # Unexpected status (e.g. temporary 5xx) — do not mark expired yet, just record
            cfg["last_keepalive"] = now_str
            cfg["keepalive_error"] = f"Tymczasowy błąd serwera Biedronki (HTTP {r.status_code})"
            _save_config(conn, cfg)
            return {"alive": None, "status_code": r.status_code, "checked_at": now_str}
    except Exception as exc:
        cfg["last_keepalive"] = now_str
        cfg["keepalive_error"] = f"Błąd połączenia keep-alive: {exc}"
        _save_config(conn, cfg)
        return {"alive": None, "error": str(exc), "checked_at": now_str}


def _ingest_receipt_bytes(filename: str, content: bytes, raw_source: str = "biedronka_browser") -> Optional[dict]:
    """Parse downloaded PDF or JSON e-paragon bytes and save to SQLite + paragony/ folder."""
    paragony_dir = BUDGET_DATA_DIR / "paragony"
    paragony_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^\w.\-]+", "_", filename)
    if safe_name:
        dest = paragony_dir / safe_name
        if not dest.exists():
            dest.write_bytes(content)

    low_name = filename.lower()
    saved = None
    with db_session() as conn:
        if low_name.endswith(".pdf") or content[:4] == b"%PDF":
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                tf.write(content)
                tmp_path = Path(tf.name)
            try:
                parsed = parse_polish_receipt_pdf(tmp_path, store_hint="biedronka")
                if parsed["total_amount"] > 0 or parsed["items"]:
                    saved = save_receipt(conn, parsed, raw_source=raw_source)
            finally:
                tmp_path.unlink(missing_ok=True)
        elif low_name.endswith(".json") or content.lstrip()[:1] in (b"{", b"["):
            data = json.loads(content.decode("utf-8", errors="replace"))
            records = data if isinstance(data, list) else [data]
            for rec in records:
                if isinstance(rec, dict):
                    parsed = parse_biedronka_json(rec)
                    if parsed["total_amount"] > 0 or parsed["items"]:
                        saved = save_receipt(conn, parsed, raw_source=raw_source, raw_payload=rec)
        if saved:
            rematch_all_receipts(conn)
    return saved


def _looks_like_receipt_payload(obj: Any) -> list[dict]:
    """Detect if an intercepted JSON API response from moja.biedronka.pl contains e-receipts."""
    candidates: list[dict] = []
    if isinstance(obj, dict):
        # Single receipt?
        keys_low = {str(k).lower() for k in obj.keys()}
        if ({"items", "totalamount"} <= keys_low) or ({"products", "total"} <= keys_low) or (
            {"header", "body"} <= keys_low and ("paragon" in json.dumps(obj).lower() or "biedronka" in json.dumps(obj).lower())
        ):
            return [obj]
        # List inside wrapper?
        for k in ("receipts", "items", "transactions", "documents", "content", "data", "paragony"):
            v = obj.get(k)
            if isinstance(v, list) and v and isinstance(v[0], dict):
                sample_keys = {str(sk).lower() for sk in v[0].keys()}
                if sample_keys & {"totalamount", "receiptid", "transactiondate", "paragonid", "products", "items"}:
                    candidates.extend([x for x in v if isinstance(x, dict)])
    elif isinstance(obj, list) and obj and isinstance(obj[0], dict):
        sample_keys = {str(sk).lower() for sk in obj[0].keys()}
        if sample_keys & {"totalamount", "receiptid", "transactiondate", "paragonid", "products", "items"}:
            candidates.extend([x for x in obj if isinstance(x, dict)])
    return candidates


async def _scan_open_biedronka_page(page: Any, context: Any) -> int:
    """Inspect links/buttons on the currently open logged-in moja.biedronka.pl page and download e-paragon files."""
    imported_now = 0
    try:
        hrefs: list[str] = await page.evaluate(
            """() => Array.from(document.querySelectorAll('a[href]'))
                .map(a => a.href)
                .filter(h => /paragon|receipt|pdf|json|pobierz|download|dokument/i.test(h))"""
        )
    except Exception:
        hrefs = []

    seen: set[str] = set()
    for href in hrefs[:40]:
        if href in seen or href.startswith("javascript:") or href.startswith("#"):
            continue
        seen.add(href)
        try:
            resp = await context.request.get(href, timeout=15000)
            if resp.status != 200:
                continue
            ctype = (resp.headers.get("content-type") or "").lower()
            body = await resp.body()
            if "pdf" in ctype or body[:4] == b"%PDF":
                fname = f"biedronka_{abs(hash(href)) % 10**9}.pdf"
                res = _ingest_receipt_bytes(fname, body)
                if res:
                    imported_now += 1
                    browser_state.receipts_captured += 1
                    if res.get("matched_transaction_id"):
                        browser_state.matched_to_card += 1
            elif "json" in ctype:
                try:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    recs = _looks_like_receipt_payload(data)
                    for rec in recs:
                        with db_session() as conn:
                            parsed = parse_biedronka_json(rec)
                            res = save_receipt(conn, parsed, raw_source="biedronka_browser", raw_payload=rec)
                            imported_now += 1
                            browser_state.receipts_captured += 1
                            if res.get("matched_transaction_id"):
                                browser_state.matched_to_card += 1
                except Exception:
                    pass
        except Exception:
            continue
    return imported_now


def _start_vnc_stack() -> list[subprocess.Popen]:
    """Start on-demand Xvfb + x11vnc + websockify/noVNC for remote browser login inside Docker."""
    procs: list[subprocess.Popen] = []
    # Clean stale X lock if container restarted mid-session
    for stale in ("/tmp/.X99-lock", "/tmp/.X11-unix/X99"):
        try:
            Path(stale).unlink(missing_ok=True)
        except Exception:
            pass

    xvfb = subprocess.Popen(
        ["Xvfb", REMOTE_VNC_DISPLAY, "-screen", "0", "1180x820x24", "-ac", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    procs.append(xvfb)
    time.sleep(0.6)

    x11vnc = subprocess.Popen(
        [
            "x11vnc",
            "-display", REMOTE_VNC_DISPLAY,
            "-nopw",
            "-forever",
            "-shared",
            "-rfbport", "5900",
            "-listen", "127.0.0.1",
            "-quiet",
            "-noxdamage",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    procs.append(x11vnc)
    time.sleep(0.4)

    websockify = subprocess.Popen(
        [
            "websockify",
            "--web", "/usr/share/novnc",
            f"0.0.0.0:{REMOTE_VNC_PORT}",
            "127.0.0.1:5900",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    procs.append(websockify)
    time.sleep(0.4)
    return procs


def _stop_vnc_stack(procs: list[subprocess.Popen]) -> None:
    for proc in reversed(procs):
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


async def _run_biedronka_browser() -> None:
    from playwright.async_api import async_playwright

    browser_state.state = "launching"
    browser_state.message = (
        "Uruchamiam zdalne okno Chromium na Raspberry Pi..."
        if REMOTE_VNC_ENABLED
        else "Uruchamiam widoczne okno Chromium na moja.biedronka.pl..."
    )
    browser_state.receipts_captured = 0
    browser_state.matched_to_card = 0
    browser_state.vnc_ready = False

    stop_event = asyncio.Event()
    scan_event = asyncio.Event()
    action_queue: asyncio.Queue = asyncio.Queue()
    browser_state.stop_event = stop_event
    browser_state.scan_event = scan_event
    browser_state.action_queue = action_queue

    # Check if user opted to save local credentials for automatic prefill
    saved_u = ""
    saved_p = ""
    with db_session() as conn:
        cfg0 = _load_config(conn)
        saved_u = str(cfg0.get("saved_username") or "")
        saved_p = str(cfg0.get("saved_password") or "")

    BIEDRONKA_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    exec_path = CHROMIUM_BIN if Path(CHROMIUM_BIN).exists() else None
    vnc_procs: list[subprocess.Popen] = []

    try:
        launch_env = dict(os.environ)
        chromium_args = ["--disable-blink-features=AutomationControlled"]
        context_kwargs: dict[str, Any] = {
            "user_data_dir": str(BIEDRONKA_PROFILE_DIR),
            "executable_path": exec_path,
            "headless": False,
            "accept_downloads": True,
        }

        if REMOTE_VNC_ENABLED:
            vnc_procs = await asyncio.to_thread(_start_vnc_stack)
            launch_env["DISPLAY"] = REMOTE_VNC_DISPLAY
            chromium_args.extend(
                [
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--window-position=0,0",
                    "--window-size=1180,820",
                    "--start-maximized",
                ]
            )
            context_kwargs["viewport"] = {"width": 1180, "height": 820}
            context_kwargs["env"] = launch_env
            browser_state.vnc_ready = True
        else:
            context_kwargs["no_viewport"] = True

        context_kwargs["args"] = chromium_args

        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(**context_kwargs)
            page = context.pages[0] if context.pages else await context.new_page()

            async def handle_download(download: Any) -> None:
                try:
                    suggested = download.suggested_filename or f"biedronka_{int(time.time())}.pdf"
                    tmp_file = Path(tempfile.gettempdir()) / f"bied_{int(time.time())}_{suggested}"
                    await download.save_as(str(tmp_file))
                    data = tmp_file.read_bytes()
                    tmp_file.unlink(missing_ok=True)
                    res = _ingest_receipt_bytes(suggested, data)
                    if res:
                        browser_state.receipts_captured += 1
                        if res.get("matched_transaction_id"):
                            browser_state.matched_to_card += 1
                        browser_state.message = (
                            f"Zaimportowano e-paragon ({suggested})! "
                            f"Łącznie przechwycono: {browser_state.receipts_captured} (sparowano: {browser_state.matched_to_card})."
                        )
                except Exception as exc:
                    browser_state.message = f"Błąd odczytu pobranego pliku: {exc}"

            async def handle_response(response: Any) -> None:
                try:
                    url = response.url
                    if "biedronka" not in url.lower() or response.status != 200:
                        return
                    ctype = (response.headers.get("content-type") or "").lower()
                    if "pdf" in ctype:
                        body = await response.body()
                        if body[:4] == b"%PDF":
                            fname = f"biedronka_xhr_{abs(hash(url)) % 10**9}.pdf"
                            res = _ingest_receipt_bytes(fname, body)
                            if res:
                                browser_state.receipts_captured += 1
                                if res.get("matched_transaction_id"):
                                    browser_state.matched_to_card += 1
                    elif "json" in ctype and any(
                        kw in url.lower() for kw in ("paragon", "receipt", "transaction", "history", "zakup", "ticket")
                    ):
                        body = await response.body()
                        data = json.loads(body.decode("utf-8", errors="replace"))
                        recs = _looks_like_receipt_payload(data)
                        if recs:
                            with db_session() as conn:
                                for rec in recs:
                                    parsed = parse_biedronka_json(rec)
                                    if parsed["total_amount"] > 0 or parsed["items"]:
                                        res = save_receipt(
                                            conn, parsed, raw_source="biedronka_browser", raw_payload=rec
                                        )
                                        browser_state.receipts_captured += 1
                                        if res.get("matched_transaction_id"):
                                            browser_state.matched_to_card += 1
                                rematch_all_receipts(conn)
                except Exception:
                    pass

            context.on("page", lambda new_p: (
                new_p.on("download", lambda d: asyncio.create_task(handle_download(d))),
                new_p.on("response", lambda r: asyncio.create_task(handle_response(r))),
            ))
            page.on("download", lambda d: asyncio.create_task(handle_download(d)))
            page.on("response", lambda r: asyncio.create_task(handle_response(r)))

            browser_state.state = "waiting_login"
            browser_state.message = (
                "Zaloguj się na swoje konto Moja Biedronka w poniższym oknie (przejdź weryfikację i kod SMS). "
                "Gdy logowanie się uda, aplikacja sama pobierze sesję, zsynchronizuje paragony i zamknie okno!"
            )

            await page.goto(BIEDRONKA_LOGIN_URL, wait_until="domcontentloaded", timeout=30000)

            async def _fill_fields(active_p: Any, username: str, password: str) -> str:
                filled = []
                if username:
                    for sel in ("#username", "input[name='username']", "input[type='email']", "input[type='tel']", "input[type='text']"):
                        loc = active_p.locator(sel).first
                        if await loc.count() > 0 and await loc.is_visible():
                            await loc.fill(username)
                            filled.append("login")
                            break
                if password:
                    for sel in ("#password", "input[name='password']", "input[type='password']"):
                        loc = active_p.locator(sel).first
                        if await loc.count() > 0 and await loc.is_visible():
                            await loc.fill(password)
                            filled.append("hasło")
                            break
                return ", ".join(filled)

            started_at = time.time()
            logged_in_recorded = False
            auto_filled_user = False
            auto_filled_pass = False
            while not stop_event.is_set():
                # Auto-timeout after 10 minutes so Raspberry Pi never wastes RAM if forgotten open
                if time.time() - started_at > 600:
                    browser_state.message = "Upłynął limit czasu (10 min) — zamykam zdalne okno logowania."
                    break
                if not context.pages:
                    break
                try:
                    active_page = context.pages[-1]
                    cur_url = active_page.url
                    browser_state.last_url = cur_url

                    # Auto-prefill saved credentials when login/password inputs appear on konto.biedronka.pl
                    if "konto.biedronka.pl" in cur_url:
                        if saved_u and not auto_filled_user:
                            u_loc = active_page.locator("#username, input[name='username']").first
                            if await u_loc.count() > 0 and await u_loc.is_visible():
                                cur_v = await u_loc.input_value()
                                if not cur_v:
                                    await u_loc.fill(saved_u)
                                auto_filled_user = True
                        if saved_p and not auto_filled_pass:
                            p_loc = active_page.locator("#password, input[name='password'], input[type='password']").first
                            if await p_loc.count() > 0 and await p_loc.is_visible():
                                cur_v = await p_loc.input_value()
                                if not cur_v:
                                    await p_loc.fill(saved_p)
                                auto_filled_pass = True

                    # Process user-triggered fill / type actions from the web UI bar
                    while not action_queue.empty():
                        act = action_queue.get_nowait()
                        kind = act.get("kind")
                        if kind == "fill_credentials":
                            u_val = act.get("username") or saved_u
                            p_val = act.get("password") or saved_p
                            if act.get("remember") and u_val and p_val:
                                saved_u, saved_p = u_val, p_val
                            what = await _fill_fields(active_page, u_val, p_val)
                            if what:
                                browser_state.message = f"Wpisano w formularzu Biedronki: {what}."
                            else:
                                browser_state.message = "Nie znaleziono widocznego pola loginu/hasła na bieżącym ekranie."
                        elif kind == "type_text":
                            txt = str(act.get("text") or "")
                            if txt:
                                await active_page.keyboard.type(txt, delay=15)
                                browser_state.message = "Wysłano tekst do aktywnego pola w oknie Biedronki."

                    is_portal = (
                        cur_url.startswith("https://moja.biedronka.pl")
                        and "/oauth/" not in cur_url
                        and "konto.biedronka.pl" not in cur_url
                    )
                    if is_portal and not logged_in_recorded:
                        cookies = await context.cookies(["https://moja.biedronka.pl"])
                        cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
                        has_session = any(
                            c["name"].lower() in ("phpsessid", "rememberme", "session") or "auth" in c["name"].lower()
                            for c in cookies
                        )
                        if has_session and cur_url.rstrip("/") != "https://moja.biedronka.pl":
                            logged_in_recorded = True
                            with db_session() as conn:
                                cfg = _load_config(conn)
                                cfg["cookie"] = cookie_header
                                cfg["session_expired"] = False
                                cfg["keepalive_error"] = None
                                cfg["last_keepalive"] = time.strftime("%Y-%m-%d %H:%M:%S")
                                cfg["last_sync"] = time.strftime("%Y-%m-%d %H:%M:%S")
                                _save_config(conn, cfg)
                            browser_state.state = "syncing"
                            browser_state.message = (
                                "Zalogowano do Moja Biedronka! Zapisano świeżą sesję i synchronizuję e-paragony..."
                            )
                            try:
                                with db_session() as conn:
                                    sres = await sync_receipts(conn)
                                browser_state.receipts_captured += sres.get("inserted", 0) + sres.get("updated", 0)
                                browser_state.matched_to_card += sres.get("matched_to_card", 0)
                                browser_state.state = "done"
                                browser_state.message = (
                                    f"Sesja odświeżona i zsynchronizowana! E-paragonów pobranych: {sres.get('eparagons_fetched', 0)}, "
                                    f"nowych: {sres.get('inserted', 0)}, sparowanych z kartą: {sres.get('matched_to_card', 0)}."
                                )
                                if REMOTE_VNC_ENABLED:
                                    # Automatically close remote browser to free Pi RAM right away!
                                    break
                            except Exception as exc:
                                browser_state.state = "logged_in"
                                browser_state.message = f"Zalogowano (błąd auto-sync: {exc}). Kliknij Synchronizuj Biedronkę."

                    if scan_event.is_set():
                        scan_event.clear()
                        browser_state.state = "syncing"
                        browser_state.message = "Synchronizuję e-paragony z Twojej zalogowanej sesji Moja Biedronka..."
                        cookies = await context.cookies(["https://moja.biedronka.pl"])
                        cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
                        with db_session() as conn:
                            cfg = _load_config(conn)
                            if cookie_header:
                                cfg["cookie"] = cookie_header
                                cfg["session_expired"] = False
                                cfg["keepalive_error"] = None
                                _save_config(conn, cfg)
                            sres = await sync_receipts(conn)
                        browser_state.receipts_captured += sres.get("inserted", 0) + sres.get("updated", 0)
                        browser_state.matched_to_card += sres.get("matched_to_card", 0)
                        browser_state.state = "logged_in"
                        browser_state.message = (
                            f"Gotowe! Pobrano {sres.get('eparagons_fetched', 0)} e-paragonów JSON "
                            f"(nowych: {sres.get('inserted', 0)}, sparowano z kartą: {sres.get('matched_to_card', 0)})."
                        )
                except Exception:
                    break

                await asyncio.sleep(0.8)

            try:
                await context.close()
            except Exception:
                pass

        if browser_state.state not in ("done", "error"):
            browser_state.state = "done"
            browser_state.message = "Zamknięto zdalne okno logowania Moja Biedronka."
    except Exception as exc:
        browser_state.state = "error"
        browser_state.message = f"Błąd uruchamiania okna Chromium: {exc}"
    finally:
        browser_state.vnc_ready = False
        if vnc_procs:
            await asyncio.to_thread(_stop_vnc_stack, vnc_procs)


async def launch_browser_login() -> dict:
    try:
        import playwright  # noqa: F401
    except ImportError:
        raise ValueError(
            "Okno Chromium działa tylko na komputerze z ekranem. Na serwerze / Raspberry Pi zaloguj się na moja.biedronka.pl na swoim komputerze i wklej ciasteczko (Cookie) w sekcji „Odśwież sesję na Raspberry Pi”."
        )
    if browser_state.task is not None and not browser_state.task.done():
        return browser_state.to_dict()
    browser_state.task = asyncio.create_task(_run_biedronka_browser())
    await asyncio.sleep(0.3)
    return browser_state.to_dict()


async def trigger_browser_scan() -> dict:
    if browser_state.task is None or browser_state.task.done():
        raise ValueError("Okno przeglądarki Moja Biedronka nie jest uruchomione.")
    if browser_state.scan_event:
        browser_state.scan_event.set()
    return browser_state.to_dict()


async def fill_browser_credentials(
    conn: sqlite3.Connection,
    username: str = "",
    password: str = "",
    remember: bool = False,
) -> dict:
    if remember and username.strip() and password:
        save_credentials(conn, username.strip(), password)
    if browser_state.task is None or browser_state.task.done() or browser_state.action_queue is None:
        return {"queued": False, "saved": bool(remember and username.strip() and password)}
    await browser_state.action_queue.put(
        {
            "kind": "fill_credentials",
            "username": username.strip(),
            "password": password,
            "remember": remember,
        }
    )
    return {"queued": True, "saved": bool(remember and username.strip() and password)}


async def type_browser_text(text: str) -> dict:
    if browser_state.task is None or browser_state.task.done() or browser_state.action_queue is None:
        raise ValueError("Zdalne okno logowania nie jest uruchomione.")
    await browser_state.action_queue.put({"kind": "type_text", "text": text})
    return {"queued": True}


async def close_browser_login() -> dict:
    if browser_state.stop_event:
        browser_state.stop_event.set()
    await asyncio.sleep(0.3)
    return browser_state.to_dict()


async def sync_receipts(
    conn: sqlite3.Connection,
    begin_date: Optional[str] = None,
    end_date: Optional[str] = None,
    max_pages: int = 6,
) -> dict:
    """
    Directly fetch Biedronka receipts & full JPK e-paragon JSON files from moja.biedronka.pl
    using the locally saved browser session cookie.
    """
    from datetime import datetime, timedelta

    cfg = _load_config(conn)
    cookie = cfg.get("cookie")
    if not cookie:
        raise ValueError(
            "Brak aktywnej sesji Moja Biedronka. Kliknij „Otwórz okno logowania Moja Biedronka” i zaloguj się na swoje konto."
        )

    now = datetime.now()
    end_d = end_date or now.strftime("%Y-%m-%d")
    begin_d = begin_date or (now - timedelta(days=190)).strftime("%Y-%m-%d")

    headers = {
        "Cookie": cookie,
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
        "Referer": "https://moja.biedronka.pl/panel/paragons",
        "Origin": "https://moja.biedronka.pl",
    }

    existing_with_items = {
        r["external_id"]
        for r in conn.execute(
            """
            SELECT DISTINCT r.external_id
            FROM receipts r
            JOIN receipt_items ri ON ri.receipt_id = r.id
            WHERE r.store = 'biedronka' AND r.external_id IS NOT NULL
            """
        ).fetchall()
    }

    all_recs: list[dict] = []
    seen_ids: set[str] = set()

    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
        for page_num in range(1, max_pages + 1):
            r = await client.post(
                f"{BIEDRONKA_PORTAL_URL}/panel/ajax/paragons",
                data={
                    "page": str(page_num),
                    "begin_data": begin_d,
                    "end_data": end_d,
                    "order": "desc",
                    "short": "0",
                },
                headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
            )
            if r.status_code != 200:
                cfg["session_expired"] = True
                cfg["keepalive_error"] = f"HTTP {r.status_code} podczas synchronizacji"
                _save_config(conn, cfg)
                raise ValueError(
                    f"Sesja Moja Biedronka wygasła lub zwróciła HTTP {r.status_code}. Odśwież sesję w zakładce Lidl & Biedronka."
                )
            cookie = _merge_cookies(cookie, r)
            headers["Cookie"] = cookie
            try:
                payload = r.json()
            except Exception:
                cfg["session_expired"] = True
                cfg["keepalive_error"] = "Sesja wygasła (przekierowanie na stronę logowania)"
                _save_config(conn, cfg)
                raise ValueError(
                    "Sesja Moja Biedronka wygasła (przekierowanie na stronę logowania). Odśwież sesję w zakładce Lidl & Biedronka."
                )
            recs = payload.get("Receipts") if isinstance(payload, dict) else None
            if not recs:
                break
            new_on_page = 0
            for rec in recs:
                rid = str(rec.get("Id") or "")
                if rid and rid not in seen_ids:
                    seen_ids.add(rid)
                    all_recs.append(rec)
                    new_on_page += 1
            if new_on_page == 0 or len(recs) < 50:
                break

        inserted = 0
        updated = 0
        skipped = 0
        matched = 0
        eparagons_fetched = 0
        errors: list[str] = []

        for rec in all_recs:
            rid = str(rec.get("Id") or "")
            ext_id = f"biedronka:{rid}"
            if ext_id in existing_with_items:
                skipped += 1
                continue

            if rec.get("IsElectronicPrintoutRequested"):
                try:
                    rj = await client.get(
                        f"{BIEDRONKA_PORTAL_URL}/panel/download/json/{rid}",
                        headers=headers,
                    )
                    if rj.status_code == 200:
                        jdata = rj.json()
                        parsed = parse_biedronka_json(jdata, meta=rec)
                        res = save_receipt(conn, parsed, raw_source="biedronka_portal", raw_payload=jdata)
                        eparagons_fetched += 1
                        if res["status"] == "inserted":
                            inserted += 1
                        else:
                            updated += 1
                        if res["matched_transaction_id"]:
                            matched += 1
                        continue
                    else:
                        errors.append(f"{rid}: HTTP {rj.status_code}")
                except Exception as exc:
                    errors.append(f"{rid}: {exc}")

            # Non-e-paragon (paper receipt): still save transaction summary & match to card
            raw_dt = str(rec.get("DateTime") or "")
            parsed_summary = {
                "store": "biedronka",
                "external_id": ext_id,
                "store_name": f"Biedronka {rec.get('Store') or ''}".strip(),
                "receipt_date": raw_dt[:10] if len(raw_dt) >= 10 else end_d,
                "receipt_time": raw_dt[11:19] if len(raw_dt) >= 19 else None,
                "total_amount": round(float(rec.get("TotalValue") or 0.0), 2),
                "total_discount": round(abs(float(rec.get("Discount") or 0.0)), 2),
                "payment_method": "Karta",
                "items": [],
            }
            res = save_receipt(conn, parsed_summary, raw_source="biedronka_portal_summary", raw_payload=rec)
            if res["status"] == "inserted":
                inserted += 1
            else:
                updated += 1
            if res["matched_transaction_id"]:
                matched += 1

        matched += rematch_all_receipts(conn)

    cfg["cookie"] = cookie
    cfg["session_expired"] = False
    cfg["keepalive_error"] = None
    cfg["last_keepalive"] = time.strftime("%Y-%m-%d %H:%M:%S")
    cfg["last_sync"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _save_config(conn, cfg)

    return {
        "provider": "biedronka",
        "period": f"{begin_d}..{end_d}",
        "receipts_seen": len(all_recs),
        "eparagons_fetched": eparagons_fetched,
        "inserted": inserted,
        "updated": updated,
        "skipped_existing": skipped,
        "matched_to_card": matched,
        "errors": errors[:10],
    }
