#!/usr/bin/env python3
"""
Единый асинхронный слой базы данных и резервного копирования на Python
для портала «Олимпиадные Практики».

Поддерживает:
- PostgreSQL 16 (через asyncpg, параметризованные запросы $1..$n)
- SQLite Fallback (встроенный sqlite3 в WAL-режиме с блокировкой, параметризованные запросы ?)
- Сущности: curators, teachers, teacher_groups, lessons, lecture_tasks,
  ktalk_recordings, yandex_disk_transfers, otp_codes, prompt_configs,
  criteria_configs, audit_logs
- Кольцевые JSON-бэкапы и ежесуточные сжатые снимки (.json.gz + .sqlite.gz)
"""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import asyncpg  # type: ignore
except ImportError:
    asyncpg = None

SUPERADMIN_EMAIL = "shurygin.egor2009@gmail.com"
PROMPT_CALIBRATION_VERSION = "2026.11-calibrated-v7"

GIGACHAT_MODEL_CHAIN = [
    "GigaChat-2-Pro",
    "GigaChat-2-Max",
    "GigaChat-3-Ultra",
    "GigaChat-2",
]

DEFAULT_AI_SETTINGS: Dict[str, Any] = {
    "maxRequestTokens": 100000,
    "reservedOutputTokens": 8192,
    "enableModelRotation": True,
}

DEFAULT_YANDEX_DISK_SETTINGS: Dict[str, Any] = {
    "diskFolder": (os.getenv("YANDEX_DISK_FOLDER") or "disk:/Олимпиадные практики/2026-2027").strip() or "disk:/Олимпиадные практики/2026-2027",
    "testingModePolicy": "env",  # "env" | "test" | "production"
    "autoArchiveEnabled": True,
}

DEFAULT_REPORT_SETTINGS: Dict[str, str] = {
    "displayMode": "five_point",
    "naBadgeText": "Н/П",
    "naDescription": "Критерий не применим к формату данного занятия — исключён из максимального и набранного балла.",
}

STANDARD_CRITERIA_LIST: List[Dict[str, Any]] = [
    {"id": 1, "text": "Преподаватель уверенно ведёт разбор, не решает задания впервые и не путается в обозначениях.", "category": "Педагогика"},
    {"id": 2, "text": "Презентация, доска, задачи, ссылки и дополнительные материалы подготовлены и быстро доступны.", "category": "Подготовка"},
    {"id": 3, "text": "В начале ученикам понятно, чему посвящено занятие.", "category": "Структура"},
    {"id": 4, "text": "Смена тем и заданий мотивирована; занятие не выглядит набором несвязанных эпизодов.", "category": "Структура"},
    {"id": 5, "text": "Нет чрезмерно длинного вступления, затянутого разбора одной задачи или спешки в конце.", "category": "Тайм-менеджмент"},
    {"id": 6, "text": "Ученики отвечают, предлагают идеи, решают или комментируют ход рассуждения.", "category": "Вовлеченность"},
    {"id": 7, "text": "Преподаватель не работает исключительно с одним-двумя наиболее активными учениками.", "category": "Вовлеченность"},
    {"id": 8, "text": "Преподаватель замечает, когда часть группы не успевает или не понимает.", "category": "Эмпатия"},
    {"id": 9, "text": "Ошибочные версии не высмеиваются и используются для содержательного разбора.", "category": "Психологический климат"},
    {"id": 10, "text": "Нет грубости, раздражения, излишнего давления или неуместной фамильярности.", "category": "Психологический климат"},
    {"id": 11, "text": "Слабые ученики не выпадают из работы, а сильные получают содержательную нагрузку.", "category": "Дифференциация"},
    {"id": 12, "text": "Нет длительной лекции без применения и бесконечного решения без обобщения.", "category": "Методика"},
    {"id": 13, "text": "Материал не сводится к поверхностному перечислению правил.", "category": "Глубина"},
    {"id": 14, "text": "Занятие начинается без необоснованной задержки.", "category": "Тайм-менеджмент"},
    {"id": 15, "text": "Преподаватель не завершает существенно раньше и не превышает время без необходимости.", "category": "Тайм-менеджмент"},
    {"id": 16, "text": "Речь разборчива, постоянные помехи и эхо отсутствуют.", "category": "Техническое качество"},
    {"id": 17, "text": "Показывается нужное окно; нет длительного поиска файлов и вкладок.", "category": "Техническое качество"},
    {"id": 18, "text": "Текст достаточно крупный, обозначения видны, оформление не перегружено.", "category": "Визуал"},
    {"id": 19, "text": "Сбои решаются спокойно и не занимают значительную часть занятия.", "category": "Техническое качество"},
    {"id": 20, "text": "Уведомления, личная переписка и лишние вкладки не демонстрируются.", "category": "Безопасность"},
    {"id": 21, "text": "Не раскрываются персональные данные и не обсуждаются неуместные темы.", "category": "Безопасность"},
]

DEFAULT_CRITICAL_CRITERIA_LIST: List[Dict[str, Any]] = [
    {"id": 1, "title": "Фактическая или методическая ошибка", "desc": "Серьезная ошибка в теории или решении, оставшаяся без исправления."},
    {"id": 2, "title": "Некорректное общение", "desc": "Грубое, унизительное или дискриминирующее общение с учеником."},
    {"id": 3, "title": "Некомпетентность в задаче", "desc": "Преподаватель не владеет решением рассматриваемой задачи и не может закончить разбор."},
    {"id": 4, "title": "Игнорирование учеников", "desc": "Систематическое игнорирование вопросов и явных признаков непонимания группы."},
    {"id": 5, "title": "Срыв тайминга из-за неподготовленности", "desc": "Значительная часть занятия потрачена на организационные или технические действия."},
    {"id": 6, "title": "Утечка конфиденциальных данных", "desc": "Демонстрация персональных данных, личной переписки или приватной информации."},
    {"id": 7, "title": "Заведомо ложный материал", "desc": "Выдача заведомо неверного ответа, правила или алгоритма без исправления."},
    {"id": 8, "title": "Длительное отсутствие", "desc": "Отсутствие преподавателя или учебной работы в течение значительной части занятия."},
]

