from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from datetime import datetime, time as datetime_time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
from urllib.parse import urlencode, urlparse

import requests
from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, session, url_for
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.utils import secure_filename

if __package__:
    from .main import (
        FREIE_PRESSE_LOGIN_URL,
        FREIE_PRESSE_PROFILE_DIR,
        LVZ_LOGIN_URL,
        LVZ_PROFILE_DIR,
        RADIO_DRESDEN_LOGIN_URL,
        RADIO_DRESDEN_PROFILE_DIR,
        SAECHSISCHE_LOGIN_URL,
        SAECHSISCHE_PROFILE_DIR,
        SOURCE_LOGO_SUFFIXES,
        freie_presse_storage_state_path,
        has_persistent_profile_state,
        has_freie_presse_auth_state,
        has_lvz_auth_state,
        has_radio_dresden_auth_state,
        has_saechsische_auth_state,
        lvz_storage_state_path,
        PDF_FONT_FAMILIES,
        PDF_LAYOUTS,
        PdfLayout,
        SectionPlanEntry,
        core_build_pressespiegel,
        acquire_source_profile_lock,
        layout_to_dict,
        launch_persistent_source_context,
        load_custom_layout_config,
        normalize_hex_color,
        normalize_url,
        prepare_section_groups,
        prepare_urls,
        radio_dresden_storage_state_path,
        register_custom_pdf_font,
        release_source_profile_lock,
        saechsische_storage_state_path,
        save_custom_layout_config,
        validate_background_image,
        validate_cover_image,
        validate_main_logo,
    )
else:  # Keep the historic `web_app:app` WSGI target working for existing hosts.
    from main import (
        FREIE_PRESSE_LOGIN_URL,
        FREIE_PRESSE_PROFILE_DIR,
        LVZ_LOGIN_URL,
        LVZ_PROFILE_DIR,
        RADIO_DRESDEN_LOGIN_URL,
        RADIO_DRESDEN_PROFILE_DIR,
        SAECHSISCHE_LOGIN_URL,
        SAECHSISCHE_PROFILE_DIR,
        SOURCE_LOGO_SUFFIXES,
        freie_presse_storage_state_path,
        has_persistent_profile_state,
        has_freie_presse_auth_state,
        has_lvz_auth_state,
        has_radio_dresden_auth_state,
        has_saechsische_auth_state,
        lvz_storage_state_path,
        PDF_FONT_FAMILIES,
        PDF_LAYOUTS,
        PdfLayout,
        SectionPlanEntry,
        core_build_pressespiegel,
        acquire_source_profile_lock,
        layout_to_dict,
        launch_persistent_source_context,
        load_custom_layout_config,
        normalize_hex_color,
        normalize_url,
        prepare_section_groups,
        prepare_urls,
        radio_dresden_storage_state_path,
        register_custom_pdf_font,
        release_source_profile_lock,
        saechsische_storage_state_path,
        save_custom_layout_config,
        validate_background_image,
        validate_cover_image,
        validate_main_logo,
    )


BASE_DIR = Path(__file__).resolve().parent
SPORTWERK_DIR = BASE_DIR.parent
TRELLO_DIR = SPORTWERK_DIR / "Trello"
PARTICIPATION_DIR = SPORTWERK_DIR / "Teilnahmebedingungen"
TEMPLATE_DIR = SPORTWERK_DIR / "templates"
STATIC_DIR = SPORTWERK_DIR / "static"
FAVICON_PATH = STATIC_DIR / "favicon.png"
INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_DIR = INSTANCE_DIR / "uploads"
OUTPUT_DIR = INSTANCE_DIR / "outputs"
PARTICIPATION_OUTPUT_DIR = INSTANCE_DIR / "teilnahmebedingungen"
JOB_STATE_DIR = INSTANCE_DIR / "job-state"
SAVED_PRESSESPIEGEL_PATH = INSTANCE_DIR / "pressespiegel_saved.json"
ALLOWED_UPLOAD_KINDS = {"background", "cover", "logo", "font"}


def load_env_file(path: Path = SPORTWERK_DIR / ".env") -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and not os.environ.get(key):
            os.environ[key] = value


load_env_file()
load_env_file(SPORTWERK_DIR / ".env.local")
# In the monorepo, local app credentials may be kept in the repository-root
# .env.local alongside the GateKeeper configuration. Load it last so app-local
# files and already-exported service variables retain precedence.
load_env_file(SPORTWERK_DIR.parents[1] / ".env.local")

app = Flask(
    __name__,
    template_folder=str(TEMPLATE_DIR),
    static_folder=str(STATIC_DIR),
    static_url_path="/assets",
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PREFERRED_URL_SCHEME"] = (
    "https" if os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", "").startswith("https://") else "http"
)


def get_app_version() -> str:
    configured_version = os.environ.get("SPORTWERK_APP_VERSION")
    if configured_version:
        return configured_version

    try:
        commit_result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=SPORTWERK_DIR,
            check=True,
            capture_output=True,
            text=True,
        )
        commit = commit_result.stdout.strip() or "local"
        dirty_result = subprocess.run(
            ["git", "status", "--short"],
            cwd=SPORTWERK_DIR,
            check=True,
            capture_output=True,
            text=True,
        )
        return f"{commit}-dirty" if dirty_result.stdout.strip() else commit
    except Exception:
        return "local"


@app.context_processor
def inject_app_version() -> dict[str, str]:
    return {"app_version": get_app_version()}


@app.get("/favicon.png")
def favicon():
    if not FAVICON_PATH.exists():
        return "", 404
    return send_file(FAVICON_PATH, mimetype="image/x-icon", max_age=60 * 60 * 24)


JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
SAVED_PRESSESPIEGEL_LOCK = threading.Lock()
FREIE_PRESSE_AUTH_LOCK = threading.Lock()
FREIE_PRESSE_REMOTE_LOCK = threading.Lock()
FREIE_PRESSE_REMOTE: dict[str, Any] = {
    "loop": None,
    "context": None,
    "profile_lock": None,
    "action_lock": None,
    "finish": threading.Event(),
}
REMOTE_AUTH_LOCKS: dict[str, threading.Lock] = {
    source: threading.Lock()
    for source in ("saechsische", "lvz", "radiodresden")
}
REMOTE_AUTH_LOCKS["freiepresse"] = FREIE_PRESSE_REMOTE_LOCK
REMOTE_AUTH_SESSIONS: dict[str, dict[str, Any]] = {
    source: {
        "loop": None,
        "context": None,
        "profile_lock": None,
        "action_lock": None,
        "finish": threading.Event(),
    }
    for source in ("saechsische", "lvz", "radiodresden")
}
REMOTE_AUTH_SESSIONS["freiepresse"] = FREIE_PRESSE_REMOTE
FREIE_PRESSE_AUTH_JOB: dict[str, Any] = {
    "state": "idle",
    "message": "Kein Loginvorgang aktiv.",
    "started_at": None,
    "updated_at": None,
}
SAECHSISCHE_AUTH_LOCK = threading.Lock()
SAECHSISCHE_AUTH_JOB: dict[str, Any] = {
    "state": "idle",
    "message": "Kein Loginvorgang aktiv.",
    "started_at": None,
    "updated_at": None,
}
LVZ_AUTH_LOCK = threading.Lock()
LVZ_AUTH_JOB: dict[str, Any] = {
    "state": "idle",
    "message": "Kein Loginvorgang aktiv.",
    "started_at": None,
    "updated_at": None,
}
RADIO_DRESDEN_AUTH_LOCK = threading.Lock()
RADIO_DRESDEN_AUTH_JOB: dict[str, Any] = {
    "state": "idle",
    "message": "Kein Loginvorgang aktiv.",
    "started_at": None,
    "updated_at": None,
}
TRELLO_JOBS: dict[str, dict[str, Any]] = {}
TRELLO_JOBS_LOCK = threading.Lock()
TRELLO_SCHEDULE_PATH = INSTANCE_DIR / "trello-mirror-schedule.json"
TRELLO_SCHEDULE_LOCK = threading.RLock()
TRELLO_SCHEDULE_DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "weekday": 0,
    "time": "08:00",
    "timezone": "Europe/Berlin",
    "enabled_at": None,
    "last_scheduled_for": None,
    "last_run_at": None,
    "last_run_state": "idle",
    "last_run_error": None,
    "last_job_id": None,
}
_TRELLO_SCHEDULER_STARTED = False
_TRELLO_SCHEDULER_START_LOCK = threading.Lock()
_TRELLO_SCHEDULER_LOCK_FILE = None
_TRELLO_SCHEDULER_WAKE = threading.Event()
PARTICIPATION_JOBS: dict[str, dict[str, Any]] = {}
PARTICIPATION_JOBS_LOCK = threading.Lock()
TRELLO_ACTIONS = {
    "mirror": {
        "script": "main.py",
        "label": "Boards spiegeln",
        "status": "Spiegelung wird ausgeführt",
    },
    "summary": {
        "script": "summary.py",
        "label": "KI-Zusammenfassung",
        "status": "Zusammenfassung wird erstellt",
    },
    "assigned": {
        "script": "assigned.py",
        "label": "Meine Karten kopieren",
        "status": "Zugewiesene Karten werden kopiert",
    },
}

_participation_module = None
PUBLIC_ENDPOINTS = {"login", "local_login", "start_google_login", "google_callback", "logout", "static"}
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


