#!/usr/bin/env python3
"""
yandex_disk_backend.py

Выделенный Python-модуль и внутренний сервис интеграции с Яндекс.Диском:
1. Выгрузка видеозаписей Контур.Толка в настраиваемую папку Яндекс.Диска (YANDEX_DISK_FOLDER)
   с автоматической публикацией и сохранением публичной ссылки (public_url) в отдельной таблице БД
   `yandex_disk_transfers` (PostgreSQL 16 / SQLite fallback) и резервном JSON-бэкапе.
2. Генерация подробного имени файла на основе всех доступных метаданных встречи Контур.Толка
   (название, описание, дата, длительность, организатор, логин/email, комната).
3. FIFO-очередь переноса на Яндекс.Диск с честным отслеживанием этапов (`pending` -> `downloading` ->
   `uploading` -> `publishing` -> `completed` / `failed`). Пометка «На Яндекс.Диске» ставится
   исключительно после подтверждённой загрузки и получения публичной ссылки.
4. Загрузка видеофайлов с публичной ссылки Яндекс.Диска (`disk.yandex.ru` / `disk.yandex.com` / `yadi.sk`)
   для конвейера ИИ-проверки лекций с защитой от SSRF и гарантированной очисткой временных файлов.
"""

from __future__ import annotations

import asyncio
import datetime
import ipaddress
import json
import logging
import os
import random
import re
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

from dotenv import load_dotenv
import httpx

load_dotenv()

try:
    import asyncpg  # type: ignore
except ImportError:
    asyncpg = None

import fetch_talk
import yd_disk_client
import yd_folder_matcher

logger = logging.getLogger(__name__)

YANDEX_DISK_API_BASE = "https://cloud-api.yandex.net/v1/disk"
ALLOWED_YANDEX_DISK_HOSTS = ("disk.yandex.ru", "disk.yandex.com", "yadi.sk")
VALID_TRANSFER_STATUSES = ("pending", "downloading", "uploading", "publishing", "completed", "failed")
ACTIVE_TRANSFER_STATUSES = ("pending", "downloading", "uploading", "publishing")
VIDEO_EXTENSIONS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")
TRANSCRIPT_EXTENSIONS = (".txt", ".vtt", ".srt", ".md")


def get_data_dir() -> str:
    env_dir = os.getenv("APP_DATA_DIR", "").strip()
    d = os.path.abspath(env_dir) if env_dir else os.path.join(os.getcwd(), "data")
    os.makedirs(d, exist_ok=True)
    return d


def get_temp_videos_dir() -> str:
    d = os.path.abspath(os.path.join(os.getcwd(), "temp_lectures", "yandex_disk"))
    os.makedirs(d, exist_ok=True)
    return d


def get_artifacts_dir() -> str:
    d = os.path.abspath(os.path.join(os.getcwd(), "artifacts"))
    os.makedirs(d, exist_ok=True)
    return d


def get_yandex_disk_token() -> str:
    return (os.getenv("YANDEX_DISK_TOKEN") or "").strip()


_runtime_disk_folder: Optional[str] = None


def normalize_disk_folder(raw_folder: Optional[str], strict: bool = False) -> str:
    val = (raw_folder or "").replace("\x00", "").replace("\\", "/").strip()
    if not val:
        return "disk:/Олимпиадные практики/2026-2027"
    if strict and ".." in val.split("/"):
        raise ValueError("Недопустимый путь папки: переходы '..' запрещены.")
    if val in ("/", "disk:", "disk:/"):
        return "disk:/"
    if val.startswith("disk:/"):
        cleaned = "/" + val[len("disk:/"):].strip("/")
    elif val.startswith("disk:"):
        cleaned = "/" + val[len("disk:"):].strip("/")
    else:
        cleaned = "/" + val.strip("/")
    # Запрещаем переходы каталогов ..
    parts = [p.strip() for p in cleaned.split("/") if p.strip() and p.strip() not in (".", "..")]
    if not parts:
        return "disk:/Олимпиадные практики/2026-2027"
    return "disk:/" + "/".join(parts)


def set_runtime_disk_folder(raw_folder: Optional[str]) -> str:
    global _runtime_disk_folder
    if raw_folder is None or not str(raw_folder).strip():
        _runtime_disk_folder = None
        return get_configured_disk_folder()
    _runtime_disk_folder = normalize_disk_folder(str(raw_folder), strict=True)
    return _runtime_disk_folder


def get_configured_disk_folder() -> str:
    if _runtime_disk_folder:
        return _runtime_disk_folder
    return normalize_disk_folder(os.getenv("YANDEX_DISK_FOLDER", "disk:/Олимпиадные практики/2026-2027"))


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_json_loads(raw: Any, default: Any = None) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return default
        try:
            return json.loads(s)
        except Exception:
            return default
    return default


# ==============================================================================
# 1. ВАЛИДАЦИЯ URL, ЗАЩИТА ОТ SSRF И САНИТИЗАЦИЯ ИМЁН ФАЙЛОВ
# ==============================================================================

def _host_matches_domain(host: str, domain: str) -> bool:
    h = host.lower().strip(".")
    d = domain.lower().strip(".")
    return h == d or h.endswith("." + d)


