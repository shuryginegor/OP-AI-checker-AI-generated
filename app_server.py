#!/usr/bin/env python3
"""
Единый Python-сервер платформы контроля качества онлайн-занятий «Олимпиадные Практики».

Объединяет на одном порту (по умолчанию 3000):
- FastAPI REST API (/api/*) с HMAC-сессиями, Email OTP, 2FA и строгим RBAC (curator / senior_curator)
- Автоматическую фоновую синхронизацию Контур.Толка (раз в 5 мин)
- Автоматическую архивацию записей, транскриптов и саммари в подпапки Яндекс.Диска (строго без автозапуска ИИ)
- Очередь ИИ-проверок (строго по клику куратора, по 1 лекции, чтение из папки Яндекс.Диска)
- Ежедневное сжатое резервное копирование и кольцевые бэкапы
- Серверную генерацию отчётов Excel (.xlsx) через openpyxl
- Раздачу собранного фронтенда (dist/) или проксирование на Vite в dev-режиме (APP_DEV_MODE=1)
"""

from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import uuid

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
import httpx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
import uvicorn

import ai_gigachat
from py_db import (
    DEFAULT_CRITICAL_CRITERIA_LIST,
    DEFAULT_FACTORY_PROMPT,
    GIGACHAT_MODEL_CHAIN,
    SUPERADMIN_EMAIL,
    db,
    extract_ktalk_recording_key_from_url,
    normalize_url_key,
)
from py_email import send_otp_email
from py_ktalk_sync import is_ktalk_sync_configured, ktalk_sync_manager
from py_yd_admin_routes import create_yd_admin_router
from testing_config import is_testing_mode
import yandex_disk_backend
import yd_disk_client

# ==============================================================================
# КОНФИГУРАЦИЯ И БЕЗОПАСНОСТЬ
# ==============================================================================

TOKEN_SECRET = os.getenv("TOKEN_SECRET") or "olymp-secret-key-2026-checker-secret-secure-salt-2026"
SESSION_TTL_MS = 10 * 24 * 60 * 60 * 1000
OTP_TTL_MS = 5 * 60 * 1000
MAX_STAGE_TIMEOUT_SEC = 30 * 60

ACTIVE_TASK_STATUSES = {"pending", "downloading", "extracting", "uploading", "analyzing"}
ACTIVE_YD_STATUSES = {"pending", "downloading", "uploading", "publishing"}

ROOT_DIR = Path(__file__).resolve().parent
DIST_DIR = ROOT_DIR / "dist"
PUBLIC_DIR = ROOT_DIR / "public"
DEV_MODE = os.getenv("APP_DEV_MODE", "").strip() == "1"
VITE_PORT = int(os.getenv("VITE_INTERNAL_PORT") or "5173")

# Rate limiter: 60 запросов в минуту с одного IP на auth/2FA маршруты
_rate_limit_buckets: Dict[str, Dict[str, Any]] = {}

# Глобальное состояние очередей и фоновых процессов
_ai_queue_lock = asyncio.Lock()
_ai_queue_wakeup = False
_ai_active_task_id: Optional[str] = None
_ai_worker_task: Optional[asyncio.Task] = None

_archive_queue_lock = asyncio.Lock()
_archive_queue_wakeup = False
_archive_queue_force_once = False
_archive_worker_task: Optional[asyncio.Task] = None

_yd_transfer_lock = asyncio.Lock()
_yd_transfer_wakeup = False
_yd_transfer_worker_task: Optional[asyncio.Task] = None

_bg_tasks: List[asyncio.Task] = []
_vite_proc: Optional[subprocess.Popen] = None
_http_proxy_client: Optional[httpx.AsyncClient] = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for") or ""
    if fwd:
        return fwd.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def _check_rate_limit(request: Request) -> None:
    ip = _client_ip(request)
    now = time.time() * 1000.0
    entry = _rate_limit_buckets.get(ip)
    if not entry or now > entry["resetAt"]:
        _rate_limit_buckets[ip] = {"count": 1, "resetAt": now + 60_000.0}
        return
    entry["count"] += 1
    if entry["count"] > 60:
        raise HTTPException(
            status_code=429,
            detail={"success": False, "message": "Слишком много запросов. Повторите попытку через минуту."},
        )


def _generate_otp_code() -> str:
    return str(secrets.randbelow(900_000) + 100_000)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(raw: str) -> bytes:
    pad = "=" * ((4 - len(raw) % 4) % 4)
    return base64.urlsafe_b64decode(raw + pad)