def get_env_value(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    if value:
        return value.strip()

    if sys.platform == "win32":
        try:
            import winreg

            registry_scopes = (
                (winreg.HKEY_CURRENT_USER, "Environment"),
                (
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
                ),
            )
            for root_key, key_path in registry_scopes:
                try:
                    with winreg.OpenKey(root_key, key_path) as key:
                        registry_value, _value_type = winreg.QueryValueEx(key, name)
                except OSError:
                    continue
                if registry_value:
                    return str(registry_value).strip()
        except OSError:
            pass

    return default.strip()


def job_state_path(kind: str, job_id: str) -> Path:
    safe_job_id = secure_filename(job_id)
    return JOB_STATE_DIR / kind / f"{safe_job_id}.json"


def save_job_state(kind: str, job_id: str, job: dict[str, Any]) -> None:
    target_path = job_state_path(kind, job_id)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target_path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    temp_path.replace(target_path)


def normalize_pressespiegel_job_state(job: dict[str, Any]) -> dict[str, Any]:
    summary = job.get("summary")
    if not isinstance(summary, dict):
        return job

    articles = summary.get("articles")
    if not isinstance(articles, list):
        return job

    normalized_articles: list[Any] = []
    for article in articles:
        if not isinstance(article, dict):
            normalized_articles.append(article)
            continue
        normalized_article = dict(article)
        article_url = normalized_article.get("url")
        if isinstance(article_url, str):
            normalized_article["url"] = normalize_url(article_url) or article_url
        normalized_articles.append(normalized_article)

    normalized_summary = {**summary, "articles": normalized_articles}
    return {**job, "summary": normalized_summary}


def load_job_state(kind: str, job_id: str) -> dict[str, Any] | None:
    target_path = job_state_path(kind, job_id)
    if not target_path.exists():
        return None
    try:
        data = json.loads(target_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if kind == "pressespiegel":
        normalized_data = normalize_pressespiegel_job_state(data)
        if normalized_data != data:
            save_job_state(kind, job_id, normalized_data)
        return normalized_data
    return data


def load_saved_pressespiegel_items() -> list[dict[str, Any]]:
    if not SAVED_PRESSESPIEGEL_PATH.exists():
        return []
    try:
        data = json.loads(SAVED_PRESSESPIEGEL_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    normalized_items = [normalize_saved_pressespiegel_item(item) for item in items if isinstance(item, dict)]
    if normalized_items != items:
        save_saved_pressespiegel_items(normalized_items)
    return normalized_items


def normalize_saved_pressespiegel_item(item: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(item)
    sections, _section_errors = prepare_section_groups(parse_saved_sections(item.get("sections")))
    fallback_urls, _fallback_errors = prepare_urls(parse_saved_url_lines(item.get("fallback_urls")))
    normalized["sections"] = [{"heading": section.heading, "urls": section.urls} for section in sections]
    normalized["fallback_urls"] = fallback_urls
    return normalized


def save_saved_pressespiegel_items(items: list[dict[str, Any]]) -> None:
    SAVED_PRESSESPIEGEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = SAVED_PRESSESPIEGEL_PATH.with_suffix(".tmp")
    temp_path.write_text(
        json.dumps({"items": items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp_path.replace(SAVED_PRESSESPIEGEL_PATH)


def iso_from_timestamp(timestamp: float | None) -> str | None:
    if not timestamp:
        return None
    return datetime.fromtimestamp(timestamp).isoformat()


def set_freie_presse_auth_job(state: str, message: str) -> None:
    with FREIE_PRESSE_AUTH_LOCK:
        FREIE_PRESSE_AUTH_JOB.update(
            {
                "state": state,
                "message": message,
                "updated_at": datetime.now().isoformat(),
            }
        )
        if state == "running" and not FREIE_PRESSE_AUTH_JOB.get("started_at"):
            FREIE_PRESSE_AUTH_JOB["started_at"] = datetime.now().isoformat()
        if state in {"idle", "finished", "failed"}:
            FREIE_PRESSE_AUTH_JOB["started_at"] = None


def set_saechsische_auth_job(state: str, message: str) -> None:
    with SAECHSISCHE_AUTH_LOCK:
        SAECHSISCHE_AUTH_JOB.update(
            {
                "state": state,
                "message": message,
                "updated_at": datetime.now().isoformat(),
            }
        )
        if state == "running" and not SAECHSISCHE_AUTH_JOB.get("started_at"):
            SAECHSISCHE_AUTH_JOB["started_at"] = datetime.now().isoformat()
        if state in {"idle", "finished", "failed"}:
            SAECHSISCHE_AUTH_JOB["started_at"] = None


def set_lvz_auth_job(state: str, message: str) -> None:
    with LVZ_AUTH_LOCK:
        LVZ_AUTH_JOB.update(
            {
                "state": state,
                "message": message,
                "updated_at": datetime.now().isoformat(),
            }
        )
        if state == "running" and not LVZ_AUTH_JOB.get("started_at"):
            LVZ_AUTH_JOB["started_at"] = datetime.now().isoformat()
        if state in {"idle", "finished", "failed"}:
            LVZ_AUTH_JOB["started_at"] = None


def set_radio_dresden_auth_job(state: str, message: str) -> None:
    with RADIO_DRESDEN_AUTH_LOCK:
        RADIO_DRESDEN_AUTH_JOB.update(
            {
                "state": state,
                "message": message,
                "updated_at": datetime.now().isoformat(),
            }
        )
        if state == "running" and not RADIO_DRESDEN_AUTH_JOB.get("started_at"):
            RADIO_DRESDEN_AUTH_JOB["started_at"] = datetime.now().isoformat()
        if state in {"idle", "finished", "failed"}:
            RADIO_DRESDEN_AUTH_JOB["started_at"] = None


def login_context_is_open(context) -> bool:
    return any(not open_page.is_closed() for open_page in context.pages)


async def try_write_storage_state(context, storage_state_path: Path) -> bool:
    try:
        await context.storage_state(path=str(storage_state_path))
        try:
            storage_state_path.chmod(0o600)
        except OSError:
            pass
        return True
    except PlaywrightError as exc:
        if "Target page, context or browser has been closed" in str(exc):
            return False
        raise


async def run_source_login_capture(
    *,
    label: str,
    login_url: str,
    profile_dir: Path,
    storage_state_path: Path,
    set_job,
    source: str = "freiepresse",
) -> None:
    storage_state_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        storage_state_path.parent.chmod(0o700)
        profile_dir.chmod(0o700)
    except OSError:
        pass
    profile_lock = acquire_source_profile_lock(profile_dir)
    if profile_lock is None:
        set_job(
            "failed",
            f"Das {label}-Profil ist gerade belegt oder für den Server nicht zugänglich. "
            "Bitte den laufenden Pressespiegel-Lauf beenden und erneut versuchen.",
        )
        return

    pending_marker = profile_dir.parent / ".login-pending"
    remote_context = None
    final_state_saved = False
    completed_by_admin = False
    phase = "browser_start"
    set_job("running", "Sicherer Login-Browser wird gestartet.")
    try:
        if source == "freiepresse" and not has_freie_presse_auth_state():
            pending_marker.write_text("Login noch nicht bestätigt.\n", encoding="utf-8")
            try:
                pending_marker.chmod(0o600)
            except OSError:
                pass
        async with async_playwright() as playwright:
            context = await launch_persistent_source_context(
                playwright,
                profile_dir,
                headless=True,
            )
            phase = "publisher_navigation"
            remote_context = context
            loop = asyncio.get_running_loop()
            remote = REMOTE_AUTH_SESSIONS[source]
            with REMOTE_AUTH_LOCKS[source]:
                remote.update(
                    {
                        "loop": loop,
                        "context": context,
                        "profile_lock": profile_lock,
                        "action_lock": asyncio.Lock(),
                        "finish": threading.Event(),
                    }
                )
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                await page.set_viewport_size({"width": 1440, "height": 1000})
                await page.goto(login_url, wait_until="domcontentloaded", timeout=45_000)
                phase = "login_session_capture"
                set_job(
                    "running",
                    f"{label} im eingeblendeten Browser anmelden. Danach „Session speichern“ wählen.",
                )

                await try_write_storage_state(context, storage_state_path)
                deadline = time.monotonic() + 15 * 60
                while time.monotonic() < deadline:
                    finish_event = remote["finish"]
                    if finish_event.is_set():
                        completed_by_admin = True
                        break
                    if not login_context_is_open(context):
                        break
                    await try_write_storage_state(context, storage_state_path)
                    await asyncio.sleep(5)

                if login_context_is_open(context):
                    final_state_saved = await try_write_storage_state(context, storage_state_path)
            finally:
                try:
                    await context.close()
                except PlaywrightError:
                    pass

        if completed_by_admin and final_state_saved:
            try:
                pending_marker.unlink(missing_ok=True)
            except OSError:
                pass
            set_job("finished", f"{label}-Login wurde gespeichert.")
        else:
            set_job(
                "failed",
                f"{label}-Login wurde nicht bestätigt. Bitte erneut starten und nach erfolgreicher Anmeldung "
                "„Session speichern“ wählen.",
            )
    except Exception as exc:
        app.logger.exception(
            "Publisher login failed (source=%s, phase=%s)",
            source,
            phase,
        )
        # Do not expose browser URLs, profile paths, or request data in the UI.
        if isinstance(exc, PlaywrightError) and phase == "browser_start":
            message = (
                "Headless Chromium konnte nicht gestartet werden. Bitte Playwright-Chromium "
                "und dessen Linux-Abhängigkeiten auf dem Server prüfen."
            )
        elif isinstance(exc, PlaywrightError):
            message = (
                "Der Browser wurde gestartet, aber die Anmeldeseite konnte nicht geladen oder "
                "bedient werden. Bitte Serverprotokolle prüfen."
            )
        else:
            message = "Der Loginvorgang ist fehlgeschlagen. Bitte erneut versuchen oder Serverprotokolle prüfen."
        set_job("failed", f"{label}-Login fehlgeschlagen. {message}")
    finally:
        remote = REMOTE_AUTH_SESSIONS[source]
        with REMOTE_AUTH_LOCKS[source]:
            if remote.get("context") is remote_context:
                remote.update(
                    {
                        "loop": None,
                        "context": None,
                        "profile_lock": None,
                        "action_lock": None,
                        "finish": threading.Event(),
                    }
                )
        release_source_profile_lock(profile_lock)


async def run_freie_presse_login_capture() -> None:
    await run_source_login_capture(
        label="Freie-Presse",
        login_url=FREIE_PRESSE_LOGIN_URL,
        profile_dir=FREIE_PRESSE_PROFILE_DIR,
        storage_state_path=freie_presse_storage_state_path(),
        set_job=set_freie_presse_auth_job,
    )


async def run_saechsische_login_capture() -> None:
    await run_source_login_capture(
        label="Sächsische-Zeitung",
        login_url=SAECHSISCHE_LOGIN_URL,
        profile_dir=SAECHSISCHE_PROFILE_DIR,
        storage_state_path=saechsische_storage_state_path(),
        set_job=set_saechsische_auth_job,
        source="saechsische",
    )


async def run_lvz_login_capture() -> None:
    await run_source_login_capture(
        label="Leipziger-Volkszeitung",
        login_url=LVZ_LOGIN_URL,
        profile_dir=LVZ_PROFILE_DIR,
        storage_state_path=lvz_storage_state_path(),
        set_job=set_lvz_auth_job,
        source="lvz",
    )


async def run_radio_dresden_login_capture() -> None:
    await run_source_login_capture(
        label="Radio-Dresden",
        login_url=RADIO_DRESDEN_LOGIN_URL,
        profile_dir=RADIO_DRESDEN_PROFILE_DIR,
        storage_state_path=radio_dresden_storage_state_path(),
        set_job=set_radio_dresden_auth_job,
        source="radiodresden",
    )


def start_freie_presse_login_thread() -> bool:
    with FREIE_PRESSE_AUTH_LOCK:
        if FREIE_PRESSE_AUTH_JOB.get("state") == "running":
            return False
        FREIE_PRESSE_AUTH_JOB.update(
            {
                "state": "running",
                "message": "Loginfenster wird vorbereitet.",
                "started_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
            }
        )

    thread = threading.Thread(
        target=lambda: asyncio.run(run_freie_presse_login_capture()),
        name="FreiePresseAuth",
        daemon=True,
    )
    thread.start()
    return True


def start_saechsische_login_thread() -> bool:
    with SAECHSISCHE_AUTH_LOCK:
        if SAECHSISCHE_AUTH_JOB.get("state") == "running":
            return False
        SAECHSISCHE_AUTH_JOB.update(
            {
                "state": "running",
                "message": "Loginfenster wird vorbereitet.",
                "started_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
            }
        )

    thread = threading.Thread(
        target=lambda: asyncio.run(run_saechsische_login_capture()),
        name="SaechsischeAuth",
        daemon=True,
    )
    thread.start()
    return True


def start_lvz_login_thread() -> bool:
    with LVZ_AUTH_LOCK:
        if LVZ_AUTH_JOB.get("state") == "running":
            return False
        LVZ_AUTH_JOB.update(
            {
                "state": "running",
                "message": "Loginfenster wird vorbereitet.",
                "started_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
            }
        )

    thread = threading.Thread(
        target=lambda: asyncio.run(run_lvz_login_capture()),
        name="LvzAuth",
        daemon=True,
    )
    thread.start()
    return True


def start_radio_dresden_login_thread() -> bool:
    with RADIO_DRESDEN_AUTH_LOCK:
        if RADIO_DRESDEN_AUTH_JOB.get("state") == "running":
            return False
        RADIO_DRESDEN_AUTH_JOB.update(
            {
                "state": "running",
                "message": "Loginfenster wird vorbereitet.",
                "started_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
            }
        )

    thread = threading.Thread(
        target=lambda: asyncio.run(run_radio_dresden_login_capture()),
        name="RadioDresdenAuth",
        daemon=True,
    )
    thread.start()
    return True


def freie_presse_auth_status_payload() -> dict[str, Any]:
    storage_state_path = freie_presse_storage_state_path()
    with FREIE_PRESSE_AUTH_LOCK:
        job = dict(FREIE_PRESSE_AUTH_JOB)
    return {
        "configured": has_freie_presse_auth_state(),
        "state": job.get("state", "idle"),
        "message": job.get("message") or "",
        "started_at": job.get("started_at"),
        "updated_at": job.get("updated_at"),
        "remote_control": job.get("state") == "running",
        "storage_state_updated_at": (
            iso_from_timestamp(storage_state_path.stat().st_mtime)
            if storage_state_path.exists()
            else None
        ),
    }


def _check_same_origin_post() -> bool:
    fetch_site = request.headers.get("Sec-Fetch-Site", "").lower()
    if fetch_site == "cross-site":
        return False
    origin = request.headers.get("Origin")
    if not origin:
        return True
    parsed_origin = urlparse(origin)
    origin_matches_request = (
        parsed_origin.scheme.lower() == request.scheme.lower()
        and parsed_origin.netloc.lower() == request.host.lower()
    )
    if origin_matches_request:
        return True

    # Next.js and other reverse proxies may forward the browser's Origin while
    # Flask sees the internal upstream host/scheme. Fetch Metadata is set by the
    # browser (not script code), so same-origin is a safe fallback for that
    # proxy-rewritten request. Keep rejecting cross-site requests above.
    return (
        fetch_site == "same-origin"
        and parsed_origin.scheme.lower() in {"http", "https"}
        and bool(parsed_origin.netloc)
    )


def _run_source_browser_command(source: str, command):
    if source not in REMOTE_AUTH_SESSIONS:
        raise RuntimeError("Unbekannte Loginquelle.")
    remote = REMOTE_AUTH_SESSIONS[source]
    with REMOTE_AUTH_LOCKS[source]:
        loop = remote.get("loop")
        context = remote.get("context")
        action_lock = remote.get("action_lock")
    if loop is None or context is None or action_lock is None or loop.is_closed():
        raise RuntimeError("Der Login-Browser ist nicht aktiv.")

    async def execute():
        async with action_lock:
            pages = [page for page in context.pages if not page.is_closed()]
            if not pages:
                raise RuntimeError("Der Login-Browser wurde geschlossen.")
            return await command(pages[-1])

    return asyncio.run_coroutine_threadsafe(execute(), loop).result(timeout=15)


@app.get("/pressespiegel/auth/<source>/browser-frame")
def source_browser_frame(source: str):
    if source not in REMOTE_AUTH_SESSIONS:
        return jsonify({"error": "Unbekannte Loginquelle."}), 404
    async def capture(page):
        return await page.screenshot(type="png", animations="disabled", timeout=10_000)

    try:
        screenshot = _run_source_browser_command(source, capture)
    except Exception:
        return jsonify({"error": "Der Login-Browser ist nicht verfügbar. Bitte Login erneut starten."}), 409
    response = Response(screenshot, mimetype="image/png")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.post("/pressespiegel/auth/<source>/browser-action")
def source_browser_action(source: str):
    if source not in REMOTE_AUTH_SESSIONS:
        return jsonify({"error": "Unbekannte Loginquelle."}), 404
    if not _check_same_origin_post():
        return jsonify({"error": "Ungültige Herkunft der Anfrage."}), 403
    if request.content_length is not None and request.content_length > 4096:
        return jsonify({"error": "Browseraktion ist zu groß."}), 413
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Ungültige Browseraktion."}), 400

    action = payload.get("action")
    if action == "click":
        try:
            x, y = int(payload.get("x")), int(payload.get("y"))
        except (TypeError, ValueError):
            return jsonify({"error": "Ungültige Klickposition."}), 400
        if not (0 <= x < 1440 and 0 <= y < 1000):
            return jsonify({"error": "Klickposition liegt außerhalb der Loginseite."}), 400

        async def click(page):
            await page.mouse.click(x, y)

        command = click
    elif action == "type":
        value = payload.get("text")
        if not isinstance(value, str) or len(value) > 2000:
            return jsonify({"error": "Texteingabe ist ungültig oder zu lang."}), 400

        async def type_text(page):
            await page.keyboard.type(value, delay=15)

        command = type_text
    elif action == "press":
        key = payload.get("key")
        if not isinstance(key, str):
            return jsonify({"error": "Bitte eine Taste oder Tastenkombination angeben."}), 400
        key = key.strip()
        if not key or len(key) > 64 or not key.isprintable():
            return jsonify({"error": "Die Taste oder Tastenkombination ist ungültig."}), 400

        async def press_key(page):
            await page.keyboard.press(key)

        command = press_key
    elif action == "scroll":
        try:
            delta_y = int(payload.get("deltaY", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "Ungültige Scrollbewegung."}), 400
        if not -1000 <= delta_y <= 1000:
            return jsonify({"error": "Scrollbewegung liegt außerhalb des erlaubten Bereichs."}), 400

        async def scroll_page(page):
            await page.mouse.wheel(0, delta_y)

        command = scroll_page
    else:
        return jsonify({"error": "Unbekannte Browseraktion."}), 400

    try:
        _run_source_browser_command(source, command)
    except Exception:
        app.logger.exception(
            "Remote publisher browser action failed (source=%s, action=%s)",
            source,
            action,
        )
        return jsonify({"error": "Eingabe konnte nicht an den Login-Browser gesendet werden."}), 409
    return jsonify({"success": True})


@app.post("/pressespiegel/auth/<source>/complete")
def complete_source_auth(source: str):
    if not _check_same_origin_post():
        return jsonify({"error": "Ungültige Herkunft der Anfrage."}), 403
    if source not in REMOTE_AUTH_SESSIONS:
        return jsonify({"error": "Unbekannte Loginquelle."}), 404
    remote = REMOTE_AUTH_SESSIONS[source]
    with REMOTE_AUTH_LOCKS[source]:
        finish_event = remote.get("finish")
        context = remote.get("context")
    if context is None or finish_event is None:
        return jsonify({"error": "Es läuft keine Login-Erneuerung."}), 409
    finish_event.set()
    return jsonify({"success": True, "message": "Session wird gespeichert."}), 202


def saechsische_auth_status_payload() -> dict[str, Any]:
    storage_state_path = saechsische_storage_state_path()
    with SAECHSISCHE_AUTH_LOCK:
        job = dict(SAECHSISCHE_AUTH_JOB)
    return {
        "configured": has_saechsische_auth_state(),
        "state": job.get("state", "idle"),
        "message": job.get("message") or "",
        "started_at": job.get("started_at"),
        "updated_at": job.get("updated_at"),
        "remote_control": job.get("state") == "running",
        "storage_state_updated_at": (
            iso_from_timestamp(storage_state_path.stat().st_mtime)
            if storage_state_path.exists()
            else None
        ),
    }


def lvz_auth_status_payload() -> dict[str, Any]:
    storage_state_path = lvz_storage_state_path()
    with LVZ_AUTH_LOCK:
        job = dict(LVZ_AUTH_JOB)
    return {
        "configured": has_lvz_auth_state(),
        "state": job.get("state", "idle"),
        "message": job.get("message") or "",
        "started_at": job.get("started_at"),
        "updated_at": job.get("updated_at"),
        "remote_control": job.get("state") == "running",
        "storage_state_updated_at": (
            iso_from_timestamp(storage_state_path.stat().st_mtime)
            if storage_state_path.exists()
            else None
        ),
    }


def radio_dresden_auth_status_payload() -> dict[str, Any]:
    storage_state_path = radio_dresden_storage_state_path()
    with RADIO_DRESDEN_AUTH_LOCK:
        job = dict(RADIO_DRESDEN_AUTH_JOB)
    return {
        "configured": has_radio_dresden_auth_state(),
        "state": job.get("state", "idle"),
        "message": job.get("message") or "",
        "started_at": job.get("started_at"),
        "updated_at": job.get("updated_at"),
        "remote_control": job.get("state") == "running",
        "storage_state_updated_at": (
            iso_from_timestamp(storage_state_path.stat().st_mtime)
            if storage_state_path.exists()
            else None
        ),
    }


def saved_pressespiegel_url_count(item: dict[str, Any]) -> int:
    section_count = sum(len(section.get("urls", [])) for section in item.get("sections", []))
    return section_count + len(item.get("fallback_urls", []))


def saved_pressespiegel_summary(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item["id"],
        "name": item["name"],
        "created_at": item.get("created_at"),
        "updated_at": item.get("updated_at"),
        "section_count": len(item.get("sections", [])),
        "url_count": saved_pressespiegel_url_count(item),
    }


def parse_saved_url_lines(value: Any) -> list[str]:
    if isinstance(value, str):
        return value.splitlines()
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    return []


def parse_saved_sections(value: Any) -> list[tuple[str, list[str]]]:
    if not isinstance(value, list):
        return []
    groups: list[tuple[str, list[str]]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        groups.append((str(item.get("heading") or ""), parse_saved_url_lines(item.get("urls"))))
    return groups


def parse_saved_layout(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}

    allowed_fields = {
        "layout_id",
        "cover_style",
        "title_text",
        "font_family",
        "background_kind",
        "background_hex",
        "background_image_path",
        "cover_image_path",
        "accent_hex",
        "main_logo_path",
    }
    layout = {
        key: str(raw_value).strip()
        for key, raw_value in value.items()
        if key in allowed_fields and raw_value is not None and str(raw_value).strip()
    }
    if "background_hex" in layout:
        layout["background_hex"] = normalize_hex_color(layout["background_hex"])
    if "accent_hex" in layout:
        layout["accent_hex"] = normalize_hex_color(layout["accent_hex"], "#F28C28")
    if layout.get("background_kind") not in {None, "color", "image"}:
        layout.pop("background_kind", None)
    if layout.get("cover_style") not in {None, "classic", "brand_band", "editorial", "image"}:
        layout.pop("cover_style", None)
    return layout


def build_saved_pressespiegel_item(raw_payload: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    name = re.sub(r"\s+", " ", str(raw_payload.get("name") or "")).strip()
    if not name:
        raise ValueError("Bitte gib einen Namen für den Pressespiegel ein.")
    if len(name) > 120:
        raise ValueError("Der Name darf maximal 120 Zeichen lang sein.")

    sections, section_errors = prepare_section_groups(parse_saved_sections(raw_payload.get("sections")))
    fallback_urls, fallback_errors = prepare_urls(parse_saved_url_lines(raw_payload.get("fallback_urls")))
    input_errors = section_errors + fallback_errors
    if input_errors:
        raise ValueError("Bitte korrigiere diese Eingaben: " + "; ".join(input_errors[:5]))
    if not sections and not fallback_urls:
        raise ValueError("Bitte füge mindestens eine gültige Artikel-URL ein.")

    now = datetime.now().isoformat(timespec="seconds")
    item_id = str((existing or {}).get("id") or raw_payload.get("id") or uuid.uuid4().hex)
    item_id = secure_filename(item_id) or uuid.uuid4().hex
    return {
        "id": item_id,
        "name": name,
        "sections": [{"heading": section.heading, "urls": section.urls} for section in sections],
        "fallback_urls": fallback_urls,
        "layout": parse_saved_layout(raw_payload.get("layout")),
        "created_at": (existing or {}).get("created_at") or now,
        "updated_at": now,
    }


def get_secret_key() -> str:
    secret_key = get_env_value("SPORTWERK_SECRET_KEY")
    if secret_key:
        return secret_key
    if os.environ.get("FLASK_ENV") == "production" or "gunicorn" in Path(sys.argv[0]).name:
        raise RuntimeError(
            "SPORTWERK_SECRET_KEY is required for server/Gunicorn operation. "
            "Set it in the service environment or Sportwerk/.env so OAuth sessions stay stable."
        )
    app.logger.warning("SPORTWERK_SECRET_KEY is not set; using a temporary local development key.")
    return secrets.token_hex(32)


app.config["SECRET_KEY"] = get_secret_key()


def is_loopback_host(hostname: str | None) -> bool:
    if not hostname:
        return False
    normalized = hostname.strip().lower()
    return normalized in {"localhost", "127.0.0.1", "::1"} or normalized.startswith("127.")


def is_truthy_env(name: str) -> bool:
    return get_env_value(name).strip().lower() in {"1", "true", "yes", "on"}


def request_host_name() -> str:
    return urlparse(f"//{request.host}").hostname or request.host.split(":", 1)[0]


def is_local_auth_enabled() -> bool:
    runtime_environment = get_env_value("SPORTWERK_ENV").strip().lower()
    local_environment = runtime_environment in {"local", "development", "test"}
    original_proxy_environment = request.environ.get("werkzeug.proxy_fix.orig", {})
    client_address = original_proxy_environment.get("REMOTE_ADDR", request.remote_addr)
    is_direct_request = not request.headers.get("X-Forwarded-For")
    return (
        is_truthy_env("SPORTWERK_LOCAL_AUTH")
        and local_environment
        and is_direct_request
        and is_loopback_host(request_host_name())
        and is_loopback_host(client_address)
    )


def get_local_auth_user() -> dict[str, str | None]:
    email = get_env_value("SPORTWERK_LOCAL_AUTH_EMAIL", "local@sportwerk.test")
    name = get_env_value("SPORTWERK_LOCAL_AUTH_NAME", "Sportwerk Local")
    return {
        "email": email,
        "name": name,
        "picture": None,
        "sub": f"local:{email}",
    }


def start_local_session() -> None:
    session["user"] = get_local_auth_user()
    session["auth_method"] = "local"


def is_same_redirect_target(first_url: str, second_url: str) -> bool:
    first = urlparse(first_url)
    second = urlparse(second_url)
    return (
        first.scheme == second.scheme
        and first.hostname == second.hostname
        and first.port == second.port
        and first.path == second.path
    )


def derive_google_redirect_uri() -> str:
    return url_for("google_callback", _external=True)


def get_google_redirect_uri() -> str:
    configured_redirect_uri = get_env_value("GOOGLE_OAUTH_REDIRECT_URI")
    if not configured_redirect_uri:
        return derive_google_redirect_uri()

    configured_host = urlparse(configured_redirect_uri).hostname
    request_host = request_host_name()
    request_is_public = not is_loopback_host(request_host)
    derived_redirect_uri = derive_google_redirect_uri()
    if is_loopback_host(configured_host) and request_is_public:
        app.logger.warning(
            "Ignoring loopback GOOGLE_OAUTH_REDIRECT_URI=%s for public request host=%s. "
            "Using derived redirect URI=%s.",
            configured_redirect_uri,
            request.host,
            derived_redirect_uri,
        )
        return derived_redirect_uri

    if (
        is_loopback_host(configured_host)
        and is_loopback_host(request_host)
        and not is_same_redirect_target(configured_redirect_uri, derived_redirect_uri)
    ):
        app.logger.warning(
            "Ignoring mismatched loopback GOOGLE_OAUTH_REDIRECT_URI=%s for local request host=%s. "
            "Using derived redirect URI=%s.",
            configured_redirect_uri,
            request.host,
            derived_redirect_uri,
        )
        return derived_redirect_uri

    return configured_redirect_uri


def get_google_oauth_config() -> dict[str, str]:
    return {
        "client_id": get_env_value("GOOGLE_OAUTH_CLIENT_ID"),
        "client_secret": get_env_value("GOOGLE_OAUTH_CLIENT_SECRET"),
        "redirect_uri": get_google_redirect_uri(),
    }


def is_auth_configured() -> bool:
    config = get_google_oauth_config()
    return bool(config["client_id"] and config["client_secret"])


def wants_json_response() -> bool:
    return request.path.startswith(
        ("/jobs", "/pressespiegel/saved", "/pressespiegel/auth", "/trello/jobs", "/teilnahmebedingungen/jobs", "/teilnahmebedingungen/question")
    ) or (
        request.accept_mimetypes.best == "application/json"
        and request.accept_mimetypes["application/json"] >= request.accept_mimetypes["text/html"]
    )


def safe_next_url(target: str | None) -> str:
    if not target or not target.startswith("/") or target.startswith("//"):
        return url_for("dashboard")
    return target


def is_allowed_google_user(email: str) -> bool:
    normalized_email = email.strip().lower()
    allowed_emails = {
        item.strip().lower()
        for item in get_env_value("SPORTWERK_ALLOWED_EMAILS").split(",")
        if item.strip()
    }
    allowed_domains = {
        item.strip().lower().lstrip("@")
        for item in get_env_value("SPORTWERK_ALLOWED_DOMAINS").split(",")
        if item.strip()
    }

    if allowed_domains:
        domain = normalized_email.rsplit("@", 1)[-1] if "@" in normalized_email else ""
    else:
        domain = ""

    if allowed_emails or allowed_domains:
        return normalized_email in allowed_emails or domain in allowed_domains
    return True


@app.before_request
def require_google_login():
    if request.method == "OPTIONS" or request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if session.get("auth_method") == "local":
        if is_local_auth_enabled():
            return None
        session.clear()
    if session.get("user"):
        return None
    if is_local_auth_enabled():
        start_local_session()
        return None
    if wants_json_response():
        return jsonify({"error": "Bitte melde dich mit Google an."}), 401
    return redirect(url_for("login", next=request.full_path if request.query_string else request.path))


@app.errorhandler(404)
def not_found(_error):
    if wants_json_response():
        return jsonify({"error": "Nicht gefunden."}), 404
    return render_template("error.html", title="Nicht gefunden", message="Diese Seite existiert nicht."), 404


@app.errorhandler(413)
def file_too_large(_error):
    if wants_json_response():
        return jsonify({"error": "Die hochgeladene Datei ist zu gross."}), 413
    return (
        render_template(
            "error.html",
            title="Datei zu gross",
            message="Die hochgeladene Datei ueberschreitet die erlaubte Groesse.",
        ),
        413,
    )


@app.errorhandler(500)
def internal_error(error):
    app.logger.exception("Unhandled Sportwerk server error")
    if wants_json_response():
        return jsonify({"error": "Interner Serverfehler. Bitte versuche es spaeter erneut."}), 500
    return (
        render_template(
            "error.html",
            title="Serverfehler",
            message="Die Anfrage konnte gerade nicht verarbeitet werden.",
        ),
        500,
    )


@app.get("/login")
def login():
    if session.get("user"):
        return redirect(safe_next_url(request.args.get("next")))
    if is_local_auth_enabled():
        start_local_session()
        return redirect(safe_next_url(request.args.get("next")))
    return render_template(
        "login.html",
        next_url=safe_next_url(request.args.get("next")),
        local_auth_enabled=is_local_auth_enabled(),
    )


@app.get("/auth/local")
def local_login():
    if not is_local_auth_enabled():
        return redirect(url_for("login", next=request.args.get("next"), error="local_disabled"))
    start_local_session()
    return redirect(safe_next_url(request.args.get("next")))


@app.get("/auth/google")
def start_google_login():
    if not is_auth_configured():
        app.logger.warning(
            "Google OAuth is missing GOOGLE_OAUTH_CLIENT_ID or GOOGLE_OAUTH_CLIENT_SECRET."
        )
        return redirect(url_for("login", next=request.args.get("next"), error="unavailable"))

    oauth_state = secrets.token_urlsafe(32)
    next_url = safe_next_url(request.args.get("next"))
    session["oauth_state"] = oauth_state
    session["oauth_next"] = next_url

    config = get_google_oauth_config()
    query = urlencode(
        {
            "client_id": config["client_id"],
            "redirect_uri": config["redirect_uri"],
            "response_type": "code",
            "scope": "openid email profile",
            "state": oauth_state,
            "access_type": "online",
            "prompt": "select_account",
        }
    )
    return redirect(f"{GOOGLE_AUTH_URL}?{query}")


@app.get("/auth/google/callback")
def google_callback():
    expected_state = session.pop("oauth_state", None)
    next_url = session.pop("oauth_next", url_for("dashboard"))
    received_state = request.args.get("state")
    if not expected_state or received_state != expected_state:
        return redirect(url_for("login", next=next_url, error="state"))

    error = request.args.get("error")
    if error:
        return redirect(url_for("login", next=next_url, error=error))

    code = request.args.get("code")
    if not code:
        return redirect(url_for("login", next=next_url, error="missing_code"))

    config = get_google_oauth_config()
    token_response = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": config["client_id"],
            "client_secret": config["client_secret"],
            "redirect_uri": config["redirect_uri"],
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    if token_response.status_code != 200:
        return redirect(url_for("login", next=next_url, error="token"))

    token_payload = token_response.json()
    raw_id_token = token_payload.get("id_token")
    if not raw_id_token:
        return redirect(url_for("login", next=next_url, error="identity"))

    try:
        identity = id_token.verify_oauth2_token(
            raw_id_token,
            google_requests.Request(),
            config["client_id"],
        )
    except ValueError:
        return redirect(url_for("login", next=next_url, error="identity"))

    email = identity.get("email", "")
    if not email or not identity.get("email_verified") or not is_allowed_google_user(email):
        return redirect(url_for("login", next=next_url, error="not_allowed"))

    session["user"] = {
        "email": email,
        "name": identity.get("name") or email,
        "picture": identity.get("picture"),
        "sub": identity.get("sub"),
    }
    return redirect(safe_next_url(next_url))


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def ensure_instance_dirs() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    PARTICIPATION_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)


def load_participation_module():
    global _participation_module
    if _participation_module is not None:
        return _participation_module

    if __package__.startswith("apps.sportwerk_web."):
        from ..Teilnahmebedingungen import main as module
    else:
        from Teilnahmebedingungen import main as module

    _participation_module = module
    return module


def load_layout_state() -> tuple[dict[str, Any], list[PdfLayout]]:
    custom_fonts, custom_layouts = load_custom_layout_config()
    PDF_FONT_FAMILIES.update(custom_fonts)
    layouts = list(PDF_LAYOUTS) + custom_layouts
    return custom_fonts, layouts


def layout_payload(layouts: list[PdfLayout]) -> list[dict[str, Any]]:
    return [layout_to_dict(layout) | {"is_custom": layout.is_custom} for layout in layouts]


def find_layout(layouts: list[PdfLayout], layout_id: str | None) -> PdfLayout:
    for layout in layouts:
        if layout.layout_id == layout_id:
            return layout
    return layouts[0]


def save_upload(field_name: str, upload_kind: str) -> Path | None:
    if upload_kind not in ALLOWED_UPLOAD_KINDS:
        raise ValueError("Unbekannter Upload-Typ.")

    uploaded_file = request.files.get(field_name)
    if uploaded_file is None or not uploaded_file.filename:
        return None

    safe_name = secure_filename(uploaded_file.filename)
    if not safe_name:
        raise ValueError("Der Dateiname ist ungültig.")

    target_dir = UPLOAD_DIR / upload_kind
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{uuid.uuid4().hex}_{safe_name}"
    uploaded_file.save(target_path)
    return target_path


def parse_sections_from_form() -> tuple[list[SectionPlanEntry], list[str]]:
    headings = request.form.getlist("section_heading")
    url_blocks = request.form.getlist("section_urls")
    raw_groups = [(heading, urls.splitlines()) for heading, urls in zip(headings, url_blocks)]
    return prepare_section_groups(raw_groups)


def parse_fallback_urls() -> tuple[list[str], list[str]]:
    return prepare_urls(request.form.get("fallback_urls", "").splitlines())


def save_source_logo_uploads(job_id: str) -> tuple[Path | None, list[str]]:
    uploads = request.files.getlist("source_logos")
    if not uploads:
        return None, []

    target_dir = UPLOAD_DIR / "source-logos" / job_id
    saved: list[str] = []
    invalid: list[str] = []

    for upload in uploads:
        if upload is None or not upload.filename:
            continue
        safe_name = secure_filename(Path(upload.filename).name)
        if not safe_name:
            continue
        if Path(safe_name).suffix.lower() not in SOURCE_LOGO_SUFFIXES:
            invalid.append(f"{upload.filename}: nur PNG- oder SVG-Dateien werden als Quellenlogo akzeptiert")
            continue
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / safe_name
        counter = 2
        while target_path.exists():
            target_path = target_dir / f"{Path(safe_name).stem}_{counter}{Path(safe_name).suffix}"
            counter += 1
        upload.save(target_path)
        saved.append(safe_name)

    if not saved:
        return None, invalid
    return target_dir, invalid


def build_layout_from_form(layouts: list[PdfLayout]) -> tuple[PdfLayout, dict[str, Any]]:
    base_layout = find_layout(layouts, request.form.get("layout_id"))
    background_upload = save_upload("background_image", "background")
    cover_upload = save_upload("cover_image", "cover")
    logo_upload = save_upload("main_logo", "logo")
    font_upload = save_upload("font_file", "font")

    custom_fonts, custom_layouts = load_custom_layout_config()
    font_family = request.form.get("font_family") or base_layout.font_family
    uploaded_font_label: str | None = None
    if font_upload is not None:
        font = register_custom_pdf_font(font_upload, request.form.get("font_label"))
        PDF_FONT_FAMILIES[font.label] = font
        custom_fonts[font.label] = font
        uploaded_font_label = font.label
        font_family = font.label

    if font_family not in PDF_FONT_FAMILIES:
        raise ValueError("Die ausgewählte Schriftart ist nicht verfügbar.")

    background_kind = request.form.get("background_kind") or base_layout.background_kind
    background_hex = normalize_hex_color(request.form.get("background_hex") or base_layout.background_hex)
    background_image_path = request.form.get("background_image_path") or base_layout.background_image_path
    if background_upload is not None:
        validate_background_image(background_upload)
        background_kind = "image"
        background_image_path = str(background_upload)
    elif background_kind == "image":
        if not background_image_path:
            raise ValueError("Bitte lade ein Hintergrundbild hoch oder wähle Farbe als Hintergrund.")
        validate_background_image(Path(background_image_path))

    main_logo_path = request.form.get("main_logo_path") or base_layout.main_logo_path
    if logo_upload is not None:
        validate_main_logo(logo_upload)
        main_logo_path = str(logo_upload)
    elif main_logo_path and Path(main_logo_path).is_absolute():
        validate_main_logo(Path(main_logo_path))

    cover_style = request.form.get("cover_style") or base_layout.cover_style
    cover_image_path = request.form.get("cover_image_path") or base_layout.cover_image_path
    if cover_upload is not None:
        validate_cover_image(cover_upload)
        cover_style = "image"
        cover_image_path = str(cover_upload)
    elif cover_style == "image":
        if not cover_image_path:
            raise ValueError("Bitte lade ein Titelseitenbild hoch oder wähle einen anderen Titelseitenstil.")
        validate_cover_image(Path(cover_image_path))

    if cover_style not in {"classic", "brand_band", "editorial", "image"}:
        raise ValueError("Der Titelseitenstil ist ungültig.")

    layout = PdfLayout(
        layout_id=base_layout.layout_id,
        name=base_layout.name,
        font_family=font_family,
        background_hex=background_hex,
        background_kind=background_kind,
        background_image_path=background_image_path,
        cover_style=cover_style,
        cover_image_path=cover_image_path if cover_style == "image" else None,
        main_logo_path=main_logo_path,
        accent_hex=normalize_hex_color(request.form.get("accent_hex") or base_layout.accent_hex, "#F28C28"),
        title_text=(request.form.get("title_text") or base_layout.title_text).strip() or "PRESSESPIEGEL",
        is_custom=base_layout.is_custom,
    )

    save_name = (request.form.get("save_layout_name") or "").strip()
    if save_name:
        custom_layout = PdfLayout(
            layout_id=f"custom_{uuid.uuid4().hex[:10]}",
            name=save_name,
            font_family=layout.font_family,
            background_hex=layout.background_hex,
            background_kind=layout.background_kind,
            background_image_path=layout.background_image_path,
            cover_style=layout.cover_style,
            cover_image_path=layout.cover_image_path,
            main_logo_path=layout.main_logo_path,
            accent_hex=layout.accent_hex,
            title_text=layout.title_text,
            is_custom=True,
        )
        custom_layouts = [existing for existing in custom_layouts if existing.name != save_name]
        custom_layouts.append(custom_layout)
        save_custom_layout_config(custom_fonts, custom_layouts)
    elif font_upload is not None:
        save_custom_layout_config(custom_fonts, custom_layouts)

    return layout, {"uploaded_font_label": uploaded_font_label}


def build_layout_from_payload(layouts: list[PdfLayout], payload: dict[str, Any]) -> PdfLayout:
    base_layout = find_layout(layouts, str(payload.get("layout_id") or ""))
    custom_fonts, _custom_layouts = load_custom_layout_config()
    font_family = str(payload.get("font_family") or base_layout.font_family).strip()
    available_fonts = set(PDF_FONT_FAMILIES) | set(custom_fonts)
    if font_family not in available_fonts:
        raise ValueError("Die ausgewählte Schriftart ist nicht verfügbar.")

    background_kind = str(payload.get("background_kind") or base_layout.background_kind).strip()
    if background_kind not in {"color", "image"}:
        raise ValueError("Der Hintergrundtyp ist ungültig.")
    background_hex = normalize_hex_color(str(payload.get("background_hex") or base_layout.background_hex))
    background_image_path = str(payload.get("background_image_path") or base_layout.background_image_path or "").strip()
    if background_kind == "image":
        if not background_image_path:
            raise ValueError("Bitte lade ein Hintergrundbild hoch oder wähle Farbe als Hintergrund.")
        validate_background_image(Path(background_image_path))

    cover_style = str(payload.get("cover_style") or base_layout.cover_style).strip()
    if cover_style not in {"classic", "brand_band", "editorial", "image"}:
        raise ValueError("Der Titelseitenstil ist ungültig.")
    cover_image_path = str(payload.get("cover_image_path") or base_layout.cover_image_path or "").strip()
    if cover_style == "image":
        if not cover_image_path:
            raise ValueError("Bitte lade ein Titelseitenbild hoch oder wähle einen anderen Titelseitenstil.")
        validate_cover_image(Path(cover_image_path))

    main_logo_path = str(payload.get("main_logo_path") or base_layout.main_logo_path or "").strip()
    if main_logo_path and Path(main_logo_path).is_absolute():
        validate_main_logo(Path(main_logo_path))

    return PdfLayout(
        layout_id=base_layout.layout_id,
        name=base_layout.name,
        font_family=font_family,
        background_hex=background_hex,
        background_kind=background_kind,
        background_image_path=background_image_path or None,
        cover_style=cover_style,
        cover_image_path=cover_image_path if cover_style == "image" else None,
        main_logo_path=main_logo_path or None,
        accent_hex=normalize_hex_color(str(payload.get("accent_hex") or base_layout.accent_hex), "#F28C28"),
        title_text=str(payload.get("title_text") or base_layout.title_text).strip() or "PRESSESPIEGEL",
        is_custom=base_layout.is_custom,
    )


def save_named_layout(name: str, layout: PdfLayout) -> tuple[PdfLayout, list[PdfLayout]]:
    custom_fonts, custom_layouts = load_custom_layout_config()
    custom_layout = PdfLayout(
        layout_id=f"custom_{uuid.uuid4().hex[:10]}",
        name=name,
        font_family=layout.font_family,
        background_hex=layout.background_hex,
        background_kind=layout.background_kind,
        background_image_path=layout.background_image_path,
        cover_style=layout.cover_style,
        cover_image_path=layout.cover_image_path,
        main_logo_path=layout.main_logo_path,
        accent_hex=layout.accent_hex,
        title_text=layout.title_text,
        is_custom=True,
    )
    custom_layouts = [existing for existing in custom_layouts if existing.name != name]
    custom_layouts.append(custom_layout)
    save_custom_layout_config(custom_fonts, custom_layouts)
    return custom_layout, list(PDF_LAYOUTS) + custom_layouts


def update_job(job_id: str, **changes: Any) -> None:
    with JOBS_LOCK:
        if "progress" in changes:
            current_progress = float(JOBS[job_id].get("progress") or 0)
            next_progress = max(0, min(100, round(float(changes["progress"]), 1)))
            changes["progress"] = max(current_progress, next_progress)
        JOBS[job_id].update(changes)
        save_job_state("pressespiegel", job_id, JOBS[job_id])


def append_job_log(job_id: str, message: str) -> None:
    with JOBS_LOCK:
        JOBS[job_id]["logs"].append(message)
        save_job_state("pressespiegel", job_id, JOBS[job_id])


def update_trello_job(job_id: str, **changes: Any) -> None:
    with TRELLO_JOBS_LOCK:
        TRELLO_JOBS[job_id].update(changes)
        save_job_state("trello", job_id, TRELLO_JOBS[job_id])


def append_trello_job_log(job_id: str, message: str) -> None:
    with TRELLO_JOBS_LOCK:
        TRELLO_JOBS[job_id]["logs"].append(message)
        save_job_state("trello", job_id, TRELLO_JOBS[job_id])


def load_trello_schedule() -> dict[str, Any]:
    with TRELLO_SCHEDULE_LOCK:
        schedule = dict(TRELLO_SCHEDULE_DEFAULTS)
        try:
            stored = json.loads(TRELLO_SCHEDULE_PATH.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                schedule.update({key: value for key, value in stored.items() if key in schedule})
        except FileNotFoundError:
            pass
        except (OSError, json.JSONDecodeError) as exc:
            app.logger.warning("Trello-Zeitplan konnte nicht gelesen werden: %s", exc)

        try:
            schedule["weekday"] = max(0, min(6, int(schedule["weekday"])))
            datetime_time.fromisoformat(schedule["time"])
        except (TypeError, ValueError):
            schedule["weekday"] = TRELLO_SCHEDULE_DEFAULTS["weekday"]
            schedule["time"] = TRELLO_SCHEDULE_DEFAULTS["time"]
        schedule["enabled"] = schedule["enabled"] is True
        return schedule


def save_trello_schedule(schedule: dict[str, Any]) -> None:
    with TRELLO_SCHEDULE_LOCK:
        ensure_instance_dirs()
        temp_path = TRELLO_SCHEDULE_PATH.with_suffix(".tmp")
        temp_path.write_text(json.dumps(schedule, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            temp_path.chmod(0o600)
        except OSError:
            pass
        temp_path.replace(TRELLO_SCHEDULE_PATH)


def next_trello_schedule_at(schedule: dict[str, Any], now: datetime | None = None) -> datetime | None:
    if not schedule.get("enabled"):
        return None
    timezone = ZoneInfo("Europe/Berlin")
    current = now.astimezone(timezone) if now else datetime.now(timezone)
    scheduled_time = datetime_time.fromisoformat(schedule["time"])
    days_until = (int(schedule["weekday"]) - current.weekday()) % 7
    scheduled_date = current.date() + timedelta(days=days_until)
    candidate = datetime.combine(scheduled_date, scheduled_time, tzinfo=timezone)
    return candidate if candidate > current else candidate + timedelta(days=7)


def public_trello_schedule() -> dict[str, Any]:
    schedule = load_trello_schedule()
    next_run = next_trello_schedule_at(schedule)
    return {
        **schedule,
        "next_run_at": next_run.isoformat(timespec="minutes") if next_run else None,
    }


def update_participation_job(job_id: str, **changes: Any) -> None:
    with PARTICIPATION_JOBS_LOCK:
        PARTICIPATION_JOBS[job_id].update(changes)
        save_job_state("teilnahmebedingungen", job_id, PARTICIPATION_JOBS[job_id])


def append_participation_job_log(job_id: str, message: str) -> None:
    with PARTICIPATION_JOBS_LOCK:
        PARTICIPATION_JOBS[job_id]["logs"].append(message)
        save_job_state("teilnahmebedingungen", job_id, PARTICIPATION_JOBS[job_id])


def article_to_dict(article) -> dict[str, Any]:
    return {
        "url": article.source_url or article.url,
        "title": article.title,
        "site_name": article.site_name,
        "article_date": article.article_date,
        "section_heading": article.section_heading,
        "capture_note": article.capture_note,
        "logo_warning": article.logo_warning,
        "error": article.error,
        "successful": article.successful,
    }


def run_job(
    job_id: str,
    urls: list[str],
    sections: list[SectionPlanEntry],
    layout: PdfLayout,
    source_logo_dir: Path | None,
) -> None:
    output_path = OUTPUT_DIR / f"pressespiegel_{job_id}.pdf"
    cancel_event = threading.Event()

    def status_callback(message: str) -> None:
        update_job(job_id, status_text=message)

    def progress_callback(value: float) -> None:
        update_job(job_id, progress=max(0, min(100, round(value, 1))))

    def log_callback(message: str) -> None:
        append_job_log(job_id, message)

    try:
        update_job(job_id, state="running", status_text="Verarbeitung gestartet")
        summary = asyncio.run(
            core_build_pressespiegel(
                urls,
                sections,
                output_path,
                layout,
                source_logo_dir,
                status_callback,
                progress_callback,
                log_callback,
                cancel_event,
            )
        )
        successful = len(summary.successful_articles)
        failed = len(summary.failed_articles)
        if summary.cancelled:
            update_job(job_id, state="cancelled", status_text="Abgebrochen", progress=0)
        elif successful == 0:
            update_job(job_id, state="failed", status_text="Keine Artikel konnten verarbeitet werden", progress=100)
        else:
            update_job(
                job_id,
                state="finished",
                status_text=f"Fertig: {successful} Artikel, {failed} Fehler",
                progress=100,
                preview_url=f"/jobs/{job_id}/preview",
                download_url=f"/jobs/{job_id}/download",
                summary={
                    "successful": successful,
                    "failed": failed,
                    "articles": [article_to_dict(article) for article in summary.articles],
                },
            )
    except Exception as exc:
        update_job(job_id, state="failed", status_text=str(exc), progress=100)
        append_job_log(job_id, f"Fehler: {exc}")


@app.get("/")
def dashboard():
    return render_template("dashboard.html")


@app.get("/trello")
def trello_tool():
    return render_template("trello.html")


@app.get("/trello/schedule")
def get_trello_schedule():
    return jsonify(public_trello_schedule())


@app.put("/trello/schedule")
def put_trello_schedule():
    payload = request.get_json(silent=True) or {}
    enabled = payload.get("enabled")
    weekday = payload.get("weekday")
    scheduled_time = payload.get("time")
    if not isinstance(enabled, bool):
        return jsonify({"error": "enabled muss true oder false sein."}), 400
    if isinstance(weekday, bool) or not isinstance(weekday, int) or not 0 <= weekday <= 6:
        return jsonify({"error": "Bitte einen gültigen Wochentag auswählen."}), 400
    try:
        datetime_time.fromisoformat(scheduled_time)
    except (TypeError, ValueError):
        return jsonify({"error": "Bitte eine gültige Uhrzeit im Format HH:MM angeben."}), 400

    with TRELLO_SCHEDULE_LOCK:
        schedule = load_trello_schedule()
        changed_schedule = weekday != schedule["weekday"] or scheduled_time != schedule["time"]
        was_enabled = schedule["enabled"]
        schedule.update({"enabled": enabled, "weekday": weekday, "time": scheduled_time})
        if enabled and (not was_enabled or changed_schedule):
            schedule["enabled_at"] = datetime.now(ZoneInfo("Europe/Berlin")).isoformat(timespec="seconds")
        elif not enabled:
            schedule["enabled_at"] = None
        save_trello_schedule(schedule)
    _TRELLO_SCHEDULER_WAKE.set()
    return jsonify(public_trello_schedule())


@app.get("/teilnahmebedingungen")
def participation_tool():
    return render_template("teilnahmebedingungen.html")


@app.get("/aufgabenverwaltung")
def task_management_tool():
    return render_template("aufgabenverwaltung.html")


@app.get("/pressespiegel")
def index():
    ensure_instance_dirs()
    _custom_fonts, layouts = load_layout_state()
    with SAVED_PRESSESPIEGEL_LOCK:
        saved_pressespiegel = load_saved_pressespiegel_items()
    return render_template(
        "index.html",
        layouts=layouts,
        layouts_json=layout_payload(layouts),
        saved_pressespiegel_json=saved_pressespiegel,
        fonts=sorted(PDF_FONT_FAMILIES),
        default_layout=layouts[0],
    )


@app.get("/pressespiegel/saved")
def list_saved_pressespiegel():
    ensure_instance_dirs()
    with SAVED_PRESSESPIEGEL_LOCK:
        items = load_saved_pressespiegel_items()
    return jsonify({"items": [saved_pressespiegel_summary(item) for item in items]})


@app.get("/pressespiegel/saved/<saved_id>")
def get_saved_pressespiegel(saved_id: str):
    safe_id = secure_filename(saved_id)
    with SAVED_PRESSESPIEGEL_LOCK:
        for item in load_saved_pressespiegel_items():
            if item.get("id") == safe_id:
                return jsonify({"item": item})
    return jsonify({"error": "Gespeicherter Pressespiegel nicht gefunden."}), 404


@app.post("/pressespiegel/saved")
def save_pressespiegel():
    ensure_instance_dirs()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Ungültige Speicherdaten."}), 400

    requested_id = secure_filename(str(payload.get("id") or ""))
    with SAVED_PRESSESPIEGEL_LOCK:
        items = load_saved_pressespiegel_items()
        existing = next((item for item in items if item.get("id") == requested_id), None)
        try:
            item = build_saved_pressespiegel_item(payload, existing)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        items = [candidate for candidate in items if candidate.get("id") != item["id"]]
        items.append(item)
        items.sort(key=lambda candidate: str(candidate.get("updated_at") or ""), reverse=True)
        save_saved_pressespiegel_items(items)

    return jsonify({"item": item, "summary": saved_pressespiegel_summary(item)})


@app.delete("/pressespiegel/saved/<saved_id>")
def delete_saved_pressespiegel(saved_id: str):
    safe_id = secure_filename(saved_id)
    with SAVED_PRESSESPIEGEL_LOCK:
        items = load_saved_pressespiegel_items()
        next_items = [item for item in items if item.get("id") != safe_id]
        if len(next_items) == len(items):
            return jsonify({"error": "Gespeicherter Pressespiegel nicht gefunden."}), 404
        save_saved_pressespiegel_items(next_items)
    return jsonify({"success": True})


@app.post("/pressespiegel/layouts")
def save_pressespiegel_layout():
    ensure_instance_dirs()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Ungültige Layoutdaten."}), 400

    name = str(payload.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Bitte gib einen Layoutnamen ein."}), 400

    raw_layout = payload.get("layout")
    if not isinstance(raw_layout, dict):
        return jsonify({"error": "Ungültige Layoutdaten."}), 400

    _custom_fonts, layouts = load_layout_state()
    try:
        layout = build_layout_from_payload(layouts, raw_layout)
        custom_layout, updated_layouts = save_named_layout(name, layout)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(
        {
            "layout": layout_to_dict(custom_layout) | {"is_custom": True},
            "layouts": layout_payload(updated_layouts),
        }
    )


@app.get("/pressespiegel/auth/freiepresse")
def freie_presse_auth_status():
    return jsonify(freie_presse_auth_status_payload())


@app.post("/pressespiegel/auth/freiepresse/start")
def start_freie_presse_auth():
    started = start_freie_presse_login_thread()
    payload = freie_presse_auth_status_payload()
    payload["started"] = started
    if not started:
        payload["message"] = "Freie-Presse-Login laeuft bereits."
    return jsonify(payload)


@app.get("/pressespiegel/auth/saechsische")
def saechsische_auth_status():
    return jsonify(saechsische_auth_status_payload())


@app.post("/pressespiegel/auth/saechsische/start")
def start_saechsische_auth():
    started = start_saechsische_login_thread()
    payload = saechsische_auth_status_payload()
    payload["started"] = started
    if not started:
        payload["message"] = "Sächsische-Zeitung-Login laeuft bereits."
    return jsonify(payload)


@app.get("/pressespiegel/auth/lvz")
def lvz_auth_status():
    return jsonify(lvz_auth_status_payload())


@app.post("/pressespiegel/auth/lvz/start")
def start_lvz_auth():
    started = start_lvz_login_thread()
    payload = lvz_auth_status_payload()
    payload["started"] = started
    if not started:
        payload["message"] = "Leipziger-Volkszeitung-Login laeuft bereits."
    return jsonify(payload)


@app.get("/pressespiegel/auth/radiodresden")
def radio_dresden_auth_status():
    return jsonify(radio_dresden_auth_status_payload())


@app.post("/pressespiegel/auth/radiodresden/start")
def start_radio_dresden_auth():
    started = start_radio_dresden_login_thread()
    payload = radio_dresden_auth_status_payload()
    payload["started"] = started
    if not started:
        payload["message"] = "Radio-Dresden-Login laeuft bereits."
    return jsonify(payload)


@app.post("/jobs")
def create_job():
    ensure_instance_dirs()
    _custom_fonts, layouts = load_layout_state()
    try:
        sections, section_errors = parse_sections_from_form()
        fallback_urls, fallback_errors = parse_fallback_urls()
        urls = [] if sections else fallback_urls
        if not sections and not urls:
            return jsonify({"error": "Bitte füge mindestens eine gültige Artikel-URL ein."}), 400

        layout, extra = build_layout_from_form(layouts)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    job_id = uuid.uuid4().hex
    source_logo_dir, source_logo_errors = save_source_logo_uploads(job_id)
    with JOBS_LOCK:
        JOBS[job_id] = {
            "id": job_id,
            "state": "queued",
            "progress": 0,
            "status_text": "Wartet auf Verarbeitung",
            "logs": [],
            "preview_url": None,
            "download_url": None,
            "summary": None,
            "input_errors": section_errors + fallback_errors + source_logo_errors,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "layout": layout.name,
            "source_logo_dir": str(source_logo_dir) if source_logo_dir else None,
            **extra,
        }
        save_job_state("pressespiegel", job_id, JOBS[job_id])

    thread = threading.Thread(target=run_job, args=(job_id, urls, sections, layout, source_logo_dir), daemon=True)
    thread.start()
    return jsonify({"job_id": job_id, "status_url": url_for("job_status", job_id=job_id)})


def run_trello_job(job_id: str, action: str, scheduled: bool = False) -> None:
    action_config = TRELLO_ACTIONS[action]
    script_path = TRELLO_DIR / action_config["script"]
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0

    try:
        update_trello_job(job_id, state="running", status_text=action_config["status"])
        if scheduled:
            mark_scheduled_trello_run_running(job_id)
        append_trello_job_log(job_id, f"Starte {action_config['label']} ...")
        process = subprocess.Popen(
            [sys.executable, "-u", str(script_path)],
            cwd=TRELLO_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=creationflags,
        )

        assert process.stdout is not None
        for line in process.stdout:
            append_trello_job_log(job_id, line.rstrip())

        return_code = process.wait()
        if return_code == 0:
            update_trello_job(job_id, state="finished", status_text="Fertig", progress=100)
            finish_scheduled_trello_run(job_id, "finished")
        else:
            error_text = f"Fehlgeschlagen mit Exit-Code {return_code}"
            update_trello_job(
                job_id,
                state="failed",
                status_text=error_text,
                progress=100,
            )
            finish_scheduled_trello_run(job_id, "failed", error_text)
    except Exception as exc:
        update_trello_job(job_id, state="failed", status_text=str(exc), progress=100)
        append_trello_job_log(job_id, f"Fehler: {exc}")
        finish_scheduled_trello_run(job_id, "failed", str(exc))


def finish_scheduled_trello_run(job_id: str, state: str, error: str | None = None) -> None:
    with TRELLO_SCHEDULE_LOCK:
        schedule = load_trello_schedule()
        if schedule.get("last_job_id") != job_id:
            return
        schedule["last_run_state"] = state
        schedule["last_run_error"] = error
        save_trello_schedule(schedule)


def mark_scheduled_trello_run_running(job_id: str) -> None:
    with TRELLO_SCHEDULE_LOCK:
        schedule = load_trello_schedule()
        if schedule.get("last_job_id") == job_id:
            schedule["last_run_state"] = "running"
            save_trello_schedule(schedule)


def create_trello_job_record(action: str, *, scheduled: bool = False) -> str | None:
    job_id = uuid.uuid4().hex
    action_config = TRELLO_ACTIONS[action]
    with TRELLO_JOBS_LOCK:
        if scheduled and any(
            job.get("action") == "mirror" and job.get("state") in {"queued", "running"}
            for job in TRELLO_JOBS.values()
        ):
            return None
        TRELLO_JOBS[job_id] = {
            "id": job_id,
            "action": action,
            "label": action_config["label"],
            "state": "queued",
            "progress": 0,
            "status_text": "Automatische Spiegelung wartet auf Ausführung" if scheduled else "Wartet auf Ausführung",
            "logs": [],
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "trigger": "schedule" if scheduled else "manual",
        }
        save_job_state("trello", job_id, TRELLO_JOBS[job_id])
    return job_id


def launch_trello_job(job_id: str, action: str, *, scheduled: bool = False) -> None:
    thread = threading.Thread(
        target=run_trello_job,
        args=(job_id, action, scheduled),
        daemon=True,
    )
    thread.start()


def check_trello_schedule() -> None:
    now = datetime.now(ZoneInfo("Europe/Berlin"))
    job_id = None
    with TRELLO_SCHEDULE_LOCK:
        schedule = load_trello_schedule()
        if not schedule["enabled"]:
            return
        weekday = schedule["weekday"]
        scheduled_time = datetime_time.fromisoformat(schedule["time"])
        days_since = (now.weekday() - weekday) % 7
        occurrence = datetime.combine(now.date() - timedelta(days=days_since), scheduled_time, tzinfo=now.tzinfo)
        if occurrence > now:
            return
        enabled_at = schedule.get("enabled_at")
        if enabled_at and occurrence < datetime.fromisoformat(enabled_at):
            return
        last_scheduled_for = schedule.get("last_scheduled_for")
        if last_scheduled_for and occurrence <= datetime.fromisoformat(last_scheduled_for):
            return

        schedule["last_scheduled_for"] = occurrence.isoformat(timespec="seconds")
        schedule["last_run_at"] = now.isoformat(timespec="seconds")
        schedule["last_run_state"] = "queued"
        schedule["last_run_error"] = None
        schedule["last_job_id"] = None
        job_id = create_trello_job_record("mirror", scheduled=True)
        if job_id:
            schedule["last_job_id"] = job_id
        else:
            schedule["last_run_state"] = "skipped"
            schedule["last_run_error"] = "Eine manuelle Spiegelung läuft bereits."
        save_trello_schedule(schedule)

    if job_id:
        launch_trello_job(job_id, "mirror", scheduled=True)


def trello_scheduler_loop() -> None:
    while True:
        try:
            check_trello_schedule()
        except Exception:
            app.logger.exception("Fehler beim Prüfen des Trello-Zeitplans")
        _TRELLO_SCHEDULER_WAKE.wait(20)
        _TRELLO_SCHEDULER_WAKE.clear()


def acquire_trello_scheduler_process_lock():
    ensure_instance_dirs()
    lock_file = (INSTANCE_DIR / "trello-mirror-scheduler.lock").open("a+b")
    lock_file.seek(0)
    if os.name == "nt":
        import msvcrt
        if lock_file.seek(0, os.SEEK_END) == 0:
            lock_file.write(b"\0")
            lock_file.flush()
        lock_file.seek(0)
        try:
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            lock_file.close()
            return None
    else:
        import fcntl
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock_file.close()
            return None
    return lock_file


def start_trello_scheduler() -> None:
    global _TRELLO_SCHEDULER_STARTED, _TRELLO_SCHEDULER_LOCK_FILE
    if get_env_value("SPORTWERK_ENV").lower() == "test":
        return
    if get_env_value("FLASK_DEBUG") == "1" and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return
    with _TRELLO_SCHEDULER_START_LOCK:
        if _TRELLO_SCHEDULER_STARTED:
            return
        try:
            lock_file = acquire_trello_scheduler_process_lock()
        except OSError:
            app.logger.exception("Trello-Zeitplan konnte keine Prozesssperre anlegen")
            return
        if lock_file is None:
            return
        _TRELLO_SCHEDULER_LOCK_FILE = lock_file
        thread = threading.Thread(target=trello_scheduler_loop, name="trello-mirror-scheduler", daemon=True)
        thread.start()
        _TRELLO_SCHEDULER_STARTED = True


@app.post("/trello/jobs")
def create_trello_job():
    action = request.form.get("action")
    if not action and request.is_json:
        payload = request.get_json(silent=True) or {}
        action = payload.get("action")
    if action not in TRELLO_ACTIONS:
        return jsonify({"error": "Unbekannte Trello-Aktion."}), 400

    job_id = create_trello_job_record(action)
    assert job_id is not None
    launch_trello_job(job_id, action)
    return jsonify({"job_id": job_id, "status_url": url_for("trello_job_status", job_id=job_id)})


@app.get("/trello/jobs/<job_id>")
def trello_job_status(job_id: str):
    with TRELLO_JOBS_LOCK:
        job = TRELLO_JOBS.get(job_id)
        if job is None:
            job = load_job_state("trello", job_id)
            if job is None:
                return jsonify({"error": "Job nicht gefunden."}), 404
            TRELLO_JOBS[job_id] = job
        return jsonify(job)


def run_participation_job(job_id: str, payload: dict[str, str]) -> None:
    job_dir = PARTICIPATION_OUTPUT_DIR / job_id
    zip_path = job_dir / "Teilnahmebedingungen.zip"

    try:
        update_participation_job(job_id, state="running", status_text="Dokumente werden erstellt", progress=20)
        append_participation_job_log(job_id, "Starte Dokumentenerstellung ...")
        module = load_participation_module()
        result = module.generate_participation_documents(
            club_name=payload["club_name"],
            opponent=payload["opponent"],
            game_day=payload["game_day"],
            output_dir=job_dir,
            question=payload.get("question") or None,
            caption=payload.get("caption") or None,
            include_caption=payload.get("include_caption", True) is True or str(payload.get("include_caption", "true")).strip().lower() in {"true", "1", "on", "yes"},
        )

        update_participation_job(job_id, status_text="ZIP wird vorbereitet", progress=82)
        append_participation_job_log(job_id, f"Erstellt: {result.terms_path.name}")
        if result.caption_path is not None:
            append_participation_job_log(job_id, f"Erstellt: {result.caption_path.name}")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(result.terms_path, result.terms_path.name)
            if result.caption_path is not None:
                archive.write(result.caption_path, result.caption_path.name)

        update_participation_job(
            job_id,
            state="finished",
            status_text="Fertig",
            progress=100,
            download_url=f"/teilnahmebedingungen/jobs/{job_id}/download",
            summary={
                "question": result.question,
                "caption": result.caption,
                "include_caption": result.caption_path is not None,
                "files": [result.terms_path.name] + ([result.caption_path.name] if result.caption_path else []),
            },
        )
        append_participation_job_log(job_id, "Download ist bereit.")
    except Exception as exc:
        update_participation_job(job_id, state="failed", status_text=str(exc), progress=100)
        append_participation_job_log(job_id, f"Fehler: {exc}")


@app.post("/teilnahmebedingungen/jobs")
def create_participation_job():
    ensure_instance_dirs()
    payload = request.form.to_dict()
    if request.is_json:
        payload.update(request.get_json(silent=True) or {})

    club_name = (payload.get("club_name") or "").strip()
    opponent = (payload.get("opponent") or "").strip()
    game_day = (payload.get("game_day") or "").strip()
    question = (payload.get("question") or "").strip()
    caption = (payload.get("caption") or "").strip()
    include_caption_raw = payload.get("include_caption", "true")
    if isinstance(include_caption_raw, bool):
        include_caption = include_caption_raw
    elif isinstance(include_caption_raw, str) and include_caption_raw.strip().lower() in {"true", "1", "on", "yes", "false", "0", "off", "no", ""}:
        include_caption = include_caption_raw.strip().lower() in {"true", "1", "on", "yes"}
    else:
        return jsonify({"error": "Bitte wähle eine gültige Caption-Option aus."}), 400
    raw_mode = payload.get("mode", "auto")
    mode = raw_mode.strip().lower() if isinstance(raw_mode, str) else ""

    if mode not in {"auto", "manual"}:
        return jsonify({"error": "Bitte wähle eine gültige Texterstellung aus."}), 400
    if mode == "manual" and (not question or (include_caption and not caption)):
        missing = "Gewinnspielfrage" if not question else "Caption"
        return jsonify({"error": f"Im manuellen Modus muss {missing} ausgefüllt sein."}), 400

    if not club_name:
        return jsonify({"error": "Bitte gib einen Verein an."}), 400
    if not opponent:
        return jsonify({"error": "Bitte gib einen Gegner an."}), 400
    if not game_day:
        return jsonify({"error": "Bitte gib ein Spieldatum an."}), 400

    job_id = uuid.uuid4().hex
    with PARTICIPATION_JOBS_LOCK:
        PARTICIPATION_JOBS[job_id] = {
            "id": job_id,
            "state": "queued",
            "progress": 0,
            "status_text": "Wartet auf Ausführung",
            "logs": [],
            "download_url": None,
            "summary": None,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        save_job_state("teilnahmebedingungen", job_id, PARTICIPATION_JOBS[job_id])

    thread_payload = {
        "club_name": club_name,
        "opponent": opponent,
        "game_day": game_day,
        "question": question,
        "caption": caption,
        "include_caption": include_caption,
    }
    thread = threading.Thread(target=run_participation_job, args=(job_id, thread_payload), daemon=True)
    thread.start()
    return jsonify({"job_id": job_id, "status_url": url_for("participation_job_status", job_id=job_id)})


@app.post("/teilnahmebedingungen/question")
def generate_participation_question():
    payload = request.get_json(silent=True) or {}
    club_name = str(payload.get("club_name") or "").strip()
    game_day = str(payload.get("game_day") or "").strip()
    if not club_name:
        return jsonify({"error": "Bitte gib zuerst einen Verein an."}), 400
    if not game_day:
        return jsonify({"error": "Bitte gib zuerst ein Spieldatum an."}), 400
    try:
        module = load_participation_module()
        question = module.create_question(club_name, module.parse_game_day(game_day))
    except Exception:
        app.logger.exception("KI-Gewinnspielfrage konnte nicht erstellt werden")
        return jsonify({"error": "Die Frage konnte gerade nicht generiert werden. Bitte prüfe die KI-Konfiguration und versuche es erneut."}), 502
    if not question:
        return jsonify({"error": "Die KI hat keine Frage zurückgegeben. Bitte versuche es erneut."}), 502
    return jsonify({"question": question})


@app.get("/teilnahmebedingungen/jobs/<job_id>")
def participation_job_status(job_id: str):
    with PARTICIPATION_JOBS_LOCK:
        job = PARTICIPATION_JOBS.get(job_id)
        if job is None:
            job = load_job_state("teilnahmebedingungen", job_id)
            if job is None:
                return jsonify({"error": "Job nicht gefunden."}), 404
            PARTICIPATION_JOBS[job_id] = job
        return jsonify(job)


@app.get("/teilnahmebedingungen/jobs/<job_id>/download")
def download_participation_documents(job_id: str):
    zip_path = PARTICIPATION_OUTPUT_DIR / job_id / "Teilnahmebedingungen.zip"
    if not zip_path.exists():
        return redirect(url_for("participation_tool"))
    return send_file(zip_path, as_attachment=True, download_name="Teilnahmebedingungen.zip", mimetype="application/zip")


@app.get("/jobs/<job_id>")
def job_status(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            job = load_job_state("pressespiegel", job_id)
            if job is None:
                return jsonify({"error": "Job nicht gefunden."}), 404
            JOBS[job_id] = job
        return jsonify(job)


@app.get("/jobs/<job_id>/preview")
def preview_pdf(job_id: str):
    output_path = OUTPUT_DIR / f"pressespiegel_{job_id}.pdf"
    if not output_path.exists():
        return redirect(url_for("index"))
    return send_file(output_path, as_attachment=False, download_name="pressespiegel.pdf", mimetype="application/pdf")


@app.get("/jobs/<job_id>/download")
def download_pdf(job_id: str):
    output_path = OUTPUT_DIR / f"pressespiegel_{job_id}.pdf"
    if not output_path.exists():
        return redirect(url_for("index"))
    return send_file(output_path, as_attachment=True, download_name="pressespiegel.pdf", mimetype="application/pdf")


start_trello_scheduler()


if __name__ == "__main__":
    ensure_instance_dirs()
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