def is_yandex_disk_url(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    return any(_host_matches_domain(host, dom) for dom in ALLOWED_YANDEX_DISK_HOSTS)


def validate_yandex_disk_public_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Укажите публичную ссылку на Яндекс.Диск.")
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        raise ValueError("Публичная ссылка Яндекс.Диска должна начинаться с https://.")
    if parsed.username or parsed.password:
        raise ValueError("Недопустимые учётные данные в URL.")
    host = (parsed.hostname or "").lower()
    if not host or not any(_host_matches_domain(host, dom) for dom in ALLOWED_YANDEX_DISK_HOSTS):
        raise ValueError("Поддерживаются только публичные ссылки доменов disk.yandex.ru, disk.yandex.com или yadi.sk.")
    if not parsed.path or parsed.path.strip("/") == "":
        raise ValueError("Публичная ссылка Яндекс.Диска не содержит путь к файлу (/i/... или /d/...).")
    return raw


def _is_ip_disallowed(ip_obj: ipaddress._BaseAddress) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def assert_safe_remote_url(url: str, require_https: bool = True) -> str:
    """Проверяет URL скачивания на отсутствие SSRF (локальных и приватных адресов)."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if require_https and scheme != "https":
        if not (os.getenv("YANDEX_DISK_ALLOW_TEST_HTTP") == "1" and scheme == "http"):
            raise ValueError(f"Запрещённая схема URL: {scheme}")
    elif scheme not in ("http", "https"):
        raise ValueError(f"Неподдерживаемая схема URL: {scheme}")

    host = (parsed.hostname or "").strip()
    if not host:
        raise ValueError("URL не содержит имени хоста.")
    if parsed.username or parsed.password:
        raise ValueError("Запрещено указывать логин/пароль в URL.")

    if os.getenv("YANDEX_DISK_ALLOW_TEST_HTTP") == "1" and host in ("127.0.0.1", "localhost"):
        return raw

    # Проверка если передан IP напрямую
    try:
        ip_lit = ipaddress.ip_address(host)
        if _is_ip_disallowed(ip_lit):
            raise ValueError(f"Доступ к локальному или приватному IP ({host}) запрещён.")
        return raw
    except ValueError as err:
        if "запрещён" in str(err):
            raise

    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        # Если DNS временно недоступен в офлайн-тесте без ALLOW_TEST_HTTP — пробуем только проверку на localhost
        if host.lower() in ("localhost", "localhost.localdomain"):
            raise ValueError("Доступ к localhost запрещён.")
        return raw

    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        ip_str = sockaddr[0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if _is_ip_disallowed(ip_obj):
                raise ValueError(f"Разрешённый IP-адрес ({ip_str}) для {host} относится к приватной сети.")
        except ValueError as ip_err:
            if "относится к приватной" in str(ip_err):
                raise
    return raw


def validate_ktalk_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Укажите ссылку на запись встречи Контур.Толка.")
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        if not (os.getenv("YANDEX_DISK_ALLOW_TEST_HTTP") == "1" and parsed.scheme.lower() == "http"):
            raise ValueError("Ссылка на Контур.Толк должна начинаться с https://.")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("Некорректная ссылка на Контур.Толк.")
    assert_safe_remote_url(raw, require_https=(os.getenv("YANDEX_DISK_ALLOW_TEST_HTTP") != "1"))

    configured_domain = (os.getenv("TALK_DOMAIN") or "").strip()
    if configured_domain:
        cfg_host = urlparse(configured_domain if "://" in configured_domain else f"https://{configured_domain}").hostname or ""
        if cfg_host and not _host_matches_domain(host, cfg_host) and not _host_matches_domain(host, "ktalk.ru"):
            raise ValueError(f"Домен ссылки ({host}) не совпадает с корпоративным доменом Контур.Толка ({cfg_host}).")
    elif not _host_matches_domain(host, "ktalk.ru") and os.getenv("YANDEX_DISK_ALLOW_TEST_HTTP") != "1":
        raise ValueError("Поддерживаются ссылки на встречи домена *.ktalk.ru.")

    # Проверяем наличие ключа записи
    fetch_talk.extract_record_id(raw)
    return raw


def sanitize_filename(raw_name: str, default_ext: str = ".mp4", max_stem_len: int = 160) -> str:
    """
    Очищает имя файла от опасных символов пути, переходов '..', управляющих символов
    и гарантирует безопасное видео-расширение.
    """
    txt = str(raw_name or "").replace("\x00", " ").strip()
    # Берём только имя без каких-либо слэшей (исключаем path traversal)
    txt = txt.replace("\\", "/").split("/")[-1]
    txt = txt.replace("..", " ")
    # Убираем запрещённые символы ФС Windows/Unix/Yandex Disk
    txt = re.sub(r'[<>:"/\\|?*\r\n\t]+', " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip(" .-_")

    if not txt:
        txt = f"Лекция_КТалк_{int(time.time())}"

    ext = default_ext
    lower = txt.lower()
    for known_ext in VIDEO_EXTENSIONS:
        if lower.endswith(known_ext):
            ext = known_ext
            txt = txt[: -len(known_ext)].strip(" .-_")
            break

    stem = re.sub(r"\s+", "_", txt)
    stem = re.sub(r"_+", "_", stem).strip("._-")
    if not stem:
        stem = f"Лекция_КТалк_{int(time.time())}"

    if len(stem) > max_stem_len:
        stem = stem[:max_stem_len].rstrip("._-")

    return f"{stem}{ext}"


def extract_ktalk_description(raw_meta: Optional[Dict[str, Any]]) -> str:
    if not isinstance(raw_meta, dict):
        return ""
    for key in (
        "description",
        "meetingDescription",
        "agenda",
        "comment",
        "notes",
        "topicDescription",
        "summary",
    ):
        val = raw_meta.get(key)
        if isinstance(val, str) and val.strip():
            return re.sub(r"\s+", " ", val.strip())
    room = raw_meta.get("room")
    if isinstance(room, dict):
        r_desc = room.get("description")
        if isinstance(r_desc, str) and r_desc.strip():
            return re.sub(r"\s+", " ", r_desc.strip())
    return ""


def _format_date_for_filename(raw_date: str) -> str:
    s = (raw_date or "").strip()
    if not s:
        return ""
    # Пытаемся распарсить ISO дату или YYYY-MM-DD HH:MM
    clean = s.replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(clean)
        return dt.strftime("%Y-%m-%d_%H-%M")
    except Exception:
        pass
    m = re.search(r"(\d{4}-\d{2}-\d{2})[T\s_](\d{2})[:\-](\d{2})", s)
    if m:
        return f"{m.group(1)}_{m.group(2)}-{m.group(3)}"
    m2 = re.search(r"(\d{4}-\d{2}-\d{2})", s)
    if m2:
        return m2.group(1)
    return re.sub(r"[^0-9A-Za-zА-Яа-яЁё_-]", "-", s)[:20]


def _extract_naming_fields(meta: Dict[str, Any]) -> Dict[str, str]:
    raw_meta = meta.get("rawMetadata") if isinstance(meta.get("rawMetadata"), dict) else {}
    created_by = raw_meta.get("createdBy") if isinstance(raw_meta.get("createdBy"), dict) else {}

    title = str(meta.get("title") or raw_meta.get("title") or raw_meta.get("topic") or "").strip()
    description = str(meta.get("description") or meta.get("meetingDescription") or extract_ktalk_description(raw_meta) or "").strip()
    created_date = str(meta.get("createdDate") or meta.get("date") or raw_meta.get("createdDate") or raw_meta.get("startTime") or "").strip()
    duration = str(meta.get("duration") or "").strip()

    first_name = str(created_by.get("firstname") or created_by.get("firstName") or "").strip()
    surname = str(created_by.get("surname") or created_by.get("lastName") or "").strip()
    full_from_parts = f"{first_name} {surname}".strip()
    author_name = str(
        meta.get("authorName")
        or full_from_parts
        or created_by.get("name")
        or created_by.get("fullName")
        or created_by.get("displayName")
        or ""
    ).strip()
    if author_name.lower() in ("не указан", "не указан(а)", "unknown", "—", "-"):
        author_name = ""

    author_login = str(meta.get("authorLogin") or created_by.get("login") or created_by.get("username") or "").strip()
    author_email = str(meta.get("authorEmail") or created_by.get("email") or "").strip()
    room_name = str(meta.get("roomName") or raw_meta.get("roomName") or (raw_meta.get("room") or {}).get("name") or "").strip()
    recording_key = str(meta.get("recordingKey") or raw_meta.get("key") or raw_meta.get("id") or "").strip()

    return {
        "authorName": author_name,
        "title": title,
        "createdDate": created_date,
        "description": description,
        "duration": duration,
        "authorLogin": author_login,
        "authorEmail": author_email,
        "roomName": room_name,
        "recordingKey": recording_key,
    }


def build_default_yandex_disk_filename(meta: Dict[str, Any]) -> str:
    """
    Формирует единое имя видеофайла на Яндекс.Диске строго в порядке:
    преподаватель -> название встречи -> дата -> остальное (описание, длительность, комната, логин/ключ).
    """
    fields = _extract_naming_fields(meta)
    stem = yd_folder_matcher.build_lecture_canonical_base_name(
        teacher_name=fields["authorName"],
        lesson_title=fields["title"],
        start_time_str=fields["createdDate"],
        description=fields["description"],
        duration=fields["duration"],
        author_login=fields["authorLogin"],
        author_email=fields["authorEmail"],
        room_name=fields["roomName"],
        recording_key=fields["recordingKey"],
        max_len=165,
    )
    return sanitize_filename(f"{stem}.mp4", default_ext=".mp4", max_stem_len=165)


def resolve_target_disk_path(base_folder: str, file_name: str, metadata: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """
    Модульный резолвер пути на Яндекс.Диске для плоского хранения одного файла.
    """
    folder = normalize_disk_folder(base_folder)
    safe_file = sanitize_filename(file_name, default_ext=".mp4")
    return folder, f"{folder}/{safe_file}"


def sanitize_folder_name(raw_name: str, max_len: int = 165) -> str:
    """Очищает имя подпапки на Яндекс.Диске от переходов '..' и опасных символов."""
    txt = str(raw_name or "").replace("\x00", " ").replace("\\", "/").strip()
    txt = txt.split("/")[-1].replace("..", " ")
    txt = re.sub(r'[<>:"/\\|?*\r\n\t]+', " ", txt)
    txt = re.sub(r"\s+", "_", txt).strip(" .-_")
    txt = re.sub(r"_+", "_", txt).strip(" .-_")
    if not txt:
        txt = f"Занятие_КТалк_{int(time.time())}"
    if len(txt) > max_len:
        txt = txt[:max_len].rstrip("._-")
    return txt or f"Занятие_{int(time.time())}"


def build_ktalk_subfolder_name(meta: Dict[str, Any]) -> str:
    """Формирует имя подпапки урока идентичное базовому имени видеофайла."""
    default_mp4 = build_default_yandex_disk_filename(meta)
    stem = default_mp4
    for ext in VIDEO_EXTENSIONS:
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
            break
    return sanitize_folder_name(stem, max_len=165)


def resolve_lesson_subfolder_paths(
    base_folder: str,
    subfolder_name: str,
    video_filename: str,
) -> Dict[str, str]:
    """Возвращает безопасные пути подпапки урока и артефактов на Яндекс.Диске с идентичной длиной имени."""
    root = normalize_disk_folder(base_folder)
    base_prefix = "disk:" if root == "disk:/" else root.rstrip("/")
    sub = sanitize_folder_name(subfolder_name, max_len=165)
    folder_path = f"{base_prefix}/{sub}"
    safe_video = sanitize_filename(video_filename, default_ext=".mp4", max_stem_len=165)
    return {
        "baseFolder": root,
        "subfolderName": sub,
        "subfolderPath": folder_path,
        "videoFile": safe_video,
        "videoPath": f"{folder_path}/{safe_video}",
        "transcriptPath": f"{folder_path}/transcript.txt",
        "summaryPath": f"{folder_path}/summary.txt",
        "metadataPath": f"{folder_path}/ktalk_metadata.json",
    }


# ==============================================================================
# 2. РАБОТА С БД (`yandex_disk_transfers`) И КОЛЬЦЕВОЙ БЭКАП ДЛЯ DOCKER
# ==============================================================================

class YandexDiskRepository:
    """
    Управляет отдельной таблицей `yandex_disk_transfers` в PostgreSQL 16 (через asyncpg)
    или SQLite fallback + синхронным JSON-бэкапом и восстановлением при запуске контейнера.
    """

    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = os.path.abspath(data_dir) if data_dir else get_data_dir()
        os.makedirs(self.data_dir, exist_ok=True)
        self.sqlite_file = os.path.join(self.data_dir, "app_database.sqlite")
        self.backup_primary = os.path.join(self.data_dir, "yandex_disk_transfers_backup.json")
        self.backup_secondary = os.path.join(self.data_dir, "yandex_disk_transfers.json")

        self.pg_pool = None
        self.sqlite_conn: Optional[sqlite3.Connection] = None
        self.is_postgres = False
        self._db_lock = threading.RLock()

    async def init_db(self) -> bool:
        db_type = (os.getenv("DB_TYPE") or "postgres").strip().lower()
        host = os.getenv("DB_HOST", "localhost")
        port = int(os.getenv("DB_PORT") or "5432")
        user = os.getenv("DB_USER", "postgres")
        password = os.getenv("DB_PASSWORD", "postgres_password")
        database = os.getenv("DB_NAME", "lecture_db")

        if db_type == "postgres" and asyncpg is not None:
            for attempt in range(1, 4):
                try:
                    self.pg_pool = await asyncpg.create_pool(
                        host=host,
                        port=port,
                        user=user,
                        password=password,
                        database=database,
                        min_size=1,
                        max_size=5,
                        timeout=5.0,
                    )
                    async with self.pg_pool.acquire() as conn:
                        await conn.execute("SELECT 1")
                    self.is_postgres = True
                    await self._init_tables_pg()
                    logger.info(f"[YandexDisk DB] ✅ Подключено к PostgreSQL ({host}:{port}/{database}).")
                    break
                except Exception as e:
                    logger.warning(f"[YandexDisk DB] Попытка {attempt}/3 подключения к PostgreSQL не удалась: {e}")
                    if self.pg_pool is not None:
                        try:
                            await self.pg_pool.close()
                        except Exception:
                            pass
                        self.pg_pool = None
                    if attempt < 3:
                        await asyncio.sleep(1.0)

        if not self.is_postgres:
            with self._db_lock:
                self.sqlite_conn = sqlite3.connect(self.sqlite_file, check_same_thread=False, timeout=15.0)
                self.sqlite_conn.row_factory = sqlite3.Row
                self.sqlite_conn.execute("PRAGMA journal_mode = WAL;")
                self.sqlite_conn.execute("PRAGMA synchronous = NORMAL;")
                self._init_tables_sqlite()
                logger.info(f"[YandexDisk DB] ✅ Инициализирована SQLite ({self.sqlite_file}).")

        await self.hydrate_from_backup()
        await self.reset_interrupted_to_pending()
        await self.create_backup()
        return self.is_postgres

    async def close(self) -> None:
        if self.pg_pool is not None:
            try:
                await self.pg_pool.close()
            except Exception:
                pass
            self.pg_pool = None
        if self.sqlite_conn is not None:
            with self._db_lock:
                try:
                    self.sqlite_conn.close()
                except Exception:
                    pass
                self.sqlite_conn = None

    async def _init_tables_pg(self) -> None:
        if not self.pg_pool:
            return
        async with self.pg_pool.acquire() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS yandex_disk_transfers (
                  id VARCHAR(64) PRIMARY KEY,
                  recording_key VARCHAR(128),
                  source_url TEXT NOT NULL,
                  meeting_title TEXT,
                  meeting_description TEXT,
                  meeting_date VARCHAR(64),
                  duration VARCHAR(64),
                  author_name VARCHAR(255),
                  author_login VARCHAR(255),
                  author_email VARCHAR(255),
                  room_name VARCHAR(255),
                  file_name TEXT NOT NULL,
                  disk_folder TEXT NOT NULL,
                  disk_path TEXT NOT NULL,
                  public_url TEXT,
                  public_key TEXT,
                  resource_id TEXT,
                  status VARCHAR(32) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'downloading', 'uploading', 'publishing', 'completed', 'failed')),
                  progress_pct INTEGER NOT NULL DEFAULT 0
                    CHECK (progress_pct >= 0 AND progress_pct <= 100),
                  file_size_bytes BIGINT,
                  error_message TEXT,
                  initiator_email VARCHAR(255) NOT NULL,
                  raw_metadata_json TEXT,
                  created_at VARCHAR(64) NOT NULL,
                  updated_at VARCHAR(64) NOT NULL,
                  completed_at VARCHAR(64)
                );
                CREATE INDEX IF NOT EXISTS idx_yd_transfers_recording_key ON yandex_disk_transfers (recording_key);
                CREATE INDEX IF NOT EXISTS idx_yd_transfers_status ON yandex_disk_transfers (status);
                CREATE INDEX IF NOT EXISTS idx_yd_transfers_created_at ON yandex_disk_transfers (created_at DESC);
                """
            )

    def _init_tables_sqlite(self) -> None:
        if not self.sqlite_conn:
            return
        with self._db_lock:
            self.sqlite_conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS yandex_disk_transfers (
                  id TEXT PRIMARY KEY,
                  recording_key TEXT,
                  source_url TEXT NOT NULL,
                  meeting_title TEXT,
                  meeting_description TEXT,
                  meeting_date TEXT,
                  duration TEXT,
                  author_name TEXT,
                  author_login TEXT,
                  author_email TEXT,
                  room_name TEXT,
                  file_name TEXT NOT NULL,
                  disk_folder TEXT NOT NULL,
                  disk_path TEXT NOT NULL,
                  public_url TEXT,
                  public_key TEXT,
                  resource_id TEXT,
                  status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'downloading', 'uploading', 'publishing', 'completed', 'failed')),
                  progress_pct INTEGER NOT NULL DEFAULT 0
                    CHECK (progress_pct >= 0 AND progress_pct <= 100),
                  file_size_bytes INTEGER,
                  error_message TEXT,
                  initiator_email TEXT NOT NULL,
                  raw_metadata_json TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  completed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_yd_transfers_recording_key ON yandex_disk_transfers (recording_key);
                CREATE INDEX IF NOT EXISTS idx_yd_transfers_status ON yandex_disk_transfers (status);
                CREATE INDEX IF NOT EXISTS idx_yd_transfers_created_at ON yandex_disk_transfers (created_at DESC);
                """
            )
            self.sqlite_conn.commit()

    def _row_to_dict(self, row: Any) -> Dict[str, Any]:
        r = dict(row)
        status = r.get("status") or "pending"
        pub_url = r.get("public_url") or None
        is_confirmed = status == "completed" and bool(pub_url)
        return {
            "id": r.get("id"),
            "recordingKey": r.get("recording_key") or None,
            "sourceUrl": r.get("source_url") or "",
            "meetingTitle": r.get("meeting_title") or "",
            "meetingDescription": r.get("meeting_description") or "",
            "meetingDate": r.get("meeting_date") or "",
            "duration": r.get("duration") or "",
            "authorName": r.get("author_name") or "",
            "authorLogin": r.get("author_login") or "",
            "authorEmail": r.get("author_email") or "",
            "roomName": r.get("room_name") or "",
            "fileName": r.get("file_name") or "",
            "diskFolder": r.get("disk_folder") or "",
            "diskPath": r.get("disk_path") or "",
            "publicUrl": pub_url,
            "publicKey": r.get("public_key") or None,
            "resourceId": r.get("resource_id") or None,
            "status": status,
            "onYandexDisk": is_confirmed,
            "progressPct": int(r.get("progress_pct") or 0),
            "fileSizeBytes": int(r["file_size_bytes"]) if r.get("file_size_bytes") is not None else None,
            "errorMessage": r.get("error_message") or None,
            "initiatorEmail": r.get("initiator_email") or "",
            "rawMetadata": _safe_json_loads(r.get("raw_metadata_json"), None),
            "createdAt": r.get("created_at") or "",
            "updatedAt": r.get("updated_at") or "",
            "completedAt": r.get("completed_at") or None,
        }

    async def upsert_transfer(self, rec: Dict[str, Any], save_backup: bool = True) -> Dict[str, Any]:
        status = rec.get("status", "pending")
        if status not in VALID_TRANSFER_STATUSES:
            status = "pending"
        pct = max(0, min(100, int(rec.get("progressPct", 0))))
        raw_meta_json = json.dumps(rec["rawMetadata"], ensure_ascii=False) if rec.get("rawMetadata") is not None else None
        now_iso = _utc_now_iso()
        created_at = rec.get("createdAt") or now_iso
        updated_at = rec.get("updatedAt") or now_iso

        params_tuple = (
            rec["id"],
            rec.get("recordingKey"),
            rec["sourceUrl"],
            rec.get("meetingTitle", ""),
            rec.get("meetingDescription", ""),
            rec.get("meetingDate", ""),
            rec.get("duration", ""),
            rec.get("authorName", ""),
            rec.get("authorLogin", ""),
            rec.get("authorEmail", ""),
            rec.get("roomName", ""),
            rec["fileName"],
            rec["diskFolder"],
            rec["diskPath"],
            rec.get("publicUrl"),
            rec.get("publicKey"),
            rec.get("resourceId"),
            status,
            pct,
            rec.get("fileSizeBytes"),
            rec.get("errorMessage"),
            rec.get("initiatorEmail", ""),
            raw_meta_json,
            created_at,
            updated_at,
            rec.get("completedAt"),
        )

        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO yandex_disk_transfers (
                      id, recording_key, source_url, meeting_title, meeting_description,
                      meeting_date, duration, author_name, author_login, author_email,
                      room_name, file_name, disk_folder, disk_path, public_url,
                      public_key, resource_id, status, progress_pct, file_size_bytes,
                      error_message, initiator_email, raw_metadata_json,
                      created_at, updated_at, completed_at
                    ) VALUES (
                      $1, $2, $3, $4, $5,
                      $6, $7, $8, $9, $10,
                      $11, $12, $13, $14, $15,
                      $16, $17, $18, $19, $20,
                      $21, $22, $23,
                      $24, $25, $26
                    )
                    ON CONFLICT (id) DO UPDATE SET
                      recording_key = EXCLUDED.recording_key,
                      source_url = EXCLUDED.source_url,
                      meeting_title = EXCLUDED.meeting_title,
                      meeting_description = EXCLUDED.meeting_description,
                      meeting_date = EXCLUDED.meeting_date,
                      duration = EXCLUDED.duration,
                      author_name = EXCLUDED.author_name,
                      author_login = EXCLUDED.author_login,
                      author_email = EXCLUDED.author_email,
                      room_name = EXCLUDED.room_name,
                      file_name = EXCLUDED.file_name,
                      disk_folder = EXCLUDED.disk_folder,
                      disk_path = EXCLUDED.disk_path,
                      public_url = EXCLUDED.public_url,
                      public_key = EXCLUDED.public_key,
                      resource_id = EXCLUDED.resource_id,
                      status = EXCLUDED.status,
                      progress_pct = EXCLUDED.progress_pct,
                      file_size_bytes = EXCLUDED.file_size_bytes,
                      error_message = EXCLUDED.error_message,
                      initiator_email = EXCLUDED.initiator_email,
                      raw_metadata_json = COALESCE(EXCLUDED.raw_metadata_json, yandex_disk_transfers.raw_metadata_json),
                      updated_at = EXCLUDED.updated_at,
                      completed_at = EXCLUDED.completed_at
                    """,
                    *params_tuple,
                )
        elif self.sqlite_conn is not None:
            with self._db_lock:
                self.sqlite_conn.execute(
                    """
                    INSERT INTO yandex_disk_transfers (
                      id, recording_key, source_url, meeting_title, meeting_description,
                      meeting_date, duration, author_name, author_login, author_email,
                      room_name, file_name, disk_folder, disk_path, public_url,
                      public_key, resource_id, status, progress_pct, file_size_bytes,
                      error_message, initiator_email, raw_metadata_json,
                      created_at, updated_at, completed_at
                    ) VALUES (
                      ?, ?, ?, ?, ?,
                      ?, ?, ?, ?, ?,
                      ?, ?, ?, ?, ?,
                      ?, ?, ?, ?, ?,
                      ?, ?, ?,
                      ?, ?, ?
                    )
                    ON CONFLICT (id) DO UPDATE SET
                      recording_key = excluded.recording_key,
                      source_url = excluded.source_url,
                      meeting_title = excluded.meeting_title,
                      meeting_description = excluded.meeting_description,
                      meeting_date = excluded.meeting_date,
                      duration = excluded.duration,
                      author_name = excluded.author_name,
                      author_login = excluded.author_login,
                      author_email = excluded.author_email,
                      room_name = excluded.room_name,
                      file_name = excluded.file_name,
                      disk_folder = excluded.disk_folder,
                      disk_path = excluded.disk_path,
                      public_url = excluded.public_url,
                      public_key = excluded.public_key,
                      resource_id = excluded.resource_id,
                      status = excluded.status,
                      progress_pct = excluded.progress_pct,
                      file_size_bytes = excluded.file_size_bytes,
                      error_message = excluded.error_message,
                      initiator_email = excluded.initiator_email,
                      raw_metadata_json = COALESCE(excluded.raw_metadata_json, yandex_disk_transfers.raw_metadata_json),
                      updated_at = excluded.updated_at,
                      completed_at = excluded.completed_at
                    """,
                    params_tuple,
                )
                self.sqlite_conn.commit()

        if save_backup:
            await self.create_backup()
        saved = await self.get_transfer_by_id(rec["id"])
        return saved or rec

    async def get_all_transfers(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                db_rows = await conn.fetch(
                    "SELECT * FROM yandex_disk_transfers ORDER BY created_at DESC, id DESC"
                )
                rows = [self._row_to_dict(r) for r in db_rows]
        elif self.sqlite_conn is not None:
            with self._db_lock:
                cur = self.sqlite_conn.execute(
                    "SELECT * FROM yandex_disk_transfers ORDER BY created_at DESC, id DESC"
                )
                rows = [self._row_to_dict(r) for r in cur.fetchall()]
        return rows

    async def get_transfer_by_id(self, transfer_id: str) -> Optional[Dict[str, Any]]:
        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                row = await conn.fetchrow("SELECT * FROM yandex_disk_transfers WHERE id = $1", transfer_id)
                return self._row_to_dict(row) if row else None
        elif self.sqlite_conn is not None:
            with self._db_lock:
                cur = self.sqlite_conn.execute("SELECT * FROM yandex_disk_transfers WHERE id = ?", (transfer_id,))
                row = cur.fetchone()
                return self._row_to_dict(row) if row else None
        return None

    async def get_pending_transfers_fifo(self) -> List[Dict[str, Any]]:
        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT * FROM yandex_disk_transfers WHERE status = 'pending' ORDER BY created_at ASC, id ASC"
                )
                return [self._row_to_dict(r) for r in rows]
        elif self.sqlite_conn is not None:
            with self._db_lock:
                cur = self.sqlite_conn.execute(
                    "SELECT * FROM yandex_disk_transfers WHERE status = 'pending' ORDER BY created_at ASC, id ASC"
                )
                return [self._row_to_dict(r) for r in cur.fetchall()]
        return []

    async def get_active_transfer_for_key_or_url(
        self, recording_key: Optional[str], source_url: str
    ) -> Optional[Dict[str, Any]]:
        norm_url = source_url.strip().lower().rstrip("/")
        all_items = await self.get_all_transfers()
        for item in all_items:
            if item.get("status") not in ACTIVE_TRANSFER_STATUSES:
                continue
            if recording_key and item.get("recordingKey") and item["recordingKey"].lower() == recording_key.lower():
                return item
            if (item.get("sourceUrl") or "").strip().lower().rstrip("/") == norm_url:
                return item
        return None

    async def update_transfer_status(
        self,
        transfer_id: str,
        status: str,
        progress_pct: int,
        *,
        public_url: Optional[str] = None,
        public_key: Optional[str] = None,
        resource_id: Optional[str] = None,
        file_size_bytes: Optional[int] = None,
        error_message: Optional[str] = None,
        completed_at: Optional[str] = None,
        clear_error: bool = False,
        save_backup: bool = True,
    ) -> None:
        if status not in VALID_TRANSFER_STATUSES:
            raise ValueError(f"Недопустимый статус: {status}")
        pct = max(0, min(100, int(progress_pct)))
        now_iso = _utc_now_iso()

        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE yandex_disk_transfers SET
                      status = $1,
                      progress_pct = $2,
                      public_url = COALESCE($3, public_url),
                      public_key = COALESCE($4, public_key),
                      resource_id = COALESCE($5, resource_id),
                      file_size_bytes = COALESCE($6, file_size_bytes),
                      error_message = CASE WHEN $7 THEN NULL ELSE COALESCE($8, error_message) END,
                      completed_at = COALESCE($9, completed_at),
                      updated_at = $10
                    WHERE id = $11
                    """,
                    status,
                    pct,
                    public_url,
                    public_key,
                    resource_id,
                    file_size_bytes,
                    clear_error,
                    error_message,
                    completed_at,
                    now_iso,
                    transfer_id,
                )
        elif self.sqlite_conn is not None:
            with self._db_lock:
                self.sqlite_conn.execute(
                    """
                    UPDATE yandex_disk_transfers SET
                      status = ?,
                      progress_pct = ?,
                      public_url = COALESCE(?, public_url),
                      public_key = COALESCE(?, public_key),
                      resource_id = COALESCE(?, resource_id),
                      file_size_bytes = COALESCE(?, file_size_bytes),
                      error_message = CASE WHEN ? THEN NULL ELSE COALESCE(?, error_message) END,
                      completed_at = COALESCE(?, completed_at),
                      updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        pct,
                        public_url,
                        public_key,
                        resource_id,
                        file_size_bytes,
                        1 if clear_error else 0,
                        error_message,
                        completed_at,
                        now_iso,
                        transfer_id,
                    ),
                )
                self.sqlite_conn.commit()

        if save_backup:
            await self.create_backup()

    async def requeue_transfer(self, transfer_id: str, new_file_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        item = await self.get_transfer_by_id(transfer_id)
        if not item:
            return None
        file_name = item["fileName"]
        disk_folder = item["diskFolder"]
        disk_path = item["diskPath"]
        if new_file_name and new_file_name.strip():
            disk_folder, disk_path = resolve_target_disk_path(
                disk_folder or get_configured_disk_folder(),
                new_file_name.strip(),
                item.get("rawMetadata"),
            )
            file_name = disk_path.split("/")[-1]
        now_iso = _utc_now_iso()

        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE yandex_disk_transfers SET
                      status = 'pending',
                      progress_pct = 0,
                      public_url = NULL,
                      public_key = NULL,
                      error_message = NULL,
                      completed_at = NULL,
                      file_name = $1,
                      disk_folder = $2,
                      disk_path = $3,
                      updated_at = $4
                    WHERE id = $5
                    """,
                    file_name,
                    disk_folder,
                    disk_path,
                    now_iso,
                    transfer_id,
                )
        elif self.sqlite_conn is not None:
            with self._db_lock:
                self.sqlite_conn.execute(
                    """
                    UPDATE yandex_disk_transfers SET
                      status = 'pending',
                      progress_pct = 0,
                      public_url = NULL,
                      public_key = NULL,
                      error_message = NULL,
                      completed_at = NULL,
                      file_name = ?,
                      disk_folder = ?,
                      disk_path = ?,
                      updated_at = ?
                    WHERE id = ?
                    """,
                    (file_name, disk_folder, disk_path, now_iso, transfer_id),
                )
                self.sqlite_conn.commit()

        await self.create_backup()
        return await self.get_transfer_by_id(transfer_id)

    async def reset_interrupted_to_pending(self) -> int:
        now_iso = _utc_now_iso()
        count = 0
        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    UPDATE yandex_disk_transfers
                    SET status = 'pending', progress_pct = 0, updated_at = $1
                    WHERE status IN ('downloading', 'uploading', 'publishing')
                    RETURNING id
                    """,
                    now_iso,
                )
                count = len(rows)
        elif self.sqlite_conn is not None:
            with self._db_lock:
                cur = self.sqlite_conn.execute(
                    """
                    UPDATE yandex_disk_transfers
                    SET status = 'pending', progress_pct = 0, updated_at = ?
                    WHERE status IN ('downloading', 'uploading', 'publishing')
                    """,
                    (now_iso,),
                )
                count = cur.rowcount or 0
                self.sqlite_conn.commit()
        if count > 0:
            logger.info(f"[YandexDisk Queue] Возвращено в очередь {count} прерванных переносов на Яндекс.Диск.")
            await self.create_backup()
        return count

    async def create_backup(self) -> int:
        try:
            items = await self.get_all_transfers()
            tmp_path = os.path.join(self.data_dir, "yandex_disk_transfers_backup.tmp.json")
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(items[:2000], f, ensure_ascii=False, indent=2)
            shutil.copyfile(tmp_path, self.backup_primary)
            shutil.copyfile(tmp_path, self.backup_secondary)
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            return len(items)
        except Exception as e:
            logger.warning(f"[YandexDisk Backup] Ошибка сохранения бэкапа: {e}")
            return 0

    async def hydrate_from_backup(self) -> int:
        loaded_items: List[Dict[str, Any]] = []
        loaded_path = ""
        for cand in (self.backup_primary, self.backup_secondary):
            if os.path.exists(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as f:
                        parsed = json.load(f)
                    if isinstance(parsed, list) and parsed:
                        loaded_items = parsed
                        loaded_path = cand
                        break
                except Exception as e:
                    logger.warning(f"[YandexDisk Hydration] Ошибка чтения {cand}: {e}")

        if not loaded_items:
            return 0

        existing = await self.get_all_transfers()
        existing_map = {item["id"]: item for item in existing if item.get("id")}
        restored = 0
        for item in loaded_items:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            cur = existing_map.get(item["id"])
            if cur and cur.get("status") == "completed" and cur.get("publicUrl"):
                continue
            await self.upsert_transfer(item, save_backup=False)
            restored += 1

        if restored > 0:
            logger.info(f"[YandexDisk Hydration] ✅ Восстановлено {restored} записей из {loaded_path}")
        return restored

    async def get_ktalk_recordings(self, include_hidden: bool = False) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        if self.is_postgres and self.pg_pool:
            async with self.pg_pool.acquire() as conn:
                if include_hidden:
                    db_rows = await conn.fetch("SELECT * FROM ktalk_recordings ORDER BY created_date DESC")
                else:
                    db_rows = await conn.fetch(
                        "SELECT * FROM ktalk_recordings WHERE status != 'hidden' ORDER BY created_date DESC"
                    )
                for r in db_rows:
                    rows.append(self._ktalk_row_to_dict(r))
        elif self.sqlite_conn is not None:
            with self._db_lock:
                # Проверяем, существует ли таблица ktalk_recordings (на случай автономного старта до server.ts)
                chk = self.sqlite_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='ktalk_recordings'"
                ).fetchone()
                if chk:
                    if include_hidden:
                        cur = self.sqlite_conn.execute("SELECT * FROM ktalk_recordings ORDER BY created_date DESC")
                    else:
                        cur = self.sqlite_conn.execute(
                            "SELECT * FROM ktalk_recordings WHERE status != 'hidden' ORDER BY created_date DESC"
                        )
                    for r in cur.fetchall():
                        rows.append(self._ktalk_row_to_dict(r))

        # Если таблица ещё пуста, пробуем прочитать резервный JSON ktalk_recordings.json
        if not rows:
            ktalk_json = os.path.join(self.data_dir, "ktalk_recordings.json")
            if os.path.exists(ktalk_json):
                try:
                    with open(ktalk_json, "r", encoding="utf-8") as f:
                        raw_list = json.load(f)
                    if isinstance(raw_list, list):
                        for item in raw_list:
                            if not isinstance(item, dict) or not item.get("recordingKey"):
                                continue
                            if not include_hidden and item.get("status") == "hidden":
                                continue
                            rows.append(item)
                except Exception:
                    pass
        return rows

    def _ktalk_row_to_dict(self, row: Any) -> Dict[str, Any]:
        r = dict(row)
        raw_meta = _safe_json_loads(r.get("raw_metadata_json"), None)
        return {
            "recordingKey": r.get("recording_key"),
            "lectureUrl": r.get("lecture_url") or "",
            "title": r.get("title") or "Онлайн-встреча КТалк",
            "createdDate": r.get("created_date") or "",
            "duration": r.get("duration") or "",
            "authorName": r.get("author_name") or "",
            "authorLogin": r.get("author_login") or "",
            "authorEmail": r.get("author_email") or "",
            "roomName": r.get("room_name") or "",
            "resolutions": _safe_json_loads(r.get("resolutions_json"), []),
            "hasTranscript": bool(r.get("has_transcript")),
            "hasSummary": bool(r.get("has_summary")),
            "status": r.get("status") or "new",
            "hiddenBy": r.get("hidden_by") or None,
            "hiddenAt": r.get("hidden_at") or None,
            "syncedAt": r.get("synced_at") or "",
            "rawMetadata": raw_meta,
        }

    async def get_ktalk_recording_by_key(self, recording_key: str) -> Optional[Dict[str, Any]]:
        recs = await self.get_ktalk_recordings(include_hidden=True)
        target_low = recording_key.lower().strip()
        for r in recs:
            if str(r.get("recordingKey") or "").lower() == target_low:
                return r
        return None

    async def log_audit(self, actor_email: str, actor_role: str, action: str, target: str, details: str, ip: str = "127.0.0.1") -> None:
        try:
            if self.is_postgres and self.pg_pool:
                async with self.pg_pool.acquire() as conn:
                    await conn.execute(
                        "INSERT INTO audit_logs (actor_email, actor_role, action, target, details, ip_address) VALUES ($1, $2, $3, $4, $5, $6)",
                        actor_email,
                        actor_role,
                        action,
                        target,
                        details,
                        ip,
                    )
            elif self.sqlite_conn is not None:
                with self._db_lock:
                    chk = self.sqlite_conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='audit_logs'"
                    ).fetchone()
                    if chk:
                        self.sqlite_conn.execute(
                            "INSERT INTO audit_logs (actor_email, actor_role, action, target, details, ip_address) VALUES (?, ?, ?, ?, ?, ?)",
                            (actor_email, actor_role, action, target, details, ip),
                        )
                        self.sqlite_conn.commit()
        except Exception as e:
            logger.warning(f"[YandexDisk Audit] Ошибка записи audit_logs: {e}")