def create_session_token(curator: Dict[str, Any]) -> str:
    payload_obj = {
        "email": str(curator["email"]).lower().strip(),
        "role": curator["role"],
        "ts": int(time.time() * 1000),
    }
    payload_b64 = _b64url_encode(json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(TOKEN_SECRET.encode("utf-8"), f"curator_session:{payload_b64}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return f"cs.{payload_b64}.{sig}"


def verify_session_token(token: str) -> Optional[Dict[str, Any]]:
    if not token or not token.startswith("cs."):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    payload_b64, sig = parts[1], parts[2]
    expected_sig = hmac.new(
        TOKEN_SECRET.encode("utf-8"),
        f"curator_session:{payload_b64}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        parsed = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    ts = int(parsed.get("ts") or 0)
    if (int(time.time() * 1000) - ts) > SESSION_TTL_MS:
        return None
    return parsed


def is_senior_curator(curator: Optional[Dict[str, Any]]) -> bool:
    if not curator:
        return False
    return curator.get("role") == "senior_curator" or str(curator.get("email") or "").lower().strip() == SUPERADMIN_EMAIL


def sanitize_task_for_role(task: Optional[Dict[str, Any]], senior: bool) -> Optional[Dict[str, Any]]:
    if not task:
        return None
    if senior:
        return dict(task)
    cleaned = dict(task)
    for key in ("tokenUsage", "framesUploaded", "framesPlanned", "modelAttempts"):
        cleaned.pop(key, None)
    tm = cleaned.get("talkMetadata")
    if isinstance(tm, dict):
        tm_clean = dict(tm)
        tm_clean.pop("framesUploaded", None)
        tm_clean.pop("framesPlanned", None)
        cleaned["talkMetadata"] = tm_clean
    return cleaned


def validate_lecture_url(raw_url: str) -> Tuple[bool, str, bool]:
    """Проверяет ссылку (КТалк или публичный Яндекс.Диск). Возвращает (valid, err_or_clean, is_yd)."""
    trimmed = (raw_url or "").strip()
    if not trimmed:
        return False, "Укажите ссылку на запись занятия.", False
    try:
        parsed = urlparse(trimmed)
    except Exception:
        return False, "Некорректный формат URL.", False

    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and yandex_disk_backend.is_yandex_disk_url(trimmed):
        return False, "Укажите защищённую ссылку HTTPS на Яндекс.Диск (https://disk.yandex.ru/... или https://yadi.sk/...).", True

    if yandex_disk_backend.is_yandex_disk_url(trimmed):
        try:
            clean_yd = yandex_disk_backend.validate_yandex_disk_public_url(trimmed)
            return True, clean_yd, True
        except ValueError as ve:
            return False, str(ve), True

    if parsed.scheme not in ("http", "https") or not host:
        return False, "Некорректный формат URL.", False

    # Запрещаем локальные / приватные адреса для KTalk
    try:
        yandex_disk_backend.assert_safe_remote_url(trimmed)
    except ValueError as ve:
        return False, str(ve), False

    if "ktalk.ru" not in host and "/recordings/" not in (parsed.path or "") and "/records/" not in (parsed.path or ""):
        return False, "Разрешены только ссылки на Контур.Толк (ktalk.ru) или публичные ссылки Яндекс.Диска (disk.yandex.ru / yadi.sk).", False

    return True, trimmed, False


async def get_authenticated_curator(request: Request) -> Dict[str, Any]:
    auth_header = request.headers.get("authorization") or ""
    token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
    payload = verify_session_token(token)
    if not payload:
        raise HTTPException(
            status_code=401,
            detail={"success": False, "code": "UNAUTHORIZED", "message": "Недействительная или истекшая сессия. Пожалуйста, войдите снова."},
        )
    curator = await db.get_curator_by_email(str(payload.get("email") or ""))
    if not curator:
        raise HTTPException(
            status_code=401,
            detail={"success": False, "code": "REVOKED", "message": "Ваш аккаунт куратора был удален из системы."},
        )
    if curator.get("status") == "blocked":
        raise HTTPException(
            status_code=403,
            detail={"success": False, "code": "BLOCKED", "message": "Ваш аккаунт куратора заблокирован старшим администратором."},
        )
    return curator


async def require_senior_curator(curator: Dict[str, Any] = Depends(get_authenticated_curator)) -> Dict[str, Any]:
    if not is_senior_curator(curator):
        raise HTTPException(
            status_code=403,
            detail={"success": False, "code": "FORBIDDEN", "message": "Доступ разрешен только старшим кураторам."},
        )
    return curator


# ==============================================================================
# ОЧЕРЕДЬ АВТОМАТИЧЕСКОЙ АРХИВАЦИИ КТАЛК -> ЯНДЕКС.ДИСК
# ==============================================================================

def select_archive_candidates_for_mode(
    pending: List[Dict[str, Any]],
    testing_mode: bool,
    force_manual: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    В режиме продакшена (TESTING_MODE=false) или при явном ручном запуске возвращает
    всю очередь FIFO на последовательную выгрузку по одной лекции.
    В тестовом режиме (TESTING_MODE=true) автоматическая выгрузка при старте и
    синхронизации полностью отключена — ни одна лекция не уходит без ручного запуска.
    """
    if not pending:
        return [], []
    if not testing_mode or force_manual:
        return list(pending), []
    return [], list(pending)


async def get_effective_yd_runtime() -> Tuple[Dict[str, Any], bool]:
    cfg = await db.get_yandex_disk_settings()
    try:
        yandex_disk_backend.set_runtime_disk_folder(cfg.get("diskFolder"))
    except ValueError:
        pass
    policy = str(cfg.get("testingModePolicy") or "env").lower()
    if policy == "test":
        eff_test = True
    elif policy == "production":
        eff_test = False
    else:
        eff_test = is_testing_mode()
    return cfg, eff_test


async def _process_archive_queue_loop() -> None:
    global _archive_queue_wakeup, _archive_queue_force_once
    if _archive_queue_lock.locked():
        _archive_queue_wakeup = True
        return
    async with _archive_queue_lock:
        while True:
            _archive_queue_wakeup = False
            yd_cfg, testing_mode = await get_effective_yd_runtime()
            force_now = _archive_queue_force_once
            _archive_queue_force_once = False
            if not yd_cfg.get("autoArchiveEnabled", True) and not force_now:
                break

            pending = await db.get_pending_archive_lessons_fifo()
            if not pending:
                if not _archive_queue_wakeup:
                    break
                continue

            to_process, to_skip = select_archive_candidates_for_mode(
                pending,
                testing_mode,
                force_manual=force_now,
            )

            if to_skip:
                skip_reason = (
                    "Пропущено в тестовом режиме (TESTING_MODE=true): автоматическая выгрузка с Контур.Толка "
                    "при запуске и синхронизации отключена. При необходимости любую лекцию можно выгрузить "
                    "вручную кнопкой на карточке."
                )
                for skipped_lesson in to_skip:
                    await db.upsert_lesson(
                        {
                            **skipped_lesson,
                            "archiveStatus": "skipped_test",
                            "archiveProgressPct": 0,
                            "archiveError": skip_reason,
                            "updatedAt": _now_iso(),
                        },
                        sync_backup=False,
                    )
                await db.create_lessons_backup()
                await db.log_audit_event(
                    "system@olympiadpractices.ru",
                    "system",
                    "LESSON_ARCHIVE_SKIPPED_TEST_MODE",
                    to_skip[0]["id"],
                    f"TESTING_MODE=true: пропущено {len(to_skip)} лекций, автоматическая выгрузка при старте отключена.",
                    "127.0.0.1",
                )

            if not to_process:
                if not _archive_queue_wakeup:
                    break
                continue

            yd_token = yandex_disk_backend.get_yandex_disk_token()
            api_key = (os.getenv("TALK_API_KEY") or "").strip()
            if not yd_token or not api_key:
                err_msg = (
                    "Не задан YANDEX_DISK_TOKEN в .env на сервере — автоматическая выгрузка с Контур.Толка на Яндекс.Диск невозможна."
                    if not yd_token
                    else "Не задан TALK_API_KEY в .env на сервере — скачивание записи из Контур.Толка невозможно."
                )
                for target_les in to_process:
                    await db.upsert_lesson(
                        {
                            **target_les,
                            "archiveStatus": "failed",
                            "archiveProgressPct": 100,
                            "archiveError": err_msg,
                            "updatedAt": _now_iso(),
                        },
                        sync_backup=False,
                    )
                    await db.log_audit_event(
                        "system@olympiadpractices.ru",
                        "system",
                        "LESSON_ARCHIVE_FAILED",
                        target_les["id"],
                        err_msg,
                        "127.0.0.1",
                    )
                await db.create_lessons_backup()
                break

            lesson = to_process[0]
            await _archive_single_lesson(lesson)


def format_exception_as_interpreter_trace(exc: Exception) -> str:
    """
    Форматирует исключение ровно в таком виде, в каком его бросает интерпретатор Python,
    включая тип ошибки (ValueError, TypeError, RuntimeError и т.д.), сообщение и стек вызовов.
    """
    tb = traceback.format_exc().strip()
    if tb and not tb.startswith("NoneType"):
        return tb
    exc_type = type(exc).__name__
    exc_msg = str(exc).strip()
    return f"{exc_type}: {exc_msg}" if exc_msg else f"{exc_type}: (ошибка без описания)"


async def _archive_single_lesson(lesson: Dict[str, Any]) -> Dict[str, Any]:
    lid = lesson["id"]
    now = _now_iso()

    async def on_progress(stage: str, pct: int) -> None:
        await db.upsert_lesson(
            {
                **lesson,
                "archiveStatus": stage,
                "archiveProgressPct": pct,
                "archiveError": None,
                "updatedAt": _now_iso(),
            },
            sync_backup=False,
        )

    try:
        await get_effective_yd_runtime()
        res = await yandex_disk_backend.archive_ktalk_lesson_to_yandex_disk(lesson, progress_cb=on_progress)
        updated_lesson = await db.upsert_lesson(
            {
                **lesson,
                "yandexDiskFolderPath": res["subfolderPath"],
                "yandexFolderUrl": res["publicUrl"],
                "yandexPublicKey": res.get("publicKey"),
                "yandexResourceId": res.get("resourceId"),
                "yandexVideoFile": res.get("videoFile"),
                "yandexTranscriptFile": res.get("transcriptFile"),
                "hasVideo": bool(res.get("hasVideo", True)),
                "hasTranscript": bool(res.get("hasTranscript")),
                "routingStatus": res.get("routingStatus"),
                "routingDetails": res.get("routingDetails"),
                "matchedGroupFolder": res.get("matchedGroupFolder"),
                "matchedSubgroupFolder": res.get("matchedSubgroupFolder"),
                "parsedLessonTitle": res.get("parsedLessonTitle"),
                "archiveStatus": "ready",
                "archiveProgressPct": 100,
                "archiveError": None,
                "updatedAt": _now_iso(),
            },
            sync_backup=True,
        )

        # Синхронизируем с таблицей yandex_disk_transfers для полной совместимости и бэкапов
        await db.upsert_yandex_disk_transfer(
            {
                "id": f"yd_auto_{lid}",
                "recordingKey": lesson.get("recordingKey"),
                "sourceUrl": lesson.get("ktalkUrl") or "",
                "meetingTitle": lesson.get("title") or "",
                "meetingDescription": lesson.get("description") or "",
                "meetingDate": lesson.get("lessonDate") or "",
                "duration": lesson.get("duration") or "",
                "authorName": lesson.get("organizerName") or lesson.get("teacherName") or "",
                "authorLogin": lesson.get("organizerLogin") or "",
                "authorEmail": lesson.get("organizerEmail") or "",
                "roomName": lesson.get("roomName") or "",
                "fileName": res.get("videoFile") or "video.mp4",
                "diskFolder": res["subfolderPath"],
                "diskPath": f"{res['subfolderPath'].rstrip('/')}/{res.get('videoFile') or 'video.mp4'}",
                "publicUrl": res["publicUrl"],
                "publicKey": res.get("publicKey"),
                "resourceId": res.get("resourceId"),
                "status": "completed",
                "progressPct": 100,
                "fileSizeBytes": res.get("fileSizeBytes"),
                "errorMessage": None,
                "initiatorEmail": "auto_archive@olympiadpractices.ru",
                "rawMetadata": lesson.get("metadata"),
                "createdAt": now,
                "updatedAt": _now_iso(),
                "completedAt": _now_iso(),
            },
            sync_backup=True,
        )

        routing_tag = res.get("routingStatus") or "auto"
        await db.log_audit_event(
            "system@olympiadpractices.ru",
            "system",
            "LESSON_ARCHIVED_TO_YANDEX_DISK",
            lid,
            f"Запись и транскрипт выгружены на Яндекс.Диск [маршрут={routing_tag}]: {res['subfolderPath']} -> {res['publicUrl']}",
            "127.0.0.1",
        )
        return updated_lesson

    except Exception as exc:
        err_msg = format_exception_as_interpreter_trace(exc)
        print(f"[Archive Worker] ❌ Ошибка архивации {lid}:\n{err_msg}", flush=True)
        updated_lesson = await db.upsert_lesson(
            {
                **lesson,
                "archiveStatus": "failed",
                "archiveProgressPct": 100,
                "archiveError": err_msg,
                "updatedAt": _now_iso(),
            },
            sync_backup=True,
        )
        await db.log_audit_event(
            "system@olympiadpractices.ru",
            "system",
            "LESSON_ARCHIVE_FAILED",
            lid,
            f"Не удалось выгрузить занятие на Яндекс.Диск: {err_msg[:400]}",
            "127.0.0.1",
        )
        return updated_lesson


def trigger_archive_queue(force_once: bool = False) -> None:
    global _archive_worker_task, _archive_queue_wakeup, _archive_queue_force_once
    if force_once:
        _archive_queue_force_once = True
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _archive_worker_task and not _archive_worker_task.done():
        _archive_queue_wakeup = True
        return
    _archive_worker_task = loop.create_task(_process_archive_queue_loop())


# ==============================================================================
# ОЧЕРЕДЬ РУЧНЫХ ВЫГРУЗОК YANDEX_DISK_TRANSFERS (ДЛЯ API СОВМЕСТИМОСТИ)
# ==============================================================================

async def _process_yd_transfer_queue() -> None:
    global _yd_transfer_wakeup
    if _yd_transfer_lock.locked():
        _yd_transfer_wakeup = True
        return
    async with _yd_transfer_lock:
        while True:
            _yd_transfer_wakeup = False
            all_tr = await db.get_all_yandex_disk_transfers()
            pending = [t for t in all_tr if t.get("status") == "pending"]
            pending.sort(key=lambda x: (str(x.get("createdAt") or ""), str(x.get("id") or "")))
            if not pending:
                if not _yd_transfer_wakeup:
                    break
                continue
            tr = pending[0]
            await _execute_single_yd_transfer(tr)


async def _execute_single_yd_transfer(tr: Dict[str, Any]) -> None:
    tid = tr["id"]
    token = yandex_disk_backend.get_yandex_disk_token()
    api_key = (os.getenv("TALK_API_KEY") or "").strip()
    if not token:
        err = "Не задан YANDEX_DISK_TOKEN в .env на сервере."
        await db.upsert_yandex_disk_transfer({**tr, "status": "failed", "progressPct": 100, "errorMessage": err, "updatedAt": _now_iso()})
        await db.log_audit_event(tr.get("initiatorEmail") or "system", "system", "YANDEX_DISK_TRANSFER_FAILED", tid, err, "127.0.0.1")
        return
    if not api_key:
        err = "Не задан TALK_API_KEY в .env на сервере для скачивания записи с Контур.Толка."
        await db.upsert_yandex_disk_transfer({**tr, "status": "failed", "progressPct": 100, "errorMessage": err, "updatedAt": _now_iso()})
        await db.log_audit_event(tr.get("initiatorEmail") or "system", "system", "YANDEX_DISK_TRANSFER_FAILED", tid, err, "127.0.0.1")
        return

    pseudo_lesson = {
        "id": f"tr_{tid}",
        "recordingKey": tr.get("recordingKey"),
        "ktalkUrl": tr.get("sourceUrl"),
        "title": tr.get("meetingTitle") or tr.get("fileName"),
        "description": tr.get("meetingDescription") or "",
        "lessonDate": tr.get("meetingDate") or "",
        "duration": tr.get("duration") or "",
        "organizerName": tr.get("authorName") or "",
        "organizerLogin": tr.get("authorLogin") or "",
        "organizerEmail": tr.get("authorEmail") or "",
        "roomName": tr.get("roomName") or "",
        "metadata": tr.get("rawMetadata") or {},
    }

    async def on_prog(stage: str, pct: int) -> None:
        await db.upsert_yandex_disk_transfer({**tr, "status": stage, "progressPct": pct, "updatedAt": _now_iso()}, sync_backup=False)

    try:
        res = await yandex_disk_backend.archive_ktalk_lesson_to_yandex_disk(pseudo_lesson, progress_cb=on_prog)
        now = _now_iso()
        await db.upsert_yandex_disk_transfer(
            {
                **tr,
                "diskFolder": res["subfolderPath"],
                "diskPath": f"{res['subfolderPath'].rstrip('/')}/{res.get('videoFile') or tr['fileName']}",
                "publicUrl": res["publicUrl"],
                "publicKey": res.get("publicKey"),
                "resourceId": res.get("resourceId"),
                "status": "completed",
                "progressPct": 100,
                "fileSizeBytes": res.get("fileSizeBytes"),
                "errorMessage": None,
                "updatedAt": now,
                "completedAt": now,
            }
        )
        # Если в lessons есть карточка с этим recording_key — обновим её папку
        if tr.get("recordingKey"):
            les = await db.get_lesson_by_recording_key(tr["recordingKey"])
            if les:
                await db.upsert_lesson(
                    {
                        **les,
                        "yandexDiskFolderPath": res["subfolderPath"],
                        "yandexFolderUrl": res["publicUrl"],
                        "yandexPublicKey": res.get("publicKey"),
                        "yandexResourceId": res.get("resourceId"),
                        "yandexVideoFile": res.get("videoFile"),
                        "yandexTranscriptFile": res.get("transcriptFile"),
                        "hasVideo": True,
                        "hasTranscript": bool(res.get("hasTranscript")),
                        "archiveStatus": "ready",
                        "archiveProgressPct": 100,
                        "archiveError": None,
                        "updatedAt": now,
                    }
                )
        await db.log_audit_event(
            tr.get("initiatorEmail") or "system",
            "curator",
            "YANDEX_DISK_TRANSFER_COMPLETED",
            tid,
            f"Лекция выгружена на Яндекс.Диск: {res['publicUrl']}",
            "127.0.0.1",
        )
    except Exception as exc:
        err = format_exception_as_interpreter_trace(exc)
        await db.upsert_yandex_disk_transfer({**tr, "status": "failed", "progressPct": 100, "errorMessage": err, "updatedAt": _now_iso()})
        await db.log_audit_event(tr.get("initiatorEmail") or "system", "system", "YANDEX_DISK_TRANSFER_FAILED", tid, err[:400], "127.0.0.1")


def trigger_yd_transfer_queue() -> None:
    global _yd_transfer_worker_task, _yd_transfer_wakeup
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _yd_transfer_worker_task and not _yd_transfer_worker_task.done():
        _yd_transfer_wakeup = True
        return
    _yd_transfer_worker_task = loop.create_task(_process_yd_transfer_queue())


# ==============================================================================
# ОЧЕРЕДЬ ИИ-ПРОВЕРОК (СТРОГО ПО ОДНОЙ, ТОЛЬКО ПО КЛИКУ КУРАТОРА)
# ==============================================================================

async def _run_single_ai_pipeline_task(task: Dict[str, Any]) -> None:
    global _ai_active_task_id
    task_id = task["id"]
    _ai_active_task_id = task_id
    await db.update_lecture_task_progress(task_id, "downloading", 15, extras={"errorMessage": None})

    cmd = [
        sys.executable,
        str(ROOT_DIR / "ktalk_gigachat_pipeline.py"),
        task_id,
        task["lectureUrl"],
        task["teacherName"],
        task.get("subject") or "",
        task.get("groupName") or "",
        task.get("curatorEmail") or "",
        task.get("additionalInfo") or "",
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(ROOT_DIR),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    last_stage_time = time.monotonic()
    stdout_chunks: List[bytes] = []
    stderr_lines: List[str] = []

    async def read_stdout() -> None:
        assert proc.stdout is not None
        while True:
            chunk = await proc.stdout.read(65536)
            if not chunk:
                break
            stdout_chunks.append(chunk)

    async def read_stderr() -> None:
        nonlocal last_stage_time
        assert proc.stderr is not None
        while True:
            raw_line = await proc.stderr.readline()
            if not raw_line:
                break
            last_stage_time = time.monotonic()
            text = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if text:
                stderr_lines.append(text)
                print(f"[AI Pipeline {task_id}] {text}", flush=True)
            m = re.search(r"\[STAGE\]\s+(downloading|extracting|uploading|analyzing)", text)
            if m:
                st = m.group(1)
                pct = {"downloading": 15, "extracting": 40, "uploading": 65, "analyzing": 85}.get(st, 15)
                await db.update_lecture_task_progress(task_id, st, pct)

    async def watchdog() -> None:
        while proc.returncode is None:
            await asyncio.sleep(5)
            if (time.monotonic() - last_stage_time) > MAX_STAGE_TIMEOUT_SEC:
                try:
                    proc.kill()
                except Exception:
                    pass
                break

    watch_task = asyncio.create_task(watchdog())
    try:
        await asyncio.gather(read_stdout(), read_stderr())
        ret_code = await proc.wait()
    finally:
        watch_task.cancel()
        try:
            await watch_task
        except asyncio.CancelledError:
            pass

    stdout_str = b"".join(stdout_chunks).decode("utf-8", errors="replace").strip()
    lines = [ln.strip() for ln in stdout_str.splitlines() if ln.strip()]

    result_obj: Optional[Dict[str, Any]] = None
    if lines:
        for cand in reversed(lines):
            if cand.startswith("{"):
                try:
                    result_obj = json.loads(cand)
                    break
                except Exception:
                    pass

    if ret_code == 0 and isinstance(result_obj, dict):
        task_data = result_obj.get("task") if isinstance(result_obj.get("task"), dict) else result_obj
        raw_score = task_data.get("totalScore")
        has_valid_score = isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool)
        is_explicit_failed = (
            task_data.get("status") == "failed"
            or bool(task_data.get("isCorrupted"))
            or not result_obj.get("success", True)
        )
        is_missing_score = not is_explicit_failed and not has_valid_score
        is_failed = is_explicit_failed or is_missing_score
        if is_failed:
            if is_missing_score:
                err_reason = (
                    "Пайплайн завершился без итоговой оценки (totalScore). "
                    "Сырой ответ сохранён для диагностики — повторите проверку."
                )
            else:
                err_reason = (
                    task_data.get("errorMessage")
                    or result_obj.get("error")
                    or "Нейросеть вернула ошибку или некорректный формат отчёта."
                )
            await db.update_lecture_task_progress(
                task_id,
                "failed",
                100,
                total_score=None,
                positive_highlights=task_data.get("positiveHighlights") or [],
                recommendations=task_data.get("recommendations") or [],
                criteria=task_data.get("criteria") or [],
                critical_violations=task_data.get("criticalViolations") or [],
                talk_metadata=task_data.get("talkMetadata"),
                is_corrupted=bool(task_data.get("isCorrupted")) or is_missing_score,
                raw_broken_response=task_data.get("rawBrokenResponse") or (stdout_str if is_missing_score else None),
                teacher_name=task_data.get("teacherName") or task["teacherName"],
                subject=task_data.get("subject") or task.get("subject"),
                extras={
                    "errorMessage": err_reason,
                    "aiModel": task_data.get("aiModel"),
                    "framesUploaded": task_data.get("framesUploaded"),
                    "framesPlanned": task_data.get("framesPlanned"),
                    "modelAttempts": task_data.get("modelAttempts"),
                },
            )
            await db.log_audit_event(
                task.get("curatorEmail") or "system",
                "system",
                "KTALK_PIPELINE_FAILED",
                task_id,
                f"Ошибка проверки: {err_reason}",
                "127.0.0.1",
            )
        else:
            normalized_score = int(round(float(raw_score)))
            await db.update_lecture_task_progress(
                task_id,
                "completed",
                100,
                total_score=normalized_score,
                positive_highlights=task_data.get("positiveHighlights") or [],
                recommendations=task_data.get("recommendations") or [],
                criteria=task_data.get("criteria") or [],
                critical_violations=task_data.get("criticalViolations") or [],
                talk_metadata=task_data.get("talkMetadata"),
                is_corrupted=False,
                raw_broken_response="",
                teacher_name=task_data.get("teacherName") or task["teacherName"],
                subject=task_data.get("subject") or task.get("subject"),
                extras={
                    "errorMessage": None,
                    "applicableCount": task_data.get("applicableCount"),
                    "earnedPoints": task_data.get("earnedPoints"),
                    "maxPoints": task_data.get("maxPoints"),
                    "aiModel": task_data.get("aiModel"),
                    "tokenUsage": task_data.get("tokenUsage"),
                    "framesUploaded": task_data.get("framesUploaded"),
                    "framesPlanned": task_data.get("framesPlanned"),
                    "modelAttempts": task_data.get("modelAttempts"),
                },
            )
            await db.log_audit_event(
                task.get("curatorEmail") or "system",
                "system",
                "KTALK_TASK_COMPLETED",
                task_id,
                f"Оценка {normalized_score}/100 ({task_data.get('aiModel') or 'GigaChat'})",
                "127.0.0.1",
            )
    else:
        tail_err = "\n".join(stderr_lines[-20:]) if stderr_lines else f"Код возврата {ret_code}"
        await db.update_lecture_task_progress(
            task_id,
            "failed",
            100,
            total_score=None,
            is_corrupted=True,
            raw_broken_response=stdout_str or tail_err,
            extras={"errorMessage": tail_err},
        )
        await db.log_audit_event(
            task.get("curatorEmail") or "system",
            "system",
            "KTALK_PIPELINE_CRASHED",
            task_id,
            f"Аварийная остановка пайплайна: {tail_err[:500]}",
            "127.0.0.1",
        )

    await db.create_lecture_tasks_backup()
    await db.create_lessons_backup()
    _ai_active_task_id = None


async def _process_ai_queue_loop() -> None:
    global _ai_queue_wakeup, _ai_active_task_id
    if _ai_queue_lock.locked():
        _ai_queue_wakeup = True
        return
    async with _ai_queue_lock:
        try:
            while True:
                _ai_queue_wakeup = False
                pending = await db.get_pending_lecture_tasks_fifo()
                if not pending:
                    if not _ai_queue_wakeup:
                        break
                    continue
                next_task = pending[0]
                try:
                    await _run_single_ai_pipeline_task(next_task)
                except Exception as exc:
                    err = format_exception_as_interpreter_trace(exc)
                    print(f"[AI Queue] ❌ Сбой выполнения {next_task['id']}:\n{err}", flush=True)
                    await db.update_lecture_task_progress(
                        next_task["id"],
                        "failed",
                        100,
                        total_score=None,
                        extras={"errorMessage": err},
                    )
                    await db.create_lecture_tasks_backup()
                finally:
                    _ai_active_task_id = None
        finally:
            _ai_active_task_id = None


def trigger_ai_queue() -> None:
    global _ai_worker_task, _ai_queue_wakeup
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _ai_worker_task and not _ai_worker_task.done():
        _ai_queue_wakeup = True
        return
    _ai_worker_task = loop.create_task(_process_ai_queue_loop())


# ==============================================================================
# ФОНОВЫЕ ЦИКЛЫ (СИНХРОНИЗАЦИЯ, БЭКАПЫ И DEV-РЕЖИМ VITE)
# ==============================================================================

async def _ktalk_periodic_loop() -> None:
    await asyncio.sleep(2)
    while True:
        try:
            if is_ktalk_sync_configured():
                await ktalk_sync_manager.sync_now()
        except Exception as exc:
            print(f"[KTalk Periodic] Ошибка: {exc}", flush=True)
        await asyncio.sleep(5 * 60)


async def _hourly_backup_loop() -> None:
    while True:
        await asyncio.sleep(3600)
        try:
            await db.create_lecture_tasks_backup()
            await db.create_lessons_backup()
            await db.create_teachers_backup()
        except Exception as exc:
            print(f"[Backup Hourly] Ошибка: {exc}", flush=True)


async def _hourly_yd_tree_sync_loop() -> None:
    await asyncio.sleep(4)
    while True:
        try:
            yd_token = yandex_disk_backend.get_yandex_disk_token()
            if yd_token:
                yd_cfg, _ = await get_effective_yd_runtime()
                await yd_disk_client.yd_tree_sync_manager.sync_now(
                    yd_cfg.get("diskFolder") or yandex_disk_backend.get_configured_disk_folder(),
                    token=yd_token,
                    api_base=yandex_disk_backend.YANDEX_DISK_API_BASE,
                    force=True,
                )
        except Exception as exc:
            print(f"[YandexDisk Tree Sync] Ошибка ежечасного обновления дерева папок: {exc}", flush=True)
        await asyncio.sleep(yd_disk_client.TREE_SYNC_INTERVAL_SEC)


async def _daily_snapshot_loop() -> None:
    await asyncio.sleep(8)
    while True:
        try:
            await db.create_daily_full_backup()
        except Exception as exc:
            print(f"[Backup Daily] Ошибка: {exc}", flush=True)
        await asyncio.sleep(24 * 3600)


async def _start_vite_dev_server() -> None:
    global _vite_proc, _http_proxy_client
    npx_bin = shutil.which("npx") or "npx"
    env = {**os.environ, "PORT": str(VITE_PORT)}
    _vite_proc = subprocess.Popen(
        [npx_bin, "vite", "--port", str(VITE_PORT), "--host", "127.0.0.1"],
        cwd=str(ROOT_DIR),
        env=env,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    _http_proxy_client = httpx.AsyncClient(base_url=f"http://127.0.0.1:{VITE_PORT}", timeout=30.0)
    # Короткое ожидание готовности Vite
    for _ in range(40):
        if _vite_proc.poll() is not None:
            break
        try:
            r = await _http_proxy_client.get("/")
            if r.status_code < 500:
                print(f"[Vite Dev] ✅ Внутренний Vite запущен на 127.0.0.1:{VITE_PORT}", flush=True)
                return
        except Exception:
            pass
        await asyncio.sleep(0.25)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _vite_proc, _http_proxy_client
    await db.init()
    await get_effective_yd_runtime()

    yd_disk_client.yd_tree_sync_manager.set_persistence_callbacks(
        load_cb=lambda: db.get_criteria_config("yandex_disk_tree_cache"),
        save_cb=lambda data: db.save_criteria_config("yandex_disk_tree_cache", data, "system@olympiadpractices.ru"),
    )
    await yd_disk_client.yd_tree_sync_manager.hydrate_from_db()

    async def on_ktalk_synced() -> None:
        trigger_archive_queue()

    ktalk_sync_manager.on_synced_callback = on_ktalk_synced

    # Если токены теперь появились в .env, возвращаем в очередь те карточки, которые ранее упали именно из-за отсутствия токена
    if yandex_disk_backend.get_yandex_disk_token() and (os.getenv("TALK_API_KEY") or "").strip():
        all_lessons = await db.get_lessons(include_hidden=False)
        for les in all_lessons:
            if (
                les.get("sourceType") == "ktalk"
                and les.get("archiveStatus") == "failed"
                and any(
                    marker in str(les.get("archiveError") or "")
                    for marker in ("Не задан YANDEX_DISK_TOKEN", "Не задан TALK_API_KEY")
                )
            ):
                await db.upsert_lesson(
                    {**les, "archiveStatus": "pending", "archiveProgressPct": 0, "archiveError": None, "updatedAt": _now_iso()},
                    sync_backup=False,
                )

    # Удаляем зависшие временные файлы старых прерванных выгрузок (старше 2 часов)
    try:
        tmp_yd_dir = Path(yandex_disk_backend.get_temp_videos_dir())
        cutoff = time.time() - 2 * 3600
        for p in tmp_yd_dir.iterdir():
            try:
                if p.is_file() and p.stat().st_mtime < cutoff:
                    p.unlink()
            except Exception:
                pass
    except Exception:
        pass

    # Запускаем очереди для восстановленных pending-задач и архивации
    trigger_ai_queue()
    trigger_archive_queue()
    trigger_yd_transfer_queue()

    _bg_tasks.append(asyncio.create_task(_ktalk_periodic_loop()))
    _bg_tasks.append(asyncio.create_task(_hourly_backup_loop()))
    _bg_tasks.append(asyncio.create_task(_hourly_yd_tree_sync_loop()))
    _bg_tasks.append(asyncio.create_task(_daily_snapshot_loop()))

    if DEV_MODE:
        await _start_vite_dev_server()

    try:
        yield
    finally:
        for t in _bg_tasks:
            t.cancel()
        for worker in (_ai_worker_task, _archive_worker_task, _yd_transfer_worker_task):
            if worker and not worker.done():
                worker.cancel()
        if _http_proxy_client is not None:
            await _http_proxy_client.aclose()
            _http_proxy_client = None
        if _vite_proc is not None and _vite_proc.poll() is None:
            try:
                _vite_proc.terminate()
                _vite_proc.wait(timeout=3)
            except Exception:
                try:
                    _vite_proc.kill()
                except Exception:
                    pass
            _vite_proc = None
        await db.close()


app = FastAPI(title="Олимпиадные Практики API", lifespan=lifespan)

# Явные доверенные origin без wildcard с credentials
_allowed_origins = ["http://localhost:3000", "http://127.0.0.1:3000", "http://127.0.0.1:5173"]
_app_url = (os.getenv("APP_URL") or "").strip().rstrip("/")
if _app_url and _app_url not in _allowed_origins:
    _allowed_origins.append(_app_url)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# Единый обработчик HTTPException в формате { success: false, ... }
@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict):
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    return JSONResponse(status_code=exc.status_code, content={"success": False, "message": str(exc.detail)})


# ==============================================================================
# СЛУЖЕБНЫЕ И СТАТИЧЕСКИЕ ЭНДПОИНТЫ
# ==============================================================================

@app.get("/api/config")
async def api_config():
    yd_cfg, eff_testing = await get_effective_yd_runtime()
    return {
        "success": True,
        "testingMode": eff_testing,
        "testingModePolicy": yd_cfg.get("testingModePolicy", "env"),
        "yandexDiskConfigured": bool(yandex_disk_backend.get_yandex_disk_token()),
        "yandexDiskFolder": yd_cfg.get("diskFolder") or yandex_disk_backend.get_configured_disk_folder(),
        "ktalkConfigured": is_ktalk_sync_configured(),
        "appTitle": "Олимпиадные Практики — Контроль качества занятий",
    }


@app.get("/api/db-schema.jpg")
async def api_db_schema():
    schema_path = ROOT_DIR / "db_schema.jpg"
    if schema_path.exists():
        return FileResponse(str(schema_path), media_type="image/jpeg")
    raise HTTPException(status_code=404, detail={"success": False, "message": "Схема БД не найдена."})


# ==============================================================================
# АУТЕНТИФИКАЦИЯ EMAIL OTP
# ==============================================================================

@app.post("/api/auth/request-code")
async def api_auth_request_code(request: Request):
    _check_rate_limit(request)
    body = await request.json()
    clean_email = str(body.get("email") or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Введите корректный адрес электронной почты."})

    curator = await db.get_curator_by_email(clean_email)
    ip = _client_ip(request)
    if not curator:
        await db.log_audit_event(clean_email, "unknown", "LOGIN_REJECTED_NOT_WHITELISTED", "auth", "Email отсутствует в белом списке", ip)
        raise HTTPException(
            status_code=403,
            detail={
                "success": False,
                "message": "Доступ запрещен: данный Email отсутствует в белом списке кураторов. Обратитесь к старшему куратору.",
            },
        )
    if curator.get("status") == "blocked":
        await db.log_audit_event(clean_email, curator["role"], "LOGIN_REJECTED_BLOCKED", "auth", "Аккаунт куратора заблокирован", ip)
        raise HTTPException(status_code=403, detail={"success": False, "message": "Ваш доступ куратора временно заблокирован."})

    code = _generate_otp_code()
    await db.store_otp(clean_email, code, "login", int(time.time() * 1000) + OTP_TTL_MS)
    mail_res = await send_otp_email(clean_email, code, "login")
    await db.log_audit_event(clean_email, curator["role"], "LOGIN_CODE_REQUESTED", "auth", f"Запрошен код авторизации (SMTP sent={mail_res['sent']})", ip)

    return {"success": True, "message": mail_res["message"]}


@app.post("/api/auth/verify-code")
async def api_auth_verify_code(request: Request):
    _check_rate_limit(request)
    body = await request.json()
    clean_email = str(body.get("email") or "").strip().lower()
    clean_code = str(body.get("code") or "").strip()
    if not clean_email or not clean_code:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите Email и 6-значный код подтверждения."})

    curator = await db.get_curator_by_email(clean_email)
    if not curator or curator.get("status") == "blocked":
        raise HTTPException(status_code=403, detail={"success": False, "message": "Доступ куратора не разрешен."})

    ver = await db.verify_otp(clean_email, clean_code, "login")
    ip = _client_ip(request)
    if not ver["valid"]:
        await db.log_audit_event(clean_email, curator["role"], "LOGIN_FAILED_BAD_CODE", "auth", ver["message"], ip)
        raise HTTPException(status_code=400, detail={"success": False, "message": ver["message"]})

    await db.touch_curator_login(clean_email)
    token = create_session_token(curator)
    await db.log_audit_event(clean_email, curator["role"], "LOGIN_SUCCESS", "auth", "Успешный вход в кабинет куратора", ip)

    return {
        "success": True,
        "token": token,
        "curator": {
            "id": curator["id"],
            "email": curator["email"],
            "fullName": curator["fullName"],
            "role": curator["role"],
            "status": curator["status"],
        },
    }


@app.get("/api/auth/me")
async def api_auth_me(curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    return {"success": True, "curator": curator}


# ==============================================================================
# УПРАВЛЕНИЕ КУРАТОРАМИ (SENIOR CURATOR ONLY)
# ==============================================================================

@app.get("/api/curators")
async def api_get_curators(_: Dict[str, Any] = Depends(require_senior_curator)):
    return {"success": True, "curators": await db.get_curators()}


@app.post("/api/curators")
async def api_add_curator(request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    body = await request.json()
    clean_email = str(body.get("email") or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите корректный Email нового куратора."})
    existing = await db.get_curator_by_email(clean_email)
    if existing:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Куратор с таким Email уже добавлен в белый список."})

    assign_role = "senior_curator" if body.get("role") == "senior_curator" else "curator"
    display_name = str(body.get("fullName") or "").strip() or clean_email.split("@")[0]
    new_curator = {
        "id": f"cur_{int(time.time() * 1000)}_{secrets.token_hex(2)}",
        "email": clean_email,
        "fullName": display_name,
        "role": assign_role,
        "status": "active",
        "addedBy": senior["email"],
        "createdAt": _now_iso(),
    }
    await db.insert_curator(new_curator)
    await db.log_audit_event(
        senior["email"],
        senior["role"],
        "CURATOR_ADDED",
        clean_email,
        f"Добавлен куратор {display_name} ({clean_email}), роль: {assign_role}",
        _client_ip(request),
    )
    return {"success": True, "message": f"Куратор {clean_email} успешно добавлен в белый список.", "curator": new_curator}


@app.delete("/api/curators/{target_email}")
async def api_delete_curator(target_email: str, request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    clean_target = target_email.strip().lower()
    if clean_target == SUPERADMIN_EMAIL:
        raise HTTPException(status_code=403, detail={"success": False, "message": "Запрещено удалять главного администратора портала."})
    if clean_target == senior["email"].lower():
        raise HTTPException(status_code=400, detail={"success": False, "message": "Нельзя удалить свой собственный аккаунт."})
    deleted = await db.delete_curator(clean_target)
    if not deleted:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Куратор не найден."})
    await db.log_audit_event(senior["email"], senior["role"], "CURATOR_DELETED", clean_target, "Куратор удален из белого списка", _client_ip(request))
    return {"success": True, "message": f"Доступ для {clean_target} полностью удален."}


@app.patch("/api/curators/{target_email}/role")
async def api_update_curator_role(target_email: str, request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    clean_target = target_email.strip().lower()
    body = await request.json()
    role = body.get("role")
    if role not in ("curator", "senior_curator"):
        raise HTTPException(status_code=400, detail={"success": False, "message": "Недопустимая роль."})
    if clean_target == SUPERADMIN_EMAIL and role != "senior_curator":
        raise HTTPException(status_code=403, detail={"success": False, "message": "Нельзя понизить главного администратора."})
    if clean_target == senior["email"].lower() and role != "senior_curator":
        raise HTTPException(status_code=400, detail={"success": False, "message": "Вы не можете снять права старшего куратора с самого себя."})

    await db.update_curator_role(clean_target, role)
    await db.log_audit_event(senior["email"], senior["role"], "CURATOR_ROLE_CHANGED", clean_target, f"Роль изменена на: {role}", _client_ip(request))
    return {"success": True, "message": f"Роль для {clean_target} изменена."}


@app.patch("/api/curators/{target_email}/status")
async def api_update_curator_status(target_email: str, request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    clean_target = target_email.strip().lower()
    body = await request.json()
    status = body.get("status")
    if status not in ("active", "blocked"):
        raise HTTPException(status_code=400, detail={"success": False, "message": "Недопустимый статус."})
    if clean_target == SUPERADMIN_EMAIL and status == "blocked":
        raise HTTPException(status_code=403, detail={"success": False, "message": "Нельзя заблокировать главного администратора."})
    if clean_target == senior["email"].lower():
        raise HTTPException(status_code=400, detail={"success": False, "message": "Нельзя заблокировать самого себя."})

    await db.update_curator_status(clean_target, status)
    await db.log_audit_event(senior["email"], senior["role"], "CURATOR_STATUS_CHANGED", clean_target, f"Статус изменен на: {status}", _client_ip(request))
    return {"success": True, "message": f"Статус для {clean_target} изменен на {status}."}


# ==============================================================================
# СИСТЕМНЫЙ ПРОМПТ, КРИТЕРИИ И НАСТРОЙКИ ИИ
# ==============================================================================

@app.get("/api/prompt/data")
async def api_prompt_data(_: Dict[str, Any] = Depends(require_senior_curator)):
    active = await db.get_prompt_config("active") or DEFAULT_FACTORY_PROMPT
    base = await db.get_prompt_config("base") or DEFAULT_FACTORY_PROMPT
    audit_logs = await db.get_audit_logs(40)
    report_settings = await db.get_report_settings()
    return {
        "success": True,
        "active": active,
        "base": base,
        "factory": DEFAULT_FACTORY_PROMPT,
        "audit_logs": audit_logs,
        "reportSettings": report_settings,
    }


@app.post("/api/prompt/request-save-code")
async def api_prompt_request_save_code(request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    _check_rate_limit(request)
    body = await request.json()
    action = str(body.get("action") or "save_active").strip()
    code = _generate_otp_code()
    await db.store_otp(senior["email"], code, "prompt_save", int(time.time() * 1000) + OTP_TTL_MS)
    action_labels = {
        "save_active": "Обновление рабочего системного промпта",
        "save_base": "Сохранение базового эталонного промпта",
        "reset_to_base": "Сброс промпта к базовому эталону",
        "reset_to_factory": "Сброс промпта к заводским настройкам",
        "save_report_settings": "Сохранение настроек формата отображения оценок (Н/П)",
    }
    res = await send_otp_email(senior["email"], code, "prompt_save", action_labels.get(action, action))
    await db.log_audit_event(senior["email"], senior["role"], "PROMPT_2FA_REQUESTED", action, f"Запрошен 2FA-код (sent={res['sent']})", _client_ip(request))
    return {"success": True, "message": f"2FA-код подтверждения отправлен на {senior['email']}. Проверьте почту."}


@app.post("/api/prompt/confirm-save")
async def api_prompt_confirm_save(request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    _check_rate_limit(request)
    body = await request.json()
    code = str(body.get("code") or "").strip()
    action = str(body.get("action") or "").strip()
    prompt_text = str(body.get("prompt_text") or "")
    report_settings = body.get("reportSettings")

    if not code or not action:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Не указан 2FA-код или действие."})

    ver = await db.verify_otp(senior["email"], code, "prompt_save")
    if not ver["valid"]:
        await db.log_audit_event(senior["email"], senior["role"], "PROMPT_SAVE_FAILED_BAD_CODE", action, ver["message"], _client_ip(request))
        raise HTTPException(status_code=400, detail={"success": False, "message": ver["message"]})

    msg = "Изменения успешно применены."
    if action == "save_active":
        if not prompt_text.strip():
            raise HTTPException(status_code=400, detail={"success": False, "message": "Текст промпта не может быть пустым."})
        await db.save_prompt_config("active", prompt_text, senior["email"])
        (db.data_dir / "prompt_active.txt").write_text(prompt_text, encoding="utf-8")
        msg = "Рабочий системный промпт ИИ обновлен!"
    elif action == "save_base":
        if not prompt_text.strip():
            raise HTTPException(status_code=400, detail={"success": False, "message": "Текст промпта не может быть пустым."})
        await db.save_prompt_config("base", prompt_text, senior["email"])
        await db.save_prompt_config("active", prompt_text, senior["email"])
        (db.data_dir / "prompt_base.txt").write_text(prompt_text, encoding="utf-8")
        (db.data_dir / "prompt_active.txt").write_text(prompt_text, encoding="utf-8")
        msg = "Новый базовый эталон промпта зафиксирован и активирован!"
    elif action == "reset_to_base":
        base_txt = await db.get_prompt_config("base") or DEFAULT_FACTORY_PROMPT
        await db.save_prompt_config("active", base_txt, senior["email"])
        (db.data_dir / "prompt_active.txt").write_text(base_txt, encoding="utf-8")
        msg = "Промпт сброшен к базовому эталону школы!"
    elif action == "reset_to_factory":
        await db.save_prompt_config("active", DEFAULT_FACTORY_PROMPT, senior["email"])
        (db.data_dir / "prompt_active.txt").write_text(DEFAULT_FACTORY_PROMPT, encoding="utf-8")
        msg = "Промпт сброшен к заводскому стандарту!"
    elif action == "save_report_settings":
        if not isinstance(report_settings, dict):
            raise HTTPException(status_code=400, detail={"success": False, "message": "Не указаны настройки отображения отчетов."})
        await db.save_report_settings(report_settings, senior["email"])
        msg = "Настройки формата оценок и «Н/П» сохранены!"
    else:
        raise HTTPException(status_code=400, detail={"success": False, "message": f"Неизвестное действие: {action}"})

    await db.log_audit_event(senior["email"], senior["role"], f"PROMPT_{action.upper()}", "system_prompt", msg, _client_ip(request))
    return {
        "success": True,
        "message": msg,
        "active": await db.get_prompt_config("active") or DEFAULT_FACTORY_PROMPT,
        "base": await db.get_prompt_config("base") or DEFAULT_FACTORY_PROMPT,
        "reportSettings": await db.get_report_settings(),
        "audit_logs": await db.get_audit_logs(40),
    }


@app.get("/api/criteria/config")
async def api_criteria_config(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    criteria_file = db.data_dir / "criteria_active.json"
    cfg: Optional[Dict[str, Any]] = None
    if criteria_file.exists():
        try:
            cfg = json.loads(criteria_file.read_text(encoding="utf-8"))
        except Exception:
            cfg = None
    if not isinstance(cfg, dict):
        cfg = await db.get_criteria_config("active")
    report_settings = await db.get_report_settings()
    if isinstance(cfg, dict) and isinstance(cfg.get("standardCriteria"), list):
        return {
            "success": True,
            "standardCriteria": cfg["standardCriteria"],
            "criticalCriteria": cfg.get("criticalCriteria") or DEFAULT_CRITICAL_CRITERIA_LIST,
            "reportSettings": report_settings,
            "updatedAt": cfg.get("updatedAt") or _now_iso(),
            "updatedBy": cfg.get("updatedBy") or "system",
        }
    return {
        "success": True,
        "standardCriteria": [],
        "criticalCriteria": DEFAULT_CRITICAL_CRITERIA_LIST,
        "reportSettings": report_settings,
        "updatedAt": _now_iso(),
        "updatedBy": "system",
    }


@app.post("/api/criteria/request-save-code")
async def api_criteria_request_save_code(request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    _check_rate_limit(request)
    code = _generate_otp_code()
    await db.store_otp(senior["email"], code, "criteria_save", int(time.time() * 1000) + OTP_TTL_MS)
    res = await send_otp_email(senior["email"], code, "criteria_save", "Сохранение новой матрицы критериев оценки занятий")
    await db.log_audit_event(senior["email"], senior["role"], "CRITERIA_2FA_REQUESTED", "criteria", f"Запрошен 2FA-код (sent={res['sent']})", _client_ip(request))
    return {"success": True, "message": f"2FA-код для изменения критериев отправлен на {senior['email']}."}


@app.post("/api/criteria/confirm-save")
async def api_criteria_confirm_save(request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    _check_rate_limit(request)
    body = await request.json()
    code = str(body.get("code") or "").strip()
    std_crit = body.get("standardCriteria")
    crit_crit = body.get("criticalCriteria")
    if not code:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Введите 6-значный 2FA-код."})
    if not isinstance(std_crit, list) or len(std_crit) == 0:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Список стандартных критериев не может быть пустым."})
    if not isinstance(crit_crit, list):
        raise HTTPException(status_code=400, detail={"success": False, "message": "Неверный формат списка критических нарушений."})

    ver = await db.verify_otp(senior["email"], code, "criteria_save")
    if not ver["valid"]:
        await db.log_audit_event(senior["email"], senior["role"], "CRITERIA_SAVE_FAILED_BAD_CODE", "criteria", ver["message"], _client_ip(request))
        raise HTTPException(status_code=400, detail={"success": False, "message": ver["message"]})

    norm_std = [
        {
            "id": idx + 1,
            "text": str((c or {}).get("text") or "").strip(),
            "category": str((c or {}).get("category") or "Методический стандарт").strip(),
        }
        for idx, c in enumerate(std_crit)
        if str((c or {}).get("text") or "").strip()
    ]
    norm_crit = [
        {
            "id": idx + 1,
            "title": str((c or {}).get("title") or "").strip(),
            "desc": str((c or {}).get("desc") or "").strip(),
        }
        for idx, c in enumerate(crit_crit)
        if str((c or {}).get("title") or "").strip()
    ]
    payload = {
        "standardCriteria": norm_std,
        "criticalCriteria": norm_crit,
        "updatedAt": _now_iso(),
        "updatedBy": senior["email"],
    }
    await db.save_criteria_config("active", payload, senior["email"])
    (db.data_dir / "criteria_active.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    await db.log_audit_event(
        senior["email"],
        senior["role"],
        "CRITERIA_UPDATED",
        "criteria",
        f"Обновлена матрица критериев: {len(norm_std)} станд. + {len(norm_crit)} крит.",
        _client_ip(request),
    )
    return {
        "success": True,
        "message": f"Критерии успешно сохранены ({len(norm_std)} станд. + {len(norm_crit)} крит.)!",
        **payload,
    }


@app.get("/api/ai/settings")
async def api_get_ai_settings(_: Dict[str, Any] = Depends(require_senior_curator)):
    settings = await db.get_ai_settings()
    tasks = await db.get_lecture_tasks()

    stats_map: Dict[str, Dict[str, Any]] = {
        m: {
            "model": m,
            "checksCount": 0,
            "promptTokens": 0,
            "completionTokens": 0,
            "totalTokens": 0,
            "lastUsedAt": None,
        }
        for m in GIGACHAT_MODEL_CHAIN
    }
    total_completed = 0
    total_with_model = 0
    for t in tasks:
        if t.get("status") == "completed":
            total_completed += 1
        model_name = t.get("aiModel") or ((t.get("talkMetadata") or {}).get("aiModel") if isinstance(t.get("talkMetadata"), dict) else None)
        if not model_name:
            continue
        total_with_model += 1
        row = stats_map.get(model_name)
        if row is None:
            row = {
                "model": model_name,
                "checksCount": 0,
                "promptTokens": 0,
                "completionTokens": 0,
                "totalTokens": 0,
                "lastUsedAt": None,
            }
            stats_map[model_name] = row
        row["checksCount"] += 1
        tu = t.get("tokenUsage")
        if isinstance(tu, dict):
            row["promptTokens"] += int(tu.get("promptTokens") or 0)
            row["completionTokens"] += int(tu.get("completionTokens") or 0)
            row["totalTokens"] += int(tu.get("totalTokens") or 0)
        if not row["lastUsedAt"] or (t.get("createdAt") and t["createdAt"] > row["lastUsedAt"]):
            row["lastUsedAt"] = t.get("createdAt")

    model_stats = list(stats_map.values())
    return {
        "success": True,
        "settings": settings,
        "modelChain": list(GIGACHAT_MODEL_CHAIN),
        "modelStats": model_stats,
        "summary": {
            "totalCompleted": total_completed,
            "totalChecksWithModel": total_with_model,
            "totalTrackedPromptTokens": sum(r["promptTokens"] for r in model_stats),
            "totalTrackedCompletionTokens": sum(r["completionTokens"] for r in model_stats),
            "totalTrackedTokens": sum(r["totalTokens"] for r in model_stats),
        },
    }


@app.put("/api/ai/settings")
async def api_put_ai_settings(request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    body = await request.json()
    cur = await db.get_ai_settings()
    raw_max = body.get("maxRequestTokens", cur["maxRequestTokens"])
    try:
        max_req_tokens = float(raw_max)
    except Exception:
        max_req_tokens = float("nan")
    if max_req_tokens != max_req_tokens or max_req_tokens < 32_000 or max_req_tokens > 256_000:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "message": "Лимит токенов на один запрос должен быть от 32 000 до 256 000."},
        )

    raw_res = body.get("reservedOutputTokens", cur["reservedOutputTokens"])
    try:
        res_out = int(raw_res)
    except Exception:
        res_out = cur["reservedOutputTokens"]
    res_out = max(2048, min(8192, res_out))

    enable_rot = bool(body["enableModelRotation"]) if isinstance(body.get("enableModelRotation"), bool) else cur["enableModelRotation"]
    saved = await db.save_ai_settings(
        {
            "maxRequestTokens": round(max_req_tokens),
            "reservedOutputTokens": res_out,
            "enableModelRotation": enable_rot,
        },
        senior["email"],
    )
    await db.log_audit_event(
        senior["email"],
        senior["role"],
        "AI_SETTINGS_UPDATED",
        "ai_settings",
        f"Лимит токенов ИИ: {saved['maxRequestTokens']}, резерв ответа: {saved['reservedOutputTokens']}, ротация: {saved['enableModelRotation']}",
        _client_ip(request),
    )
    return {
        "success": True,
        "message": f"Лимит {saved['maxRequestTokens']:,} токенов и настройки ротации моделей сохранены!".replace(",", " "),
        "settings": saved,
    }


@app.get("/api/ai/status")
async def api_get_ai_status(_: Dict[str, Any] = Depends(require_senior_curator)):
    try:
        res = await asyncio.wait_for(ai_gigachat.fetch_live_gigachat_status(), timeout=25.0)
        return res
    except Exception as exc:
        return {
            "success": False,
            "scope": os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS"),
            "availableModels": [],
            "balances": [],
            "balanceSupported": False,
            "balanceHttpStatus": None,
            "balanceNote": "Не удалось опросить API Sber GigaChat.",
            "error": str(exc),
            "checkedAt": _now_iso(),
        }


@app.get("/api/audit-logs")
async def api_get_audit_logs(limit: int = 100, _: Dict[str, Any] = Depends(require_senior_curator)):
    return {"success": True, "logs": await db.get_audit_logs(limit)}


@app.post("/api/admin/purge-database")
async def api_purge_db(request: Request, senior: Dict[str, Any] = Depends(require_senior_curator)):
    if senior["email"].lower() != SUPERADMIN_EMAIL:
        raise HTTPException(status_code=403, detail={"success": False, "message": "Только главный администратор может выполнить очистку БД."})
    await db.purge_database_to_clean_state(senior["email"])
    return {"success": True, "message": "База данных очищена от всех записей (учетные записи кураторов сохранены)."}


# ==============================================================================
# СПРАВОЧНИКИ ПРЕПОДАВАТЕЛЕЙ И УЧЕБНЫХ ГРУПП
# ==============================================================================

@app.get("/api/directory/teachers")
async def api_directory_teachers(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    teachers = await db.get_teachers()
    groups = await db.get_teacher_groups()
    return {"success": True, "teachers": teachers, "groups": groups}


@app.post("/api/directory/teachers")
async def api_create_teacher(request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    body = await request.json()
    full_name = str(body.get("fullName") or body.get("name") or "").strip()
    if not full_name:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите ФИО преподавателя."})
    t_rec = await db.ensure_teacher(
        full_name,
        subject=str(body.get("subject") or "").strip(),
        email=str(body.get("email") or "").strip(),
        login=str(body.get("login") or "").strip(),
    )
    await db.log_audit_event(curator["email"], curator["role"], "TEACHER_CREATED", full_name, "Добавлен преподаватель в справочник", _client_ip(request))
    return {"success": True, "teacher": t_rec}


@app.get("/api/directory/groups")
async def api_directory_groups(teacherId: Optional[int] = None, _: Dict[str, Any] = Depends(get_authenticated_curator)):
    groups = await db.get_teacher_groups(teacher_id=teacherId)
    return {"success": True, "groups": groups}


@app.post("/api/directory/groups")
async def api_create_group(request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    body = await request.json()
    teacher_name = str(body.get("teacherName") or "").strip()
    group_name = str(body.get("groupName") or "").strip()
    subject = str(body.get("subject") or "").strip()
    teacher_id = body.get("teacherId")
    if not group_name:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите название учебной группы."})
    if not teacher_name and teacher_id is None:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите преподавателя для привязки группы."})
    g_rec = await db.ensure_teacher_group(teacher_name, group_name, subject=subject, teacher_id=int(teacher_id) if teacher_id is not None else None)
    if not g_rec:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Не удалось создать группу."})
    await db.log_audit_event(curator["email"], curator["role"], "GROUP_CREATED", f"{g_rec['teacherName']} / {group_name}", "Добавлена учебная группа", _client_ip(request))
    return {"success": True, "group": g_rec}


@app.get("/api/teachers")
async def api_legacy_teachers(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    rows = await db.get_teachers()
    names = sorted({r["fullName"] for r in rows if r.get("fullName")})
    return {"success": True, "teachers": names, "items": rows}


# ==============================================================================
# ЕДИНЫЙ РЕЕСТР КАРТОЧЕК ЗАНЯТИЙ (/api/lessons)
# ==============================================================================

def _build_queue_position_map(tasks: List[Dict[str, Any]]) -> Dict[str, int]:
    pending = [t for t in tasks if t.get("status") == "pending"]
    pending.sort(key=lambda x: (str(x.get("createdAt") or ""), str(x.get("id") or "")))
    return {t["id"]: idx + 1 for idx, t in enumerate(pending)}


@app.get("/api/lessons")
async def api_get_lessons(
    teacherId: Optional[int] = None,
    teacherName: Optional[str] = None,
    groupId: Optional[int] = None,
    groupName: Optional[str] = None,
    subject: Optional[str] = None,
    status: Optional[str] = None,
    source: Optional[str] = None,
    q: Optional[str] = None,
    includeHidden: bool = False,
    curator: Dict[str, Any] = Depends(get_authenticated_curator),
):
    senior = is_senior_curator(curator)
    lessons = await db.get_lessons(include_hidden=includeHidden)
    tasks = await db.get_lecture_tasks()
    teachers = await db.get_teachers()
    groups = await db.get_teacher_groups()

    pos_map = _build_queue_position_map(tasks)
    task_by_id = {t["id"]: t for t in tasks}
    latest_by_lesson: Dict[str, Dict[str, Any]] = {}
    for t in tasks:
        lid = t.get("lessonId")
        if lid and lid not in latest_by_lesson:
            latest_by_lesson[lid] = t

    subjects_set = set()
    enriched: List[Dict[str, Any]] = []

    q_low = (q or "").strip().lower()
    t_name_low = (teacherName or "").strip().lower()
    g_name_low = (groupName or "").strip().lower()
    subj_low = (subject or "").strip().lower()
    src_low = (source or "").strip().lower()
    st_low = (status or "").strip().lower()

    for les in lessons:
        if les.get("subject"):
            subjects_set.add(les["subject"])

        raw_task = task_by_id.get(les.get("latestTaskId") or "") or latest_by_lesson.get(les["id"])
        masked_task: Optional[Dict[str, Any]] = None
        if raw_task:
            masked_task = sanitize_task_for_role(raw_task, senior)
            if masked_task and masked_task.get("status") == "pending":
                masked_task["queuePosition"] = pos_map.get(masked_task["id"])

        # Определяем единый статус карточки
        if masked_task and masked_task.get("status") in ACTIVE_TASK_STATUSES:
            card_status = "ai_in_progress"
        elif masked_task and masked_task.get("status") == "completed" and not masked_task.get("isCorrupted"):
            card_status = "checked"
        elif masked_task and (masked_task.get("status") == "failed" or masked_task.get("isCorrupted")):
            card_status = "ai_failed"
        elif les.get("archiveStatus") in ("pending", "downloading", "uploading", "publishing"):
            card_status = "archiving"
        elif les.get("archiveStatus") == "failed":
            card_status = "archive_failed"
        else:
            card_status = "ready_for_check"

        item = {
            **les,
            "cardStatus": card_status,
            "latestTask": masked_task,
            "checkUrl": les.get("yandexFolderUrl") or les.get("ktalkUrl") or None,
        }

        # Применяем фильтры
        if teacherId is not None and item.get("teacherId") != teacherId:
            continue
        if t_name_low and t_name_low != "all" and (item.get("teacherName") or "").strip().lower() != t_name_low:
            continue
        if groupId is not None and item.get("groupId") != groupId:
            continue
        if g_name_low and g_name_low != "all" and (item.get("groupName") or "").strip().lower() != g_name_low:
            continue
        if subj_low and subj_low != "all" and (item.get("subject") or "").strip().lower() != subj_low:
            continue
        if src_low and src_low != "all" and (item.get("sourceType") or "").lower() != src_low:
            continue
        if st_low and st_low != "all":
            if st_low == "checked" and card_status != "checked":
                continue
            elif st_low == "unchecked" and card_status == "checked":
                continue
            elif st_low == "ready_for_check" and card_status != "ready_for_check":
                continue
            elif st_low == "in_progress" and card_status not in ("ai_in_progress", "archiving"):
                continue
            elif st_low == "failed" and card_status not in ("ai_failed", "archive_failed"):
                continue

        if q_low:
            hay = " ".join([
                item.get("title") or "",
                item.get("description") or "",
                item.get("teacherName") or "",
                item.get("groupName") or "",
                item.get("subject") or "",
                item.get("organizerName") or "",
                item.get("roomName") or "",
                item.get("yandexFolderUrl") or "",
                item.get("ktalkUrl") or "",
            ]).lower()
            if q_low not in hay:
                continue

        enriched.append(item)

    yd_cfg, eff_testing = await get_effective_yd_runtime()
    return {
        "success": True,
        "lessons": enriched,
        "teachers": teachers,
        "groups": groups,
        "subjects": sorted(subjects_set),
        "ktalkSyncStatus": ktalk_sync_manager.get_status(),
        "yandexDiskConfigured": bool(yandex_disk_backend.get_yandex_disk_token()),
        "yandexDiskFolder": yd_cfg.get("diskFolder") or yandex_disk_backend.get_configured_disk_folder(),
        "testingMode": eff_testing,
        "queueStats": {
            "isProcessing": _ai_queue_lock.locked(),
            "activeTaskId": _ai_active_task_id,
            "queuedCount": len(pos_map),
        },
    }


@app.post("/api/lessons")
async def api_create_external_lesson(request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    body = await request.json()
    raw_yd_url = str(body.get("yandexFolderUrl") or body.get("lectureUrl") or "").strip()
    teacher_name = str(body.get("teacherName") or "").strip()
    group_name = str(body.get("groupName") or "").strip()
    subject = str(body.get("subject") or "").strip()
    title = str(body.get("title") or "").strip()
    description = str(body.get("description") or "").strip()
    lesson_date = str(body.get("lessonDate") or body.get("date") or "").strip()

    if not raw_yd_url:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите публичную ссылку на папку или видео на Яндекс.Диске."})
    if not teacher_name:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Выберите или укажите ФИО преподавателя."})
    if not group_name:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите учебную группу или параллель."})
    if not subject:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите предмет / дисциплину."})

    try:
        clean_url = yandex_disk_backend.validate_yandex_disk_public_url(raw_yd_url)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

    # Проверка доступности и состава публичной папки на Яндекс.Диске
    inspected: Optional[Dict[str, Any]] = None
    inspect_note: Optional[str] = None
    try:
        inspected = await yandex_disk_backend.inspect_public_yandex_disk_resource(clean_url)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})
    except Exception as net_err:
        inspect_note = f"Предварительная проверка папки недоступна ({net_err}); ссылка сохранена."

    if inspected and not inspected.get("hasVideo"):
        raise HTTPException(
            status_code=400,
            detail={"success": False, "message": "По этой публичной ссылке на Яндекс.Диске не найдено видео- или аудиофайла урока."},
        )

    final_title = title or (inspected.get("name") if inspected else "") or f"Занятие: {teacher_name} ({group_name})"
    now = _now_iso()
    lesson_id = f"les_ext_{int(time.time() * 1000)}_{secrets.token_hex(2)}"

    created = await db.upsert_lesson(
        {
            "id": lesson_id,
            "sourceType": "external",
            "recordingKey": None,
            "ktalkUrl": None,
            "title": final_title,
            "description": description,
            "lessonDate": lesson_date or now[:16].replace("T", " "),
            "duration": "",
            "teacherName": teacher_name,
            "groupName": group_name,
            "subject": subject,
            "organizerName": teacher_name,
            "yandexDiskFolderPath": "",
            "yandexFolderUrl": clean_url,
            "yandexPublicKey": inspected.get("publicKey") if inspected else clean_url,
            "yandexResourceId": inspected.get("resourceId") if inspected else None,
            "yandexVideoFile": inspected.get("videoFile") if inspected else None,
            "yandexTranscriptFile": inspected.get("transcriptFile") if inspected else None,
            "hasVideo": True if not inspected else bool(inspected.get("hasVideo")),
            "hasTranscript": bool(inspected.get("hasTranscript")) if inspected else False,
            "archiveStatus": "manual",
            "archiveProgressPct": 100,
            "archiveError": inspect_note,
            "isHidden": False,
            "metadata": inspected,
            "createdAt": now,
            "updatedAt": now,
        },
        sync_backup=True,
    )
    await db.create_teachers_backup()
    await db.log_audit_event(
        curator["email"],
        curator["role"],
        "LESSON_EXTERNAL_ADDED",
        lesson_id,
        f"Добавлено занятие вне Контур.Толка ({teacher_name}, {group_name}): {clean_url}",
        _client_ip(request),
    )
    return {
        "success": True,
        "message": "Карточка занятия со ссылкой на Яндекс.Диск добавлена в реестр.",
        "lesson": created,
    }


@app.patch("/api/lessons/{lesson_id}")
async def api_update_lesson(lesson_id: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    existing = await db.get_lesson_by_id(lesson_id)
    if not existing:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Карточка занятия не найдена."})
    body = await request.json()

    updated_fields = dict(existing)
    for k in ("teacherName", "groupName", "subject", "title", "description", "lessonDate"):
        if k in body and body[k] is not None:
            updated_fields[k] = str(body[k]).strip()

    if "yandexFolderUrl" in body and body["yandexFolderUrl"]:
        raw_yd = str(body["yandexFolderUrl"]).strip()
        if raw_yd != existing.get("yandexFolderUrl"):
            try:
                clean_yd = yandex_disk_backend.validate_yandex_disk_public_url(raw_yd)
                inspected = None
                try:
                    inspected = await yandex_disk_backend.inspect_public_yandex_disk_resource(clean_yd)
                except ValueError as ve:
                    raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})
                except Exception:
                    pass
                updated_fields["yandexFolderUrl"] = clean_yd
                if inspected:
                    updated_fields["yandexPublicKey"] = inspected.get("publicKey")
                    updated_fields["yandexResourceId"] = inspected.get("resourceId")
                    updated_fields["yandexVideoFile"] = inspected.get("videoFile")
                    updated_fields["yandexTranscriptFile"] = inspected.get("transcriptFile")
                    updated_fields["hasVideo"] = bool(inspected.get("hasVideo"))
                    updated_fields["hasTranscript"] = bool(inspected.get("hasTranscript"))
                updated_fields["archiveStatus"] = "manual" if existing.get("sourceType") == "external" else "ready"
                updated_fields["archiveProgressPct"] = 100
                updated_fields["archiveError"] = None
            except ValueError as ve:
                raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

    updated_fields["updatedAt"] = _now_iso()
    saved = await db.upsert_lesson(updated_fields, sync_backup=True)
    await db.create_teachers_backup()
    await db.log_audit_event(curator["email"], curator["role"], "LESSON_UPDATED", lesson_id, f"Обновлены поля карточки ({saved.get('teacherName')}, {saved.get('groupName')})", _client_ip(request))
    return {"success": True, "lesson": saved}


@app.post("/api/lessons/{lesson_id}/hide")
async def api_hide_lesson(lesson_id: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    saved = await db.set_lesson_hidden(lesson_id, True, curator["email"])
    if not saved:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Карточка занятия не найдена."})
    await db.log_audit_event(curator["email"], curator["role"], "LESSON_HIDDEN", lesson_id, f"Занятие скрыто как «Не лекция»: {saved.get('title')}", _client_ip(request))
    return {"success": True, "message": "Занятие скрыто из реестра.", "lesson": saved}


@app.post("/api/lessons/{lesson_id}/restore")
async def api_restore_lesson(lesson_id: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    saved = await db.set_lesson_hidden(lesson_id, False, curator["email"])
    if not saved:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Карточка занятия не найдена."})
    await db.log_audit_event(curator["email"], curator["role"], "LESSON_RESTORED", lesson_id, f"Занятие возвращено в реестр: {saved.get('title')}", _client_ip(request))
    return {"success": True, "message": "Занятие возвращено в общий реестр.", "lesson": saved}


@app.post("/api/lessons/{lesson_id}/archive-retry")
async def api_retry_lesson_archive(lesson_id: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    lesson = await db.get_lesson_by_id(lesson_id)
    if not lesson:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Карточка занятия не найдена."})
    if lesson.get("sourceType") != "ktalk" or not lesson.get("ktalkUrl"):
        raise HTTPException(status_code=400, detail={"success": False, "message": "Автоархивация на Яндекс.Диск доступна только для записей из Контур.Толка."})
    if lesson.get("archiveStatus") in ("downloading", "uploading", "publishing"):
        raise HTTPException(status_code=400, detail={"success": False, "message": "Архивация этого занятия уже выполняется."})

    updated = await db.upsert_lesson(
        {
            **lesson,
            "archiveStatus": "pending",
            "archiveProgressPct": 0,
            "archiveError": None,
            "updatedAt": _now_iso(),
        },
        sync_backup=True,
    )
    await db.log_audit_event(curator["email"], curator["role"], "LESSON_ARCHIVE_RETRIED", lesson_id, "Повторно запущена выгрузка занятия в папку Яндекс.Диска", _client_ip(request))

    # Если токенов нет — сразу честно переводим в failed, иначе ставим в очередь
    if not yandex_disk_backend.get_yandex_disk_token() or not (os.getenv("TALK_API_KEY") or "").strip():
        updated = await _archive_single_lesson(updated)
    else:
        trigger_archive_queue(force_once=True)

    return {"success": True, "message": "Выгрузка на Яндекс.Диск поставлена в очередь.", "lesson": updated}


@app.post("/api/lessons/{lesson_id}/check")
async def api_check_lesson(lesson_id: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    lesson = await db.get_lesson_by_id(lesson_id)
    if not lesson:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Карточка занятия не найдена."})

    body = await request.json()
    teacher_name = str(body.get("teacherName") or lesson.get("teacherName") or "").strip()
    group_name = str(body.get("groupName") or lesson.get("groupName") or "").strip()
    subject = str(body.get("subject") or lesson.get("subject") or "").strip()
    additional_info = str(body.get("additionalInfo") or "").strip()

    if not teacher_name:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите ФИО преподавателя перед запуском проверки."})
    if not group_name:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите учебную группу или параллель."})
    if not subject:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Укажите предмет / дисциплину."})

    # В новой архитектуре приоритетно берём ссылку на папку Яндекс.Диска!
    check_url = (lesson.get("yandexFolderUrl") or lesson.get("ktalkUrl") or "").strip()
    if not check_url:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "message": "У занятия отсутствует ссылка на папку Яндекс.Диска или Контур.Толк для проверки."},
        )

    # Проверяем, не выполняется ли уже проверка для этого занятия
    tasks = await db.get_lecture_tasks()
    for t in tasks:
        if t.get("lessonId") == lesson_id and t.get("status") in ACTIVE_TASK_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={"success": False, "code": "CHECK_IN_PROGRESS", "message": "Проверка для этого занятия уже выполняется или ожидает в очереди.", "task": t},
            )

    # Обновляем привязку преподавателя/группы/предмета на карточке
    updated_lesson = await db.upsert_lesson(
        {
            **lesson,
            "teacherName": teacher_name,
            "groupName": group_name,
            "subject": subject,
            "updatedAt": _now_iso(),
        },
        sync_backup=True,
    )

    task_id = f"lec_{int(time.time() * 1000)}_{secrets.token_hex(2)}"
    source_label = "Папка Яндекс.Диска" if yandex_disk_backend.is_yandex_disk_url(check_url) else "Контур.Толк"
    new_task = {
        "id": task_id,
        "lessonId": lesson_id,
        "lectureUrl": check_url,
        "teacherName": teacher_name,
        "subject": subject,
        "groupName": group_name,
        "date": lesson.get("lessonDate") or _now_iso()[:16].replace("T", " "),
        "totalScore": None,
        "status": "pending",
        "progressPct": 0,
        "curatorEmail": curator["email"],
        "criticalViolations": [],
        "positiveHighlights": [],
        "recommendations": [],
        "criteria": [],
        "additionalInfo": additional_info,
        "createdAt": _now_iso(),
    }
    await db.insert_lecture_task(new_task)
    await db.ensure_teacher(teacher_name, subject=subject)
    await db.ensure_teacher_group(teacher_name, group_name, subject=subject)
    await db.create_teachers_backup()
    if lesson.get("ktalkUrl"):
        await db.mark_ktalk_recording_submitted_by_url(lesson["ktalkUrl"])

    pending = await db.get_pending_lecture_tasks_fifo()
    q_pos = next((idx + 1 for idx, t in enumerate(pending) if t["id"] == task_id), 1)
    trigger_ai_queue()

    await db.log_audit_event(
        curator["email"],
        curator["role"],
        "LESSON_AI_CHECK_QUEUED",
        lesson_id,
        f"Запущена ИИ-проверка ({source_label}) для {teacher_name}, группа {group_name} -> задача {task_id}",
        _client_ip(request),
    )

    senior = is_senior_curator(curator)
    resp_task = sanitize_task_for_role(new_task, senior)
    if resp_task:
        resp_task["queuePosition"] = q_pos

    return {
        "success": True,
        "message": f"ИИ-проверка поставлена в очередь (#{q_pos}). Источник медиа: {source_label}.",
        "queuePosition": q_pos,
        "task": resp_task,
        "lesson": await db.get_lesson_by_id(lesson_id) or updated_lesson,
    }


# ==============================================================================
# АНАЛИТИКА ПО ПРЕПОДАВАТЕЛЯМ И ГРУППАМ + EXCEL (.XLSX)
# ==============================================================================

@app.get("/api/analytics/summary")
async def api_analytics_summary(curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    lessons = await db.get_lessons(include_hidden=False)
    tasks = await db.get_lecture_tasks()
    task_by_id = {t["id"]: t for t in tasks}
    latest_by_lesson: Dict[str, Dict[str, Any]] = {}
    for t in tasks:
        if t.get("lessonId") and t["lessonId"] not in latest_by_lesson:
            latest_by_lesson[t["lessonId"]] = t

    by_teacher: Dict[str, Dict[str, Any]] = {}
    by_group: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for les in lessons:
        t_name = (les.get("teacherName") or "Не указан").strip()
        g_name = (les.get("groupName") or "Без группы").strip()
        subj = (les.get("subject") or "").strip()
        raw_task = task_by_id.get(les.get("latestTaskId") or "") or latest_by_lesson.get(les["id"])

        is_completed = bool(raw_task and raw_task.get("status") == "completed" and not raw_task.get("isCorrupted") and isinstance(raw_task.get("totalScore"), (int, float)))
        score = int(raw_task["totalScore"]) if is_completed else None
        crit_count = len(raw_task.get("criticalViolations") or []) if is_completed else 0

        t_bucket = by_teacher.setdefault(
            t_name,
            {
                "teacherName": t_name,
                "subjects": set(),
                "groups": set(),
                "totalLessons": 0,
                "readyOnDiskCount": 0,
                "checkedCount": 0,
                "scores": [],
                "criticalCount": 0,
            },
        )
        t_bucket["totalLessons"] += 1
        if subj:
            t_bucket["subjects"].add(subj)
        if g_name and g_name != "Без группы":
            t_bucket["groups"].add(g_name)
        if les.get("yandexFolderUrl"):
            t_bucket["readyOnDiskCount"] += 1
        if is_completed and score is not None:
            t_bucket["checkedCount"] += 1
            t_bucket["scores"].append(score)
            if crit_count > 0:
                t_bucket["criticalCount"] += 1

        g_key = (t_name, g_name)
        g_bucket = by_group.setdefault(
            g_key,
            {
                "teacherName": t_name,
                "groupName": g_name,
                "subject": subj,
                "totalLessons": 0,
                "readyOnDiskCount": 0,
                "checkedCount": 0,
                "scores": [],
                "criticalCount": 0,
            },
        )
        if not g_bucket["subject"] and subj:
            g_bucket["subject"] = subj
        g_bucket["totalLessons"] += 1
        if les.get("yandexFolderUrl"):
            g_bucket["readyOnDiskCount"] += 1
        if is_completed and score is not None:
            g_bucket["checkedCount"] += 1
            g_bucket["scores"].append(score)
            if crit_count > 0:
                g_bucket["criticalCount"] += 1

    teacher_stats = []
    for item in by_teacher.values():
        sc = item["scores"]
        teacher_stats.append({
            "teacherName": item["teacherName"],
            "subjects": sorted(item["subjects"]),
            "groupsCount": len(item["groups"]),
            "groups": sorted(item["groups"]),
            "totalLessons": item["totalLessons"],
            "readyOnDiskCount": item["readyOnDiskCount"],
            "checkedCount": item["checkedCount"],
            "avgScore": round(sum(sc) / len(sc), 1) if sc else None,
            "minScore": min(sc) if sc else None,
            "maxScore": max(sc) if sc else None,
            "criticalCount": item["criticalCount"],
        })
    teacher_stats.sort(key=lambda x: (-x["checkedCount"], -(x["avgScore"] or 0), x["teacherName"]))

    group_stats = []
    for item in by_group.values():
        sc = item["scores"]
        group_stats.append({
            "teacherName": item["teacherName"],
            "groupName": item["groupName"],
            "subject": item["subject"],
            "totalLessons": item["totalLessons"],
            "readyOnDiskCount": item["readyOnDiskCount"],
            "checkedCount": item["checkedCount"],
            "avgScore": round(sum(sc) / len(sc), 1) if sc else None,
            "criticalCount": item["criticalCount"],
        })
    group_stats.sort(key=lambda x: (x["teacherName"], x["groupName"]))

    return {
        "success": True,
        "teacherStats": teacher_stats,
        "groupStats": group_stats,
        "totals": {
            "totalLessons": len(lessons),
            "readyOnDisk": sum(1 for l in lessons if l.get("yandexFolderUrl")),
            "checkedCount": sum(t["checkedCount"] for t in teacher_stats),
            "teachersCount": len(teacher_stats),
        },
    }


def _build_excel_workbook_bytes(
    lessons: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
) -> bytes:
    wb = Workbook()

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)

    task_by_id = {t["id"]: t for t in tasks}
    latest_by_lesson: Dict[str, Dict[str, Any]] = {}
    for t in tasks:
        if t.get("lessonId") and t["lessonId"] not in latest_by_lesson:
            latest_by_lesson[t["lessonId"]] = t

    # Лист 1: Сводка по преподавателям
    ws_teachers = wb.active
    ws_teachers.title = "Сводка по преподавателям"
    t_headers = ["Преподаватель", "Предметы", "Группы", "Всего занятий", "На Яндекс.Диске", "Проверено ИИ", "Средний балл", "Крит. нарушений"]
    ws_teachers.append(t_headers)
    for col_idx in range(1, len(t_headers) + 1):
        cell = ws_teachers.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    by_teacher: Dict[str, Dict[str, Any]] = {}
    by_group: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for les in lessons:
        t_name = (les.get("teacherName") or "Не указан").strip()
        g_name = (les.get("groupName") or "Без группы").strip()
        subj = (les.get("subject") or "").strip()
        task = task_by_id.get(les.get("latestTaskId") or "") or latest_by_lesson.get(les["id"])
        is_ok = bool(task and task.get("status") == "completed" and not task.get("isCorrupted") and isinstance(task.get("totalScore"), (int, float)))
        score = int(task["totalScore"]) if is_ok else None
        crit_len = len(task.get("criticalViolations") or []) if is_ok else 0

        tb = by_teacher.setdefault(t_name, {"subjs": set(), "groups": set(), "tot": 0, "yd": 0, "chk": 0, "scores": [], "crit": 0})
        tb["tot"] += 1
        if subj:
            tb["subjs"].add(subj)
        if g_name != "Без группы":
            tb["groups"].add(g_name)
        if les.get("yandexFolderUrl"):
            tb["yd"] += 1
        if is_ok and score is not None:
            tb["chk"] += 1
            tb["scores"].append(score)
            if crit_len > 0:
                tb["crit"] += 1

        gb = by_group.setdefault((t_name, g_name), {"subj": subj, "tot": 0, "yd": 0, "chk": 0, "scores": [], "crit": 0})
        gb["tot"] += 1
        if not gb["subj"] and subj:
            gb["subj"] = subj
        if les.get("yandexFolderUrl"):
            gb["yd"] += 1
        if is_ok and score is not None:
            gb["chk"] += 1
            gb["scores"].append(score)
            if crit_len > 0:
                gb["crit"] += 1

    # Также включаем standalone lecture_tasks без привязанной карточки (на всякий случай)
    linked_task_ids = {l.get("latestTaskId") for l in lessons if l.get("latestTaskId")} | {t["id"] for t in latest_by_lesson.values()}
    standalone_tasks = [t for t in tasks if t["id"] not in linked_task_ids]
    for st in standalone_tasks:
        t_name = (st.get("teacherName") or "Не указан").strip()
        g_name = (st.get("groupName") or "Без группы").strip()
        subj = (st.get("subject") or "").strip()
        is_ok = st.get("status") == "completed" and not st.get("isCorrupted") and isinstance(st.get("totalScore"), (int, float))
        tb = by_teacher.setdefault(t_name, {"subjs": set(), "groups": set(), "tot": 0, "yd": 0, "chk": 0, "scores": [], "crit": 0})
        tb["tot"] += 1
        if subj:
            tb["subjs"].add(subj)
        if g_name != "Без группы":
            tb["groups"].add(g_name)
        if is_ok:
            tb["chk"] += 1
            tb["scores"].append(int(st["totalScore"]))

    for t_name, tb in sorted(by_teacher.items()):
        avg = round(sum(tb["scores"]) / len(tb["scores"]), 1) if tb["scores"] else "—"
        ws_teachers.append([
            t_name,
            ", ".join(sorted(tb["subjs"])) or "—",
            ", ".join(sorted(tb["groups"])) or "—",
            tb["tot"],
            tb["yd"],
            tb["chk"],
            avg,
            tb["crit"],
        ])

    # Лист 2: Разрез по группам
    ws_groups = wb.create_sheet(title="Группы и преподаватели")
    g_headers = ["Преподаватель", "Группа", "Предмет", "Занятий", "На Яндекс.Диске", "Проверено ИИ", "Средний балл", "Крит. нарушений"]
    ws_groups.append(g_headers)
    for col_idx in range(1, len(g_headers) + 1):
        cell = ws_groups.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
    for (t_name, g_name), gb in sorted(by_group.items()):
        avg = round(sum(gb["scores"]) / len(gb["scores"]), 1) if gb["scores"] else "—"
        ws_groups.append([t_name, g_name, gb["subj"] or "—", gb["tot"], gb["yd"], gb["chk"], avg, gb["crit"]])

    # Лист 3: Детальный реестр занятий и оценок
    ws_det = wb.create_sheet(title="Реестр занятий и оценок")
    d_headers = ["ID", "Дата", "Источник", "Название", "Преподаватель", "Группа", "Предмет", "Статус Диска", "Папка Яндекс.Диска", "Ссылка КТалк", "Статус ИИ", "Итоговый балл", "Модель ИИ", "Крит. нарушения", "Рекомендации"]
    ws_det.append(d_headers)
    for col_idx in range(1, len(d_headers) + 1):
        cell = ws_det.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    for les in lessons:
        task = task_by_id.get(les.get("latestTaskId") or "") or latest_by_lesson.get(les["id"])
        score_str = f"{task['totalScore']} / 100" if (task and isinstance(task.get("totalScore"), (int, float))) else "—"
        crit_str = " | ".join(str(x) for x in (task.get("criticalViolations") or [])) if task else ""
        rec_str = " | ".join(str(x) for x in (task.get("recommendations") or [])) if task else ""
        ws_det.append([
            les["id"],
            les.get("lessonDate") or les.get("createdAt") or "",
            "Контур.Толк" if les.get("sourceType") == "ktalk" else "Внешняя ссылка",
            les.get("title") or "",
            les.get("teacherName") or "—",
            les.get("groupName") or "—",
            les.get("subject") or "—",
            les.get("archiveStatus") or "",
            les.get("yandexFolderUrl") or "",
            les.get("ktalkUrl") or "",
            task.get("status") if task else "не проверялось",
            score_str,
            task.get("aiModel") if task else "",
            crit_str,
            rec_str,
        ])

    for st in standalone_tasks:
        ws_det.append([
            st["id"],
            st.get("date") or st.get("createdAt") or "",
            "Прямая задача",
            st.get("subject") or "",
            st.get("teacherName") or "",
            st.get("groupName") or "",
            st.get("subject") or "",
            "—",
            st.get("lectureUrl") or "",
            "",
            st.get("status") or "",
            f"{st['totalScore']} / 100" if isinstance(st.get("totalScore"), (int, float)) else "—",
            st.get("aiModel") or "",
            " | ".join(str(x) for x in (st.get("criticalViolations") or [])),
            " | ".join(str(x) for x in (st.get("recommendations") or [])),
        ])

    for ws in (ws_teachers, ws_groups, ws_det):
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 12), 48)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@app.get("/api/analytics/export-excel")
async def api_export_excel(request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    lessons = await db.get_lessons(include_hidden=False)
    tasks = await db.get_lecture_tasks()
    xlsx_bytes = await asyncio.to_thread(_build_excel_workbook_bytes, lessons, tasks)
    await db.log_audit_event(
        curator["email"],
        curator["role"],
        "ANALYTICS_EXPORTED_EXCEL",
        "excel",
        f"Выгружен Excel-отчёт ({len(lessons)} занятий, {len(tasks)} проверок)",
        _client_ip(request),
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="Olympiad_Practices_Analytics_2026.xlsx"'},
    )


# ==============================================================================
# СОВМЕСТИМОСТЬ ЗАДАЧ ИИ (/api/tasks/*), KTALK И YANDEX DISK
# ==============================================================================

@app.get("/api/tasks")
async def api_get_tasks(curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    senior = is_senior_curator(curator)
    tasks = await db.get_lecture_tasks()
    pos_map = _build_queue_position_map(tasks)
    out = []
    for t in tasks:
        item = sanitize_task_for_role(t, senior)
        if item:
            if item.get("status") == "pending":
                item["queuePosition"] = pos_map.get(item["id"])
            out.append(item)
    return {
        "success": True,
        "tasks": out,
        "queueStats": {
            "isProcessing": _ai_queue_lock.locked(),
            "activeTaskId": _ai_active_task_id,
            "queuedCount": len(pos_map),
        },
    }


@app.get("/api/tasks/{task_id}")
async def api_get_task_by_id(task_id: str, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    task = await db.get_lecture_task_by_id(task_id)
    if not task:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Задача не найдена."})
    senior = is_senior_curator(curator)
    tasks = await db.get_lecture_tasks()
    pos_map = _build_queue_position_map(tasks)
    item = sanitize_task_for_role(task, senior)
    if item and item.get("status") == "pending":
        item["queuePosition"] = pos_map.get(item["id"])
    return {"success": True, "task": item}


@app.post("/api/tasks")
async def api_create_task(request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    body = await request.json()
    raw_url = str(body.get("lectureUrl") or "").strip()
    teacher_name = str(body.get("teacherName") or "").strip()
    subject = str(body.get("subject") or "").strip()
    group_name = str(body.get("groupName") or "").strip()
    additional_info = str(body.get("additionalInfo") or "").strip()

    valid, url_or_err, is_yd = validate_lecture_url(raw_url)
    if not valid:
        raise HTTPException(status_code=400, detail={"success": False, "message": url_or_err})
    clean_url = url_or_err

    if not teacher_name or not subject or not group_name:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Заполните все обязательные поля (ссылка, преподаватель, предмет и группа)."})

    existing = await db.get_blocking_lecture_task_by_url(clean_url)
    if existing:
        await db.log_audit_event(curator["email"], curator["role"], "TASK_REJECTED_DUPLICATE", existing["id"], f"Попытка повторной отправки: {clean_url}", _client_ip(request))
        raise HTTPException(
            status_code=409,
            detail={
                "success": False,
                "code": "DUPLICATE_URL",
                "message": "Эта запись уже была проверена ранее или находится в очереди! Чтобы перепроверить её, нажмите «Отправить на перепроверку».",
                "existingTask": sanitize_task_for_role(existing, is_senior_curator(curator)),
            },
        )

    # Привязываем или создаём карточку в lessons
    rkey = extract_ktalk_recording_key_from_url(clean_url) if not is_yd else None
    lesson = await db.get_lesson_by_recording_key(rkey) if rkey else None
    if lesson is None and is_yd:
        lessons_all = await db.get_lessons(include_hidden=True)
        norm_clean = normalize_url_key(clean_url)
        lesson = next((l for l in lessons_all if normalize_url_key(l.get("yandexFolderUrl") or "") == norm_clean), None)

    now = _now_iso()
    if lesson is None:
        lesson = await db.upsert_lesson(
            {
                "id": f"les_task_{int(time.time() * 1000)}_{secrets.token_hex(2)}",
                "sourceType": "external" if is_yd else "ktalk",
                "recordingKey": rkey,
                "ktalkUrl": None if is_yd else clean_url,
                "title": f"{subject} · {teacher_name}",
                "lessonDate": now[:16].replace("T", " "),
                "teacherName": teacher_name,
                "groupName": group_name,
                "subject": subject,
                "organizerName": teacher_name,
                "yandexFolderUrl": clean_url if is_yd else None,
                "archiveStatus": "manual" if is_yd else "pending",
                "archiveProgressPct": 100 if is_yd else 0,
                "hasVideo": is_yd,
                "createdAt": now,
                "updatedAt": now,
            },
            sync_backup=True,
        )

    # Если у найденной карточки уже есть выгруженная папка Яндекс.Диска — проверяем с неё!
    source_for_ai = (lesson.get("yandexFolderUrl") or clean_url).strip()

    task_id = f"lec_{int(time.time() * 1000)}_{secrets.token_hex(2)}"
    new_task = {
        "id": task_id,
        "lessonId": lesson["id"],
        "lectureUrl": source_for_ai,
        "teacherName": teacher_name,
        "subject": subject,
        "groupName": group_name,
        "date": now[:16].replace("T", " "),
        "totalScore": None,
        "status": "pending",
        "progressPct": 0,
        "curatorEmail": curator["email"],
        "criticalViolations": [],
        "positiveHighlights": [],
        "recommendations": [],
        "criteria": [],
        "additionalInfo": additional_info,
        "createdAt": now,
    }
    await db.insert_lecture_task(new_task)
    await db.ensure_teacher(teacher_name, subject=subject)
    await db.ensure_teacher_group(teacher_name, group_name, subject=subject)
    await db.create_teachers_backup()
    if not is_yd:
        await db.mark_ktalk_recording_submitted_by_url(clean_url)

    pending = await db.get_pending_lecture_tasks_fifo()
    q_pos = next((idx + 1 for idx, t in enumerate(pending) if t["id"] == task_id), 1)
    trigger_ai_queue()

    await db.log_audit_event(
        curator["email"],
        curator["role"],
        "KTALK_TASK_CREATED",
        task_id,
        f"Запись добавлена в очередь на проверку (#{q_pos}): {teacher_name}, {subject} ({group_name})",
        _client_ip(request),
    )

    resp_task = sanitize_task_for_role(new_task, is_senior_curator(curator))
    if resp_task:
        resp_task["queuePosition"] = q_pos

    return {
        "success": True,
        "message": f"Задача успешно добавлена в очередь (позиция #{q_pos}).",
        "queuePosition": q_pos,
        "task": resp_task,
    }


@app.post("/api/tasks/{task_id}/retry")
async def api_retry_task(task_id: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    existing = await db.get_lecture_task_by_id(task_id)
    if not existing:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Задача не найдена."})
    if existing.get("status") in ACTIVE_TASK_STATUSES:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Эта лекция уже находится в обработке или ожидает в очереди."})

    requeued = await db.requeue_lecture_task(task_id)
    pending = await db.get_pending_lecture_tasks_fifo()
    q_pos = next((idx + 1 for idx, t in enumerate(pending) if t["id"] == task_id), 1)
    trigger_ai_queue()
    await db.log_audit_event(
        curator["email"],
        curator["role"],
        "KTALK_TASK_RETRIED",
        task_id,
        f"Лекция возвращена в очередь (#{q_pos}): {existing.get('teacherName')}",
        _client_ip(request),
    )
    resp_task = sanitize_task_for_role(requeued, is_senior_curator(curator))
    if resp_task:
        resp_task["queuePosition"] = q_pos
    return {"success": True, "message": f"Лекция возвращена в очередь (позиция #{q_pos}).", "queuePosition": q_pos, "task": resp_task}


@app.get("/api/ktalk/recordings")
async def api_ktalk_recordings(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    recs = await db.get_unreviewed_ktalk_recordings()
    return {"success": True, "recordings": recs, "syncStatus": ktalk_sync_manager.get_status()}


@app.get("/api/ktalk/recordings/hidden")
async def api_ktalk_recordings_hidden(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    recs = await db.get_hidden_ktalk_recordings()
    return {"success": True, "recordings": recs}


@app.post("/api/ktalk/recordings/{recording_key}/hide")
async def api_ktalk_hide(recording_key: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    ok = await db.mark_ktalk_recording_status(recording_key, "hidden", curator["email"])
    if not ok:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Запись КТалк не найдена."})
    await db.log_audit_event(curator["email"], curator["role"], "KTALK_RECORDING_HIDDEN", recording_key, "Встреча скрыта как нецелевая", _client_ip(request))
    return {"success": True, "message": "Встреча скрыта из списка непроверенных."}


@app.post("/api/ktalk/recordings/{recording_key}/restore")
async def api_ktalk_restore(recording_key: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    ok = await db.mark_ktalk_recording_status(recording_key, "new", curator["email"])
    if not ok:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Запись КТалк не найдена."})
    await db.log_audit_event(curator["email"], curator["role"], "KTALK_RECORDING_RESTORED", recording_key, "Встреча возвращена в список непроверенных", _client_ip(request))
    return {"success": True, "message": "Встреча возвращена в список непроверенных."}


@app.post("/api/ktalk/sync")
async def api_ktalk_sync(request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    res = await ktalk_sync_manager.sync_now()
    unreviewed = await db.get_unreviewed_ktalk_recordings()
    if res["success"]:
        await db.log_audit_event(curator["email"], curator["role"], "KTALK_MANUAL_SYNC", "ktalk", f"Синхронизация КТалк: получено {res['fetchedCount']}, новых {res['addedCount']}", _client_ip(request))
    return {
        "success": res["success"],
        "addedCount": res["addedCount"],
        "fetchedCount": res["fetchedCount"],
        "error": res["error"],
        "recordings": unreviewed,
        "syncStatus": ktalk_sync_manager.get_status(),
    }


@app.get("/api/yandex-disk/status")
async def api_yd_status(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    yd_cfg, eff_testing = await get_effective_yd_runtime()
    return {
        "success": True,
        "configured": bool(yandex_disk_backend.get_yandex_disk_token()),
        "folder": yd_cfg.get("diskFolder") or yandex_disk_backend.get_configured_disk_folder(),
        "testingMode": eff_testing,
    }


app.include_router(
    create_yd_admin_router(
        db=db,
        require_senior_curator=require_senior_curator,
        get_effective_yd_runtime=get_effective_yd_runtime,
        is_env_testing_mode=is_testing_mode,
        trigger_archive_queue=lambda force_once=False: trigger_archive_queue(force_once=force_once),
        is_archiving_locked=lambda: _archive_queue_lock.locked(),
        get_env_default_folder=lambda: os.getenv("YANDEX_DISK_FOLDER", "disk:/Олимпиадные практики/2026-2027"),
        get_talk_configured=lambda: bool((os.getenv("TALK_API_KEY") or "").strip()),
    )
)


@app.get("/api/yandex-disk/recordings")
async def api_yd_recordings(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    all_recs = await db.get_all_ktalk_recordings()
    visible = [r for r in all_recs if r.get("status") != "hidden"]
    transfers = await db.get_all_yandex_disk_transfers()
    lessons = await db.get_lessons(include_hidden=False)

    lesson_by_key = {(l.get("recordingKey") or "").lower(): l for l in lessons if l.get("recordingKey")}
    latest_by_key: Dict[str, Dict[str, Any]] = {}
    confirmed_by_key: Dict[str, Dict[str, Any]] = {}
    for tr in transfers:
        rk = (tr.get("recordingKey") or "").lower()
        if not rk:
            continue
        if rk not in latest_by_key:
            latest_by_key[rk] = tr
        if tr.get("onYandexDisk") and rk not in confirmed_by_key:
            confirmed_by_key[rk] = tr

    enriched = []
    for rec in visible:
        rk = rec["recordingKey"].lower()
        confirmed = confirmed_by_key.get(rk)
        latest = latest_by_key.get(rk)
        les = lesson_by_key.get(rk)
        raw_meta = rec.get("rawMetadata") if isinstance(rec.get("rawMetadata"), dict) else {}
        desc = yandex_disk_backend.extract_ktalk_description(raw_meta)
        default_fn = yandex_disk_backend.build_default_yandex_disk_filename({**rec, "description": desc})

        on_disk = bool(confirmed) or bool(les and les.get("archiveStatus") == "ready" and les.get("yandexFolderUrl"))
        pub_url = (confirmed.get("publicUrl") if confirmed else None) or (les.get("yandexFolderUrl") if les else None)

        enriched.append({
            **rec,
            "description": desc,
            "defaultFileName": default_fn,
            "onYandexDisk": on_disk,
            "yandexPublicUrl": pub_url,
            "yandexFileName": confirmed.get("fileName") if confirmed else (les.get("yandexVideoFile") if les else None),
            "yandexDiskPath": confirmed.get("diskPath") if confirmed else (les.get("yandexDiskFolderPath") if les else None),
            "yandexCompletedAt": confirmed.get("completedAt") if confirmed else (les.get("updatedAt") if les else None),
            "latestTransfer": latest,
        })

    return {
        "success": True,
        "recordings": enriched,
        "transfers": transfers,
        "config": {
            "configured": bool(yandex_disk_backend.get_yandex_disk_token()),
            "folder": yandex_disk_backend.get_configured_disk_folder(),
        },
    }


@app.get("/api/yandex-disk/transfers")
async def api_yd_transfers(_: Dict[str, Any] = Depends(get_authenticated_curator)):
    transfers = await db.get_all_yandex_disk_transfers()
    pending_ids = [t["id"] for t in transfers if t.get("status") == "pending"]
    pending_ids.reverse()
    pos_map = {tid: idx + 1 for idx, tid in enumerate(pending_ids)}
    enriched = [
        {**t, "queuePosition": pos_map.get(t["id"])} if t.get("status") == "pending" else t
        for t in transfers
    ]
    return {
        "success": True,
        "transfers": enriched,
        "config": {
            "configured": bool(yandex_disk_backend.get_yandex_disk_token()),
            "folder": yandex_disk_backend.get_configured_disk_folder(),
        },
    }


@app.post("/api/yandex-disk/preview-metadata")
async def api_yd_preview_metadata(request: Request, _: Dict[str, Any] = Depends(get_authenticated_curator)):
    body = await request.json()
    source_url = str(body.get("sourceUrl") or body.get("lectureUrl") or "").strip()
    rec_key = str(body.get("recordingKey") or "").strip() or None
    try:
        clean_url = yandex_disk_backend.validate_ktalk_url(source_url)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

    rk = rec_key or extract_ktalk_recording_key_from_url(clean_url) or ""
    all_recs = await db.get_all_ktalk_recordings()
    cached = next((r for r in all_recs if r["recordingKey"].lower() == rk.lower()), None) if rk else None
    raw_meta = (cached or {}).get("rawMetadata") if isinstance((cached or {}).get("rawMetadata"), dict) else {}
    meta = {
        "recordingKey": rk,
        "lectureUrl": clean_url,
        "title": (cached or {}).get("title") or (f"Встреча КТалк {rk[:10]}" if rk else "Встреча Контур.Толк"),
        "description": yandex_disk_backend.extract_ktalk_description(raw_meta),
        "createdDate": (cached or {}).get("createdDate") or "",
        "duration": (cached or {}).get("duration") or "",
        "authorName": (cached or {}).get("authorName") or "",
        "authorLogin": (cached or {}).get("authorLogin") or "",
        "authorEmail": (cached or {}).get("authorEmail") or "",
        "roomName": (cached or {}).get("roomName") or "",
        "resolutions": (cached or {}).get("resolutions") or [],
        "rawMetadata": raw_meta,
    }
    meta["defaultFileName"] = yandex_disk_backend.build_default_yandex_disk_filename(meta)
    folder, disk_path = yandex_disk_backend.resolve_target_disk_path(yandex_disk_backend.get_configured_disk_folder(), meta["defaultFileName"], meta)
    return {"success": True, "metadata": meta, "diskFolder": folder, "diskPath": disk_path}


@app.post("/api/yandex-disk/transfers")
async def api_yd_create_transfer(request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    body = await request.json()
    source_url = str(body.get("sourceUrl") or body.get("lectureUrl") or "").strip()
    requested_name = body.get("fileName")
    rec_key = str(body.get("recordingKey") or "").strip() or None
    client_meta = body.get("metadata") if isinstance(body.get("metadata"), dict) else None

    try:
        clean_url = yandex_disk_backend.validate_ktalk_url(source_url)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

    rk = rec_key or extract_ktalk_recording_key_from_url(clean_url)
    all_tr = await db.get_all_yandex_disk_transfers()
    norm_u = normalize_url_key(clean_url)
    for item in all_tr:
        if item.get("status") not in ACTIVE_YD_STATUSES:
            continue
        if (rk and item.get("recordingKey") and item["recordingKey"].lower() == rk.lower()) or normalize_url_key(item.get("sourceUrl") or "") == norm_u:
            raise HTTPException(
                status_code=409,
                detail={"success": False, "code": "TRANSFER_IN_PROGRESS", "message": f"Эта запись уже выгружается ({item['fileName']}).", "transfer": item},
            )

    all_recs = await db.get_all_ktalk_recordings()
    cached = next((r for r in all_recs if rk and r["recordingKey"].lower() == rk.lower()), None)
    raw_meta = (cached or {}).get("rawMetadata") if isinstance((cached or {}).get("rawMetadata"), dict) else {}
    enriched = {
        "recordingKey": rk or "",
        "title": (cached or {}).get("title") or "",
        "description": yandex_disk_backend.extract_ktalk_description(raw_meta),
        "createdDate": (cached or {}).get("createdDate") or "",
        "duration": (cached or {}).get("duration") or "",
        "authorName": (cached or {}).get("authorName") or "",
        "authorLogin": (cached or {}).get("authorLogin") or "",
        "authorEmail": (cached or {}).get("authorEmail") or "",
        "roomName": (cached or {}).get("roomName") or "",
        "rawMetadata": raw_meta,
    }
    if client_meta:
        for k in ("title", "description", "createdDate", "duration", "authorName", "authorLogin", "authorEmail", "roomName"):
            if client_meta.get(k) and not enriched.get(k):
                enriched[k] = str(client_meta[k]).strip()

    chosen = (str(requested_name or "").strip()) or yandex_disk_backend.build_default_yandex_disk_filename(enriched)
    disk_folder, disk_path = yandex_disk_backend.resolve_target_disk_path(yandex_disk_backend.get_configured_disk_folder(), chosen, enriched)
    safe_fn = disk_path.split("/")[-1]
    now = _now_iso()
    tid = f"yd_{int(time.time() * 1000)}_{secrets.token_hex(2)}"
    new_tr = {
        "id": tid,
        "recordingKey": rk,
        "sourceUrl": clean_url,
        "meetingTitle": enriched["title"],
        "meetingDescription": enriched["description"],
        "meetingDate": enriched["createdDate"],
        "duration": enriched["duration"],
        "authorName": enriched["authorName"],
        "authorLogin": enriched["authorLogin"],
        "authorEmail": enriched["authorEmail"],
        "roomName": enriched["roomName"],
        "fileName": safe_fn,
        "diskFolder": disk_folder,
        "diskPath": disk_path,
        "publicUrl": None,
        "publicKey": None,
        "resourceId": None,
        "status": "pending",
        "progressPct": 0,
        "fileSizeBytes": None,
        "errorMessage": None,
        "initiatorEmail": curator["email"],
        "rawMetadata": enriched["rawMetadata"],
        "createdAt": now,
        "updatedAt": now,
        "completedAt": None,
    }
    await db.upsert_yandex_disk_transfer(new_tr)
    await db.log_audit_event(curator["email"], curator["role"], "YANDEX_DISK_TRANSFER_QUEUED", tid, f"Поставлена выгрузка: {safe_fn}", _client_ip(request))
    trigger_yd_transfer_queue()

    all_after = await db.get_all_yandex_disk_transfers()
    pending_ids = [t["id"] for t in all_after if t.get("status") == "pending"]
    pending_ids.reverse()
    pos = next((idx + 1 for idx, i in enumerate(pending_ids) if i == tid), 1)
    saved = await db.get_yandex_disk_transfer_by_id(tid) or new_tr
    return {
        "success": True,
        "message": f"Выгрузка на Яндекс.Диск поставлена в очередь (#{pos}).",
        "queuePosition": pos,
        "transfer": {**saved, "queuePosition": pos},
    }


@app.post("/api/yandex-disk/transfers/{transfer_id}/retry")
async def api_yd_retry_transfer(transfer_id: str, request: Request, curator: Dict[str, Any] = Depends(get_authenticated_curator)):
    existing = await db.get_yandex_disk_transfer_by_id(transfer_id)
    if not existing:
        raise HTTPException(status_code=404, detail={"success": False, "message": "Задача переноса не найдена."})
    if existing.get("status") in ACTIVE_YD_STATUSES:
        raise HTTPException(status_code=400, detail={"success": False, "message": "Эта выгрузка уже выполняется."})

    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    new_fn = body.get("fileName") if isinstance(body, dict) else None
    fn = existing["fileName"]
    df = existing["diskFolder"]
    dp = existing["diskPath"]
    if new_fn and str(new_fn).strip():
        df, dp = yandex_disk_backend.resolve_target_disk_path(df or yandex_disk_backend.get_configured_disk_folder(), str(new_fn).strip(), existing.get("rawMetadata"))
        fn = dp.split("/")[-1]

    updated_obj = {
        **existing,
        "fileName": fn,
        "diskFolder": df,
        "diskPath": dp,
        "status": "pending",
        "progressPct": 0,
        "publicUrl": None,
        "publicKey": None,
        "errorMessage": None,
        "completedAt": None,
        "updatedAt": _now_iso(),
    }
    await db.upsert_yandex_disk_transfer(updated_obj)
    await db.log_audit_event(curator["email"], curator["role"], "YANDEX_DISK_TRANSFER_RETRIED", transfer_id, f"Повторная выгрузка: {fn}", _client_ip(request))
    trigger_yd_transfer_queue()
    saved = await db.get_yandex_disk_transfer_by_id(transfer_id) or updated_obj
    return {"success": True, "message": "Выгрузка возвращена в очередь.", "transfer": saved}


# ==============================================================================
# ПРОКСИРОВАНИЕ VITE DEV ИЛИ РАЗДАЧА ПРОДАКШН-СТАТИКИ DIST/
# ==============================================================================

def _safe_resolve_under(base_dir: Path, rel_path: str) -> Optional[Path]:
    clean = rel_path.lstrip("/")
    if not clean:
        return None
    try:
        cand = (base_dir / clean).resolve()
        cand.relative_to(base_dir.resolve())
        if cand.is_file():
            return cand
    except Exception:
        return None
    return None


@app.api_route("/{full_path:path}", methods=["GET", "HEAD", "OPTIONS"])
async def spa_or_dev_proxy(full_path: str, request: Request):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail={"success": False, "message": "API маршрут не найден."})

    if DEV_MODE and _http_proxy_client is not None:
        target = f"/{full_path}"
        if request.url.query:
            target = f"{target}?{request.url.query}"
        fwd_headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "connection", "content-length")}
        try:
            resp = await _http_proxy_client.request(request.method, target, headers=fwd_headers)
            excluded = {"transfer-encoding", "connection", "content-encoding"}
            headers = {k: v for k, v in resp.headers.items() if k.lower() not in excluded}
            return Response(content=resp.content, status_code=resp.status_code, headers=headers)
        except Exception:
            pass

    if DIST_DIR.exists():
        cand = _safe_resolve_under(DIST_DIR, full_path)
        if cand is not None:
            return FileResponse(str(cand))
        idx = DIST_DIR / "index.html"
        if idx.exists():
            return FileResponse(str(idx))

    if PUBLIC_DIR.exists():
        pub_cand = _safe_resolve_under(PUBLIC_DIR, full_path)
        if pub_cand is not None:
            return FileResponse(str(pub_cand))

    return JSONResponse(status_code=503, content={"success": False, "message": "Фронтенд еще не собран. Запустите npm run build."})


if __name__ == "__main__":
    app_port_env = (os.getenv("APP_PORT") or "").strip()
    if app_port_env:
        port = int(app_port_env)
    elif DEV_MODE:
        port = 3000
    else:
        port = int(os.getenv("PORT") or "3000")
    print(f"[Server] 🚀 Единый Python-сервер запускается на http://0.0.0.0:{port} (DEV_MODE={DEV_MODE})", flush=True)
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
        log_level=(os.getenv("LOG_LEVEL") or "info").lower(),
    )