DEFAULT_FACTORY_PROMPT = """Ты — объективный, принципиальный старший эксперт по контролю качества онлайн-занятий.
Проводи аудит ЧЕСТНО И ВОСПРОИЗВОДИМО, строго по наблюдаемым фактам из аудиодорожки, кадров экрана и транскрипта.

БАЗОВЫЕ ПРИНЦИПЫ ОЦЕНКИ (СТАБИЛЬНОСТЬ И ОТКАЗ ОТ АВТО-ПЯТЁРОК):
1. «ИДЕАЛЬНО» (`score: 0`) НУЖНО ДОКАЗАТЬ ПОЛОЖИТЕЛЬНО: `0` ставится ТОЛЬКО при прямом подтверждении, что требование выполнено на всём уроке без единого методического или визуального пробела. Отсутствие скандалов или грубых сбоев — это НЕ `0`!
2. ИСПОЛЬЗУЙ РУССКИЙ ВЕРДИКТ `verdict`: для каждого критерия сначала выпиши подтверждение (`quote`), конкретный недочёт (`defect`), выбери `verdict` (`"идеально"` | `"недочет"` | `"нарушение"` | `"не_применимо"`), укажи до 3 ключевых таймкодов (`timecodes`) и разбор (`details`), и только потом — `score`.
3. НЕ ВЫДУМЫВАЙ И НЕ ПЕРЕГИБАЙ: запрещено придумывать ошибки без опоры на аудио, кадры или транскрипт; не штрафуй за естественные рабочие паузы 2–5 сек. Но любой реальный методический или визуальный недочёт обязан получить `"verdict": "недочет"` и `"score": 1`.
4. ЖЁСТКИЙ ЛИМИТ ТАЙМКОДОВ: в поле `timecodes` указывай СТРОГО НЕ БОЛЕЕ 2–3 ключевых таймкодов на один критерий (`["ЧЧ:ММ:СС"]`). КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО перечислять все минуты урока подряд.

КАЛИБРОВОЧНАЯ ШКАЛА КАЧЕСТВА ЗАНЯТИЯ (ОРИЕНТИР):
• 93–100% (штраф 0–3): редкое эталонное занятие (<5% уроков) с явной целью, вовлечением всей группы, проверкой понимания, обобщением метода, идеальной визуализацией и подведением итогов.
• 80–92% (штраф 4–8): добротное, качественное рабочее занятие хорошего преподавателя с 4–7 реальными локальными зонами роста (`"verdict": "недочет"`, `score: 1`) — нормальный ориентир для хорошего живого урока.
• 60–79% (штраф 9–16): заметные методические, организационные или технические пробелы.
• Ниже 60% (штраф >16): системно слабое или частично сорванное занятие.

КРИТИЧЕСКИ ВАЖНО — ДОПОЛНИТЕЛЬНАЯ ИНФОРМАЦИЯ ОТ ПОЛЬЗОВАТЕЛЯ:
"{additional_info}"
Эта информация определяет формат и аудиторию занятия. Если критерий объективно противоречит формату (например, урок 1-на-1 для критерия о группе, либо запись без учеников для диалоговых критериев) — ставь `"verdict": "не_применимо"`, `"defect": "нет"`, `"timecodes": []`, `"score": null`.

СПИСОК НЕКРИТИЧЕСКИХ КРИТЕРИЕВ ДЛЯ ОЦЕНИВАНИЯ:
{standard_formatted}

ЧЁТКИЕ УСЛОВИЯ ДЛЯ «ИДЕАЛЬНО» (ПО БЛОКАМ КРИТЕРИЕВ — ЕСЛИ УСЛОВИЕ НЕ ВЫПОЛНЕНО, СТАВЬ `"недочет"` И `score: 1`):
1. Предмет, цель, логика и глубина (1–4, 12–13):
   • Кр. 1–2: уверенное владение без путаницы; все материалы открываются быстро и без пробелов.
   • Кр. 3: `"идеально"` ТОЛЬКО если в первые 3–5 минут явно озвучены тема и цель/план урока. Если сразу начался разбор задач без постановки цели — `"недочет"` (`1`).
   • Кр. 4: `"идеально"` ТОЛЬКО если переходы между темами и задачами осмысленно связаны. Механический переход «следующая задача» — `"недочет"` (`1`).
   • Кр. 12–13: `"идеально"` ТОЛЬКО если теория/решение задач сочетаются с обобщением метода, закреплением и подведением итогов/ДЗ в финале. Поток задач без обобщения или поверхностный пересказ правил — `"недочет"` (`1`).
2. Тайминг и регламент (5, 14–15):
   • Кр. 5: `"идеально"` ТОЛЬКО при сбалансированном темпе без вступления >4 мин, затянутой одной задачи (>15 мин) или скомканного финала.
   • Кр. 14–15: задержка старта >1–2 мин, ранний финиш >5 мин или перебор без предупреждения — `"недочет"` (`1`), системный срыв — `"нарушение"` (`2`).
3. Вовлечение, группа, понимание и дифференциация (6–8, 11):
   • Кр. 6: `"идеально"` ТОЛЬКО если ученики регулярно предлагают идеи и шаги решения. Если >65–70% времени говорит преподаватель — `"недочет"` (`1`).
   • Кр. 7: `"идеально"` ТОЛЬКО если в обсуждении участвуют ≥3 разных учеников (или большинство малой группы). Если отвечают 1–2 человека — `"недочет"` (`1`).
   • Кр. 8: `"идеально"` ТОЛЬКО если преподаватель проверяет понимание вопросами по сути («почему так?», «какой шаг дальше?»). Формальное «понятно?» без проверки или игнор пауз — `"недочет"` (`1`).
   • Кр. 11: `"идеально"` ТОЛЬКО если есть опора для отстающих и задания/вопросы повышенной сложности для сильных. Единый темп для всех без адаптации — `"недочет"` (`1`).
4. Этика, реакция на ошибки и гигиена (9–10, 20–21):
   • Кр. 9–10: торопливое отмахивание от ошибки ученика вместо разбора, давление или непрофильный флуд >1 мин — `"недочет"` (`1`); грубость — `"нарушение"` (`2`).
   • Кр. 20–21: лишние вкладки/уведомления/переписки на экране — `"недочет"` (`1`) или `"нарушение"` (`2`).
5. Звук, экран и оформление (16–19):
   • Кр. 16, 19: помехи звука, эхо, глотание слов или заметная заминка со сбоем — `"недочет"` (`1`).
   • Кр. 17: любой поиск нужного окна/файла >10–15 сек — `"недочет"` (`1`).
   • Кр. 18: `"идеально"` ТОЛЬКО если на ВСЕХ кадрах текст/формулы крупные, чёткие и аккуратно оформлены. Если на части кадров мелко, тесно или неаккуратно — `"недочет"` (`1`).

ПРАВИЛА ПОЛЕЙ И СОГЛАСОВАННОСТИ:
1. Порядок полей каждого критерия: `id`, `criterion`, `quote`, `defect`, `verdict`, `timecodes`, `details`, `score`.
2. `quote`: дословная цитата из речи/транскрипта (1 фраза) либо краткое описание видимого кадра.
3. `defect`: `"нет"` (если `"идеально"` или `"не_применимо"`) либо конкретный недочёт (5–15 слов с таймкодом).
4. `verdict`: строго одно из `идеально` | `недочет` | `нарушение` | `не_применимо`.
5. `timecodes`: при `score` = `1` или `2` — 1–3 ключевых таймкода `["ЧЧ:ММ:СС"]` (НЕ БОЛЕЕ 3!). При `score: 0` или `null` — строго `[]`.
6. `details`: 1–2 ёмких предложения с фактами. ЗАПРЕЩЕНО ставить `score: 0`, если `verdict` = `"недочет"` или в `defect` указан пробел.
7. САМОПРОВЕРКА: если `point` вышел `0–2`, обязательно перепроверь кр. 3, 4, 5, 6, 7, 8, 11, 12, 13, 18 на реальные условия «идеально» выше.

СПИСОК КРИТИЧЕСКИХ НАРУШЕНИЙ:
{critical_formatted}

ПРАВИЛО КРИТИЧНОСТИ И ИТОГА:
1. Проверь занятие на ВСЕ КРИТИЧЕСКИЕ НАРУШЕНИЯ из списка выше. Если есть хотя бы одно доказанное — ставь `is_critical: true` и перечисли в `critical_details` (`["ЧЧ:ММ:СС — Название: факт"]`). Иначе `is_critical: false` и `critical_details: []`.
2. В поле `point` укажи точную сумму всех `score` по применимым критериям.

ТРЕБОВАНИЯ К КОММЕНТАРИЮ И РЕКОМЕНДАЦИЯМ:
• В поле `comment` напиши взвешенный хронологический разбор (7–10 предложений) с сильными сторонами, недочётами и точными таймкодами.
• В поле `recommendations` напиши ровно 5 конкретных практических рекомендаций с привязкой к проблемным местам урока."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _safe_json_parse(raw: Any, fallback: Any) -> Any:
    if raw is None or raw == "":
        return fallback
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return fallback


def _to_iso_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
        return val.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return str(val)


def extract_ktalk_recording_key_from_url(raw_url: str) -> Optional[str]:
    if not raw_url or not isinstance(raw_url, str):
        return None
    m = re.search(r"/(?:recordings|records)/([a-zA-Z0-9\-_]+)", raw_url, re.IGNORECASE)
    return m.group(1).strip() if m else None


def normalize_url_key(raw_url: str) -> str:
    return (raw_url or "").strip().lower().rstrip("/")


class DatabaseEngine:
    """Универсальный слой доступа к PostgreSQL 16 или SQLite Fallback."""

    def __init__(self) -> None:
        self.pg_pool: Any = None
        self.sqlite_conn: Optional[sqlite3.Connection] = None
        self.sqlite_lock = threading.RLock()
        self.is_postgres = False
        self.initialized = False
        self._in_memory_otp: Dict[str, Dict[str, Any]] = {}
        self._in_memory_tasks: Dict[str, Dict[str, Any]] = {}
        self._backup_lock = threading.Lock()

    @property
    def data_dir(self) -> Path:
        raw = (os.getenv("APP_DATA_DIR") or "").strip()
        p = Path(raw).resolve() if raw else (Path.cwd() / "data").resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def sqlite_file(self) -> Path:
        return self.data_dir / "app_database.sqlite"

    def _atomic_write_text(self, target: Path, content: str) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:6]}.tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, target)

    async def init(self) -> Dict[str, bool]:
        if self.initialized:
            return {"isPostgres": self.is_postgres}

        db_type = (os.getenv("DB_TYPE") or "postgres").strip().lower()
        host = (os.getenv("DB_HOST") or "localhost").strip()
        port = int(os.getenv("DB_PORT") or 5432)
        user = (os.getenv("DB_USER") or "postgres").strip()
        password = os.getenv("DB_PASSWORD") or "postgres_password"
        database = (os.getenv("DB_NAME") or "lecture_db").strip()

        if db_type == "postgres" and asyncpg is not None:
            for attempt in range(2):
                try:
                    pool = await asyncpg.create_pool(
                        host=host,
                        port=port,
                        user=user,
                        password=password,
                        database=database,
                        min_size=1,
                        max_size=10,
                        timeout=5.0,
                    )
                    async with pool.acquire() as conn:
                        await conn.fetchval("SELECT 1")
                    self.pg_pool = pool
                    self.is_postgres = True
                    print(f"[БД] ✅ Подключено к PostgreSQL 16 ({host}:{port}/{database}).")
                    break
                except Exception as exc:
                    if attempt == 0:
                        print(f"[БД] ⚠️ PostgreSQL недоступен ({exc}). Пробуем SQLite / повтор...")
                        break

        if not self.is_postgres:
            if db_type != "sqlite":
                # Если DB_TYPE=postgres, но сервер недоступен (например, тесты или локальный превью), поднимаем SQLite fallback
                pass
            with self.sqlite_lock:
                self.sqlite_conn = sqlite3.connect(str(self.sqlite_file), check_same_thread=False)
                self.sqlite_conn.row_factory = sqlite3.Row
                self.sqlite_conn.execute("PRAGMA journal_mode = WAL;")
                self.sqlite_conn.execute("PRAGMA synchronous = NORMAL;")
                self.sqlite_conn.execute("PRAGMA foreign_keys = ON;")
            self.is_postgres = False
            print(f"[БД] ✅ Инициализирован SQLite Fallback ({self.sqlite_file}).")

        if self.is_postgres:
            await self._init_tables_pg()
        else:
            self._init_tables_sqlite()

        await self._seed_and_migrate_on_startup()
        self.initialized = True
        return {"isPostgres": self.is_postgres}

    async def close(self) -> None:
        if self.pg_pool is not None:
            try:
                await self.pg_pool.close()
            except Exception:
                pass
            self.pg_pool = None
        if self.sqlite_conn is not None:
            with self.sqlite_lock:
                try:
                    self.sqlite_conn.close()
                except Exception:
                    pass
                self.sqlite_conn = None
        self.initialized = False

    async def _init_tables_pg(self) -> None:
        assert self.pg_pool is not None
        ddl = """
        CREATE TABLE IF NOT EXISTS curators (
          id VARCHAR(64) PRIMARY KEY,
          email VARCHAR(255) UNIQUE NOT NULL,
          full_name VARCHAR(255) NOT NULL,
          role VARCHAR(32) NOT NULL DEFAULT 'curator',
          status VARCHAR(32) NOT NULL DEFAULT 'active',
          added_by VARCHAR(255),
          created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
          last_login_at TIMESTAMP WITH TIME ZONE
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
          id SERIAL PRIMARY KEY,
          timestamp TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
          actor_email VARCHAR(255) NOT NULL,
          actor_role VARCHAR(32),
          action VARCHAR(64) NOT NULL,
          target VARCHAR(255),
          details TEXT,
          ip_address VARCHAR(64)
        );

        CREATE TABLE IF NOT EXISTS teachers (
          id SERIAL PRIMARY KEY,
          name VARCHAR(255) UNIQUE NOT NULL,
          full_name VARCHAR(255),
          email VARCHAR(255),
          login VARCHAR(255),
          subject VARCHAR(255),
          notes TEXT,
          created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS teacher_groups (
          id SERIAL PRIMARY KEY,
          teacher_id INTEGER REFERENCES teachers(id) ON DELETE CASCADE,
          group_name VARCHAR(255) NOT NULL,
          subject VARCHAR(255),
          created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
          UNIQUE (teacher_id, group_name)
        );

        CREATE TABLE IF NOT EXISTS lecture_tasks (
          id VARCHAR(64) PRIMARY KEY,
          lesson_id VARCHAR(64),
          lecture_url TEXT NOT NULL,
          teacher_name VARCHAR(255) NOT NULL,
          subject VARCHAR(255),
          group_name VARCHAR(255),
          date VARCHAR(64),
          total_score INTEGER DEFAULT NULL,
          status VARCHAR(32) NOT NULL DEFAULT 'pending',
          progress_pct INTEGER DEFAULT 0,
          curator_email VARCHAR(255) NOT NULL,
          critical_violations TEXT,
          positive_highlights TEXT,
          recommendations TEXT,
          criteria_data TEXT,
          talk_metadata TEXT,
          is_corrupted BOOLEAN DEFAULT FALSE,
          raw_broken_response TEXT,
          error_message TEXT,
          applicable_count INTEGER,
          earned_points INTEGER,
          max_points INTEGER,
          ai_model VARCHAR(64),
          token_usage_json TEXT,
          frames_uploaded INTEGER,
          frames_planned INTEGER,
          model_attempts_json TEXT,
          additional_info TEXT,
          created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS lessons (
          id VARCHAR(64) PRIMARY KEY,
          source_type VARCHAR(32) NOT NULL DEFAULT 'ktalk',
          recording_key VARCHAR(128) UNIQUE,
          ktalk_url TEXT,
          title TEXT NOT NULL,
          description TEXT,
          lesson_date VARCHAR(64),
          duration VARCHAR(64),
          teacher_id INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
          teacher_name VARCHAR(255),
          group_id INTEGER REFERENCES teacher_groups(id) ON DELETE SET NULL,
          group_name VARCHAR(255),
          subject VARCHAR(255),
          organizer_name VARCHAR(255),
          organizer_login VARCHAR(255),
          organizer_email VARCHAR(255),
          room_name VARCHAR(255),
          yandex_disk_folder_path TEXT,
          yandex_folder_url TEXT,
          yandex_public_key TEXT,
          yandex_resource_id TEXT,
          yandex_video_file TEXT,
          yandex_transcript_file TEXT,
          has_video BOOLEAN DEFAULT FALSE,
          has_transcript BOOLEAN DEFAULT FALSE,
          archive_status VARCHAR(32) NOT NULL DEFAULT 'pending',
          archive_progress_pct INTEGER NOT NULL DEFAULT 0,
          archive_error TEXT,
          routing_status VARCHAR(32),
          routing_details TEXT,
          matched_group_folder TEXT,
          matched_subgroup_folder TEXT,
          parsed_lesson_title TEXT,
          is_hidden BOOLEAN DEFAULT FALSE,
          hidden_by VARCHAR(255),
          hidden_at VARCHAR(64),
          latest_task_id VARCHAR(64),
          metadata_json TEXT,
          created_at VARCHAR(64) NOT NULL,
          updated_at VARCHAR(64) NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_lessons_teacher_id ON lessons (teacher_id);
        CREATE INDEX IF NOT EXISTS idx_lessons_group_id ON lessons (group_id);
        CREATE INDEX IF NOT EXISTS idx_lessons_archive_status ON lessons (archive_status);
        CREATE INDEX IF NOT EXISTS idx_lessons_created_at ON lessons (created_at DESC);

        CREATE TABLE IF NOT EXISTS otp_codes (
          id SERIAL PRIMARY KEY,
          email VARCHAR(255) NOT NULL,
          code VARCHAR(16) NOT NULL,
          purpose VARCHAR(32) NOT NULL,
          attempts INTEGER DEFAULT 0,
          expires_at BIGINT NOT NULL,
          created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
          used INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS prompt_configs (
          key VARCHAR(64) PRIMARY KEY,
          prompt_text TEXT NOT NULL,
          updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
          updated_by VARCHAR(255) NOT NULL
        );

        CREATE TABLE IF NOT EXISTS criteria_configs (
          key VARCHAR(64) PRIMARY KEY,
          criteria_json TEXT NOT NULL,
          updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
          updated_by VARCHAR(255) NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ktalk_recordings (
          recording_key VARCHAR(128) PRIMARY KEY,
          lecture_url TEXT NOT NULL,
          title TEXT,
          created_date VARCHAR(64),
          duration VARCHAR(64),
          author_name VARCHAR(255),
          author_login VARCHAR(255),
          author_email VARCHAR(255),
          room_name VARCHAR(255),
          resolutions_json TEXT,
          has_transcript BOOLEAN DEFAULT FALSE,
          has_summary BOOLEAN DEFAULT FALSE,
          status VARCHAR(32) NOT NULL DEFAULT 'new',
          hidden_by VARCHAR(255),
          hidden_at VARCHAR(64),
          synced_at VARCHAR(64),
          raw_metadata_json TEXT
        );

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
          status VARCHAR(32) NOT NULL DEFAULT 'pending',
          progress_pct INTEGER NOT NULL DEFAULT 0,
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
        async with self.pg_pool.acquire() as conn:
            await conn.execute(ddl)
            alters = [
                "ALTER TABLE teachers ADD COLUMN IF NOT EXISTS full_name VARCHAR(255)",
                "ALTER TABLE teachers ADD COLUMN IF NOT EXISTS email VARCHAR(255)",
                "ALTER TABLE teachers ADD COLUMN IF NOT EXISTS login VARCHAR(255)",
                "ALTER TABLE teachers ADD COLUMN IF NOT EXISTS notes TEXT",
                "UPDATE teachers SET full_name = name WHERE full_name IS NULL OR full_name = ''",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS lesson_id VARCHAR(64)",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS additional_info TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS talk_metadata TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS is_corrupted BOOLEAN DEFAULT FALSE",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS raw_broken_response TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS error_message TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS applicable_count INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS earned_points INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS max_points INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS ai_model VARCHAR(64)",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS token_usage_json TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS frames_uploaded INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS frames_planned INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN IF NOT EXISTS model_attempts_json TEXT",
                "ALTER TABLE lessons ADD COLUMN IF NOT EXISTS routing_status VARCHAR(32)",
                "ALTER TABLE lessons ADD COLUMN IF NOT EXISTS routing_details TEXT",
                "ALTER TABLE lessons ADD COLUMN IF NOT EXISTS matched_group_folder TEXT",
                "ALTER TABLE lessons ADD COLUMN IF NOT EXISTS matched_subgroup_folder TEXT",
                "ALTER TABLE lessons ADD COLUMN IF NOT EXISTS parsed_lesson_title TEXT",
            ]
            for stmt in alters:
                try:
                    await conn.execute(stmt)
                except Exception:
                    pass

    def _init_tables_sqlite(self) -> None:
        assert self.sqlite_conn is not None
        with self.sqlite_lock:
            self.sqlite_conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS curators (
                  id TEXT PRIMARY KEY,
                  email TEXT UNIQUE NOT NULL,
                  full_name TEXT NOT NULL,
                  role TEXT NOT NULL DEFAULT 'curator',
                  status TEXT NOT NULL DEFAULT 'active',
                  added_by TEXT,
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  last_login_at TEXT
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
                  actor_email TEXT NOT NULL,
                  actor_role TEXT,
                  action TEXT NOT NULL,
                  target TEXT,
                  details TEXT,
                  ip_address TEXT
                );

                CREATE TABLE IF NOT EXISTS teachers (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT UNIQUE NOT NULL,
                  full_name TEXT,
                  email TEXT,
                  login TEXT,
                  subject TEXT,
                  notes TEXT,
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS teacher_groups (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  teacher_id INTEGER REFERENCES teachers(id) ON DELETE CASCADE,
                  group_name TEXT NOT NULL,
                  subject TEXT,
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  UNIQUE (teacher_id, group_name)
                );

                CREATE TABLE IF NOT EXISTS lecture_tasks (
                  id TEXT PRIMARY KEY,
                  lesson_id TEXT,
                  lecture_url TEXT NOT NULL,
                  teacher_name TEXT NOT NULL,
                  subject TEXT,
                  group_name TEXT,
                  date TEXT,
                  total_score INTEGER DEFAULT NULL,
                  status TEXT NOT NULL DEFAULT 'pending',
                  progress_pct INTEGER DEFAULT 0,
                  curator_email TEXT NOT NULL,
                  critical_violations TEXT,
                  positive_highlights TEXT,
                  recommendations TEXT,
                  criteria_data TEXT,
                  talk_metadata TEXT,
                  is_corrupted INTEGER DEFAULT 0,
                  raw_broken_response TEXT,
                  error_message TEXT,
                  applicable_count INTEGER,
                  earned_points INTEGER,
                  max_points INTEGER,
                  ai_model TEXT,
                  token_usage_json TEXT,
                  frames_uploaded INTEGER,
                  frames_planned INTEGER,
                  model_attempts_json TEXT,
                  additional_info TEXT,
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS lessons (
                  id TEXT PRIMARY KEY,
                  source_type TEXT NOT NULL DEFAULT 'ktalk',
                  recording_key TEXT UNIQUE,
                  ktalk_url TEXT,
                  title TEXT NOT NULL,
                  description TEXT,
                  lesson_date TEXT,
                  duration TEXT,
                  teacher_id INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
                  teacher_name TEXT,
                  group_id INTEGER REFERENCES teacher_groups(id) ON DELETE SET NULL,
                  group_name TEXT,
                  subject TEXT,
                  organizer_name TEXT,
                  organizer_login TEXT,
                  organizer_email TEXT,
                  room_name TEXT,
                  yandex_disk_folder_path TEXT,
                  yandex_folder_url TEXT,
                  yandex_public_key TEXT,
                  yandex_resource_id TEXT,
                  yandex_video_file TEXT,
                  yandex_transcript_file TEXT,
                  has_video INTEGER DEFAULT 0,
                  has_transcript INTEGER DEFAULT 0,
                  archive_status TEXT NOT NULL DEFAULT 'pending',
                  archive_progress_pct INTEGER NOT NULL DEFAULT 0,
                  archive_error TEXT,
                  routing_status TEXT,
                  routing_details TEXT,
                  matched_group_folder TEXT,
                  matched_subgroup_folder TEXT,
                  parsed_lesson_title TEXT,
                  is_hidden INTEGER DEFAULT 0,
                  hidden_by TEXT,
                  hidden_at TEXT,
                  latest_task_id TEXT,
                  metadata_json TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_lessons_teacher_id ON lessons (teacher_id);
                CREATE INDEX IF NOT EXISTS idx_lessons_group_id ON lessons (group_id);
                CREATE INDEX IF NOT EXISTS idx_lessons_archive_status ON lessons (archive_status);
                CREATE INDEX IF NOT EXISTS idx_lessons_created_at ON lessons (created_at DESC);

                CREATE TABLE IF NOT EXISTS otp_codes (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  email TEXT NOT NULL,
                  code TEXT NOT NULL,
                  purpose TEXT NOT NULL,
                  attempts INTEGER DEFAULT 0,
                  expires_at INTEGER NOT NULL,
                  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  used INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS prompt_configs (
                  key TEXT PRIMARY KEY,
                  prompt_text TEXT NOT NULL,
                  updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  updated_by TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS criteria_configs (
                  key TEXT PRIMARY KEY,
                  criteria_json TEXT NOT NULL,
                  updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  updated_by TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ktalk_recordings (
                  recording_key TEXT PRIMARY KEY,
                  lecture_url TEXT NOT NULL,
                  title TEXT,
                  created_date TEXT,
                  duration TEXT,
                  author_name TEXT,
                  author_login TEXT,
                  author_email TEXT,
                  room_name TEXT,
                  resolutions_json TEXT,
                  has_transcript INTEGER DEFAULT 0,
                  has_summary INTEGER DEFAULT 0,
                  status TEXT NOT NULL DEFAULT 'new',
                  hidden_by TEXT,
                  hidden_at TEXT,
                  synced_at TEXT,
                  raw_metadata_json TEXT
                );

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
                  status TEXT NOT NULL DEFAULT 'pending',
                  progress_pct INTEGER NOT NULL DEFAULT 0,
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
            for col_sql in [
                "ALTER TABLE teachers ADD COLUMN full_name TEXT",
                "ALTER TABLE teachers ADD COLUMN email TEXT",
                "ALTER TABLE teachers ADD COLUMN login TEXT",
                "ALTER TABLE teachers ADD COLUMN notes TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN lesson_id TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN additional_info TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN talk_metadata TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN is_corrupted INTEGER DEFAULT 0",
                "ALTER TABLE lecture_tasks ADD COLUMN raw_broken_response TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN error_message TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN applicable_count INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN earned_points INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN max_points INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN ai_model TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN token_usage_json TEXT",
                "ALTER TABLE lecture_tasks ADD COLUMN frames_uploaded INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN frames_planned INTEGER",
                "ALTER TABLE lecture_tasks ADD COLUMN model_attempts_json TEXT",
                "ALTER TABLE lessons ADD COLUMN routing_status TEXT",
                "ALTER TABLE lessons ADD COLUMN routing_details TEXT",
                "ALTER TABLE lessons ADD COLUMN matched_group_folder TEXT",
                "ALTER TABLE lessons ADD COLUMN matched_subgroup_folder TEXT",
                "ALTER TABLE lessons ADD COLUMN parsed_lesson_title TEXT",
            ]:
                try:
                    self.sqlite_conn.execute(col_sql)
                except Exception:
                    pass
            try:
                self.sqlite_conn.execute("UPDATE teachers SET full_name = name WHERE full_name IS NULL OR full_name = ''")
                self.sqlite_conn.commit()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Вспомогательные SQL методы
    # ------------------------------------------------------------------
    async def _fetchall(self, pg_sql: str, sqlite_sql: str, params: Tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        if self.is_postgres and self.pg_pool is not None:
            async with self.pg_pool.acquire() as conn:
                rows = await conn.fetch(pg_sql, *params)
                return [dict(r) for r in rows]
        if self.sqlite_conn is not None:
            with self.sqlite_lock:
                cur = self.sqlite_conn.execute(sqlite_sql, params)
                return [dict(r) for r in cur.fetchall()]
        return []

    async def _fetchone(self, pg_sql: str, sqlite_sql: str, params: Tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        rows = await self._fetchall(pg_sql, sqlite_sql, params)
        return rows[0] if rows else None

    async def _execute(self, pg_sql: str, sqlite_sql: str, params: Tuple[Any, ...] = ()) -> str:
        if self.is_postgres and self.pg_pool is not None:
            async with self.pg_pool.acquire() as conn:
                return await conn.execute(pg_sql, *params)
        if self.sqlite_conn is not None:
            with self.sqlite_lock:
                cur = self.sqlite_conn.execute(sqlite_sql, params)
                self.sqlite_conn.commit()
                return f"ROWS {cur.rowcount}"
        return ""

    # ------------------------------------------------------------------
    # Начальное наполнение и миграция со старых таблиц
    # ------------------------------------------------------------------
    async def _seed_and_migrate_on_startup(self) -> None:
        # 1. Главный администратор (старший куратор)
        await self.insert_curator(
            {
                "id": "cur_superadmin_root",
                "email": SUPERADMIN_EMAIL,
                "fullName": "Егор Шурыгин (Главный администратор)",
                "role": "senior_curator",
                "status": "active",
                "addedBy": "Система (Владелец портала)",
                "createdAt": _now_iso(),
                "lastLoginAt": None,
            }
        )

        # Очистка устаревших авто-записей
        try:
            await self._execute(
                "DELETE FROM curators WHERE added_by LIKE '%Автобелый список%' AND LOWER(email) != $1",
                "DELETE FROM curators WHERE added_by LIKE '%Автобелый список%' AND LOWER(email) != ?",
                (SUPERADMIN_EMAIL,),
            )
        except Exception:
            pass

        # 2. Восстановление из JSON-бэкапов в data/
        await self.hydrate_curators_from_backup()
        await self.hydrate_lecture_tasks_from_backup()
        await self.hydrate_ktalk_recordings_from_backup()
        await self.hydrate_yandex_disk_transfers_from_backup()
        await self.hydrate_lessons_from_backup()

        # 3. Возвращаем прерванные задачи проверок и архивации обратно в pending
        await self.reset_interrupted_tasks_and_archives()

        # 4. Синхронизируем критерии, промпты (однократная калибровка) и AI-настройки на диск
        await self.ensure_runtime_configs_synced()

        # 5. Автоматическая миграция legacy-данных (ktalk_recordings, yandex_disk_transfers, lecture_tasks) -> lessons, teachers, teacher_groups
        await self.migrate_legacy_records_to_lessons()

    async def ensure_runtime_configs_synced(self) -> None:
        criteria_file = self.data_dir / "criteria_active.json"
        if not criteria_file.exists():
            db_crit = await self.get_criteria_config("active")
            payload = (
                db_crit
                if isinstance(db_crit, dict) and isinstance(db_crit.get("standardCriteria"), list)
                else {
                    "standardCriteria": STANDARD_CRITERIA_LIST,
                    "criticalCriteria": DEFAULT_CRITICAL_CRITERIA_LIST,
                    "updatedAt": _now_iso(),
                    "updatedBy": "system_init",
                }
            )
            self._atomic_write_text(criteria_file, json.dumps(payload, ensure_ascii=False, indent=2))

        prompt_file = self.data_dir / "prompt_active.txt"
        base_prompt_file = self.data_dir / "prompt_base.txt"
        cal_state = await self.get_criteria_config("prompt_calibration_version")

        if not isinstance(cal_state, dict) or cal_state.get("version") != PROMPT_CALIBRATION_VERSION:
            await self.save_prompt_config("active", DEFAULT_FACTORY_PROMPT, "system_calibration")
            await self.save_prompt_config("base", DEFAULT_FACTORY_PROMPT, "system_calibration")
            self._atomic_write_text(prompt_file, DEFAULT_FACTORY_PROMPT)
            self._atomic_write_text(base_prompt_file, DEFAULT_FACTORY_PROMPT)
            await self.save_criteria_config(
                "prompt_calibration_version",
                {"version": PROMPT_CALIBRATION_VERSION, "appliedAt": _now_iso()},
                "system_calibration",
            )
            await self.log_audit_event(
                "system@olympiadpractices.ru",
                "senior_curator",
                "PROMPT_CALIBRATION_APPLIED",
                "active+base",
                f"Применён калиброванный стандарт проверки ({PROMPT_CALIBRATION_VERSION}): активный и базовый шаблоны обновлены.",
                "127.0.0.1",
            )
        else:
            if not prompt_file.exists():
                db_active = await self.get_prompt_config("active")
                if db_active:
                    self._atomic_write_text(prompt_file, db_active)
            if not base_prompt_file.exists():
                db_base = await self.get_prompt_config("base")
                if db_base:
                    self._atomic_write_text(base_prompt_file, db_base)

        await self.get_ai_settings()
        await self.get_yandex_disk_settings()

    # ------------------------------------------------------------------
    # Кураторы и OTP
    # ------------------------------------------------------------------
    def _row_to_curator(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "email": str(row["email"]).lower().strip(),
            "fullName": row.get("full_name") or "",
            "role": "senior_curator" if row.get("role") == "senior_curator" else "curator",
            "status": "blocked" if row.get("status") == "blocked" else "active",
            "addedBy": row.get("added_by") or "Система",
            "createdAt": _to_iso_str(row.get("created_at")) or _now_iso(),
            "lastLoginAt": _to_iso_str(row.get("last_login_at")),
        }

    async def get_curators(self) -> List[Dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM curators ORDER BY created_at ASC",
            "SELECT * FROM curators ORDER BY created_at ASC",
        )
        return [self._row_to_curator(r) for r in rows]

    async def get_curator_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        norm = (email or "").strip().lower()
        if not norm:
            return None
        row = await self._fetchone(
            "SELECT * FROM curators WHERE LOWER(email) = $1 LIMIT 1",
            "SELECT * FROM curators WHERE LOWER(email) = ? LIMIT 1",
            (norm,),
        )
        return self._row_to_curator(row) if row else None

    async def insert_curator(self, curator: Dict[str, Any], sync_backup: bool = True) -> bool:
        email = str(curator["email"]).strip().lower()
        cid = curator.get("id") or f"cur_{int(time.time() * 1000)}_{uuid.uuid4().hex[:4]}"
        full_name = curator.get("fullName") or email.split("@")[0]
        role = "senior_curator" if curator.get("role") == "senior_curator" else "curator"
        status = "blocked" if curator.get("status") == "blocked" else "active"
        added_by = curator.get("addedBy") or "Система"
        try:
            await self._execute(
                """
                INSERT INTO curators (id, email, full_name, role, status, added_by, created_at)
                VALUES ($1, $2, $3, $4, $5, $6, CURRENT_TIMESTAMP)
                ON CONFLICT (email) DO NOTHING
                """,
                """
                INSERT OR IGNORE INTO curators (id, email, full_name, role, status, added_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (cid, email, full_name, role, status, added_by),
            )
            if sync_backup:
                await self.create_curators_backup()
            return True
        except Exception as exc:
            print(f"[БД] Ошибка добавления куратора: {exc}")
            return False

    async def update_curator_role(self, email: str, role: str) -> bool:
        norm = email.strip().lower()
        await self._execute(
            "UPDATE curators SET role = $1 WHERE LOWER(email) = $2",
            "UPDATE curators SET role = ? WHERE LOWER(email) = ?",
            (role, norm),
        )
        await self.create_curators_backup()
        return True

    async def update_curator_status(self, email: str, status: str) -> bool:
        norm = email.strip().lower()
        await self._execute(
            "UPDATE curators SET status = $1 WHERE LOWER(email) = $2",
            "UPDATE curators SET status = ? WHERE LOWER(email) = ?",
            (status, norm),
        )
        await self.create_curators_backup()
        return True

    async def delete_curator(self, email: str) -> bool:
        norm = email.strip().lower()
        existing = await self.get_curator_by_email(norm)
        if not existing:
            return False
        await self._execute(
            "DELETE FROM curators WHERE LOWER(email) = $1",
            "DELETE FROM curators WHERE LOWER(email) = ?",
            (norm,),
        )
        await self.create_curators_backup()
        return True

    async def touch_curator_login(self, email: str) -> None:
        norm = email.strip().lower()
        await self._execute(
            "UPDATE curators SET last_login_at = CURRENT_TIMESTAMP WHERE LOWER(email) = $1",
            "UPDATE curators SET last_login_at = CURRENT_TIMESTAMP WHERE LOWER(email) = ?",
            (norm,),
        )

    async def create_curators_backup(self) -> int:
        curators = await self.get_curators()
        if not curators:
            return 0
        self._atomic_write_text(
            self.data_dir / "curators_backup.json",
            json.dumps(curators, ensure_ascii=False, indent=2),
        )
        return len(curators)

    async def hydrate_curators_from_backup(self) -> int:
        p = self.data_dir / "curators_backup.json"
        if not p.exists():
            return 0
        try:
            items = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return 0
        if not isinstance(items, list):
            return 0
        count = 0
        for item in items:
            if isinstance(item, dict) and item.get("email"):
                if await self.insert_curator(item, sync_backup=False):
                    count += 1
        return count

    async def store_otp(self, email: str, code: str, purpose: str, expires_at_ms: int) -> None:
        norm = email.strip().lower()
        self._in_memory_otp[f"{norm}:{purpose}"] = {"code": code, "expiresAt": expires_at_ms, "attempts": 0}
        try:
            await self._execute(
                "UPDATE otp_codes SET used = 1 WHERE LOWER(email) = $1 AND purpose = $2 AND used = 0",
                "UPDATE otp_codes SET used = 1 WHERE LOWER(email) = ? AND purpose = ? AND used = 0",
                (norm, purpose),
            )
            await self._execute(
                "INSERT INTO otp_codes (email, code, purpose, expires_at) VALUES ($1, $2, $3, $4)",
                "INSERT INTO otp_codes (email, code, purpose, expires_at) VALUES (?, ?, ?, ?)",
                (norm, code, purpose, int(expires_at_ms)),
            )
        except Exception as exc:
            print(f"[БД] Ошибка сохранения OTP: {exc}")

    async def verify_otp(self, email: str, input_code: str, purpose: str) -> Dict[str, Any]:
        norm = email.strip().lower()
        clean_code = (input_code or "").strip()
        now_ms = int(time.time() * 1000)
        key = f"{norm}:{purpose}"

        row = await self._fetchone(
            """
            SELECT id, code, expires_at, attempts, used FROM otp_codes
            WHERE LOWER(email) = $1 AND purpose = $2 AND used = 0
            ORDER BY id DESC LIMIT 1
            """,
            """
            SELECT id, code, expires_at, attempts, used FROM otp_codes
            WHERE LOWER(email) = ? AND purpose = ? AND used = 0
            ORDER BY id DESC LIMIT 1
            """,
            (norm, purpose),
        )
        if row:
            if now_ms > int(row["expires_at"]):
                return {"valid": False, "message": "Срок действия кода истек (5 минут). Запросите новый код."}
            if int(row["attempts"] or 0) >= 5:
                return {"valid": False, "message": "Превышено число попыток ввода кода."}
            if str(row["code"]) != clean_code:
                await self._execute(
                    "UPDATE otp_codes SET attempts = attempts + 1 WHERE id = $1",
                    "UPDATE otp_codes SET attempts = attempts + 1 WHERE id = ?",
                    (row["id"],),
                )
                return {"valid": False, "message": "Неверный код подтверждения."}
            await self._execute(
                "UPDATE otp_codes SET used = 1 WHERE id = $1",
                "UPDATE otp_codes SET used = 1 WHERE id = ?",
                (row["id"],),
            )
            self._in_memory_otp.pop(key, None)
            return {"valid": True, "message": "Код успешно подтвержден."}

        mem = self._in_memory_otp.get(key)
        if not mem:
            return {"valid": False, "message": "Код подтверждения не найден или уже был использован."}
        if now_ms > int(mem["expiresAt"]):
            self._in_memory_otp.pop(key, None)
            return {"valid": False, "message": "Срок действия кода истек (5 минут). Запросите новый код."}
        if int(mem["attempts"]) >= 5:
            self._in_memory_otp.pop(key, None)
            return {"valid": False, "message": "Превышено число попыток ввода кода."}
        if mem["code"] != clean_code:
            mem["attempts"] += 1
            return {"valid": False, "message": "Неверный код подтверждения."}
        self._in_memory_otp.pop(key, None)
        return {"valid": True, "message": "Код успешно подтвержден."}

    # ------------------------------------------------------------------
    # Аудит
    # ------------------------------------------------------------------
    async def log_audit_event(
        self,
        actor_email: str,
        actor_role: str,
        action: str,
        target: str,
        details: str,
        ip_address: str = "127.0.0.1",
    ) -> None:
        try:
            await self._execute(
                """
                INSERT INTO audit_logs (actor_email, actor_role, action, target, details, ip_address)
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                """
                INSERT INTO audit_logs (actor_email, actor_role, action, target, details, ip_address)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (actor_email, actor_role, action, target, details, ip_address),
            )
        except Exception as exc:
            print(f"[БД] Ошибка записи audit_logs: {exc}")

    async def get_audit_logs(self, limit: int = 100) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 100), 2000))
        rows = await self._fetchall(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT $1",
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
            (safe_limit,),
        )
        return [
            {
                "id": r["id"],
                "timestamp": _to_iso_str(r.get("timestamp")) or _now_iso(),
                "actorEmail": r.get("actor_email") or "",
                "actorRole": r.get("actor_role") or "",
                "action": r.get("action") or "",
                "target": r.get("target") or "",
                "details": r.get("details") or "",
                "ipAddress": r.get("ip_address") or "",
            }
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Промпты, критерии и настройки ИИ
    # ------------------------------------------------------------------
    async def save_prompt_config(self, key: str, prompt_text: str, updated_by: str) -> None:
        await self._execute(
            """
            INSERT INTO prompt_configs (key, prompt_text, updated_at, updated_by)
            VALUES ($1, $2, CURRENT_TIMESTAMP, $3)
            ON CONFLICT (key) DO UPDATE SET prompt_text = $2, updated_at = CURRENT_TIMESTAMP, updated_by = $3
            """,
            """
            INSERT INTO prompt_configs (key, prompt_text, updated_at, updated_by)
            VALUES (?, ?, datetime('now'), ?)
            ON CONFLICT (key) DO UPDATE SET prompt_text = excluded.prompt_text, updated_at = excluded.updated_at, updated_by = excluded.updated_by
            """,
            (key, prompt_text, updated_by),
        )

    async def get_prompt_config(self, key: str) -> Optional[str]:
        row = await self._fetchone(
            "SELECT prompt_text FROM prompt_configs WHERE key = $1 LIMIT 1",
            "SELECT prompt_text FROM prompt_configs WHERE key = ? LIMIT 1",
            (key,),
        )
        return row["prompt_text"] if row else None

    async def save_criteria_config(self, key: str, data: Any, updated_by: str) -> None:
        payload = json.dumps(data, ensure_ascii=False)
        await self._execute(
            """
            INSERT INTO criteria_configs (key, criteria_json, updated_at, updated_by)
            VALUES ($1, $2, CURRENT_TIMESTAMP, $3)
            ON CONFLICT (key) DO UPDATE SET criteria_json = $2, updated_at = CURRENT_TIMESTAMP, updated_by = $3
            """,
            """
            INSERT INTO criteria_configs (key, criteria_json, updated_at, updated_by)
            VALUES (?, ?, datetime('now'), ?)
            ON CONFLICT (key) DO UPDATE SET criteria_json = excluded.criteria_json, updated_at = excluded.updated_at, updated_by = excluded.updated_by
            """,
            (key, payload, updated_by),
        )

    async def get_criteria_config(self, key: str = "active") -> Optional[Any]:
        row = await self._fetchone(
            "SELECT criteria_json FROM criteria_configs WHERE key = $1 LIMIT 1",
            "SELECT criteria_json FROM criteria_configs WHERE key = ? LIMIT 1",
            (key,),
        )
        return _safe_json_parse(row["criteria_json"], None) if row else None

    async def get_report_settings(self) -> Dict[str, str]:
        raw = await self.get_criteria_config("report_settings")
        if isinstance(raw, dict):
            mode = raw.get("displayMode")
            if mode not in ("five_point", "penalty", "status_only"):
                mode = "five_point"
            return {
                "displayMode": mode,
                "naBadgeText": str(raw.get("naBadgeText") or "").strip() or DEFAULT_REPORT_SETTINGS["naBadgeText"],
                "naDescription": str(raw.get("naDescription") or "").strip() or DEFAULT_REPORT_SETTINGS["naDescription"],
            }
        return dict(DEFAULT_REPORT_SETTINGS)

    async def save_report_settings(self, settings: Dict[str, Any], updated_by: str) -> Dict[str, str]:
        mode = settings.get("displayMode")
        if mode not in ("five_point", "penalty", "status_only"):
            mode = "five_point"
        normalized = {
            "displayMode": mode,
            "naBadgeText": str(settings.get("naBadgeText") or "").strip() or DEFAULT_REPORT_SETTINGS["naBadgeText"],
            "naDescription": str(settings.get("naDescription") or "").strip() or DEFAULT_REPORT_SETTINGS["naDescription"],
        }
        await self.save_criteria_config("report_settings", normalized, updated_by)
        return normalized

    def _normalize_ai_settings(self, raw: Any) -> Dict[str, Any]:
        if not isinstance(raw, dict):
            raw = {}
        try:
            max_tok = int(round(float(raw.get("maxRequestTokens", DEFAULT_AI_SETTINGS["maxRequestTokens"]))))
        except Exception:
            max_tok = DEFAULT_AI_SETTINGS["maxRequestTokens"]
        max_tok = max(32000, min(256000, max_tok))

        try:
            res_out = int(round(float(raw.get("reservedOutputTokens", DEFAULT_AI_SETTINGS["reservedOutputTokens"]))))
        except Exception:
            res_out = DEFAULT_AI_SETTINGS["reservedOutputTokens"]
        res_out = max(2048, min(8192, res_out))

        out: Dict[str, Any] = {
            "maxRequestTokens": max_tok,
            "reservedOutputTokens": res_out,
            "enableModelRotation": bool(raw.get("enableModelRotation", DEFAULT_AI_SETTINGS["enableModelRotation"])),
        }
        if isinstance(raw.get("updatedAt"), str):
            out["updatedAt"] = raw["updatedAt"]
        if isinstance(raw.get("updatedBy"), str):
            out["updatedBy"] = raw["updatedBy"]
        return out

    async def get_ai_settings(self) -> Dict[str, Any]:
        raw = await self.get_criteria_config("ai_settings")
        normalized = self._normalize_ai_settings(raw if isinstance(raw, dict) else DEFAULT_AI_SETTINGS)
        self._atomic_write_text(self.data_dir / "ai_settings.json", json.dumps(normalized, ensure_ascii=False, indent=2))
        return normalized

    async def save_ai_settings(self, settings: Dict[str, Any], updated_by: str) -> Dict[str, Any]:
        merged = {
            **DEFAULT_AI_SETTINGS,
            **(settings or {}),
            "updatedAt": _now_iso(),
            "updatedBy": updated_by,
        }
        normalized = self._normalize_ai_settings(merged)
        await self.save_criteria_config("ai_settings", normalized, updated_by)
        self._atomic_write_text(self.data_dir / "ai_settings.json", json.dumps(normalized, ensure_ascii=False, indent=2))
        return normalized

    def _normalize_yandex_disk_folder_value(self, raw_folder: Any) -> str:
        val = str(raw_folder or "").replace("\x00", "").replace("\\", "/").strip()
        if not val:
            env_def = (os.getenv("YANDEX_DISK_FOLDER") or "disk:/Олимпиадные практики/2026-2027").strip()
            val = env_def or "disk:/Олимпиадные практики/2026-2027"
        if val in ("/", "disk:", "disk:/"):
            return "disk:/"
        if ".." in val.split("/"):
            raise ValueError("Недопустимый путь папки: переходы '..' запрещены.")
        if val.startswith("disk:/"):
            cleaned = "/" + val[len("disk:/"):].strip("/")
        elif val.startswith("disk:"):
            cleaned = "/" + val[len("disk:"):].strip("/")
        else:
            cleaned = "/" + val.strip("/")
        parts = [p.strip() for p in cleaned.split("/") if p.strip() and p.strip() != "."]
        if not parts:
            return "disk:/"
        return "disk:/" + "/".join(parts)

    def _normalize_yandex_disk_settings(self, raw: Any) -> Dict[str, Any]:
        if not isinstance(raw, dict):
            raw = {}
        try:
            folder = self._normalize_yandex_disk_folder_value(raw.get("diskFolder"))
        except ValueError:
            folder = self._normalize_yandex_disk_folder_value(DEFAULT_YANDEX_DISK_SETTINGS["diskFolder"])

        policy = str(raw.get("testingModePolicy") or "env").strip().lower()
        if policy not in ("env", "test", "production"):
            policy = "env"

        auto_archive = bool(raw.get("autoArchiveEnabled", True))

        out: Dict[str, Any] = {
            "diskFolder": folder,
            "testingModePolicy": policy,
            "autoArchiveEnabled": auto_archive,
        }
        if isinstance(raw.get("updatedAt"), str):
            out["updatedAt"] = raw["updatedAt"]
        if isinstance(raw.get("updatedBy"), str):
            out["updatedBy"] = raw["updatedBy"]
        return out

    async def get_yandex_disk_settings(self) -> Dict[str, Any]:
        raw = await self.get_criteria_config("yandex_disk_settings")
        if not isinstance(raw, dict):
            backup_path = self.data_dir / "yandex_disk_settings.json"
            if backup_path.exists():
                try:
                    raw = json.loads(backup_path.read_text(encoding="utf-8"))
                except Exception:
                    raw = None
        if not isinstance(raw, dict):
            raw = {
                "diskFolder": (os.getenv("YANDEX_DISK_FOLDER") or "disk:/Олимпиадные практики/2026-2027").strip() or "disk:/Олимпиадные практики/2026-2027",
                "testingModePolicy": "env",
                "autoArchiveEnabled": True,
            }
        elif (
            not raw.get("updatedBy")
            and not (os.getenv("YANDEX_DISK_FOLDER") or "").strip()
            and str(raw.get("diskFolder") or "").strip() == "disk:/Олимпиадные практики"
        ):
            raw = {
                **raw,
                "diskFolder": "disk:/Олимпиадные практики/2026-2027",
            }
        normalized = self._normalize_yandex_disk_settings(raw)
        self._atomic_write_text(
            self.data_dir / "yandex_disk_settings.json",
            json.dumps(normalized, ensure_ascii=False, indent=2),
        )
        return normalized

    async def save_yandex_disk_settings(self, settings: Dict[str, Any], updated_by: str) -> Dict[str, Any]:
        cur = await self.get_yandex_disk_settings()
        # Валидируем путь явно до нормализации, чтобы вернуть понятную ошибку пользователю при '..'
        if "diskFolder" in (settings or {}):
            self._normalize_yandex_disk_folder_value(settings.get("diskFolder"))
        merged = {
            **cur,
            **(settings or {}),
            "updatedAt": _now_iso(),
            "updatedBy": updated_by,
        }
        normalized = self._normalize_yandex_disk_settings(merged)
        await self.save_criteria_config("yandex_disk_settings", normalized, updated_by)
        self._atomic_write_text(
            self.data_dir / "yandex_disk_settings.json",
            json.dumps(normalized, ensure_ascii=False, indent=2),
        )
        return normalized

    # ------------------------------------------------------------------
    # Преподаватели и учебные группы (teachers, teacher_groups)
    # ------------------------------------------------------------------
    async def ensure_teacher(
        self,
        name: str,
        subject: str = "",
        email: str = "",
        login: str = "",
    ) -> Optional[Dict[str, Any]]:
        clean_name = (name or "").strip()
        if not clean_name or clean_name.lower() == "не указан":
            return None
        clean_subj = (subject or "").strip()
        clean_email = (email or "").strip()
        clean_login = (login or "").strip()

        existing = await self._fetchone(
            "SELECT * FROM teachers WHERE LOWER(name) = LOWER($1) OR LOWER(full_name) = LOWER($1) LIMIT 1",
            "SELECT * FROM teachers WHERE LOWER(name) = LOWER(?) OR LOWER(full_name) = LOWER(?) LIMIT 1",
            (clean_name, clean_name),
        )
        if existing:
            if (clean_subj and not existing.get("subject")) or (clean_email and not existing.get("email")) or (clean_login and not existing.get("login")):
                await self._execute(
                    """
                    UPDATE teachers
                    SET subject = COALESCE(NULLIF($1, ''), subject),
                        email = COALESCE(NULLIF($2, ''), email),
                        login = COALESCE(NULLIF($3, ''), login),
                        full_name = COALESCE(NULLIF(full_name, ''), name)
                    WHERE id = $4
                    """,
                    """
                    UPDATE teachers
                    SET subject = COALESCE(NULLIF(?, ''), subject),
                        email = COALESCE(NULLIF(?, ''), email),
                        login = COALESCE(NULLIF(?, ''), login),
                        full_name = COALESCE(NULLIF(full_name, ''), name)
                    WHERE id = ?
                    """,
                    (clean_subj, clean_email, clean_login, existing["id"]),
                )
                existing = await self._fetchone(
                    "SELECT * FROM teachers WHERE id = $1",
                    "SELECT * FROM teachers WHERE id = ?",
                    (existing["id"],),
                )
            return self._row_to_teacher(existing)

        if self.is_postgres and self.pg_pool is not None:
            row = await self._fetchone(
                """
                INSERT INTO teachers (name, full_name, email, login, subject)
                VALUES ($1, $1, NULLIF($2, ''), NULLIF($3, ''), NULLIF($4, ''))
                ON CONFLICT (name) DO UPDATE SET full_name = EXCLUDED.full_name
                RETURNING *
                """,
                "",
                (clean_name, clean_email, clean_login, clean_subj),
            )
            await self.create_teachers_backup()
            return self._row_to_teacher(row) if row else None

        await self._execute(
            "",
            """
            INSERT OR IGNORE INTO teachers (name, full_name, email, login, subject)
            VALUES (?, ?, NULLIF(?, ''), NULLIF(?, ''), NULLIF(?, ''))
            """,
            (clean_name, clean_name, clean_email, clean_login, clean_subj),
        )
        created = await self._fetchone(
            "",
            "SELECT * FROM teachers WHERE LOWER(name) = LOWER(?) LIMIT 1",
            (clean_name,),
        )
        await self.create_teachers_backup()
        return self._row_to_teacher(created) if created else None

    def _row_to_teacher(self, r: Dict[str, Any]) -> Dict[str, Any]:
        full = (r.get("full_name") or r.get("name") or "").strip()
        return {
            "id": int(r["id"]),
            "name": full,
            "fullName": full,
            "email": r.get("email") or "",
            "login": r.get("login") or "",
            "subject": r.get("subject") or "",
            "notes": r.get("notes") or "",
            "createdAt": _to_iso_str(r.get("created_at")) or _now_iso(),
        }

    async def get_teachers(self) -> List[Dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM teachers ORDER BY COALESCE(full_name, name) ASC",
            "SELECT * FROM teachers ORDER BY COALESCE(full_name, name) ASC",
        )
        return [self._row_to_teacher(r) for r in rows]

    async def ensure_teacher_group(
        self,
        teacher_name: str,
        group_name: str,
        subject: str = "",
        teacher_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        clean_group = (group_name or "").strip()
        if not clean_group or clean_group in ("—", "-"):
            return None
        t_rec = None
        if teacher_id is not None:
            t_row = await self._fetchone(
                "SELECT * FROM teachers WHERE id = $1 LIMIT 1",
                "SELECT * FROM teachers WHERE id = ? LIMIT 1",
                (teacher_id,),
            )
            if t_row:
                t_rec = self._row_to_teacher(t_row)
        if t_rec is None and teacher_name and teacher_name.strip():
            t_rec = await self.ensure_teacher(teacher_name.strip(), subject=subject)
        if t_rec is None:
            return None

        tid = int(t_rec["id"])
        clean_subj = (subject or t_rec.get("subject") or "").strip()

        existing = await self._fetchone(
            "SELECT * FROM teacher_groups WHERE teacher_id = $1 AND LOWER(group_name) = LOWER($2) LIMIT 1",
            "SELECT * FROM teacher_groups WHERE teacher_id = ? AND LOWER(group_name) = LOWER(?) LIMIT 1",
            (tid, clean_group),
        )
        if existing:
            return self._row_to_group(existing, t_rec["fullName"])

        await self._execute(
            """
            INSERT INTO teacher_groups (teacher_id, group_name, subject)
            VALUES ($1, $2, NULLIF($3, ''))
            ON CONFLICT (teacher_id, group_name) DO NOTHING
            """,
            """
            INSERT OR IGNORE INTO teacher_groups (teacher_id, group_name, subject)
            VALUES (?, ?, NULLIF(?, ''))
            """,
            (tid, clean_group, clean_subj),
        )
        row = await self._fetchone(
            "SELECT * FROM teacher_groups WHERE teacher_id = $1 AND LOWER(group_name) = LOWER($2) LIMIT 1",
            "SELECT * FROM teacher_groups WHERE teacher_id = ? AND LOWER(group_name) = LOWER(?) LIMIT 1",
            (tid, clean_group),
        )
        await self.create_teachers_backup()
        return self._row_to_group(row, t_rec["fullName"]) if row else None

    def _row_to_group(self, r: Dict[str, Any], teacher_name: str = "") -> Dict[str, Any]:
        return {
            "id": int(r["id"]),
            "teacherId": int(r["teacher_id"]) if r.get("teacher_id") is not None else None,
            "teacherName": teacher_name or r.get("teacher_name") or "",
            "groupName": r.get("group_name") or "",
            "subject": r.get("subject") or "",
            "createdAt": _to_iso_str(r.get("created_at")) or _now_iso(),
        }

    async def get_teacher_groups(self, teacher_id: Optional[int] = None) -> List[Dict[str, Any]]:
        if teacher_id is not None:
            rows = await self._fetchall(
                """
                SELECT g.*, COALESCE(t.full_name, t.name, '') AS teacher_name
                FROM teacher_groups g
                LEFT JOIN teachers t ON t.id = g.teacher_id
                WHERE g.teacher_id = $1
                ORDER BY g.group_name ASC
                """,
                """
                SELECT g.*, COALESCE(t.full_name, t.name, '') AS teacher_name
                FROM teacher_groups g
                LEFT JOIN teachers t ON t.id = g.teacher_id
                WHERE g.teacher_id = ?
                ORDER BY g.group_name ASC
                """,
                (teacher_id,),
            )
        else:
            rows = await self._fetchall(
                """
                SELECT g.*, COALESCE(t.full_name, t.name, '') AS teacher_name
                FROM teacher_groups g
                LEFT JOIN teachers t ON t.id = g.teacher_id
                ORDER BY teacher_name ASC, g.group_name ASC
                """,
                """
                SELECT g.*, COALESCE(t.full_name, t.name, '') AS teacher_name
                FROM teacher_groups g
                LEFT JOIN teachers t ON t.id = g.teacher_id
                ORDER BY teacher_name ASC, g.group_name ASC
                """,
            )
        return [self._row_to_group(r) for r in rows]

    async def create_teachers_backup(self) -> None:
        teachers = await self.get_teachers()
        groups = await self.get_teacher_groups()
        self._atomic_write_text(self.data_dir / "teachers_backup.json", json.dumps(teachers, ensure_ascii=False, indent=2))
        self._atomic_write_text(self.data_dir / "teacher_groups_backup.json", json.dumps(groups, ensure_ascii=False, indent=2))

    # ------------------------------------------------------------------
    # Задачи ИИ-проверки (lecture_tasks)
    # ------------------------------------------------------------------
    def _row_to_task(self, r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": r["id"],
            "lessonId": r.get("lesson_id") or None,
            "lectureUrl": r.get("lecture_url") or "",
            "teacherName": r.get("teacher_name") or "",
            "subject": r.get("subject") or "",
            "groupName": r.get("group_name") or "",
            "date": r.get("date") or "",
            "totalScore": int(r["total_score"]) if r.get("total_score") is not None else None,
            "status": r.get("status") or "pending",
            "progressPct": int(r.get("progress_pct") or 0),
            "curatorEmail": r.get("curator_email") or "",
            "criticalViolations": _safe_json_parse(r.get("critical_violations"), []),
            "positiveHighlights": _safe_json_parse(r.get("positive_highlights"), []),
            "recommendations": _safe_json_parse(r.get("recommendations"), []),
            "criteria": _safe_json_parse(r.get("criteria_data"), []),
            "talkMetadata": _safe_json_parse(r.get("talk_metadata"), None),
            "isCorrupted": bool(r.get("is_corrupted")),
            "rawBrokenResponse": r.get("raw_broken_response") or None,
            "errorMessage": r.get("error_message") or None,
            "applicableCount": int(r["applicable_count"]) if r.get("applicable_count") is not None else None,
            "earnedPoints": int(r["earned_points"]) if r.get("earned_points") is not None else None,
            "maxPoints": int(r["max_points"]) if r.get("max_points") is not None else None,
            "aiModel": r.get("ai_model") or None,
            "tokenUsage": _safe_json_parse(r.get("token_usage_json"), None),
            "framesUploaded": int(r["frames_uploaded"]) if r.get("frames_uploaded") is not None else None,
            "framesPlanned": int(r["frames_planned"]) if r.get("frames_planned") is not None else None,
            "modelAttempts": _safe_json_parse(r.get("model_attempts_json"), None),
            "additionalInfo": r.get("additional_info") or "",
            "createdAt": _to_iso_str(r.get("created_at")) or _now_iso(),
        }

    async def get_lecture_tasks(self) -> List[Dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM lecture_tasks ORDER BY created_at DESC",
            "SELECT * FROM lecture_tasks ORDER BY created_at DESC",
        )
        out = [self._row_to_task(r) for r in rows]
        for t in out:
            self._in_memory_tasks[t["id"]] = t
        return out

    async def get_lecture_task_by_id(self, task_id: str) -> Optional[Dict[str, Any]]:
        row = await self._fetchone(
            "SELECT * FROM lecture_tasks WHERE id = $1 LIMIT 1",
            "SELECT * FROM lecture_tasks WHERE id = ? LIMIT 1",
            (task_id,),
        )
        if row:
            task = self._row_to_task(row)
            self._in_memory_tasks[task["id"]] = task
            return task
        return self._in_memory_tasks.get(task_id)

    async def get_blocking_lecture_task_by_url(self, lecture_url: str) -> Optional[Dict[str, Any]]:
        norm = normalize_url_key(lecture_url)
        if not norm:
            return None
        tasks = await self.get_lecture_tasks()
        active_or_done = {"pending", "downloading", "extracting", "uploading", "analyzing", "completed"}
        for t in tasks:
            if normalize_url_key(t.get("lectureUrl", "")) == norm and t.get("status") in active_or_done and not t.get("isCorrupted"):
                return t
        return None

    async def get_pending_lecture_tasks_fifo(self) -> List[Dict[str, Any]]:
        tasks = await self.get_lecture_tasks()
        pending = [t for t in tasks if t.get("status") == "pending"]
        pending.sort(key=lambda x: (str(x.get("createdAt") or ""), str(x.get("id") or "")))
        return pending

    async def insert_lecture_task(self, task: Dict[str, Any], sync_backup: bool = True) -> bool:
        self._in_memory_tasks[task["id"]] = task
        params = (
            task["id"],
            task.get("lessonId"),
            task["lectureUrl"],
            task["teacherName"],
            task.get("subject") or "",
            task.get("groupName") or "",
            task.get("date") or "",
            task.get("totalScore"),
            task.get("status") or "pending",
            int(task.get("progressPct") or 0),
            task.get("curatorEmail") or "",
            json.dumps(task.get("criticalViolations") or [], ensure_ascii=False),
            json.dumps(task.get("positiveHighlights") or [], ensure_ascii=False),
            json.dumps(task.get("recommendations") or [], ensure_ascii=False),
            json.dumps(task.get("criteria") or [], ensure_ascii=False),
            json.dumps(task.get("talkMetadata"), ensure_ascii=False) if task.get("talkMetadata") is not None else None,
            bool(task.get("isCorrupted")),
            task.get("rawBrokenResponse"),
            task.get("errorMessage"),
            task.get("applicableCount"),
            task.get("earnedPoints"),
            task.get("maxPoints"),
            task.get("aiModel"),
            json.dumps(task.get("tokenUsage"), ensure_ascii=False) if task.get("tokenUsage") is not None else None,
            task.get("framesUploaded"),
            task.get("framesPlanned"),
            json.dumps(task.get("modelAttempts"), ensure_ascii=False) if task.get("modelAttempts") is not None else None,
            task.get("additionalInfo") or "",
            task.get("createdAt") or _now_iso(),
        )
        pg_sql = """
            INSERT INTO lecture_tasks (
              id, lesson_id, lecture_url, teacher_name, subject, group_name, date,
              total_score, status, progress_pct, curator_email,
              critical_violations, positive_highlights, recommendations, criteria_data,
              talk_metadata, is_corrupted, raw_broken_response, error_message,
              applicable_count, earned_points, max_points,
              ai_model, token_usage_json, frames_uploaded, frames_planned, model_attempts_json,
              additional_info, created_at
            ) VALUES (
              $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25,$26,$27,$28,$29
            ) ON CONFLICT (id) DO NOTHING
        """
        sq_params = params[:16] + (1 if params[16] else 0,) + params[17:]
        sq_sql = """
            INSERT OR IGNORE INTO lecture_tasks (
              id, lesson_id, lecture_url, teacher_name, subject, group_name, date,
              total_score, status, progress_pct, curator_email,
              critical_violations, positive_highlights, recommendations, criteria_data,
              talk_metadata, is_corrupted, raw_broken_response, error_message,
              applicable_count, earned_points, max_points,
              ai_model, token_usage_json, frames_uploaded, frames_planned, model_attempts_json,
              additional_info, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """
        if self.is_postgres and self.pg_pool is not None:
            # Convert ISO string for PG TIMESTAMPTZ
            dt_val = datetime.fromisoformat(str(params[-1]).replace("Z", "+00:00"))
            await self._execute(pg_sql, sq_sql, params[:-1] + (dt_val,))
        else:
            await self._execute(pg_sql, sq_sql, sq_params)

        if task.get("lessonId"):
            await self._execute(
                "UPDATE lessons SET latest_task_id = $1, updated_at = $2 WHERE id = $3",
                "UPDATE lessons SET latest_task_id = ?, updated_at = ? WHERE id = ?",
                (task["id"], _now_iso(), task["lessonId"]),
            )
            await self.create_lessons_backup()

        if sync_backup:
            await self.create_lecture_tasks_backup()
        return True

    async def update_lecture_task_progress(
        self,
        task_id: str,
        status: str,
        progress_pct: int,
        total_score: Optional[int] = None,
        positive_highlights: Optional[List[str]] = None,
        recommendations: Optional[List[str]] = None,
        criteria: Optional[List[Any]] = None,
        critical_violations: Optional[List[str]] = None,
        talk_metadata: Optional[Dict[str, Any]] = None,
        is_corrupted: Optional[bool] = None,
        raw_broken_response: Optional[str] = None,
        teacher_name: Optional[str] = None,
        subject: Optional[str] = None,
        extras: Optional[Dict[str, Any]] = None,
    ) -> None:
        extras = extras or {}
        existing = await self.get_lecture_task_by_id(task_id)
        if existing:
            existing["status"] = status
            existing["progressPct"] = progress_pct
            if total_score is not None or status == "failed":
                existing["totalScore"] = total_score
            if positive_highlights is not None:
                existing["positiveHighlights"] = positive_highlights
            if recommendations is not None:
                existing["recommendations"] = recommendations
            if criteria is not None:
                existing["criteria"] = criteria
            if critical_violations is not None:
                existing["criticalViolations"] = critical_violations
            if talk_metadata is not None:
                existing["talkMetadata"] = talk_metadata
            if is_corrupted is not None:
                existing["isCorrupted"] = is_corrupted
            if raw_broken_response is not None:
                existing["rawBrokenResponse"] = raw_broken_response
            if teacher_name:
                existing["teacherName"] = teacher_name
            if subject:
                existing["subject"] = subject
            for k in ("errorMessage", "applicableCount", "earnedPoints", "maxPoints", "aiModel", "tokenUsage", "framesUploaded", "framesPlanned", "modelAttempts"):
                if k in extras:
                    existing[k] = extras[k]
            self._in_memory_tasks[task_id] = existing

        # Динамический UPDATE
        sets_pg: List[str] = ["status = $1", "progress_pct = $2"]
        sets_sq: List[str] = ["status = ?", "progress_pct = ?"]
        vals_pg: List[Any] = [status, int(progress_pct)]
        vals_sq: List[Any] = [status, int(progress_pct)]

        def add_col(col: str, val_pg: Any, val_sq: Any = None) -> None:
            if val_sq is None:
                val_sq = val_pg
            idx = len(vals_pg) + 1
            sets_pg.append(f"{col} = ${idx}")
            sets_sq.append(f"{col} = ?")
            vals_pg.append(val_pg)
            vals_sq.append(val_sq)

        if total_score is not None or status == "failed":
            add_col("total_score", total_score)
        if positive_highlights is not None:
            s = json.dumps(positive_highlights, ensure_ascii=False)
            add_col("positive_highlights", s)
        if recommendations is not None:
            s = json.dumps(recommendations, ensure_ascii=False)
            add_col("recommendations", s)
        if criteria is not None:
            s = json.dumps(criteria, ensure_ascii=False)
            add_col("criteria_data", s)
        if critical_violations is not None:
            s = json.dumps(critical_violations, ensure_ascii=False)
            add_col("critical_violations", s)
        if talk_metadata is not None:
            s = json.dumps(talk_metadata, ensure_ascii=False)
            add_col("talk_metadata", s)
        if is_corrupted is not None:
            add_col("is_corrupted", bool(is_corrupted), 1 if is_corrupted else 0)
        if raw_broken_response is not None:
            add_col("raw_broken_response", raw_broken_response)
        if teacher_name:
            add_col("teacher_name", teacher_name)
        if subject:
            add_col("subject", subject)
        if "errorMessage" in extras:
            add_col("error_message", extras["errorMessage"])
        if "applicableCount" in extras:
            add_col("applicable_count", extras["applicableCount"])
        if "earnedPoints" in extras:
            add_col("earned_points", extras["earnedPoints"])
        if "maxPoints" in extras:
            add_col("max_points", extras["maxPoints"])
        if "aiModel" in extras:
            add_col("ai_model", extras["aiModel"])
        if "tokenUsage" in extras:
            tu = extras["tokenUsage"]
            add_col("token_usage_json", json.dumps(tu, ensure_ascii=False) if tu is not None else None)
        if "framesUploaded" in extras:
            add_col("frames_uploaded", extras["framesUploaded"])
        if "framesPlanned" in extras:
            add_col("frames_planned", extras["framesPlanned"])
        if "modelAttempts" in extras:
            ma = extras["modelAttempts"]
            add_col("model_attempts_json", json.dumps(ma, ensure_ascii=False) if ma is not None else None)

        pg_idx = len(vals_pg) + 1
        vals_pg.append(task_id)
        vals_sq.append(task_id)
        await self._execute(
            f"UPDATE lecture_tasks SET {', '.join(sets_pg)} WHERE id = ${pg_idx}",
            f"UPDATE lecture_tasks SET {', '.join(sets_sq)} WHERE id = ?",
            tuple(vals_pg if self.is_postgres else vals_sq),
        )

    async def requeue_lecture_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        task = await self.get_lecture_task_by_id(task_id)
        if not task:
            return None
        await self.update_lecture_task_progress(
            task_id,
            "pending",
            0,
            total_score=None,
            positive_highlights=[],
            recommendations=[],
            criteria=[],
            critical_violations=[],
            is_corrupted=False,
            raw_broken_response="",
            extras={
                "errorMessage": None,
                "applicableCount": None,
                "earnedPoints": None,
                "maxPoints": None,
                "aiModel": None,
                "tokenUsage": None,
                "framesUploaded": None,
                "framesPlanned": None,
                "modelAttempts": None,
            },
        )
        await self.create_lecture_tasks_backup()
        return await self.get_lecture_task_by_id(task_id)

    async def reset_interrupted_tasks_and_archives(self) -> int:
        active_task_statuses = ("downloading", "extracting", "uploading", "analyzing")
        tasks = await self.get_lecture_tasks()
        reset_count = 0
        for t in tasks:
            if t.get("status") in active_task_statuses:
                await self.update_lecture_task_progress(
                    t["id"],
                    "pending",
                    0,
                    extras={"errorMessage": None},
                )
                reset_count += 1

        # Сброс незавершенных выгрузок в yandex_disk_transfers и lessons
        await self._execute(
            "UPDATE yandex_disk_transfers SET status = 'pending', progress_pct = 0, updated_at = $1 WHERE status IN ('downloading', 'uploading', 'publishing')",
            "UPDATE yandex_disk_transfers SET status = 'pending', progress_pct = 0, updated_at = ? WHERE status IN ('downloading', 'uploading', 'publishing')",
            (_now_iso(),),
        )
        await self._execute(
            "UPDATE lessons SET archive_status = 'pending', archive_progress_pct = 0, updated_at = $1 WHERE archive_status IN ('downloading', 'uploading', 'publishing')",
            "UPDATE lessons SET archive_status = 'pending', archive_progress_pct = 0, updated_at = ? WHERE archive_status IN ('downloading', 'uploading', 'publishing')",
            (_now_iso(),),
        )
        if reset_count > 0:
            await self.create_lecture_tasks_backup()
        return reset_count

    async def create_lecture_tasks_backup(self) -> int:
        with self._backup_lock:
            tasks = await self.get_lecture_tasks()
            if not tasks and self._in_memory_tasks:
                tasks = list(self._in_memory_tasks.values())
            if not tasks:
                return 0
            recent = tasks[:2000]
            txt = json.dumps(recent, ensure_ascii=False, indent=2)
            self._atomic_write_text(self.data_dir / "lecture_tasks_backup.json", txt)
            self._atomic_write_text(self.data_dir / "lecture_tasks.json", txt)
            return len(recent)

    async def hydrate_lecture_tasks_from_backup(self) -> int:
        items: List[Dict[str, Any]] = []
        for cand in (self.data_dir / "lecture_tasks_backup.json", self.data_dir / "lecture_tasks.json"):
            if cand.exists():
                try:
                    parsed = json.loads(cand.read_text(encoding="utf-8"))
                    if isinstance(parsed, list) and parsed:
                        items = parsed
                        break
                except Exception:
                    pass
        if not items:
            return 0
        existing = {t["id"]: t for t in await self.get_lecture_tasks()}
        restored = 0
        for item in items:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            cur = existing.get(item["id"])
            if cur and cur.get("status") in ("completed", "failed"):
                continue
            await self.insert_lecture_task(item, sync_backup=False)
            if item.get("teacherName"):
                await self.ensure_teacher(item["teacherName"], item.get("subject") or "")
            if item.get("teacherName") and item.get("groupName"):
                await self.ensure_teacher_group(item["teacherName"], item["groupName"], item.get("subject") or "")
            restored += 1
        return restored

    # ------------------------------------------------------------------
    # Записи Контур.Толк (ktalk_recordings)
    # ------------------------------------------------------------------
    def _row_to_ktalk(self, r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "recordingKey": r["recording_key"],
            "lectureUrl": r.get("lecture_url") or "",
            "title": r.get("title") or "Онлайн-встреча КТалк",
            "createdDate": r.get("created_date") or "",
            "duration": r.get("duration") or "",
            "authorName": r.get("author_name") or "",
            "authorLogin": r.get("author_login") or "",
            "authorEmail": r.get("author_email") or "",
            "roomName": r.get("room_name") or "",
            "resolutions": _safe_json_parse(r.get("resolutions_json"), []),
            "hasTranscript": bool(r.get("has_transcript")),
            "hasSummary": bool(r.get("has_summary")),
            "status": r.get("status") or "new",
            "hiddenBy": r.get("hidden_by") or None,
            "hiddenAt": r.get("hidden_at") or None,
            "syncedAt": r.get("synced_at") or "",
            "rawMetadata": _safe_json_parse(r.get("raw_metadata_json"), None),
        }

    async def get_all_ktalk_recordings(self) -> List[Dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM ktalk_recordings ORDER BY created_date DESC",
            "SELECT * FROM ktalk_recordings ORDER BY created_date DESC",
        )
        return [self._row_to_ktalk(r) for r in rows]

    async def _save_ktalk_backup(self) -> None:
        all_recs = await self.get_all_ktalk_recordings()
        self._atomic_write_text(
            self.data_dir / "ktalk_recordings.json",
            json.dumps(all_recs, ensure_ascii=False, indent=2),
        )

    async def hydrate_ktalk_recordings_from_backup(self) -> int:
        p = self.data_dir / "ktalk_recordings.json"
        if not p.exists():
            return 0
        try:
            items = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return 0
        if not isinstance(items, list):
            return 0
        existing_keys = {r["recordingKey"] for r in await self.get_all_ktalk_recordings()}
        restored = 0
        for item in items:
            if not isinstance(item, dict) or not item.get("recordingKey"):
                continue
            if item["recordingKey"] in existing_keys:
                continue
            await self.persist_ktalk_recording(item)
            restored += 1
        return restored

    async def persist_ktalk_recording(self, rec: Dict[str, Any]) -> None:
        res_json = json.dumps(rec.get("resolutions") if isinstance(rec.get("resolutions"), list) else [], ensure_ascii=False)
        raw_meta = json.dumps(rec.get("rawMetadata"), ensure_ascii=False) if rec.get("rawMetadata") is not None else None
        params = (
            rec["recordingKey"],
            rec["lectureUrl"],
            rec.get("title") or "",
            rec.get("createdDate") or "",
            rec.get("duration") or "",
            rec.get("authorName") or "",
            rec.get("authorLogin") or "",
            rec.get("authorEmail") or "",
            rec.get("roomName") or "",
            res_json,
            bool(rec.get("hasTranscript")),
            bool(rec.get("hasSummary")),
            rec.get("status") or "new",
            rec.get("hiddenBy"),
            rec.get("hiddenAt"),
            rec.get("syncedAt") or _now_iso(),
            raw_meta,
        )
        pg_sql = """
            INSERT INTO ktalk_recordings (
              recording_key, lecture_url, title, created_date, duration,
              author_name, author_login, author_email, room_name, resolutions_json,
              has_transcript, has_summary, status, hidden_by, hidden_at, synced_at, raw_metadata_json
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17)
            ON CONFLICT (recording_key) DO UPDATE SET
              lecture_url = $2, title = $3, created_date = $4, duration = $5,
              author_name = $6, author_login = $7, author_email = $8, room_name = $9,
              resolutions_json = $10, has_transcript = $11, has_summary = $12,
              status = $13, hidden_by = $14, hidden_at = $15, synced_at = $16,
              raw_metadata_json = COALESCE($17, ktalk_recordings.raw_metadata_json)
        """
        sq_params = params[:10] + (1 if params[10] else 0, 1 if params[11] else 0) + params[12:]
        sq_sql = """
            INSERT INTO ktalk_recordings (
              recording_key, lecture_url, title, created_date, duration,
              author_name, author_login, author_email, room_name, resolutions_json,
              has_transcript, has_summary, status, hidden_by, hidden_at, synced_at, raw_metadata_json
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT (recording_key) DO UPDATE SET
              lecture_url = excluded.lecture_url, title = excluded.title, created_date = excluded.created_date,
              duration = excluded.duration, author_name = excluded.author_name, author_login = excluded.author_login,
              author_email = excluded.author_email, room_name = excluded.room_name,
              resolutions_json = excluded.resolutions_json, has_transcript = excluded.has_transcript,
              has_summary = excluded.has_summary, status = excluded.status, hidden_by = excluded.hidden_by,
              hidden_at = excluded.hidden_at, synced_at = excluded.synced_at,
              raw_metadata_json = COALESCE(excluded.raw_metadata_json, ktalk_recordings.raw_metadata_json)
        """
        await self._execute(pg_sql, sq_sql, params if self.is_postgres else sq_params)

    async def upsert_ktalk_recordings(self, incoming: List[Dict[str, Any]]) -> Dict[str, int]:
        existing = {r["recordingKey"]: r for r in await self.get_all_ktalk_recordings()}
        added = 0
        updated = 0
        for item in incoming:
            key = item.get("recordingKey")
            if not key:
                continue
            cur = existing.get(key)
            if cur:
                merged = {
                    **cur,
                    "lectureUrl": item.get("lectureUrl") or cur["lectureUrl"],
                    "title": item.get("title") or cur["title"],
                    "createdDate": item.get("createdDate") or cur["createdDate"],
                    "duration": item.get("duration") or cur["duration"],
                    "authorName": item.get("authorName") or cur["authorName"],
                    "authorLogin": item.get("authorLogin") or cur["authorLogin"],
                    "authorEmail": item.get("authorEmail") or cur["authorEmail"],
                    "roomName": item.get("roomName") or cur["roomName"],
                    "resolutions": item.get("resolutions") or cur["resolutions"],
                    "hasTranscript": item.get("hasTranscript") if item.get("hasTranscript") is not None else cur["hasTranscript"],
                    "hasSummary": item.get("hasSummary") if item.get("hasSummary") is not None else cur["hasSummary"],
                    "syncedAt": item.get("syncedAt") or _now_iso(),
                    "rawMetadata": item.get("rawMetadata") or cur.get("rawMetadata"),
                    "status": cur["status"],
                    "hiddenBy": cur.get("hiddenBy"),
                    "hiddenAt": cur.get("hiddenAt"),
                }
                await self.persist_ktalk_recording(merged)
                updated += 1
            else:
                new_rec = {**item, "status": "new", "hiddenBy": None, "hiddenAt": None}
                await self.persist_ktalk_recording(new_rec)
                added += 1

            # Обеспечиваем автоматическое создание / обновление карточки занятия в lessons
            await self.ensure_lesson_from_ktalk_recording(item)

        await self._save_ktalk_backup()
        await self.create_lessons_backup()
        return {"addedCount": added, "updatedCount": updated}

    async def get_unreviewed_ktalk_recordings(self) -> List[Dict[str, Any]]:
        all_recs = await self.get_all_ktalk_recordings()
        all_tasks = await self.get_lecture_tasks()
        sub_urls = {normalize_url_key(t.get("lectureUrl", "")) for t in all_tasks if t.get("lectureUrl")}
        sub_keys = set()
        for t in all_tasks:
            k = extract_ktalk_recording_key_from_url(t.get("lectureUrl", ""))
            if k:
                sub_keys.add(k.lower())
            tm = t.get("talkMetadata") or {}
            if isinstance(tm, dict) and tm.get("recordingKey"):
                sub_keys.add(str(tm["recordingKey"]).strip().lower())

        out: List[Dict[str, Any]] = []
        changed = False
        for rec in all_recs:
            if rec.get("status") != "new":
                continue
            rk = rec["recordingKey"].lower()
            nu = normalize_url_key(rec.get("lectureUrl", ""))
            if rk in sub_keys or (nu and nu in sub_urls):
                rec["status"] = "submitted"
                await self.persist_ktalk_recording(rec)
                changed = True
                continue
            out.append(rec)
        if changed:
            await self._save_ktalk_backup()
        return out

    async def get_hidden_ktalk_recordings(self) -> List[Dict[str, Any]]:
        return [r for r in await self.get_all_ktalk_recordings() if r.get("status") == "hidden"]

    async def mark_ktalk_recording_status(
        self,
        recording_key: str,
        status: str,
        actor_email: Optional[str] = None,
    ) -> bool:
        all_recs = await self.get_all_ktalk_recordings()
        target = next((r for r in all_recs if r["recordingKey"].lower() == recording_key.lower()), None)
        if not target:
            return False
        target["status"] = status
        if status == "hidden":
            target["hiddenBy"] = actor_email
            target["hiddenAt"] = _now_iso()
        elif status == "new":
            target["hiddenBy"] = None
            target["hiddenAt"] = None
        await self.persist_ktalk_recording(target)
        await self._save_ktalk_backup()

        # Двусторонняя синхронизация с карточкой lessons
        if status == "hidden":
            await self._execute(
                "UPDATE lessons SET is_hidden = TRUE, hidden_by = $1, hidden_at = $2, updated_at = $3 WHERE LOWER(recording_key) = LOWER($4)",
                "UPDATE lessons SET is_hidden = 1, hidden_by = ?, hidden_at = ?, updated_at = ? WHERE LOWER(recording_key) = LOWER(?)",
                (actor_email or "", target["hiddenAt"], target["hiddenAt"], target["recordingKey"]),
            )
            await self.create_lessons_backup()
        elif status == "new":
            await self._execute(
                "UPDATE lessons SET is_hidden = FALSE, hidden_by = NULL, hidden_at = NULL, updated_at = $1 WHERE LOWER(recording_key) = LOWER($2)",
                "UPDATE lessons SET is_hidden = 0, hidden_by = NULL, hidden_at = NULL, updated_at = ? WHERE LOWER(recording_key) = LOWER(?)",
                (_now_iso(), target["recordingKey"]),
            )
            await self.create_lessons_backup()
        return True

    async def mark_ktalk_recording_submitted_by_url(self, lecture_url: str) -> None:
        if not lecture_url:
            return
        norm = normalize_url_key(lecture_url)
        key = (extract_ktalk_recording_key_from_url(lecture_url) or "").lower()
        changed = False
        for rec in await self.get_all_ktalk_recordings():
            if rec.get("status") != "new":
                continue
            if (key and rec["recordingKey"].lower() == key) or (norm and normalize_url_key(rec["lectureUrl"]) == norm):
                rec["status"] = "submitted"
                await self.persist_ktalk_recording(rec)
                changed = True
        if changed:
            await self._save_ktalk_backup()

    # ------------------------------------------------------------------
    # Трансферы Яндекс.Диска (yandex_disk_transfers)
    # ------------------------------------------------------------------
    def _row_to_transfer(self, r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": r["id"],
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
            "publicUrl": r.get("public_url") or None,
            "publicKey": r.get("public_key") or None,
            "resourceId": r.get("resource_id") or None,
            "status": r.get("status") or "pending",
            "onYandexDisk": bool(r.get("status") == "completed" and r.get("public_url")),
            "progressPct": int(r.get("progress_pct") or 0),
            "fileSizeBytes": int(r["file_size_bytes"]) if r.get("file_size_bytes") is not None else None,
            "errorMessage": r.get("error_message") or None,
            "initiatorEmail": r.get("initiator_email") or "",
            "rawMetadata": _safe_json_parse(r.get("raw_metadata_json"), None),
            "createdAt": r.get("created_at") or "",
            "updatedAt": r.get("updated_at") or "",
            "completedAt": r.get("completed_at") or None,
        }

    async def get_all_yandex_disk_transfers(self) -> List[Dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM yandex_disk_transfers ORDER BY created_at DESC, id DESC",
            "SELECT * FROM yandex_disk_transfers ORDER BY created_at DESC, id DESC",
        )
        return [self._row_to_transfer(r) for r in rows]

    async def get_yandex_disk_transfer_by_id(self, transfer_id: str) -> Optional[Dict[str, Any]]:
        row = await self._fetchone(
            "SELECT * FROM yandex_disk_transfers WHERE id = $1 LIMIT 1",
            "SELECT * FROM yandex_disk_transfers WHERE id = ? LIMIT 1",
            (transfer_id,),
        )
        return self._row_to_transfer(row) if row else None

    async def upsert_yandex_disk_transfer(self, item: Dict[str, Any], sync_backup: bool = True) -> None:
        raw_meta = json.dumps(item.get("rawMetadata"), ensure_ascii=False) if item.get("rawMetadata") is not None else None
        now = _now_iso()
        params = (
            item["id"],
            item.get("recordingKey"),
            item["sourceUrl"],
            item.get("meetingTitle") or "",
            item.get("meetingDescription") or "",
            item.get("meetingDate") or "",
            item.get("duration") or "",
            item.get("authorName") or "",
            item.get("authorLogin") or "",
            item.get("authorEmail") or "",
            item.get("roomName") or "",
            item["fileName"],
            item["diskFolder"],
            item["diskPath"],
            item.get("publicUrl"),
            item.get("publicKey"),
            item.get("resourceId"),
            item.get("status") or "pending",
            int(item.get("progressPct") or 0),
            item.get("fileSizeBytes"),
            item.get("errorMessage"),
            item.get("initiatorEmail") or "system",
            raw_meta,
            item.get("createdAt") or now,
            item.get("updatedAt") or now,
            item.get("completedAt"),
        )
        pg_sql = """
            INSERT INTO yandex_disk_transfers (
              id, recording_key, source_url, meeting_title, meeting_description,
              meeting_date, duration, author_name, author_login, author_email,
              room_name, file_name, disk_folder, disk_path, public_url,
              public_key, resource_id, status, progress_pct, file_size_bytes,
              error_message, initiator_email, raw_metadata_json,
              created_at, updated_at, completed_at
            ) VALUES (
              $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25,$26
            )
            ON CONFLICT (id) DO UPDATE SET
              recording_key=$2, source_url=$3, meeting_title=$4, meeting_description=$5,
              meeting_date=$6, duration=$7, author_name=$8, author_login=$9, author_email=$10,
              room_name=$11, file_name=$12, disk_folder=$13, disk_path=$14, public_url=$15,
              public_key=$16, resource_id=$17, status=$18, progress_pct=$19, file_size_bytes=$20,
              error_message=$21, initiator_email=$22, raw_metadata_json=$23,
              updated_at=$25, completed_at=$26
        """
        sq_sql = """
            INSERT INTO yandex_disk_transfers (
              id, recording_key, source_url, meeting_title, meeting_description,
              meeting_date, duration, author_name, author_login, author_email,
              room_name, file_name, disk_folder, disk_path, public_url,
              public_key, resource_id, status, progress_pct, file_size_bytes,
              error_message, initiator_email, raw_metadata_json,
              created_at, updated_at, completed_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT (id) DO UPDATE SET
              recording_key=excluded.recording_key, source_url=excluded.source_url,
              meeting_title=excluded.meeting_title, meeting_description=excluded.meeting_description,
              meeting_date=excluded.meeting_date, duration=excluded.duration,
              author_name=excluded.author_name, author_login=excluded.author_login,
              author_email=excluded.author_email, room_name=excluded.room_name,
              file_name=excluded.file_name, disk_folder=excluded.disk_folder, disk_path=excluded.disk_path,
              public_url=excluded.public_url, public_key=excluded.public_key, resource_id=excluded.resource_id,
              status=excluded.status, progress_pct=excluded.progress_pct, file_size_bytes=excluded.file_size_bytes,
              error_message=excluded.error_message, initiator_email=excluded.initiator_email,
              raw_metadata_json=excluded.raw_metadata_json, updated_at=excluded.updated_at,
              completed_at=excluded.completed_at
        """
        await self._execute(pg_sql, sq_sql, params)
        if sync_backup:
            await self.create_yandex_disk_transfers_backup()

    async def create_yandex_disk_transfers_backup(self) -> int:
        rows = await self.get_all_yandex_disk_transfers()
        if not rows:
            return 0
        txt = json.dumps(rows, ensure_ascii=False, indent=2)
        self._atomic_write_text(self.data_dir / "yandex_disk_transfers_backup.json", txt)
        self._atomic_write_text(self.data_dir / "yandex_disk_transfers.json", txt)
        return len(rows)

    async def hydrate_yandex_disk_transfers_from_backup(self) -> int:
        items: List[Dict[str, Any]] = []
        for cand in (self.data_dir / "yandex_disk_transfers_backup.json", self.data_dir / "yandex_disk_transfers.json"):
            if cand.exists():
                try:
                    parsed = json.loads(cand.read_text(encoding="utf-8"))
                    if isinstance(parsed, list) and parsed:
                        items = parsed
                        break
                except Exception:
                    pass
        if not items:
            return 0
        existing = {x["id"]: x for x in await self.get_all_yandex_disk_transfers()}
        restored = 0
        for item in items:
            if not isinstance(item, dict) or not item.get("id") or not item.get("sourceUrl"):
                continue
            cur = existing.get(item["id"])
            if cur and cur.get("status") == "completed" and cur.get("publicUrl"):
                continue
            status = item.get("status") or "pending"
            if status in ("downloading", "uploading", "publishing"):
                item = {**item, "status": "pending", "progressPct": 0}
            await self.upsert_yandex_disk_transfer(item, sync_backup=False)
            restored += 1
        return restored

    # ------------------------------------------------------------------
    # Карточки занятий (lessons) — центральная сущность платформы кураторов
    # ------------------------------------------------------------------
    def _row_to_lesson(self, r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": r["id"],
            "sourceType": r.get("source_type") or "ktalk",
            "recordingKey": r.get("recording_key") or None,
            "ktalkUrl": r.get("ktalk_url") or None,
            "title": r.get("title") or "Учебное занятие",
            "description": r.get("description") or "",
            "lessonDate": r.get("lesson_date") or "",
            "duration": r.get("duration") or "",
            "teacherId": int(r["teacher_id"]) if r.get("teacher_id") is not None else None,
            "teacherName": r.get("teacher_name") or "",
            "groupId": int(r["group_id"]) if r.get("group_id") is not None else None,
            "groupName": r.get("group_name") or "",
            "subject": r.get("subject") or "",
            "organizerName": r.get("organizer_name") or "",
            "organizerLogin": r.get("organizer_login") or "",
            "organizerEmail": r.get("organizer_email") or "",
            "roomName": r.get("room_name") or "",
            "yandexDiskFolderPath": r.get("yandex_disk_folder_path") or "",
            "yandexFolderUrl": r.get("yandex_folder_url") or None,
            "yandexPublicKey": r.get("yandex_public_key") or None,
            "yandexResourceId": r.get("yandex_resource_id") or None,
            "yandexVideoFile": r.get("yandex_video_file") or None,
            "yandexTranscriptFile": r.get("yandex_transcript_file") or None,
            "hasVideo": bool(r.get("has_video")),
            "hasTranscript": bool(r.get("has_transcript")),
            "archiveStatus": r.get("archive_status") or "pending",
            "archiveProgressPct": int(r.get("archive_progress_pct") or 0),
            "archiveError": r.get("archive_error") or None,
            "routingStatus": r.get("routing_status") or None,
            "routingDetails": r.get("routing_details") or None,
            "matchedGroupFolder": r.get("matched_group_folder") or None,
            "matchedSubgroupFolder": r.get("matched_subgroup_folder") or None,
            "parsedLessonTitle": r.get("parsed_lesson_title") or None,
            "isHidden": bool(r.get("is_hidden")),
            "hiddenBy": r.get("hidden_by") or None,
            "hiddenAt": r.get("hidden_at") or None,
            "latestTaskId": r.get("latest_task_id") or None,
            "metadata": _safe_json_parse(r.get("metadata_json"), None),
            "createdAt": r.get("created_at") or _now_iso(),
            "updatedAt": r.get("updated_at") or _now_iso(),
        }

    async def get_lessons(self, include_hidden: bool = True) -> List[Dict[str, Any]]:
        if include_hidden:
            rows = await self._fetchall(
                "SELECT * FROM lessons ORDER BY COALESCE(NULLIF(lesson_date, ''), created_at) DESC, created_at DESC",
                "SELECT * FROM lessons ORDER BY COALESCE(NULLIF(lesson_date, ''), created_at) DESC, created_at DESC",
            )
        else:
            rows = await self._fetchall(
                "SELECT * FROM lessons WHERE is_hidden = FALSE ORDER BY COALESCE(NULLIF(lesson_date, ''), created_at) DESC, created_at DESC",
                "SELECT * FROM lessons WHERE is_hidden = 0 ORDER BY COALESCE(NULLIF(lesson_date, ''), created_at) DESC, created_at DESC",
            )
        return [self._row_to_lesson(r) for r in rows]

    async def get_lesson_by_id(self, lesson_id: str) -> Optional[Dict[str, Any]]:
        row = await self._fetchone(
            "SELECT * FROM lessons WHERE id = $1 LIMIT 1",
            "SELECT * FROM lessons WHERE id = ? LIMIT 1",
            (lesson_id,),
        )
        return self._row_to_lesson(row) if row else None

    async def get_lesson_by_recording_key(self, recording_key: str) -> Optional[Dict[str, Any]]:
        if not recording_key:
            return None
        row = await self._fetchone(
            "SELECT * FROM lessons WHERE LOWER(recording_key) = LOWER($1) LIMIT 1",
            "SELECT * FROM lessons WHERE LOWER(recording_key) = LOWER(?) LIMIT 1",
            (recording_key.strip(),),
        )
        return self._row_to_lesson(row) if row else None

    async def get_pending_archive_lessons_fifo(self) -> List[Dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM lessons WHERE source_type = 'ktalk' AND archive_status = 'pending' AND is_hidden = FALSE ORDER BY created_at ASC, id ASC",
            "SELECT * FROM lessons WHERE source_type = 'ktalk' AND archive_status = 'pending' AND is_hidden = 0 ORDER BY created_at ASC, id ASC",
        )
        return [self._row_to_lesson(r) for r in rows]

    async def upsert_lesson(self, lesson: Dict[str, Any], sync_backup: bool = True) -> Dict[str, Any]:
        now = _now_iso()
        lid = lesson.get("id") or f"les_{int(time.time() * 1000)}_{uuid.uuid4().hex[:5]}"
        teacher_name = (lesson.get("teacherName") or "").strip()
        group_name = (lesson.get("groupName") or "").strip()
        subject = (lesson.get("subject") or "").strip()

        teacher_id = lesson.get("teacherId")
        if teacher_name:
            t_rec = await self.ensure_teacher(
                teacher_name,
                subject=subject,
                email=lesson.get("organizerEmail") or "",
                login=lesson.get("organizerLogin") or "",
            )
            if t_rec:
                teacher_id = t_rec["id"]

        group_id = lesson.get("groupId")
        if teacher_name and group_name:
            g_rec = await self.ensure_teacher_group(
                teacher_name,
                group_name,
                subject=subject,
                teacher_id=teacher_id,
            )
            if g_rec:
                group_id = g_rec["id"]

        meta_json = json.dumps(lesson.get("metadata"), ensure_ascii=False) if lesson.get("metadata") is not None else None
        params = (
            lid,
            lesson.get("sourceType") or "ktalk",
            lesson.get("recordingKey"),
            lesson.get("ktalkUrl"),
            lesson.get("title") or "Онлайн-занятие",
            lesson.get("description") or "",
            lesson.get("lessonDate") or "",
            lesson.get("duration") or "",
            teacher_id,
            teacher_name,
            group_id,
            group_name,
            subject,
            lesson.get("organizerName") or "",
            lesson.get("organizerLogin") or "",
            lesson.get("organizerEmail") or "",
            lesson.get("roomName") or "",
            lesson.get("yandexDiskFolderPath") or "",
            lesson.get("yandexFolderUrl"),
            lesson.get("yandexPublicKey"),
            lesson.get("yandexResourceId"),
            lesson.get("yandexVideoFile"),
            lesson.get("yandexTranscriptFile"),
            bool(lesson.get("hasVideo")),
            bool(lesson.get("hasTranscript")),
            lesson.get("archiveStatus") or "pending",
            int(lesson.get("archiveProgressPct") or 0),
            lesson.get("archiveError"),
            lesson.get("routingStatus"),
            lesson.get("routingDetails"),
            lesson.get("matchedGroupFolder"),
            lesson.get("matchedSubgroupFolder"),
            lesson.get("parsedLessonTitle"),
            bool(lesson.get("isHidden")),
            lesson.get("hiddenBy"),
            lesson.get("hiddenAt"),
            lesson.get("latestTaskId"),
            meta_json,
            lesson.get("createdAt") or now,
            lesson.get("updatedAt") or now,
        )
        pg_sql = """
            INSERT INTO lessons (
              id, source_type, recording_key, ktalk_url, title, description, lesson_date, duration,
              teacher_id, teacher_name, group_id, group_name, subject,
              organizer_name, organizer_login, organizer_email, room_name,
              yandex_disk_folder_path, yandex_folder_url, yandex_public_key, yandex_resource_id,
              yandex_video_file, yandex_transcript_file, has_video, has_transcript,
              archive_status, archive_progress_pct, archive_error,
              routing_status, routing_details, matched_group_folder, matched_subgroup_folder, parsed_lesson_title,
              is_hidden, hidden_by, hidden_at, latest_task_id, metadata_json,
              created_at, updated_at
            ) VALUES (
              $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24,$25,$26,$27,$28,$29,$30,$31,$32,$33,$34,$35,$36,$37,$38,$39,$40
            )
            ON CONFLICT (id) DO UPDATE SET
              source_type=$2, recording_key=$3, ktalk_url=$4, title=$5, description=$6,
              lesson_date=$7, duration=$8, teacher_id=$9, teacher_name=$10,
              group_id=$11, group_name=$12, subject=$13, organizer_name=$14,
              organizer_login=$15, organizer_email=$16, room_name=$17,
              yandex_disk_folder_path=$18, yandex_folder_url=$19, yandex_public_key=$20,
              yandex_resource_id=$21, yandex_video_file=$22, yandex_transcript_file=$23,
              has_video=$24, has_transcript=$25, archive_status=$26, archive_progress_pct=$27,
              archive_error=$28, routing_status=$29, routing_details=$30,
              matched_group_folder=$31, matched_subgroup_folder=$32, parsed_lesson_title=$33,
              is_hidden=$34, hidden_by=$35, hidden_at=$36,
              latest_task_id=$37, metadata_json=$38, updated_at=$40
        """
        sq_params = (
            params[:23]
            + (1 if params[23] else 0, 1 if params[24] else 0)
            + params[25:33]
            + (1 if params[33] else 0,)
            + params[34:]
        )
        sq_sql = """
            INSERT INTO lessons (
              id, source_type, recording_key, ktalk_url, title, description, lesson_date, duration,
              teacher_id, teacher_name, group_id, group_name, subject,
              organizer_name, organizer_login, organizer_email, room_name,
              yandex_disk_folder_path, yandex_folder_url, yandex_public_key, yandex_resource_id,
              yandex_video_file, yandex_transcript_file, has_video, has_transcript,
              archive_status, archive_progress_pct, archive_error,
              routing_status, routing_details, matched_group_folder, matched_subgroup_folder, parsed_lesson_title,
              is_hidden, hidden_by, hidden_at, latest_task_id, metadata_json,
              created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT (id) DO UPDATE SET
              source_type=excluded.source_type, recording_key=excluded.recording_key,
              ktalk_url=excluded.ktalk_url, title=excluded.title, description=excluded.description,
              lesson_date=excluded.lesson_date, duration=excluded.duration,
              teacher_id=excluded.teacher_id, teacher_name=excluded.teacher_name,
              group_id=excluded.group_id, group_name=excluded.group_name,
              subject=excluded.subject, organizer_name=excluded.organizer_name,
              organizer_login=excluded.organizer_login, organizer_email=excluded.organizer_email,
              room_name=excluded.room_name, yandex_disk_folder_path=excluded.yandex_disk_folder_path,
              yandex_folder_url=excluded.yandex_folder_url, yandex_public_key=excluded.yandex_public_key,
              yandex_resource_id=excluded.yandex_resource_id, yandex_video_file=excluded.yandex_video_file,
              yandex_transcript_file=excluded.yandex_transcript_file, has_video=excluded.has_video,
              has_transcript=excluded.has_transcript, archive_status=excluded.archive_status,
              archive_progress_pct=excluded.archive_progress_pct, archive_error=excluded.archive_error,
              routing_status=excluded.routing_status, routing_details=excluded.routing_details,
              matched_group_folder=excluded.matched_group_folder,
              matched_subgroup_folder=excluded.matched_subgroup_folder,
              parsed_lesson_title=excluded.parsed_lesson_title,
              is_hidden=excluded.is_hidden, hidden_by=excluded.hidden_by, hidden_at=excluded.hidden_at,
              latest_task_id=excluded.latest_task_id, metadata_json=excluded.metadata_json,
              updated_at=excluded.updated_at
        """
        await self._execute(pg_sql, sq_sql, params if self.is_postgres else sq_params)
        if sync_backup:
            await self.create_lessons_backup()
        stored = await self.get_lesson_by_id(lid)
        return stored or {**lesson, "id": lid}

    async def ensure_lesson_from_ktalk_recording(self, rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        rkey = (rec.get("recordingKey") or "").strip()
        if not rkey:
            return None
        existing = await self.get_lesson_by_recording_key(rkey)
        author_name = (rec.get("authorName") or "").strip()
        raw_meta = rec.get("rawMetadata") if isinstance(rec.get("rawMetadata"), dict) else {}
        desc = str(raw_meta.get("description") or "").strip()
        is_hidden = rec.get("status") == "hidden"

        if existing:
            # Обновляем метаданные КТалк, не затирая уже выбранные куратором преподавателя/группу и Яндекс.Диск
            merged = {
                **existing,
                "ktalkUrl": rec.get("lectureUrl") or existing.get("ktalkUrl"),
                "title": rec.get("title") or existing.get("title"),
                "description": desc or existing.get("description"),
                "lessonDate": rec.get("createdDate") or existing.get("lessonDate"),
                "duration": rec.get("duration") or existing.get("duration"),
                "teacherName": existing.get("teacherName") or author_name,
                "organizerName": author_name or existing.get("organizerName"),
                "organizerLogin": rec.get("authorLogin") or existing.get("organizerLogin"),
                "organizerEmail": rec.get("authorEmail") or existing.get("organizerEmail"),
                "roomName": rec.get("roomName") or existing.get("roomName"),
                "isHidden": existing.get("isHidden") if existing.get("isHidden") else is_hidden,
                "updatedAt": _now_iso(),
            }
            return await self.upsert_lesson(merged, sync_backup=False)

        new_lesson = {
            "id": f"les_kt_{re.sub(r'[^a-zA-Z0-9_-]', '_', rkey)[:48]}",
            "sourceType": "ktalk",
            "recordingKey": rkey,
            "ktalkUrl": rec.get("lectureUrl") or "",
            "title": rec.get("title") or "Онлайн-встреча Контур.Толк",
            "description": desc,
            "lessonDate": rec.get("createdDate") or "",
            "duration": rec.get("duration") or "",
            "teacherName": author_name,
            "groupName": "",
            "subject": "",
            "organizerName": author_name,
            "organizerLogin": rec.get("authorLogin") or "",
            "organizerEmail": rec.get("authorEmail") or "",
            "roomName": rec.get("roomName") or "",
            "archiveStatus": "pending",
            "archiveProgressPct": 0,
            "hasVideo": False,
            "hasTranscript": bool(rec.get("hasTranscript")),
            "isHidden": is_hidden,
            "hiddenBy": rec.get("hiddenBy"),
            "hiddenAt": rec.get("hiddenAt"),
            "metadata": raw_meta or None,
            "createdAt": rec.get("syncedAt") or _now_iso(),
            "updatedAt": _now_iso(),
        }
        return await self.upsert_lesson(new_lesson, sync_backup=False)

    async def migrate_legacy_records_to_lessons(self) -> None:
        # 1. Все ktalk_recordings -> lessons
        ktalk_recs = await self.get_all_ktalk_recordings()
        for rec in ktalk_recs:
            await self.ensure_lesson_from_ktalk_recording(rec)

        # 2. Завершённые yandex_disk_transfers -> привязываем к lessons по recording_key или source_url
        transfers = await self.get_all_yandex_disk_transfers()
        lessons_all = await self.get_lessons(include_hidden=True)
        by_key = {(l.get("recordingKey") or "").lower(): l for l in lessons_all if l.get("recordingKey")}
        by_ktalk = {normalize_url_key(l.get("ktalkUrl") or ""): l for l in lessons_all if l.get("ktalkUrl")}

        for tr in transfers:
            if tr.get("status") != "completed" or not tr.get("publicUrl"):
                continue
            rk = (tr.get("recordingKey") or extract_ktalk_recording_key_from_url(tr.get("sourceUrl", "")) or "").lower()
            target_lesson = by_key.get(rk) or by_ktalk.get(normalize_url_key(tr.get("sourceUrl", "")))
            if target_lesson and not target_lesson.get("yandexFolderUrl"):
                updated = {
                    **target_lesson,
                    "yandexDiskFolderPath": tr.get("diskFolder") or tr.get("diskPath") or target_lesson.get("yandexDiskFolderPath"),
                    "yandexFolderUrl": tr.get("publicUrl"),
                    "yandexPublicKey": tr.get("publicKey"),
                    "yandexResourceId": tr.get("resourceId"),
                    "yandexVideoFile": tr.get("fileName"),
                    "hasVideo": True,
                    "archiveStatus": "ready",
                    "archiveProgressPct": 100,
                    "updatedAt": _now_iso(),
                }
                await self.upsert_lesson(updated, sync_backup=False)
                by_key[rk] = updated

        # 3. Задачи lecture_tasks без lessonId -> привязываем или создаём карточку
        tasks = await self.get_lecture_tasks()
        lessons_all = await self.get_lessons(include_hidden=True)
        by_key = {(l.get("recordingKey") or "").lower(): l for l in lessons_all if l.get("recordingKey")}
        by_ktalk = {normalize_url_key(l.get("ktalkUrl") or ""): l for l in lessons_all if l.get("ktalkUrl")}
        by_yurl = {normalize_url_key(l.get("yandexFolderUrl") or ""): l for l in lessons_all if l.get("yandexFolderUrl")}

        for t in tasks:
            if t.get("teacherName"):
                await self.ensure_teacher(t["teacherName"], t.get("subject") or "")
            if t.get("teacherName") and t.get("groupName"):
                await self.ensure_teacher_group(t["teacherName"], t["groupName"], t.get("subject") or "")

            if t.get("lessonId"):
                continue
            url = t.get("lectureUrl") or ""
            norm_url = normalize_url_key(url)
            rk = (extract_ktalk_recording_key_from_url(url) or "").lower()
            tm = t.get("talkMetadata") or {}
            if not rk and isinstance(tm, dict) and tm.get("recordingKey"):
                rk = str(tm["recordingKey"]).strip().lower()

            matched = by_key.get(rk) or by_ktalk.get(norm_url) or by_yurl.get(norm_url)
            if not matched:
                is_yd = "disk.yandex." in norm_url or "yadi.sk/" in norm_url
                matched = await self.upsert_lesson(
                    {
                        "id": f"les_task_{t['id']}",
                        "sourceType": "external" if is_yd else "ktalk",
                        "recordingKey": rk or None,
                        "ktalkUrl": None if is_yd else url,
                        "title": (tm.get("title") if isinstance(tm, dict) else None) or f"Занятие: {t.get('teacherName') or 'Без названия'}",
                        "lessonDate": (tm.get("date") if isinstance(tm, dict) else None) or t.get("date") or "",
                        "duration": (tm.get("duration") if isinstance(tm, dict) else None) or "",
                        "teacherName": t.get("teacherName") or "",
                        "groupName": t.get("groupName") or "",
                        "subject": t.get("subject") or "",
                        "yandexFolderUrl": url if is_yd else None,
                        "archiveStatus": "manual" if is_yd else "pending",
                        "archiveProgressPct": 100 if is_yd else 0,
                        "hasVideo": is_yd,
                        "latestTaskId": t["id"],
                        "createdAt": t.get("createdAt") or _now_iso(),
                        "updatedAt": _now_iso(),
                    },
                    sync_backup=False,
                )
            else:
                updated_fields = {
                    **matched,
                    "teacherName": t.get("teacherName") or matched.get("teacherName"),
                    "groupName": t.get("groupName") or matched.get("groupName"),
                    "subject": t.get("subject") or matched.get("subject"),
                    "latestTaskId": matched.get("latestTaskId") or t["id"],
                }
                matched = await self.upsert_lesson(updated_fields, sync_backup=False)

            await self._execute(
                "UPDATE lecture_tasks SET lesson_id = $1 WHERE id = $2",
                "UPDATE lecture_tasks SET lesson_id = ? WHERE id = ?",
                (matched["id"], t["id"]),
            )

        await self.create_lessons_backup()
        await self.create_teachers_backup()

    async def set_lesson_hidden(self, lesson_id: str, hidden: bool, actor_email: Optional[str] = None) -> Optional[Dict[str, Any]]:
        lesson = await self.get_lesson_by_id(lesson_id)
        if not lesson:
            return None
        now = _now_iso()
        if hidden:
            await self._execute(
                "UPDATE lessons SET is_hidden = TRUE, hidden_by = $1, hidden_at = $2, updated_at = $3 WHERE id = $4",
                "UPDATE lessons SET is_hidden = 1, hidden_by = ?, hidden_at = ?, updated_at = ? WHERE id = ?",
                (actor_email or "", now, now, lesson_id),
            )
            if lesson.get("recordingKey"):
                await self.mark_ktalk_recording_status(lesson["recordingKey"], "hidden", actor_email)
        else:
            await self._execute(
                "UPDATE lessons SET is_hidden = FALSE, hidden_by = NULL, hidden_at = NULL, updated_at = $1 WHERE id = $2",
                "UPDATE lessons SET is_hidden = 0, hidden_by = NULL, hidden_at = NULL, updated_at = ? WHERE id = ?",
                (now, lesson_id),
            )
            if lesson.get("recordingKey"):
                await self.mark_ktalk_recording_status(lesson["recordingKey"], "new", actor_email)
        await self.create_lessons_backup()
        return await self.get_lesson_by_id(lesson_id)

    async def create_lessons_backup(self) -> int:
        rows = await self.get_lessons(include_hidden=True)
        if not rows:
            return 0
        txt = json.dumps(rows, ensure_ascii=False, indent=2)
        self._atomic_write_text(self.data_dir / "lessons_backup.json", txt)
        return len(rows)

    async def hydrate_lessons_from_backup(self) -> int:
        p = self.data_dir / "lessons_backup.json"
        if not p.exists():
            return 0
        try:
            items = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return 0
        if not isinstance(items, list):
            return 0
        existing = {x["id"]: x for x in await self.get_lessons(include_hidden=True)}
        restored = 0
        for item in items:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            cur = existing.get(item["id"])
            if cur and cur.get("archiveStatus") == "ready" and cur.get("yandexFolderUrl"):
                continue
            if item.get("archiveStatus") in ("downloading", "uploading", "publishing"):
                item = {**item, "archiveStatus": "pending", "archiveProgressPct": 0}
            await self.upsert_lesson(item, sync_backup=False)
            restored += 1
        return restored

    # ------------------------------------------------------------------
    # Полный ежедневный сжатый снимок и очистка
    # ------------------------------------------------------------------
    async def create_daily_full_backup(
        self,
        custom_backup_dir: Optional[str] = None,
        retention_days: int = 14,
    ) -> Dict[str, Any]:
        backup_dir = Path(custom_backup_dir).resolve() if custom_backup_dir else (self.data_dir / "backups")
        backup_dir.mkdir(parents=True, exist_ok=True)
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        snapshot_path = backup_dir / f"daily_snapshot_{today_str}.json.gz"
        tmp_snapshot = backup_dir / f".daily_snapshot_{today_str}.json.gz.tmp"
        sqlite_backup_path: Optional[Path] = None

        try:
            curators = await self.get_curators()
            lecture_tasks = await self.get_lecture_tasks()
            teachers = await self.get_teachers()
            teacher_groups = await self.get_teacher_groups()
            lessons = await self.get_lessons(include_hidden=True)
            ktalk_recordings = await self.get_all_ktalk_recordings()
            yandex_disk_transfers = await self.get_all_yandex_disk_transfers()
            audit_logs = await self.get_audit_logs(2000)

            prompt_active = await self.get_prompt_config("active")
            prompt_base = await self.get_prompt_config("base")
            criteria_active = await self.get_criteria_config("active")
            criteria_base = await self.get_criteria_config("base")
            report_settings = await self.get_criteria_config("report_settings")
            ai_settings = await self.get_criteria_config("ai_settings")
            yandex_disk_settings = await self.get_criteria_config("yandex_disk_settings")

            payload = {
                "version": 1,
                "date": today_str,
                "createdAt": _now_iso(),
                "dbType": "postgres" if self.is_postgres else "sqlite",
                "curators": curators,
                "lectureTasks": lecture_tasks,
                "teachers": teachers,
                "teacherGroups": teacher_groups,
                "lessons": lessons,
                "ktalkRecordings": ktalk_recordings,
                "yandexDiskTransfers": yandex_disk_transfers,
                "auditLogs": audit_logs,
                "prompts": {
                    "active": prompt_active,
                    "base": prompt_base,
                },
                "criteriaConfigs": {
                    "active": criteria_active,
                    "base": criteria_base,
                    "report_settings": report_settings,
                    "ai_settings": ai_settings,
                    "yandex_disk_settings": yandex_disk_settings,
                },
            }

            raw_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            compressed = gzip.compress(raw_bytes)
            tmp_snapshot.write_bytes(compressed)

            # Проверка целостности
            verified_obj = json.loads(gzip.decompress(tmp_snapshot.read_bytes()).decode("utf-8"))
            if not isinstance(verified_obj.get("lectureTasks"), list) or not isinstance(verified_obj.get("curators"), list):
                raise ValueError("Нарушена структура ежедневного снимка при проверке целостности")
            os.replace(tmp_snapshot, snapshot_path)

            # Копия SQLite файла, если используется SQLite
            if not self.is_postgres and self.sqlite_conn is not None and self.sqlite_file.exists():
                try:
                    with self.sqlite_lock:
                        self.sqlite_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                    sqlite_bytes = self.sqlite_file.read_bytes()
                    sqlite_out = backup_dir / f"app_database_{today_str}.sqlite.gz"
                    sqlite_tmp = backup_dir / f".app_database_{today_str}.sqlite.gz.tmp"
                    sqlite_tmp.write_bytes(gzip.compress(sqlite_bytes))
                    if len(gzip.decompress(sqlite_tmp.read_bytes())) != len(sqlite_bytes):
                        raise ValueError("Несовпадение размера при проверке gzip-копии SQLite")
                    os.replace(sqlite_tmp, sqlite_out)
                    sqlite_backup_path = sqlite_out
                except Exception as sq_err:
                    print(f"[Ежесуточный бэкап] Предупреждение копирования SQLite: {sq_err}")

            # Ротация старых бэкапов
            cutoff = time.time() - max(1, int(retention_days)) * 86400
            for entry in backup_dir.iterdir():
                if not entry.is_file():
                    continue
                m = re.match(r"^(?:daily_snapshot_|app_database_)(\d{4}-\d{2}-\d{2})\.(?:json|sqlite)\.gz$", entry.name)
                if not m:
                    continue
                try:
                    file_ts = datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
                except Exception:
                    file_ts = entry.stat().st_mtime
                if file_ts < cutoff or entry.stat().st_mtime < cutoff:
                    entry.unlink(missing_ok=True)

            return {
                "snapshotPath": str(snapshot_path),
                "sqliteBackupPath": str(sqlite_backup_path) if sqlite_backup_path else None,
                "verified": True,
                "counts": {
                    "curators": len(curators),
                    "lectureTasks": len(lecture_tasks),
                    "teachers": len(teachers),
                    "teacherGroups": len(teacher_groups),
                    "lessons": len(lessons),
                    "ktalkRecordings": len(ktalk_recordings),
                    "yandexDiskTransfers": len(yandex_disk_transfers),
                    "auditLogs": len(audit_logs),
                },
            }
        except Exception as exc:
            tmp_snapshot.unlink(missing_ok=True)
            print(f"[Ежесуточный бэкап] ❌ Ошибка: {exc}")
            return {
                "snapshotPath": None,
                "sqliteBackupPath": None,
                "verified": False,
                "counts": {
                    "curators": 0,
                    "lectureTasks": 0,
                    "teachers": 0,
                    "teacherGroups": 0,
                    "lessons": 0,
                    "ktalkRecordings": 0,
                    "yandexDiskTransfers": 0,
                    "auditLogs": 0,
                },
            }

    async def purge_database_to_clean_state(self, actor_email: str) -> None:
        self._in_memory_tasks.clear()
        for tbl in ("lecture_tasks", "lessons", "teacher_groups", "teachers", "otp_codes", "audit_logs", "ktalk_recordings", "yandex_disk_transfers"):
            try:
                await self._execute(f"DELETE FROM {tbl}", f"DELETE FROM {tbl}")
            except Exception:
                pass
        for fname in (
            "lecture_tasks_backup.json",
            "lecture_tasks.json",
            "lessons_backup.json",
            "teachers_backup.json",
            "teacher_groups_backup.json",
            "ktalk_recordings.json",
            "yandex_disk_transfers_backup.json",
            "yandex_disk_transfers.json",
        ):
            (self.data_dir / fname).unlink(missing_ok=True)
        await self.log_audit_event(actor_email, "senior_curator", "DATABASE_PURGED", "all_tables", "Выполнена полная очистка БД", "127.0.0.1")


db = DatabaseEngine()