# ==============================================================================
# 3. КЛИЕНТ ЯНДЕКС.ДИСКА (REST API v1): ЗАГРУЗКА, ПУБЛИКАЦИЯ И ПУБЛИЧНОЕ СКАЧИВАНИЕ
# ==============================================================================

def _yd_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"OAuth {token}",
        "Accept": "application/json",
    }


async def ensure_disk_folder(client: httpx.AsyncClient, token: str, folder_path: str, api_base: str = YANDEX_DISK_API_BASE) -> str:
    """Гарантирует существование целевой папки (включая вложенные сегменты) на Яндекс.Диске."""
    normalized = normalize_disk_folder(folder_path)
    rel = normalized[len("disk:/"):]
    segments = [s for s in rel.split("/") if s]
    current = "disk:"
    headers = _yd_headers(token)

    for seg in segments:
        current = f"{current}/{seg}"
        resp = await client.put(f"{api_base}/resources", headers=headers, params={"path": current}, timeout=20.0)
        if resp.status_code in (201, 200, 409):
            continue
        body = resp.text.strip()[:2000]
        raise RuntimeError(f"Не удалось создать папку '{current}' на Яндекс.Диске (HTTP {resp.status_code}): {body}")

    return normalized


async def inspect_admin_disk_and_folder(
    folder_path: Optional[str] = None,
    create_if_missing: bool = False,
    api_base: str = YANDEX_DISK_API_BASE,
) -> Dict[str, Any]:
    """
    Проверяет серверный токен Яндекс.Диска, квоту места и целевую папку (включая список подпапок).
    Никогда не возвращает сам токен на клиент.
    """
    token = get_yandex_disk_token()
    target_folder = normalize_disk_folder(folder_path or get_configured_disk_folder(), strict=True)
    if not token:
        return {
            "success": False,
            "tokenConfigured": False,
            "targetFolder": target_folder,
            "httpStatus": None,
            "error": "Переменная YANDEX_DISK_TOKEN не задана в секретах / .env на сервере.",
        }

    headers = _yd_headers(token)
    timeout = httpx.Timeout(connect=15.0, read=25.0, write=15.0, pool=15.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        disk_resp = await client.get(f"{api_base}/", headers=headers)
        if disk_resp.status_code != 200:
            err_body = disk_resp.text.strip()[:2000]
            return {
                "success": False,
                "tokenConfigured": True,
                "targetFolder": target_folder,
                "httpStatus": disk_resp.status_code,
                "error": f"Яндекс.Диск отклонил проверку токена (HTTP {disk_resp.status_code}): {err_body}",
            }

        disk_info = disk_resp.json() if disk_resp.content else {}
        user_obj = disk_info.get("user") if isinstance(disk_info.get("user"), dict) else {}
        total_space = int(disk_info.get("total_space") or 0)
        used_space = int(disk_info.get("used_space") or 0)
        free_space = max(0, total_space - used_space) if total_space else 0

        folder_created = False
        if create_if_missing:
            await ensure_disk_folder(client, token, target_folder, api_base=api_base)
            unsorted_dir = yd_folder_matcher.resolve_unsorted_parent_path(target_folder)
            await ensure_disk_folder(client, token, unsorted_dir, api_base=api_base)
            folder_created = True

        res_resp = await client.get(
            f"{api_base}/resources",
            headers=headers,
            params={"path": target_folder, "limit": 30, "sort": "-created"},
        )
        folder_exists = False
        folder_meta: Optional[Dict[str, Any]] = None
        items: List[Dict[str, Any]] = []
        folder_error: Optional[str] = None

        if res_resp.status_code == 200:
            res_json = res_resp.json() if res_resp.content else {}
            folder_exists = True
            emb = res_json.get("_embedded") if isinstance(res_json.get("_embedded"), dict) else {}
            raw_items = emb.get("items") if isinstance(emb.get("items"), list) else []
            for it in raw_items[:30]:
                if not isinstance(it, dict):
                    continue
                items.append({
                    "name": it.get("name") or "",
                    "type": it.get("type") or "file",
                    "path": it.get("path") or "",
                    "size": int(it.get("size") or 0) if it.get("size") is not None else None,
                    "created": it.get("created") or "",
                    "publicUrl": it.get("public_url") or None,
                })
            folder_meta = {
                "name": res_json.get("name") or target_folder.split("/")[-1],
                "path": res_json.get("path") or target_folder,
                "type": res_json.get("type") or "dir",
                "publicUrl": res_json.get("public_url") or None,
                "totalItems": int(emb.get("total") or len(raw_items)),
            }
        elif res_resp.status_code == 404:
            folder_exists = False
            folder_error = (
                f"Папка «{target_folder}» пока не найдена на вашем Диске (HTTP 404). "
                "Если вам выдали общий доступ к папке — сначала нажмите «Сохранить на Яндекс.Диск» в интерфейсе Диска, "
                "либо нажмите кнопку «Создать папку на Диске» здесь."
            )
        else:
            folder_error = f"Ошибка проверки папки «{target_folder}» (HTTP {res_resp.status_code}): {res_resp.text.strip()[:2000]}"

        return {
            "success": True,
            "tokenConfigured": True,
            "targetFolder": target_folder,
            "folderCreated": folder_created,
            "folderExists": folder_exists,
            "folderMeta": folder_meta,
            "folderItems": items,
            "folderError": folder_error,
            "disk": {
                "login": user_obj.get("login") or "",
                "displayName": user_obj.get("display_name") or user_obj.get("login") or "",
                "totalSpace": total_space,
                "usedSpace": used_space,
                "freeSpace": free_space,
                "trashSize": int(disk_info.get("trash_size") or 0),
                "isPaid": bool(disk_info.get("is_paid")),
            },
            "checkedAt": _utc_now_iso(),
        }


async def _poll_operation_until_done(
    client: httpx.AsyncClient,
    token: str,
    operation_id_or_url: str,
    api_base: str = YANDEX_DISK_API_BASE,
    max_wait_sec: int = 300,
) -> None:
    headers = _yd_headers(token)
    if operation_id_or_url.startswith("http"):
        op_url = operation_id_or_url
    else:
        op_url = f"{api_base}/operations/{quote(operation_id_or_url, safe='')}"

    deadline = time.monotonic() + max_wait_sec
    while time.monotonic() < deadline:
        resp = await client.get(op_url, headers=headers, timeout=20.0)
        if resp.status_code == 200:
            data = resp.json()
            st = str(data.get("status") or "").lower()
            if st == "success":
                return
            if st == "failed":
                raise RuntimeError(f"Операция загрузки на Яндекс.Диск завершилась ошибкой: {data}")
        await asyncio.sleep(2.0)

    raise TimeoutError("Превышено время ожидания асинхронной операции загрузки Яндекс.Диска.")


async def _stream_file_chunks(
    file_path: str,
    chunk_size: int = 128 * 1024,
    state: Optional[Dict[str, Any]] = None,
    on_chunk_cb=None,
):
    sent = 0
    last_report_ts = 0.0
    last_reported_pct = -1
    file_size = os.path.getsize(file_path)
    if state is not None:
        state["sent_bytes"] = 0
        state["total_bytes"] = file_size

    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            sent += len(chunk)
            if state is not None:
                state["sent_bytes"] = sent
            if on_chunk_cb is not None and file_size > 0:
                pct = int((sent * 100) / file_size)
                now = time.monotonic()
                if sent >= file_size or (pct - last_reported_pct >= 2 and (now - last_report_ts) >= 2.5):
                    last_reported_pct = pct
                    last_report_ts = now
                    await on_chunk_cb(sent, file_size)
            yield chunk


async def _verify_uploaded_size_on_disk(
    client: httpx.AsyncClient,
    token: str,
    disk_path: str,
    expected_size: int,
    api_base: str = YANDEX_DISK_API_BASE,
) -> Optional[Dict[str, Any]]:
    """Проверяет метаданные файла на Яндекс.Диске после обрыва/таймаута ответа PUT."""
    try:
        resp = await client.get(
            f"{api_base}/resources",
            headers=_yd_headers(token),
            params={"path": disk_path, "fields": "public_url,public_key,resource_id,size,path,name"},
            timeout=20.0,
        )
        if resp.status_code == 200:
            meta = resp.json()
            if int(meta.get("size") or 0) == int(expected_size):
                return meta
    except Exception:
        pass
    return None


async def _put_file_with_retries(
    client: httpx.AsyncClient,
    token: str,
    local_file_path: str,
    disk_path: str,
    api_base: str = YANDEX_DISK_API_BASE,
    on_upload_progress_cb=None,
    max_attempts: int = 3,
) -> Dict[str, Any]:
    """
    Надёжная потоковая загрузка файла на Яндекс.Диск с повторами при сетевых сбоях/таймаутах
    и проверкой фактического размера на сервере после ReadTimeout в конце передачи.
    """
    headers = _yd_headers(token)
    file_size = os.path.getsize(local_file_path)
    put_timeout = httpx.Timeout(connect=30.0, read=600.0, write=300.0, pool=30.0)
    last_exc: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        up_req = await client.get(
            f"{api_base}/resources/upload",
            headers=headers,
            params={"path": disk_path, "overwrite": "true"},
            timeout=30.0,
        )
        if up_req.status_code != 200:
            if up_req.status_code in (429, 500, 502, 503, 504) and attempt < max_attempts:
                await asyncio.sleep(min(10.0, attempt * 3.0))
                continue
            raise RuntimeError(
                f"Яндекс.Диск отклонил запрос ссылки загрузки (HTTP {up_req.status_code}): {up_req.text.strip()[:2000]}"
            )
        up_data = up_req.json()
        upload_href = up_data.get("href")
        operation_id = up_data.get("operation_id")
        if not upload_href:
            raise RuntimeError("Яндекс.Диск не вернул href для загрузки файла.")

        assert_safe_remote_url(upload_href, require_https=(os.getenv("YANDEX_DISK_ALLOW_TEST_HTTP") != "1"))

        put_headers = {
            "Content-Type": "application/octet-stream",
            "Content-Length": str(file_size),
        }
        stream_state: Dict[str, Any] = {"sent_bytes": 0, "total_bytes": file_size}
        try:
            put_resp = await client.put(
                upload_href,
                headers=put_headers,
                content=_stream_file_chunks(
                    local_file_path,
                    chunk_size=128 * 1024,
                    state=stream_state,
                    on_chunk_cb=on_upload_progress_cb,
                ),
                timeout=put_timeout,
            )
            if put_resp.status_code in (200, 201, 202):
                if put_resp.status_code == 202:
                    op_ref = operation_id
                    try:
                        put_json = put_resp.json()
                        op_ref = put_json.get("operation_id") or put_json.get("href") or op_ref
                    except Exception:
                        pass
                    if op_ref:
                        await _poll_operation_until_done(client, token, op_ref, api_base=api_base)
                return {"diskPath": disk_path, "size": file_size}

            if put_resp.status_code in (429, 500, 502, 503, 504) and attempt < max_attempts:
                logger.warning(
                    "[YandexDisk Upload] Попытка %d/%d вернула HTTP %s для %s, повторяем...",
                    attempt,
                    max_attempts,
                    put_resp.status_code,
                    disk_path,
                )
                await asyncio.sleep(min(12.0, attempt * 3.0))
                continue

            raise RuntimeError(
                f"Ошибка передачи файла на Яндекс.Диск (HTTP {put_resp.status_code}): {put_resp.text.strip()[:2000]}"
            )

        except (httpx.TimeoutException, httpx.TransportError) as net_err:
            last_exc = net_err
            sent_bytes = int(stream_state.get("sent_bytes") or 0)
            if sent_bytes >= file_size and file_size > 0:
                verified_meta = await _verify_uploaded_size_on_disk(
                    client, token, disk_path, file_size, api_base=api_base
                )
                if verified_meta is not None:
                    logger.info(
                        "[YandexDisk Upload] После %s все %d байт подтверждены на Диске (%s).",
                        type(net_err).__name__,
                        file_size,
                        disk_path,
                    )
                    return {"diskPath": verified_meta.get("path") or disk_path, "size": file_size}

            logger.warning(
                "[YandexDisk Upload] Попытка %d/%d для %s (%d/%d байт) завершилась ошибкой %s: %r",
                attempt,
                max_attempts,
                disk_path,
                sent_bytes,
                file_size,
                type(net_err).__name__,
                net_err,
            )
            if attempt < max_attempts:
                await asyncio.sleep(min(12.0, attempt * 3.0))
                continue
            raise

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"Не удалось загрузить файл на Яндекс.Диск после {max_attempts} попыток: {disk_path}")


async def upload_and_publish_file(
    client: httpx.AsyncClient,
    token: str,
    local_file_path: str,
    disk_path: str,
    api_base: str = YANDEX_DISK_API_BASE,
    on_publishing_cb=None,
    on_upload_progress_cb=None,
) -> Dict[str, Any]:
    """
    2-шаговая потоковая загрузка файла на Яндекс.Диск + подтверждение операции + публикация.
    Возвращает подтверждённый `public_url`, `public_key`, `resource_id`, `size`.
    """
    if not token:
        raise ValueError("Не задан OAuth-токен Яндекс.Диска (YANDEX_DISK_TOKEN).")
    if not os.path.exists(local_file_path) or os.path.getsize(local_file_path) <= 0:
        raise FileNotFoundError(f"Локальный видеофайл для загрузки отсутствует или пуст: {local_file_path}")

    headers = _yd_headers(token)
    file_size = os.path.getsize(local_file_path)

    # 1-2. Потоковая загрузка с повторами и подтверждением
    await _put_file_with_retries(
        client,
        token,
        local_file_path,
        disk_path,
        api_base=api_base,
        on_upload_progress_cb=on_upload_progress_cb,
    )

    # 3. Публикуем ресурс, чтобы получить public_url для коллег
    if on_publishing_cb is not None:
        await on_publishing_cb()

    pub_resp = await client.put(
        f"{api_base}/resources/publish",
        headers=headers,
        params={"path": disk_path},
        timeout=30.0,
    )
    if pub_resp.status_code not in (200, 201):
        raise RuntimeError(
            f"Файл загружен, но не удалось опубликовать ссылку на Яндекс.Диске (HTTP {pub_resp.status_code}): {pub_resp.text.strip()[:2000]}"
        )

    # 4. Читаем метаданные ресурса, чтобы гарантированно получить public_url и подтверждение наличия на Диске
    meta_resp = await client.get(
        f"{api_base}/resources",
        headers=headers,
        params={"path": disk_path, "fields": "public_url,public_key,resource_id,size,path,name"},
        timeout=30.0,
    )
    if meta_resp.status_code != 200:
        raise RuntimeError(
            f"Не удалось подтвердить метаданные опубликованного файла (HTTP {meta_resp.status_code}): {meta_resp.text.strip()[:2000]}"
        )
    meta_json = meta_resp.json()
    public_url = (meta_json.get("public_url") or "").strip()
    if not public_url:
        raise RuntimeError("Яндекс.Диск не вернул public_url после публикации файла.")

    return {
        "publicUrl": public_url,
        "publicKey": meta_json.get("public_key") or None,
        "resourceId": meta_json.get("resource_id") or None,
        "size": int(meta_json.get("size") or file_size),
        "diskPath": meta_json.get("path") or disk_path,
        "name": meta_json.get("name") or disk_path.split("/")[-1],
    }


async def upload_file_to_disk(
    client: httpx.AsyncClient,
    token: str,
    local_file_path: str,
    disk_path: str,
    api_base: str = YANDEX_DISK_API_BASE,
    on_upload_progress_cb=None,
) -> Dict[str, Any]:
    """2-шаговая потоковая загрузка файла на Яндекс.Диск без публикации с автоматическими повторами."""
    if not token:
        raise ValueError("Не задан OAuth-токен Яндекс.Диска (YANDEX_DISK_TOKEN).")
    if not os.path.exists(local_file_path) or os.path.getsize(local_file_path) <= 0:
        raise FileNotFoundError(f"Локальный файл для загрузки отсутствует или пуст: {local_file_path}")

    return await _put_file_with_retries(
        client,
        token,
        local_file_path,
        disk_path,
        api_base=api_base,
        on_upload_progress_cb=on_upload_progress_cb,
    )


async def publish_disk_resource(
    client: httpx.AsyncClient,
    token: str,
    disk_path: str,
    api_base: str = YANDEX_DISK_API_BASE,
) -> Dict[str, Any]:
    """Публикует файл или папку на Яндекс.Диске и подтверждает public_url."""
    headers = _yd_headers(token)
    pub_resp = await client.put(
        f"{api_base}/resources/publish",
        headers=headers,
        params={"path": disk_path},
        timeout=30.0,
    )
    if pub_resp.status_code not in (200, 201):
        raise RuntimeError(
            f"Ресурс загружен, но не удалось опубликовать ссылку на Яндекс.Диске (HTTP {pub_resp.status_code}): {pub_resp.text.strip()[:2000]}"
        )

    meta_resp = await client.get(
        f"{api_base}/resources",
        headers=headers,
        params={"path": disk_path, "fields": "public_url,public_key,resource_id,size,path,name,type"},
        timeout=30.0,
    )
    if meta_resp.status_code != 200:
        raise RuntimeError(
            f"Не удалось подтвердить метаданные опубликованного ресурса (HTTP {meta_resp.status_code}): {meta_resp.text.strip()[:2000]}"
        )
    meta_json = meta_resp.json()
    public_url = (meta_json.get("public_url") or "").strip()
    if not public_url:
        raise RuntimeError("Яндекс.Диск не вернул public_url после публикации.")

    return {
        "publicUrl": public_url,
        "publicKey": meta_json.get("public_key") or None,
        "resourceId": meta_json.get("resource_id") or None,
        "size": int(meta_json.get("size") or 0),
        "diskPath": meta_json.get("path") or disk_path,
        "name": meta_json.get("name") or disk_path.split("/")[-1],
    }


def _is_video_item(item: Dict[str, Any]) -> bool:
    if str(item.get("type") or "").lower() == "dir":
        return False
    name = str(item.get("name") or "").lower()
    mime = str(item.get("mime_type") or "").lower()
    media = str(item.get("media_type") or "").lower()
    return bool(
        media in ("video", "audio")
        or mime.startswith("video/")
        or mime.startswith("audio/")
        or any(name.endswith(ext) for ext in VIDEO_EXTENSIONS + (".mp3", ".m4a", ".wav"))
    )


def _classify_text_item(item: Dict[str, Any]) -> Optional[str]:
    if str(item.get("type") or "").lower() == "dir":
        return None
    name = str(item.get("name") or "").lower()
    if name == "ktalk_metadata.json" or name.endswith("_metadata.json"):
        return "metadata"
    if any(name.endswith(ext) for ext in TRANSCRIPT_EXTENSIONS):
        if "summary" in name or "саммари" in name or "пересказ" in name:
            return "summary"
        return "transcript"
    return None


def _normalize_subtitle_text_if_needed(raw_text: str, filename: str) -> str:
    low = (filename or "").lower()
    if not (low.endswith(".vtt") or low.endswith(".srt")):
        return raw_text.strip()
    lines = []
    for line in raw_text.splitlines():
        s = line.strip()
        if not s or s.upper() == "WEBVTT" or re.fullmatch(r"\d+", s):
            continue
        # Таймкоды VTT/SRT сжимаем в компактный префикс [ЧЧ:ММ:СС]
        m = re.match(r"^(\d{1,2}:)?(\d{2}:\d{2})[\.,]\d+\s*-->\s*.*$", s)
        if m:
            tc = f"{m.group(1) or '00:'}{m.group(2)}"
            lines.append(f"[{tc}]")
            continue
        cleaned = re.sub(r"<[^>]+>", "", s).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines).strip()


async def _download_public_href_to_path(
    client: httpx.AsyncClient,
    dl_href: str,
    output_path: str,
    max_attempts: int = 4,
) -> Tuple[bool, int, Optional[str]]:
    assert_safe_remote_url(dl_href, require_https=(os.getenv("YANDEX_DISK_ALLOW_TEST_HTTP") != "1"))
    part_path = f"{output_path}.part"
    last_err = "Неизвестная ошибка скачивания с Яндекс.Диска."
    for attempt in range(1, max_attempts + 1):
        existing_bytes = os.path.getsize(part_path) if os.path.exists(part_path) else 0
        dl_headers = {"Accept": "application/octet-stream"}
        if existing_bytes > 0:
            dl_headers["Range"] = f"bytes={existing_bytes}-"
        try:
            async with client.stream("GET", dl_href, headers=dl_headers) as r:
                if r.status_code == 416:
                    if os.path.exists(part_path):
                        os.remove(part_path)
                    continue
                if r.status_code not in (200, 206):
                    last_err = f"HTTP {r.status_code} при скачивании файла с Яндекс.Диска."
                    if r.status_code in (401, 403, 404):
                        break
                    await asyncio.sleep(min(8, attempt * 2))
                    continue
                content_type_resp = (r.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type_resp:
                    last_err = "Яндекс.Диск вернул HTML-страницу вместо файла."
                    break
                is_resumed = r.status_code == 206 and existing_bytes > 0
                if not is_resumed:
                    existing_bytes = 0
                expected_len_hdr = r.headers.get("Content-Length")
                expected_chunk = int(expected_len_hdr) if expected_len_hdr and expected_len_hdr.isdigit() else None
                received_now = 0
                mode = "ab" if is_resumed else "wb"
                with open(part_path, mode) as out_f:
                    async for chunk in r.aiter_bytes():
                        if chunk:
                            out_f.write(chunk)
                            received_now += len(chunk)
                total_bytes = existing_bytes + received_now
                if total_bytes <= 0:
                    last_err = "Скачанный с Яндекс.Диска файл оказался пустым (0 байт)."
                    if os.path.exists(part_path):
                        os.remove(part_path)
                    await asyncio.sleep(min(8, attempt * 2))
                    continue
                if expected_chunk is not None and received_now < expected_chunk:
                    last_err = f"Поток скачивания Яндекс.Диска оборвался ({received_now} из {expected_chunk} байт)."
                    await asyncio.sleep(min(8, attempt * 2))
                    continue
                os.replace(part_path, output_path)
                return True, total_bytes, None
        except Exception as net_err:
            last_err = f"Сетевой сбой при скачивании с Яндекс.Диска: {net_err}"
            if attempt < max_attempts:
                await asyncio.sleep(min(8, attempt * 2))
    for p in (part_path, output_path):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass
    return False, 0, last_err


async def inspect_public_yandex_disk_resource(
    public_url: str,
    api_base: str = YANDEX_DISK_API_BASE,
) -> Dict[str, Any]:
    """
    Проверяет публичную ссылку Яндекс.Диска (/d/... папку или /i/... файл) через Public API
    и возвращает перечень найденных видео и транскриптов без скачивания медиа.
    """
    clean_url = validate_yandex_disk_public_url(public_url)
    timeout_cfg = httpx.Timeout(connect=10.0, read=25.0, write=10.0, pool=10.0)
    async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=True) as client:
        resp = await client.get(
            f"{api_base}/public/resources",
            params={"public_key": clean_url, "limit": 100},
            timeout=20.0,
        )
        if resp.status_code != 200:
            raise ValueError(f"Публичная ссылка Яндекс.Диска недоступна (HTTP {resp.status_code}). Проверьте доступ по ссылке.")
        data = resp.json()

    res_type = str(data.get("type") or "").lower()
    if res_type == "dir":
        items = ((data.get("_embedded") or {}).get("items")) or []
        videos = [it for it in items if isinstance(it, dict) and _is_video_item(it)]
        videos.sort(key=lambda x: int(x.get("size") or 0), reverse=True)
        transcripts = [it for it in items if isinstance(it, dict) and _classify_text_item(it) == "transcript"]
        summaries = [it for it in items if isinstance(it, dict) and _classify_text_item(it) == "summary"]
        best_video = videos[0] if videos else None
        best_tr = transcripts[0] if transcripts else None
        best_sum = summaries[0] if summaries else None
        return {
            "success": True,
            "resourceType": "dir",
            "name": data.get("name") or "Папка Яндекс.Диска",
            "publicUrl": clean_url,
            "publicKey": data.get("public_key") or clean_url,
            "resourceId": data.get("resource_id") or None,
            "hasVideo": bool(best_video),
            "hasTranscript": bool(best_tr),
            "videoFile": best_video.get("name") if best_video else None,
            "videoSizeBytes": best_video.get("size") if best_video else None,
            "transcriptFile": best_tr.get("name") if best_tr else None,
            "summaryFile": best_sum.get("name") if best_sum else None,
            "itemsCount": len(items),
        }

    fake_item = {"type": res_type or "file", "name": data.get("name") or "", "mime_type": data.get("mime_type"), "media_type": data.get("media_type")}
    has_vid = _is_video_item(fake_item)
    return {
        "success": True,
        "resourceType": "file",
        "name": data.get("name") or "Файл Яндекс.Диска",
        "publicUrl": clean_url,
        "publicKey": data.get("public_key") or clean_url,
        "resourceId": data.get("resource_id") or None,
        "hasVideo": has_vid,
        "hasTranscript": False,
        "videoFile": data.get("name") if has_vid else None,
        "videoSizeBytes": data.get("size"),
        "transcriptFile": None,
        "summaryFile": None,
        "itemsCount": 1,
    }


async def download_public_yandex_disk_video(
    public_url: str,
    task_prefix: str = "",
    artifacts_dir: Optional[str] = None,
    api_base: str = YANDEX_DISK_API_BASE,
) -> Dict[str, Any]:
    """
    Скачивает видеозапись (и транскрипт/саммари/метаданные при ссылке на папку `/d/...`)
    по публичной ссылке Яндекс.Диска через Public API с SSRF-защитой и докачкой Range.
    Используется конвейером ИИ-проверки.
    """
    try:
        clean_public_url = validate_yandex_disk_public_url(public_url)
        target_dir = os.path.abspath(artifacts_dir) if artifacts_dir else get_artifacts_dir()
        os.makedirs(target_dir, exist_ok=True)
        safe_prefix = re.sub(r"[^a-zA-Z0-9_\-]", "_", task_prefix).strip("_") or f"yd_{int(time.time())}"

        timeout_cfg = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
        async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=True) as client:
            meta_resp = await client.get(
                f"{api_base}/public/resources",
                params={"public_key": clean_public_url, "limit": 100},
                timeout=20.0,
            )
            if meta_resp.status_code != 200:
                return {
                    "video": None,
                    "video_error": f"Публичная ссылка Яндекс.Диска недоступна (HTTP {meta_resp.status_code}). Проверьте, что ссылка открыта для всех.",
                    "title": None,
                    "size": None,
                }
            meta_json = meta_resp.json()
            res_type = str(meta_json.get("type") or "").lower()

            if res_type == "dir":
                items = ((meta_json.get("_embedded") or {}).get("items")) or []
                videos = [it for it in items if isinstance(it, dict) and _is_video_item(it)]
                videos.sort(key=lambda x: int(x.get("size") or 0), reverse=True)
                if not videos:
                    return {
                        "video": None,
                        "video_error": "Указана публичная ссылка на папку Яндекс.Диска, в которой не найдено видеозаписи урока.",
                        "title": meta_json.get("name"),
                        "size": None,
                    }

                best_video = videos[0]
                v_name = str(best_video.get("name") or "lesson.mp4").strip()
                v_rel_path = best_video.get("path") or f"/{v_name}"
                dl_resp = await client.get(
                    f"{api_base}/public/resources/download",
                    params={"public_key": clean_public_url, "path": v_rel_path},
                    timeout=20.0,
                )
                if dl_resp.status_code != 200:
                    return {
                        "video": None,
                        "video_error": f"Не удалось получить ссылку скачивания видео из папки Яндекс.Диска (HTTP {dl_resp.status_code}).",
                        "title": meta_json.get("name") or v_name,
                        "size": best_video.get("size"),
                    }
                dl_href = (dl_resp.json().get("href") or "").strip()
                if not dl_href:
                    return {
                        "video": None,
                        "video_error": "Публичный API Яндекс.Диска не вернул ссылку для скачивания видео из папки.",
                        "title": meta_json.get("name") or v_name,
                        "size": best_video.get("size"),
                    }

                safe_video = sanitize_filename(v_name, default_ext=".mp4", max_stem_len=100)
                video_out = os.path.abspath(os.path.join(target_dir, f"{safe_prefix}_{safe_video}"))
                ok, total_bytes, dl_err = await _download_public_href_to_path(client, dl_href, video_out)
                if not ok:
                    return {"video": None, "video_error": dl_err, "title": meta_json.get("name") or v_name, "size": best_video.get("size")}

                result_artifacts: Dict[str, Any] = {
                    "video": video_out,
                    "video_error": None,
                    "title": meta_json.get("name") or v_name,
                    "size": total_bytes,
                    "mime_type": best_video.get("mime_type") or "",
                    "transcript": None,
                    "summary": None,
                    "talk_metadata": None,
                }

                # Докачиваем транскрипт, саммари и метаданные КТалк из папки, если они там лежат
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    kind = _classify_text_item(item)
                    if not kind:
                        continue
                    if kind == "transcript" and result_artifacts["transcript"]:
                        continue
                    if kind == "summary" and result_artifacts["summary"]:
                        continue
                    if kind == "metadata" and result_artifacts["talk_metadata"]:
                        continue
                    item_name = str(item.get("name") or f"{kind}.txt").strip()
                    item_path = item.get("path") or f"/{item_name}"
                    try:
                        t_dl = await client.get(
                            f"{api_base}/public/resources/download",
                            params={"public_key": clean_public_url, "path": item_path},
                            timeout=15.0,
                        )
                        if t_dl.status_code != 200:
                            continue
                        t_href = (t_dl.json().get("href") or "").strip()
                        if not t_href:
                            continue
                        tmp_txt_path = os.path.abspath(os.path.join(target_dir, f"{safe_prefix}_{kind}_{int(time.time())}.tmp"))
                        t_ok, _, _ = await _download_public_href_to_path(client, t_href, tmp_txt_path, max_attempts=2)
                        if not t_ok or not os.path.exists(tmp_txt_path):
                            continue
                        raw_txt = open(tmp_txt_path, "r", encoding="utf-8", errors="replace").read()
                        if kind == "metadata":
                            try:
                                result_artifacts["talk_metadata"] = json.loads(raw_txt)
                            except Exception:
                                pass
                            try:
                                os.remove(tmp_txt_path)
                            except Exception:
                                pass
                        else:
                            norm_txt = _normalize_subtitle_text_if_needed(raw_txt, item_name)
                            final_txt_path = os.path.abspath(os.path.join(target_dir, f"{safe_prefix}_{kind}.txt"))
                            with open(final_txt_path, "w", encoding="utf-8") as wf:
                                wf.write(norm_txt)
                            try:
                                os.remove(tmp_txt_path)
                            except Exception:
                                pass
                            result_artifacts[kind] = final_txt_path
                    except Exception as sub_err:
                        logger.warning(f"[YandexDisk Dir] Не удалось скачать {item_name}: {sub_err}")

                return result_artifacts

            # Прямая ссылка на одиночный файл (/i/...)
            res_name = str(meta_json.get("name") or "yandex_disk_lecture.mp4").strip()
            mime_type = str(meta_json.get("mime_type") or "").lower()
            media_type = str(meta_json.get("media_type") or "").lower()
            lower_name = res_name.lower()
            looks_like_media = (
                media_type in ("video", "audio")
                or mime_type.startswith("video/")
                or mime_type.startswith("audio/")
                or mime_type == "application/octet-stream"
                or any(lower_name.endswith(ext) for ext in VIDEO_EXTENSIONS + (".mp3", ".m4a", ".wav"))
            )
            if (mime_type or media_type) and not looks_like_media:
                return {
                    "video": None,
                    "video_error": f"Файл на Яндекс.Диске «{res_name}» не является видео- или аудиозаписью ({mime_type or media_type}).",
                    "title": res_name,
                    "size": meta_json.get("size"),
                }

            dl_resp = await client.get(
                f"{api_base}/public/resources/download",
                params={"public_key": clean_public_url},
                timeout=20.0,
            )
            if dl_resp.status_code != 200:
                return {
                    "video": None,
                    "video_error": f"Не удалось получить ссылку скачивания с Яндекс.Диска (HTTP {dl_resp.status_code}).",
                    "title": res_name,
                    "size": meta_json.get("size"),
                }
            dl_href = (dl_resp.json().get("href") or "").strip()
            if not dl_href:
                return {
                    "video": None,
                    "video_error": "Публичный API Яндекс.Диска не вернул ссылку для скачивания файла.",
                    "title": res_name,
                    "size": meta_json.get("size"),
                }

            safe_file = sanitize_filename(res_name, default_ext=".mp4", max_stem_len=100)
            output_path = os.path.abspath(os.path.join(target_dir, f"{safe_prefix}_{safe_file}"))
            ok, total_bytes, dl_err = await _download_public_href_to_path(client, dl_href, output_path)
            if not ok:
                return {"video": None, "video_error": dl_err, "title": res_name, "size": meta_json.get("size")}
            return {
                "video": output_path,
                "video_error": None,
                "title": res_name,
                "size": total_bytes,
                "mime_type": mime_type,
            }

    except Exception as e:
        return {"video": None, "video_error": str(e), "title": None, "size": None}


async def archive_ktalk_lesson_to_yandex_disk(
    lesson: Dict[str, Any],
    api_base: Optional[str] = None,
    progress_cb=None,
) -> Dict[str, Any]:
    """
    Выгружает запись Контур.Толка (видео + транскрипт + саммари + метаданные)
    в отдельную подпапку на Яндекс.Диске и публикует саму подпапку.
    """
    effective_api_base = api_base or YANDEX_DISK_API_BASE
    token = get_yandex_disk_token()
    if not token:
        raise ValueError("Не задан YANDEX_DISK_TOKEN в .env на сервере.")
    api_key = fetch_talk.get_api_key()
    if not api_key:
        raise ValueError("Не задан TALK_API_KEY в .env на сервере для скачивания записи с Контур.Толка.")

    source_url = (lesson.get("ktalkUrl") or lesson.get("sourceUrl") or "").strip()
    clean_url = validate_ktalk_url(source_url)
    rec_key = (lesson.get("recordingKey") or fetch_talk.extract_record_id(clean_url)).strip()

    meta_for_naming = {
        "recordingKey": rec_key,
        "title": lesson.get("title") or "",
        "description": lesson.get("description") or "",
        "createdDate": lesson.get("lessonDate") or "",
        "duration": lesson.get("duration") or "",
        "authorName": lesson.get("organizerName") or lesson.get("teacherName") or "",
        "authorLogin": lesson.get("organizerLogin") or "",
        "authorEmail": lesson.get("organizerEmail") or "",
        "roomName": lesson.get("roomName") or "",
        "rawMetadata": lesson.get("metadata") if isinstance(lesson.get("metadata"), dict) else {},
    }

    configured_root = get_configured_disk_folder()

    temp_dir = get_temp_videos_dir()
    safe_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(lesson.get("id") or rec_key))
    local_meta_path = os.path.join(temp_dir, f"{safe_id}_ktalk_metadata.json")
    artifacts: Dict[str, Any] = {}

    try:
        if progress_cb:
            await progress_cb("downloading", 20)

        artifacts = await fetch_talk.download_all_artifacts_by_url(
            clean_url,
            api_key,
            task_prefix=f"arch_{safe_id}",
            artifacts_dir=temp_dir,
        )
        local_video = artifacts.get("video")
        if not local_video or not os.path.exists(local_video) or os.path.getsize(local_video) <= 0:
            raise RuntimeError(artifacts.get("video_error") or "Не удалось скачать видеозапись с Контур.Толка.")

        file_size = os.path.getsize(local_video)
        local_transcript = artifacts.get("transcript")
        local_summary = artifacts.get("summary")

        has_transcript = bool(local_transcript and os.path.exists(local_transcript) and os.path.getsize(local_transcript) > 0)
        has_summary = bool(local_summary and os.path.exists(local_summary) and os.path.getsize(local_summary) > 0)

        if progress_cb:
            await progress_cb("uploading", 60)

        last_upload_pct = 60

        async def _on_video_upload_progress(sent_bytes: int, total_bytes: int) -> None:
            nonlocal last_upload_pct
            if not progress_cb or total_bytes <= 0:
                return
            pct = min(84, 60 + int((sent_bytes * 24) / total_bytes))
            if pct > last_upload_pct:
                last_upload_pct = pct
                await progress_cb("uploading", pct)

        timeout_yd = httpx.Timeout(connect=30.0, read=120.0, write=120.0, pool=30.0)
        async with httpx.AsyncClient(timeout=timeout_yd) as yd_client:
            # 1. Получаем дерево существующих папок из почасового кэша (или синхронизируем, если кэш пуст/устарел > 1 ч)
            tree = await yd_disk_client.yd_tree_sync_manager.get_tree_for_routing(
                configured_root,
                token=token,
                api_base=effective_api_base,
                client=yd_client,
            )
            match_res = yd_folder_matcher.match_lecture_to_disk_tree(
                raw_title=meta_for_naming["title"],
                folder_tree=tree.get("groups") or [],
                root_folder=tree.get("rootFolder") or configured_root,
                academic_year_root=tree.get("effectiveRoot"),
                unsorted_path_override=tree.get("unsortedPath"),
                lecture_context={
                    "roomName": lesson.get("roomName") or "",
                    "groupName": lesson.get("groupName") or "",
                    "subject": lesson.get("subject") or "",
                    "description": lesson.get("description") or "",
                },
            )

            # 2. Создаём подпапку конкретной лекции и видеофайл с единым именем:
            #    преподаватель -> название встречи -> дата -> остальное
            teacher_label = (lesson.get("teacherName") or lesson.get("organizerName") or "").strip()
            effective_dt = str(meta_for_naming.get("createdDate") or "").strip() or time.strftime("%Y-%m-%d_%H-%M", time.gmtime())
            canonical_meta = {
                **meta_for_naming,
                "authorName": teacher_label or meta_for_naming.get("authorName") or "",
                "title": match_res.parsedLessonTitle or meta_for_naming.get("title") or "",
                "createdDate": effective_dt,
            }
            video_name = build_default_yandex_disk_filename(canonical_meta)
            lecture_sub_name = video_name[:-4] if video_name.lower().endswith(".mp4") else video_name
            paths = resolve_lesson_subfolder_paths(match_res.targetParentPath, lecture_sub_name, video_name)

            meta_payload = {
                "lessonId": lesson.get("id"),
                "recordingKey": rec_key,
                "ktalkUrl": clean_url,
                "title": meta_for_naming["title"],
                "parsedLessonTitle": match_res.parsedLessonTitle,
                "description": meta_for_naming["description"],
                "lessonDate": meta_for_naming["createdDate"],
                "duration": meta_for_naming["duration"],
                "organizerName": meta_for_naming["authorName"],
                "organizerLogin": meta_for_naming["authorLogin"],
                "organizerEmail": meta_for_naming["authorEmail"],
                "roomName": meta_for_naming["roomName"],
                "routingStatus": match_res.routingStatus,
                "routingDetails": match_res.reason,
                "matchedGroupFolder": match_res.matchedGroupFolder,
                "matchedSubgroupFolder": match_res.matchedSubgroupFolder,
                "targetParentPath": match_res.targetParentPath,
                "archivedAt": _utc_now_iso(),
            }
            with open(local_meta_path, "w", encoding="utf-8") as mf:
                json.dump(meta_payload, mf, ensure_ascii=False, indent=2)

            await ensure_disk_folder(yd_client, token, paths["subfolderPath"], api_base=effective_api_base)
            await upload_file_to_disk(
                yd_client,
                token,
                local_video,
                paths["videoPath"],
                api_base=effective_api_base,
                on_upload_progress_cb=_on_video_upload_progress,
            )
            if has_transcript and local_transcript:
                await upload_file_to_disk(yd_client, token, local_transcript, paths["transcriptPath"], api_base=effective_api_base)
            if has_summary and local_summary:
                await upload_file_to_disk(yd_client, token, local_summary, paths["summaryPath"], api_base=effective_api_base)
            await upload_file_to_disk(yd_client, token, local_meta_path, paths["metadataPath"], api_base=effective_api_base)

            if progress_cb:
                await progress_cb("publishing", 85)
            pub_info = await publish_disk_resource(yd_client, token, paths["subfolderPath"], api_base=effective_api_base)

        return {
            "subfolderPath": paths["subfolderPath"],
            "publicUrl": pub_info["publicUrl"],
            "publicKey": pub_info.get("publicKey"),
            "resourceId": pub_info.get("resourceId"),
            "videoFile": paths["videoFile"],
            "transcriptFile": "transcript.txt" if has_transcript else None,
            "summaryFile": "summary.txt" if has_summary else None,
            "hasVideo": True,
            "hasTranscript": has_transcript,
            "fileSizeBytes": file_size,
            "routingStatus": match_res.routingStatus,
            "routingDetails": match_res.reason,
            "matchedGroupFolder": match_res.matchedGroupFolder,
            "matchedSubgroupFolder": match_res.matchedSubgroupFolder,
            "parsedLessonTitle": match_res.parsedLessonTitle,
        }
    finally:
        for p in (
            artifacts.get("video"),
            f"{artifacts.get('video')}.part" if artifacts.get("video") else None,
            artifacts.get("audio"),
            artifacts.get("transcript"),
            artifacts.get("summary"),
            local_meta_path,
        ):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass


# ==============================================================================
# 4. ПОЛУЧЕНИЕ ПОЛНЫХ МЕТАДАННЫХ КТАЛК И МЕНЕДЖЕР ОЧЕРЕДИ ВЫГРУЗКИ
# ==============================================================================

async def enrich_ktalk_metadata(
    repo: YandexDiskRepository,
    source_url: str,
    recording_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Собирает максимум метаданных о встрече из локальной БД КТалк и живого API Контур.Толка."""
    rec_key = recording_key
    if not rec_key:
        try:
            rec_key = fetch_talk.extract_record_id(source_url)
        except Exception:
            rec_key = None

    cached = await repo.get_ktalk_recording_by_key(rec_key) if rec_key else None
    merged_meta: Dict[str, Any] = {
        "recordingKey": rec_key or "",
        "lectureUrl": source_url,
        "title": (cached or {}).get("title") or "",
        "description": "",
        "createdDate": (cached or {}).get("createdDate") or "",
        "duration": (cached or {}).get("duration") or "",
        "authorName": (cached or {}).get("authorName") or "",
        "authorLogin": (cached or {}).get("authorLogin") or "",
        "authorEmail": (cached or {}).get("authorEmail") or "",
        "roomName": (cached or {}).get("roomName") or "",
        "resolutions": (cached or {}).get("resolutions") or [],
        "rawMetadata": (cached or {}).get("rawMetadata") or {},
    }

    if isinstance(merged_meta["rawMetadata"], dict):
        merged_meta["description"] = extract_ktalk_description(merged_meta["rawMetadata"])

    api_key = fetch_talk.get_api_key()
    if api_key and rec_key:
        try:
            base_url = fetch_talk.get_base_url_from_url(source_url)
            headers = {"X-Auth-Token": api_key, "Accept": "application/json"}
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{base_url}/Domain/recordings/{rec_key}", headers=headers)
                if resp.status_code == 200:
                    detail = resp.json()
                    if isinstance(detail, dict):
                        cb = detail.get("createdBy") or detail.get("author") or detail.get("owner") or {}
                        fn = str(cb.get("firstname") or cb.get("firstName") or "").strip()
                        sn = str(cb.get("surname") or cb.get("lastName") or "").strip()
                        full_name = f"{fn} {sn}".strip() or str(cb.get("name") or cb.get("fullName") or cb.get("displayName") or "").strip()
                        room_obj = detail.get("room") or detail.get("conference") or {}

                        merged_meta["title"] = merged_meta["title"] or str(detail.get("title") or detail.get("topic") or detail.get("name") or "").strip()
                        merged_meta["createdDate"] = merged_meta["createdDate"] or str(detail.get("createdDate") or detail.get("createdAt") or detail.get("startTime") or "").strip()
                        merged_meta["authorName"] = merged_meta["authorName"] or full_name
                        merged_meta["authorLogin"] = merged_meta["authorLogin"] or str(cb.get("login") or cb.get("username") or "").strip()
                        merged_meta["authorEmail"] = merged_meta["authorEmail"] or str(cb.get("email") or "").strip()
                        merged_meta["roomName"] = merged_meta["roomName"] or str(detail.get("roomName") or room_obj.get("name") or "").strip()

                        if not merged_meta["duration"]:
                            dur = detail.get("duration") or detail.get("durationSeconds") or detail.get("durationInSeconds")
                            if isinstance(dur, (int, float)) and dur > 0:
                                sec = int(dur if dur < 100000 else dur / 1000)
                                h, rem = divmod(sec, 3600)
                                m = rem // 60
                                merged_meta["duration"] = f"{h} ч {m} мин" if h > 0 else f"{max(1, m)} мин"

                        if not merged_meta["resolutions"] and isinstance(detail.get("resolutions"), list):
                            merged_meta["resolutions"] = [
                                str(r if isinstance(r, str) else r.get("name") or r.get("qualityName") or "").strip()
                                for r in detail["resolutions"]
                                if r
                            ]
                        merged_meta["rawMetadata"] = {**(merged_meta["rawMetadata"] or {}), **detail}
                        if not merged_meta["description"]:
                            merged_meta["description"] = extract_ktalk_description(merged_meta["rawMetadata"])
        except Exception as e:
            logger.debug(f"[YandexDisk Preview] Не удалось добрать детали из API Толка для {rec_key}: {e}")

    if not merged_meta["title"]:
        merged_meta["title"] = f"Встреча КТалк {rec_key[:10]}" if rec_key else "Встреча Контур.Толк"

    merged_meta["defaultFileName"] = build_default_yandex_disk_filename(merged_meta)
    return merged_meta


class YandexDiskService:
    """Объединяет репозиторий, очередь переносов и бизнес-операции выгрузки."""

    def __init__(self, repo: YandexDiskRepository, api_base: str = YANDEX_DISK_API_BASE):
        self.repo = repo
        self.api_base = api_base
        self._queue_lock = asyncio.Lock()
        self._queue_task: Optional[asyncio.Task] = None
        self._wakeup = False

    def trigger_queue(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._queue_task and not self._queue_task.done():
            self._wakeup = True
            return
        self._queue_task = loop.create_task(self.process_queue())

    async def process_queue(self) -> None:
        if self._queue_lock.locked():
            self._wakeup = True
            return
        async with self._queue_lock:
            while True:
                self._wakeup = False
                pending = await self.repo.get_pending_transfers_fifo()
                if not pending:
                    if not self._wakeup:
                        break
                    continue
                next_item = pending[0]
                await self.execute_single_transfer(next_item["id"])

    async def execute_single_transfer(self, transfer_id: str) -> Optional[Dict[str, Any]]:
        item = await self.repo.get_transfer_by_id(transfer_id)
        if not item:
            return None

        token = get_yandex_disk_token()
        if not token:
            err = "Не задан YANDEX_DISK_TOKEN в .env на сервере."
            await self.repo.update_transfer_status(transfer_id, "failed", 100, error_message=err)
            await self.repo.log_audit(item.get("initiatorEmail") or "system", "system", "YANDEX_DISK_TRANSFER_FAILED", transfer_id, err)
            return await self.repo.get_transfer_by_id(transfer_id)

        api_key = fetch_talk.get_api_key()
        if not api_key:
            err = "Не задан TALK_API_KEY в .env на сервере для скачивания записи с Контур.Толка."
            await self.repo.update_transfer_status(transfer_id, "failed", 100, error_message=err)
            await self.repo.log_audit(item.get("initiatorEmail") or "system", "system", "YANDEX_DISK_TRANSFER_FAILED", transfer_id, err)
            return await self.repo.get_transfer_by_id(transfer_id)

        source_url = item["sourceUrl"]
        rec_key = item.get("recordingKey")
        local_video_path = ""
        temp_dir = get_temp_videos_dir()

        try:
            if not rec_key:
                rec_key = fetch_talk.extract_record_id(source_url)
            base_url = fetch_talk.get_base_url_from_url(source_url)

            # Шаг 1: Скачиваем видеозапись с Контур.Толка во временный файл
            await self.repo.update_transfer_status(transfer_id, "downloading", 15, clear_error=True)

            safe_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", transfer_id)
            local_video_path = os.path.join(temp_dir, f"{safe_id}_{rec_key}.mp4")
            qualities_to_try = ["900p"]
            raw_res = (item.get("rawMetadata") or {}).get("resolutions") if isinstance(item.get("rawMetadata"), dict) else None
            if isinstance(raw_res, list):
                for q in raw_res:
                    qs = str(q if isinstance(q, str) else (q or {}).get("name") or (q or {}).get("qualityName") or "").strip()
                    if qs and qs not in qualities_to_try:
                        qualities_to_try.append(qs)
            for fallback_q in ("720p", "1080p", "480p"):
                if fallback_q not in qualities_to_try:
                    qualities_to_try.append(fallback_q)

            dl_ok = False
            dl_err_box: Dict[str, Any] = {}
            timeout_dl = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
            async with httpx.AsyncClient(timeout=timeout_dl) as ktalk_client:
                for idx, quality in enumerate(qualities_to_try):
                    dl_err_box = {}
                    dl_ok = await fetch_talk.download_talk_video(
                        ktalk_client,
                        base_url,
                        rec_key,
                        api_key,
                        local_video_path,
                        quality=quality,
                        error_out=dl_err_box,
                    )
                    if dl_ok:
                        break
                    # Если 401/403 — качество перебирать бессмысленно
                    err_txt = str(dl_err_box.get("error") or "")
                    if "HTTP 401" in err_txt or "HTTP 403" in err_txt:
                        break
                    if idx >= 2 and "HTTP 404" not in err_txt:
                        break

            if not dl_ok or not os.path.exists(local_video_path):
                err = dl_err_box.get("error") or "Не удалось скачать видеозапись с Контур.Толка."
                raise RuntimeError(err)

            file_size = os.path.getsize(local_video_path)

            # Шаг 2: Загружаем на Яндекс.Диск и публикуем
            await self.repo.update_transfer_status(
                transfer_id, "uploading", 55, file_size_bytes=file_size
            )

            async def on_publishing():
                await self.repo.update_transfer_status(transfer_id, "publishing", 85, file_size_bytes=file_size)

            timeout_yd = httpx.Timeout(connect=20.0, read=120.0, write=120.0, pool=20.0)
            async with httpx.AsyncClient(timeout=timeout_yd) as yd_client:
                await ensure_disk_folder(yd_client, token, item["diskFolder"], api_base=self.api_base)
                pub_info = await upload_and_publish_file(
                    yd_client,
                    token,
                    local_video_path,
                    item["diskPath"],
                    api_base=self.api_base,
                    on_publishing_cb=on_publishing,
                )

            completed_iso = _utc_now_iso()
            await self.repo.update_transfer_status(
                transfer_id,
                "completed",
                100,
                public_url=pub_info["publicUrl"],
                public_key=pub_info.get("publicKey"),
                resource_id=pub_info.get("resourceId"),
                file_size_bytes=pub_info.get("size") or file_size,
                completed_at=completed_iso,
                clear_error=True,
            )
            await self.repo.log_audit(
                item.get("initiatorEmail") or "system",
                "curator",
                "YANDEX_DISK_TRANSFER_COMPLETED",
                transfer_id,
                f"Лекция успешно выгружена и опубликована на Яндекс.Диске: {item['fileName']} -> {pub_info['publicUrl']}",
            )
            return await self.repo.get_transfer_by_id(transfer_id)

        except Exception as exc:
            err_msg = str(exc) or "Неизвестная ошибка переноса на Яндекс.Диск."
            logger.error(f"[YandexDisk Transfer] Ошибка переноса {transfer_id}: {err_msg}")
            await self.repo.update_transfer_status(transfer_id, "failed", 100, error_message=err_msg)
            await self.repo.log_audit(
                item.get("initiatorEmail") or "system",
                "system",
                "YANDEX_DISK_TRANSFER_FAILED",
                transfer_id,
                f"Ошибка выгрузки на Яндекс.Диск ({item.get('fileName')}): {err_msg}",
            )
            return await self.repo.get_transfer_by_id(transfer_id)
        finally:
            # 152-ФЗ и очистка временных файлов видео
            for p in (local_video_path, f"{local_video_path}.part"):
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass

    async def create_transfer_job(
        self,
        source_url: str,
        requested_file_name: Optional[str],
        initiator_email: str,
        recording_key: Optional[str] = None,
        client_metadata: Optional[Dict[str, Any]] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        clean_url = validate_ktalk_url(source_url)
        rec_key = recording_key or fetch_talk.extract_record_id(clean_url)

        # Блокируем только если эта же запись прямо сейчас активно переносится
        existing_active = await self.repo.get_active_transfer_for_key_or_url(rec_key, clean_url)
        if existing_active:
            return 409, {
                "success": False,
                "code": "TRANSFER_IN_PROGRESS",
                "message": f"Эта запись уже находится в очереди или загружается на Яндекс.Диск ({existing_active['fileName']}).",
                "transfer": existing_active,
            }

        enriched = await enrich_ktalk_metadata(self.repo, clean_url, rec_key)
        if isinstance(client_metadata, dict):
            for k in ("title", "description", "createdDate", "duration", "authorName", "authorLogin", "authorEmail", "roomName"):
                if client_metadata.get(k) and not enriched.get(k):
                    enriched[k] = str(client_metadata[k]).strip()

        chosen_name = (requested_file_name or "").strip() or enriched.get("defaultFileName") or build_default_yandex_disk_filename(enriched)
        disk_folder, disk_path = resolve_target_disk_path(get_configured_disk_folder(), chosen_name, enriched)
        safe_file_name = disk_path.split("/")[-1]

        now_iso = _utc_now_iso()
        transfer_id = f"yd_{int(time.time() * 1000)}_{secrets.token_hex(2)}"
        new_rec = {
            "id": transfer_id,
            "recordingKey": rec_key,
            "sourceUrl": clean_url,
            "meetingTitle": enriched.get("title") or "",
            "meetingDescription": enriched.get("description") or "",
            "meetingDate": enriched.get("createdDate") or "",
            "duration": enriched.get("duration") or "",
            "authorName": enriched.get("authorName") or "",
            "authorLogin": enriched.get("authorLogin") or "",
            "authorEmail": enriched.get("authorEmail") or "",
            "roomName": enriched.get("roomName") or "",
            "fileName": safe_file_name,
            "diskFolder": disk_folder,
            "diskPath": disk_path,
            "publicUrl": None,
            "publicKey": None,
            "resourceId": None,
            "status": "pending",
            "progressPct": 0,
            "fileSizeBytes": None,
            "errorMessage": None,
            "initiatorEmail": initiator_email,
            "rawMetadata": enriched.get("rawMetadata") or {},
            "createdAt": now_iso,
            "updatedAt": now_iso,
            "completedAt": None,
        }

        saved = await self.repo.upsert_transfer(new_rec)
        await self.repo.log_audit(
            initiator_email,
            "curator",
            "YANDEX_DISK_TRANSFER_QUEUED",
            transfer_id,
            f"Поставлена выгрузка лекции на Яндекс.Диск: {safe_file_name} (папка: {disk_folder})",
        )
        self.trigger_queue()

        pending = await self.repo.get_pending_transfers_fifo()
        pos = next((idx + 1 for idx, t in enumerate(pending) if t["id"] == transfer_id), 1)
        return 200, {
            "success": True,
            "message": f"Выгрузка на Яндекс.Диск поставлена в очередь (#{pos}). Статус «На Яндекс.Диске» появится после подтверждения загрузки и публикации ссылки.",
            "queuePosition": pos,
            "transfer": {**saved, "queuePosition": pos},
        }

    async def get_cards_with_status(self) -> Dict[str, Any]:
        """Возвращает нескрытые карточки КТалк (статус != hidden) с подтверждённым статусом Яндекс.Диска."""
        recordings = await self.repo.get_ktalk_recordings(include_hidden=False)
        transfers = await self.repo.get_all_transfers()

        latest_by_key: Dict[str, Dict[str, Any]] = {}
        latest_confirmed_by_key: Dict[str, Dict[str, Any]] = {}
        latest_by_url: Dict[str, Dict[str, Any]] = {}
        latest_confirmed_by_url: Dict[str, Dict[str, Any]] = {}

        for tr in transfers:
            rk = (tr.get("recordingKey") or "").lower().strip()
            su = (tr.get("sourceUrl") or "").lower().strip().rstrip("/")
            if rk:
                if rk not in latest_by_key:
                    latest_by_key[rk] = tr
                if tr.get("onYandexDisk") and rk not in latest_confirmed_by_key:
                    latest_confirmed_by_key[rk] = tr
            if su:
                if su not in latest_by_url:
                    latest_by_url[su] = tr
                if tr.get("onYandexDisk") and su not in latest_confirmed_by_url:
                    latest_confirmed_by_url[su] = tr

        enriched_cards: List[Dict[str, Any]] = []
        for rec in recordings:
            rk = (rec.get("recordingKey") or "").lower().strip()
            su = (rec.get("lectureUrl") or "").lower().strip().rstrip("/")
            confirmed = latest_confirmed_by_key.get(rk) or latest_confirmed_by_url.get(su)
            latest = latest_by_key.get(rk) or latest_by_url.get(su)

            raw_meta = rec.get("rawMetadata") if isinstance(rec.get("rawMetadata"), dict) else {}
            desc = extract_ktalk_description(raw_meta)
            meta_for_name = {**rec, "description": desc}
            default_fn = build_default_yandex_disk_filename(meta_for_name)

            enriched_cards.append({
                **rec,
                "description": desc,
                "defaultFileName": default_fn,
                "onYandexDisk": bool(confirmed),
                "yandexPublicUrl": confirmed.get("publicUrl") if confirmed else None,
                "yandexFileName": confirmed.get("fileName") if confirmed else None,
                "yandexDiskPath": confirmed.get("diskPath") if confirmed else None,
                "yandexCompletedAt": confirmed.get("completedAt") if confirmed else None,
                "latestTransfer": latest,
            })

        return {
            "success": True,
            "recordings": enriched_cards,
            "transfers": transfers,
            "config": {
                "configured": bool(get_yandex_disk_token()),
                "folder": get_configured_disk_folder(),
            },
        }


# ==============================================================================
# 5. ВНУТРЕННИЙ HTTP-СЕРВЕР (ТОЛЬКО 127.0.0.1 + SHARED SECRET)
# ==============================================================================

_GLOBAL_LOOP: Optional[asyncio.AbstractEventLoop] = None
_GLOBAL_SERVICE: Optional[YandexDiskService] = None


def _run_coro(coro):
    if _GLOBAL_LOOP is None:
        raise RuntimeError("Event loop сервиса Яндекс.Диска не инициализирован.")
    fut = asyncio.run_coroutine_threadsafe(coro, _GLOBAL_LOOP)
    return fut.result(timeout=45.0)


class _InternalYandexDiskHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_internal_auth(self) -> bool:
        expected = os.getenv("YANDEX_DISK_INTERNAL_SECRET", "")
        if not expected:
            return True
        provided = self.headers.get("X-Internal-Secret", "")
        if not secrets.compare_digest(provided, expected):
            self._send_json(403, {"success": False, "message": "Forbidden internal request"})
            return False
        return True

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 2 * 1024 * 1024))
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send_json(200, {
                "success": True,
                "service": "yandex_disk_backend",
                "configured": bool(get_yandex_disk_token()),
                "folder": get_configured_disk_folder(),
            })
            return

        if not self._check_internal_auth():
            return
        svc = _GLOBAL_SERVICE
        if svc is None:
            self._send_json(503, {"success": False, "message": "Сервис ещё запускается."})
            return

        try:
            if parsed.path == "/yandex-disk/status":
                self._send_json(200, {
                    "success": True,
                    "configured": bool(get_yandex_disk_token()),
                    "folder": get_configured_disk_folder(),
                })
                return

            if parsed.path == "/yandex-disk/recordings":
                data = _run_coro(svc.get_cards_with_status())
                self._send_json(200, data)
                return

            if parsed.path == "/yandex-disk/transfers":
                transfers = _run_coro(svc.repo.get_all_transfers())
                pending = [t["id"] for t in transfers if t.get("status") == "pending"]
                pending.reverse()
                pos_map = {tid: idx + 1 for idx, tid in enumerate(pending)}
                enriched = [
                    {**t, "queuePosition": pos_map.get(t["id"])} if t.get("status") == "pending" else t
                    for t in transfers
                ]
                self._send_json(200, {
                    "success": True,
                    "transfers": enriched,
                    "config": {
                        "configured": bool(get_yandex_disk_token()),
                        "folder": get_configured_disk_folder(),
                    },
                })
                return

            self._send_json(404, {"success": False, "message": "Маршрут не найден."})
        except Exception as e:
            logger.error(f"[YandexDisk HTTP GET] Ошибка {parsed.path}: {e}")
            self._send_json(500, {"success": False, "message": str(e)})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if not self._check_internal_auth():
            return
        svc = _GLOBAL_SERVICE
        if svc is None:
            self._send_json(503, {"success": False, "message": "Сервис ещё запускается."})
            return

        body = self._read_json_body()
        try:
            if parsed.path == "/yandex-disk/preview-metadata":
                source_url = str(body.get("sourceUrl") or body.get("lectureUrl") or "").strip()
                clean_url = validate_ktalk_url(source_url)
                rec_key = str(body.get("recordingKey") or "").strip() or None
                meta = _run_coro(enrich_ktalk_metadata(svc.repo, clean_url, rec_key))
                folder, disk_path = resolve_target_disk_path(get_configured_disk_folder(), meta["defaultFileName"], meta)
                self._send_json(200, {
                    "success": True,
                    "metadata": meta,
                    "diskFolder": folder,
                    "diskPath": disk_path,
                })
                return

            if parsed.path == "/yandex-disk/transfers":
                source_url = str(body.get("sourceUrl") or body.get("lectureUrl") or "").strip()
                file_name = body.get("fileName")
                initiator_email = str(body.get("initiatorEmail") or "system").strip()
                recording_key = str(body.get("recordingKey") or "").strip() or None
                client_meta = body.get("metadata") if isinstance(body.get("metadata"), dict) else None
                code, resp_payload = _run_coro(
                    svc.create_transfer_job(source_url, file_name, initiator_email, recording_key, client_meta)
                )
                self._send_json(code, resp_payload)
                return

            m_retry = re.match(r"^/yandex-disk/transfers/([A-Za-z0-9_\-]+)/retry$", parsed.path)
            if m_retry:
                tid = m_retry.group(1)
                existing = _run_coro(svc.repo.get_transfer_by_id(tid))
                if not existing:
                    self._send_json(404, {"success": False, "message": "Задача переноса на Яндекс.Диск не найдена."})
                    return
                if existing.get("status") in ACTIVE_TRANSFER_STATUSES:
                    self._send_json(400, {"success": False, "message": "Эта выгрузка уже выполняется или ожидает в очереди."})
                    return
                new_fn = body.get("fileName")
                updated = _run_coro(svc.repo.requeue_transfer(tid, new_fn))
                _run_coro(
                    svc.repo.log_audit(
                        str(body.get("initiatorEmail") or "system"),
                        "curator",
                        "YANDEX_DISK_TRANSFER_RETRIED",
                        tid,
                        f"Повторный запуск выгрузки на Яндекс.Диск: {(updated or existing).get('fileName')}",
                    )
                )
                if _GLOBAL_LOOP is not None:
                    _GLOBAL_LOOP.call_soon_threadsafe(svc.trigger_queue)
                self._send_json(200, {
                    "success": True,
                    "message": "Выгрузка возвращена в очередь на Яндекс.Диск.",
                    "transfer": updated,
                })
                return

            self._send_json(404, {"success": False, "message": "Маршрут не найден."})
        except ValueError as ve:
            self._send_json(400, {"success": False, "message": str(ve)})
        except Exception as e:
            logger.error(f"[YandexDisk HTTP POST] Ошибка {parsed.path}: {e}")
            self._send_json(500, {"success": False, "message": str(e)})


def run_server() -> None:
    global _GLOBAL_LOOP, _GLOBAL_SERVICE
    logging.basicConfig(
        level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    port = int(os.getenv("YANDEX_DISK_PY_PORT", "8765"))
    loop = asyncio.new_event_loop()
    _GLOBAL_LOOP = loop

    repo = YandexDiskRepository()
    loop.run_until_complete(repo.init_db())
    svc = YandexDiskService(repo)
    _GLOBAL_SERVICE = svc

    def _loop_runner():
        asyncio.set_event_loop(loop)
        loop.call_soon(svc.trigger_queue)
        loop.run_forever()

    loop_thread = threading.Thread(target=_loop_runner, daemon=True)
    loop_thread.start()

    httpd = ThreadingHTTPServer(("127.0.0.1", port), _InternalYandexDiskHandler)
    print(
        f"[YandexDisk Python Backend] 🚀 Сервис запущен на http://127.0.0.1:{port} | "
        f"Папка: {get_configured_disk_folder()} | Токен: {'настроен' if get_yandex_disk_token() else 'НЕ ЗАДАН'}",
        file=sys.stderr,
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        try:
            _run_coro(repo.close())
        except Exception:
            pass
        loop.call_soon_threadsafe(loop.stop)


if __name__ == "__main__":
    run_server()
