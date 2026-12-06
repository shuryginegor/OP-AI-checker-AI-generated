#!/usr/bin/env python3
"""
tests/test_yd_folder_routing.py

Модульные и интеграционные тесты:
- Разбор формата «Группа:Подгруппа:Название занятия» и устойчивость к опечаткам/пробелам
- Маршрутизация по 2-уровневому дереву папок Яндекс.Диска (2026-2027 -> Группа -> Подгруппа)
- Безопасная защита от ложного совпадения номеров школ (Школа 1500 vs Школа 1347 -> unsorted)
- Обязательное создание подпапки конкретной лекции (название + время начала + преподаватель), в т.ч. в unsorted
- Эндпоинты старшего куратора /api/yandex-disk/admin/transferred, /folder-tree, /preview-match и RBAC
"""

import asyncio
import http.server
import json
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import app_server  # noqa: E402
import fetch_talk  # noqa: E402
import py_db  # noqa: E402
import yandex_disk_backend  # noqa: E402
import yd_disk_client  # noqa: E402
import yd_folder_matcher  # noqa: E402


class _ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


SAMPLE_DISK_TREE = [
    {
        "name": '"ЦОД" г. Казань',
        "path": "disk:/2026-2027/\"ЦОД\" г. Казань",
        "subgroups": [
            {"name": "Экономика - Основная группа", "path": "disk:/2026-2027/\"ЦОД\" г. Казань/Экономика - Основная группа"},
            {"name": "История - Начинающая группа", "path": "disk:/2026-2027/\"ЦОД\" г. Казань/История - Начинающая группа"},
        ],
    },
    {
        "name": "Вега",
        "path": "disk:/2026-2027/Вега",
        "subgroups": [],
    },
    {
        "name": "Золотое Сечение",
        "path": "disk:/2026-2027/Золотое Сечение",
        "subgroups": [
            {"name": "История - Начинающая группа", "path": "disk:/2026-2027/Золотое Сечение/История - Начинающая группа"},
            {"name": "История - Продвинутая группа", "path": "disk:/2026-2027/Золотое Сечение/История - Продвинутая группа"},
            {"name": "Сетевая школа по истории", "path": "disk:/2026-2027/Золотое Сечение/Сетевая школа по истории"},
            {"name": "Экономика - Начинающая группа", "path": "disk:/2026-2027/Золотое Сечение/Экономика - Начинающая группа"},
            {"name": "Экономика - Основная группа", "path": "disk:/2026-2027/Золотое Сечение/Экономика - Основная группа"},
            {"name": "Экономика - Продвинутая группа", "path": "disk:/2026-2027/Золотое Сечение/Экономика - Продвинутая группа"},
        ],
    },
    {
        "name": "Платформа 33 (г. Владимир)",
        "path": "disk:/2026-2027/Платформа 33 (г. Владимир)",
        "subgroups": [
            {"name": "Олимпиадная математика", "path": "disk:/2026-2027/Платформа 33 (г. Владимир)/Олимпиадная математика"},
        ],
    },
    {
        "name": "Школа 1347",
        "path": "disk:/2026-2027/Школа 1347",
        "subgroups": [
            {"name": "История - Начинающая группа", "path": "disk:/2026-2027/Школа 1347/История - Начинающая группа"},
        ],
    },
]


class TestYandexDiskSmartRouting(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="olymp_yd_routing_test_")
        self._orig_data_dir = os.environ.get("APP_DATA_DIR")
        self._orig_db_type = os.environ.get("DB_TYPE")
        os.environ["APP_DATA_DIR"] = self.tmp_dir
        os.environ["DB_TYPE"] = "sqlite"
        yd_disk_client.yd_tree_sync_manager.invalidate()
        yd_disk_client.yd_tree_sync_manager.set_persistence_callbacks(None, None)
        if py_db.db.initialized:
            asyncio.run(py_db.db.close())
        py_db.db.initialized = False
        py_db.db.sqlite_conn = None
        py_db.db.pg_pool = None

    def tearDown(self):
        yandex_disk_backend.set_runtime_disk_folder(None)
        yd_disk_client.yd_tree_sync_manager.invalidate()
        yd_disk_client.yd_tree_sync_manager.set_persistence_callbacks(None, None)
        if py_db.db.initialized:
            try:
                asyncio.run(py_db.db.close())
            except Exception:
                pass
        py_db.db.initialized = False
        py_db.db.sqlite_conn = None
        py_db.db.pg_pool = None
        if self._orig_data_dir is None:
            os.environ.pop("APP_DATA_DIR", None)
        else:
            os.environ["APP_DATA_DIR"] = self._orig_data_dir
        if self._orig_db_type is None:
            os.environ.pop("DB_TYPE", None)
        else:
            os.environ["DB_TYPE"] = self._orig_db_type
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_exact_fuzzy_and_unsorted_title_matching(self):
        # 1. Идеальное попадание по формату -> green ("exact")
        res_exact = yd_folder_matcher.match_lecture_to_disk_tree(
            "Золотое Сечение:Экономика - Основная группа:Выбор потребителя",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_exact.routingStatus, "exact")
        self.assertEqual(res_exact.matchedGroupFolder, "Золотое Сечение")
        self.assertEqual(res_exact.matchedSubgroupFolder, "Экономика - Основная группа")
        self.assertEqual(
            res_exact.targetParentPath,
            "disk:/2026-2027/Золотое Сечение/Экономика - Основная группа",
        )
        self.assertEqual(res_exact.parsedLessonTitle, "Выбор потребителя")

        # 2. Опечатки и лишние пробелы -> yellow ("fuzzy")
        res_typos = yd_folder_matcher.match_lecture_to_disk_tree(
            "  Золотое   Сечние : Эканомика - Асновная груупа :  Теория фирмы 2  ",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_typos.routingStatus, "fuzzy")
        self.assertEqual(res_typos.matchedGroupFolder, "Золотое Сечение")
        self.assertEqual(res_typos.matchedSubgroupFolder, "Экономика - Основная группа")
        self.assertEqual(res_typos.parsedLessonTitle, "Теория фирмы 2")

        # 3. Неполное название без кавычек + сокращение подгруппы -> yellow ("fuzzy")
        res_cod = yd_folder_matcher.match_lecture_to_disk_tree(
            "ЦОД Казань ; Эканомика Основная ; Рыночное равновесие",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_cod.routingStatus, "fuzzy")
        self.assertEqual(res_cod.matchedGroupFolder, '"ЦОД" г. Казань')
        self.assertEqual(res_cod.matchedSubgroupFolder, "Экономика - Основная группа")

        # 4. Уникальная подгруппа с опечаткой без указания школы -> yellow ("fuzzy")
        res_global = yd_folder_matcher.match_lecture_to_disk_tree(
            "Сетевая шакла по истрии: Куликовская битва",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_global.routingStatus, "fuzzy")
        self.assertEqual(res_global.matchedGroupFolder, "Золотое Сечение")
        self.assertEqual(res_global.matchedSubgroupFolder, "Сетевая школа по истории")

        # 5. Защита от путаницы номеров школ: Школа 1500 НЕ должна попадать в Школа 1347 -> red ("unsorted")
        res_diff_num = yd_folder_matcher.match_lecture_to_disk_tree(
            "Школа 1500:История - Начинающая группа:Древняя Русь",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_diff_num.routingStatus, "unsorted")
        self.assertEqual(res_diff_num.targetParentPath, "disk:/2026-2027/unsorted")

        # 6. Произвольное неформатное название -> red ("unsorted")
        res_unknown = yd_folder_matcher.match_lecture_to_disk_tree(
            "Просто созвон методистов без названия школы",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_unknown.routingStatus, "unsorted")
        self.assertEqual(res_unknown.targetParentPath, "disk:/2026-2027/unsorted")

        # 7. Имя подпапки конкретной лекции всегда идёт в порядке: преподаватель -> название -> дата -> остальное
        sub_name = yd_folder_matcher.build_lecture_upload_subfolder_name(
            lesson_title=res_exact.parsedLessonTitle,
            start_time_str="2026-12-05T14:30:00Z",
            teacher_name="Анна Фокина",
            recording_key="rec_ab12cd34",
        )
        self.assertTrue(sub_name.startswith("Анна_Фокина_Выбор_потребителя_2026-12-05_14-30_rec_ab12"))

    def test_t9_layout_abbreviations_swapped_delimiterless_and_ambiguity(self):
        # 1. Забытая английская раскладка (QWERTY -> ЙЦУКЕН) + сокращения («Экон осн») -> fuzzy (жёлтый)
        res_layout = yd_folder_matcher.match_lecture_to_disk_tree(
            "Pjkjnjt Ctxtybt:Экон осн:Выбор",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_layout.routingStatus, "fuzzy")
        self.assertEqual(res_layout.matchedGroupFolder, "Золотое Сечение")
        self.assertEqual(res_layout.matchedSubgroupFolder, "Экономика - Основная группа")
        self.assertEqual(res_layout.parsedLessonTitle, "Выбор")

        # 2. Формат с 4 частями через двоеточие (Школа:Предмет:Уровень:Тема) -> fuzzy (жёлтый)
        res_4part = yd_folder_matcher.match_lecture_to_disk_tree(
            "Золотое Сечение:Экономика:Основная группа:Тема 4",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_4part.routingStatus, "fuzzy")
        self.assertEqual(res_4part.matchedGroupFolder, "Золотое Сечение")
        self.assertEqual(res_4part.matchedSubgroupFolder, "Экономика - Основная группа")

        # 3. Перепутанный порядок (Подгруппа:Группа:Тема) -> fuzzy (жёлтый)
        res_swapped = yd_folder_matcher.match_lecture_to_disk_tree(
            "Экономика - Основная группа:Золотое Сечение:Тема 5",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_swapped.routingStatus, "fuzzy")
        self.assertEqual(res_swapped.matchedGroupFolder, "Золотое Сечение")
        self.assertEqual(res_swapped.matchedSubgroupFolder, "Экономика - Основная группа")

        # 4. Без разделителей (двоеточий) — скользящий префиксный разбор -> fuzzy (жёлтый)
        res_nodelim = yd_folder_matcher.match_lecture_to_disk_tree(
            "Золотое Сечение Экономика основная Выбор потребителя",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_nodelim.routingStatus, "fuzzy")
        self.assertEqual(res_nodelim.matchedGroupFolder, "Золотое Сечение")
        self.assertEqual(res_nodelim.matchedSubgroupFolder, "Экономика - Основная группа")

        # 5. Тире и точка с запятой свободно могут быть внутри названия группы или лекции:
        #    при двоеточиях они полностью сохраняются, а в unsorted название не обрезается
        tree_with_dash_group = [
            *SAMPLE_DISK_TREE,
            {
                "name": "Лицей 1 — корпус А",
                "path": "disk:/2026-2027/Лицей 1 — корпус А",
                "subgroups": [
                    {"name": "Биология; профиль", "path": "disk:/2026-2027/Лицей 1 — корпус А/Биология; профиль"},
                ],
            },
        ]
        res_dash_semi_exact = yd_folder_matcher.match_lecture_to_disk_tree(
            "Лицей 1 — корпус А:Биология; профиль:Занятие — часть 1; разбор задач",
            tree_with_dash_group,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_dash_semi_exact.routingStatus, "exact")
        self.assertEqual(res_dash_semi_exact.matchedGroupFolder, "Лицей 1 — корпус А")
        self.assertEqual(res_dash_semi_exact.matchedSubgroupFolder, "Биология; профиль")
        self.assertEqual(res_dash_semi_exact.parsedLessonTitle, "Занятие — часть 1; разбор задач")

        res_prose_dash_semi = yd_folder_matcher.match_lecture_to_disk_tree(
            "Разбор задач — теория чисел; метод инвариантов — часть 2",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_prose_dash_semi.routingStatus, "unsorted")
        self.assertEqual(
            res_prose_dash_semi.parsedLessonTitle,
            "Разбор задач — теория чисел; метод инвариантов — часть 2",
        )

        # 5. Школа найдена, но у неё 6 подгрупп и подгруппа не ясна -> безопасный откат в unsorted (красный)
        res_ambig = yd_folder_matcher.match_lecture_to_disk_tree(
            "Золотое Сечение:Созвон",
            SAMPLE_DISK_TREE,
            root_folder="disk:/",
            academic_year_root="disk:/2026-2027",
        )
        self.assertEqual(res_ambig.routingStatus, "unsorted")
        self.assertEqual(res_ambig.targetParentPath, "disk:/2026-2027/unsorted")

    def test_nested_2026_2027_pagination_uploaded_filter_and_hourly_cache(self):
        get_calls = []

        # Вложенная папка 2026 -> 2027, пагинация и уже выгруженные подпапки лекций
        nested_tree = {
            "disk:/": [
                {"name": "2026", "type": "dir", "path": "disk:/2026"},
            ],
            "disk:/2026": [
                {"name": "2027", "type": "dir", "path": "disk:/2026/2027"},
            ],
            "disk:/2026/2027": [
                {"name": "Золотое Сечение", "type": "dir", "path": "disk:/2026/2027/Золотое Сечение"},
                {"name": "unsorted", "type": "dir", "path": "disk:/2026/2027/unsorted"},
                # Уже выгруженная папка лекции НЕ должна попасть в список школ
                {"name": "Старый_урок_2026-12-01_10-00_Петров", "type": "dir", "path": "disk:/2026/2027/Старый_урок_2026-12-01_10-00_Петров"},
            ],
            "disk:/2026/2027/Золотое Сечение": [
                {"name": "Экономика - Основная группа", "type": "dir", "path": "disk:/2026/2027/Золотое Сечение/Экономика - Основная группа"},
                # Уже выгруженная подпапка лекции НЕ должна попасть в список подгрупп
                {"name": "Выбор_2026-12-05_14-30_Анна_Фокина", "type": "dir", "path": "disk:/2026/2027/Золотое Сечение/Выбор_2026-12-05_14-30_Анна_Фокина"},
            ],
        }

        class NestedDiskHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                req_path = (qs.get("path") or [""])[0]
                if req_path != "disk:/":
                    req_path = req_path.rstrip("/") or "disk:/"
                get_calls.append(req_path)
                if parsed.path == "/v1/disk/resources" and req_path in nested_tree:
                    items = nested_tree[req_path]
                    raw = json.dumps({
                        "path": req_path,
                        "type": "dir",
                        "_embedded": {"total": len(items), "items": items},
                    }, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                self.send_response(404)
                self.end_headers()

        server = _ReusableTCPServer(("127.0.0.1", 0), NestedDiskHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        api_base = f"http://127.0.0.1:{port}/v1/disk"

        async def run_cache_check():
            await py_db.db.init()
            mgr = yd_disk_client.YandexDiskTreeCacheManager(interval_sec=3600)
            mgr.set_persistence_callbacks(
                lambda: py_db.db.get_criteria_config("yandex_disk_tree_cache"),
                lambda payload: py_db.db.save_criteria_config("yandex_disk_tree_cache", payload, "test@system"),
            )

            # Первый запрос обращается к Диску
            t1 = await mgr.get_tree_for_routing("disk:/", token="tok_nested", api_base=api_base)
            self.assertEqual(t1["effectiveRoot"], "disk:/2026/2027")
            self.assertEqual(t1["unsortedPath"], "disk:/2026/2027/unsorted")
            self.assertTrue(t1["unsortedExists"])
            self.assertEqual(len(t1["groups"]), 1)
            self.assertEqual(t1["groups"][0]["name"], "Золотое Сечение")
            self.assertEqual(len(t1["groups"][0]["subgroups"]), 1)
            self.assertEqual(t1["groups"][0]["subgroups"][0]["name"], "Экономика - Основная группа")

            calls_after_first = len(get_calls)
            self.assertGreaterEqual(calls_after_first, 3)

            # Второй запрос в пределах 1 часа берётся строго из кэша без HTTP GET
            t2 = await mgr.get_tree_for_routing("disk:/", token="tok_nested", api_base=api_base)
            self.assertEqual(len(get_calls), calls_after_first)
            self.assertEqual(t2["effectiveRoot"], "disk:/2026/2027")

            # Принудительное обновление делает новый HTTP-запрос и обновляет кэш в БД
            await mgr.sync_now("disk:/", token="tok_nested", api_base=api_base, force=True)
            self.assertGreater(len(get_calls), calls_after_first)

            persisted = await py_db.db.get_criteria_config("yandex_disk_tree_cache")
            self.assertIsNotNone(persisted)
            self.assertEqual(persisted.get("effectiveRoot"), "disk:/2026/2027")

            # Новый менеджер гидратируется из БД и тоже не делает HTTP-запросов
            calls_before_hydrate = len(get_calls)
            mgr2 = yd_disk_client.YandexDiskTreeCacheManager(interval_sec=3600)
            mgr2.set_persistence_callbacks(
                lambda: py_db.db.get_criteria_config("yandex_disk_tree_cache"),
                lambda payload: py_db.db.save_criteria_config("yandex_disk_tree_cache", payload, "test@system"),
            )
            t3 = await mgr2.get_tree_for_routing("disk:/", token="tok_nested", api_base=api_base)
            self.assertEqual(len(get_calls), calls_before_hydrate)
            self.assertEqual(t3["groups"][0]["name"], "Золотое Сечение")

            await py_db.db.close()

        try:
            asyncio.run(run_cache_check())
        finally:
            server.shutdown()
            server.server_close()

    def test_default_olympiad_folder_2026_2027_routing(self):
        norm_default = yandex_disk_backend.normalize_disk_folder("")
        self.assertEqual(norm_default, "disk:/Олимпиадные практики/2026-2027")

        unsorted_default = yd_folder_matcher.resolve_unsorted_parent_path("disk:/Олимпиадные практики/2026-2027")
        self.assertEqual(unsorted_default, "disk:/Олимпиадные практики/2026-2027/unsorted")

        res_empty = yd_folder_matcher.match_lecture_to_disk_tree(
            raw_title="Золотое Сечение:Экономика:Вводный урок",
            folder_tree=[],
            root_folder="disk:/Олимпиадные практики/2026-2027",
        )
        self.assertEqual(res_empty.routingStatus, "unsorted")
        self.assertEqual(res_empty.targetParentPath, "disk:/Олимпиадные практики/2026-2027/unsorted")

        tree_under_default = [
            {
                "name": "Золотое Сечение",
                "path": "disk:/Олимпиадные практики/2026-2027/Золотое Сечение",
                "subgroups": [
                    {
                        "name": "Экономика - Основная группа",
                        "path": "disk:/Олимпиадные практики/2026-2027/Золотое Сечение/Экономика - Основная группа",
                    }
                ],
            }
        ]
        res_matched = yd_folder_matcher.match_lecture_to_disk_tree(
            raw_title="Золотое Сечение:Экономика - Основная группа:Спрос и предложение",
            folder_tree=tree_under_default,
            root_folder="disk:/Олимпиадные практики/2026-2027",
            academic_year_root="disk:/Олимпиадные практики/2026-2027",
        )
        self.assertEqual(res_matched.routingStatus, "exact")
        self.assertEqual(
            res_matched.targetParentPath,
            "disk:/Олимпиадные практики/2026-2027/Золотое Сечение/Экономика - Основная группа",
        )

    def test_archive_creates_nested_subfolders_and_admin_endpoints(self):
        class TreeDiskMockState:
            def __init__(self):
                self.created_dirs = []
                self.uploaded_paths = []
                self.published_paths = []

        state = TreeDiskMockState()

        # Двухуровневое дерево на мок-сервере: disk:/Олимп/2026-2027/<Группа>/<Подгруппа>
        tree_children = {
            "disk:/Олимп": [
                {"name": "2026-2027", "type": "dir", "path": "disk:/Олимп/2026-2027"},
            ],
            "disk:/Олимп/2026-2027": [
                {"name": "Золотое Сечение", "type": "dir", "path": "disk:/Олимп/2026-2027/Золотое Сечение"},
                {"name": "Школа 1347", "type": "dir", "path": "disk:/Олимп/2026-2027/Школа 1347"},
            ],
            "disk:/Олимп/2026-2027/Золотое Сечение": [
                {"name": "Экономика - Основная группа", "type": "dir", "path": "disk:/Олимп/2026-2027/Золотое Сечение/Экономика - Основная группа"},
                {"name": "История - Продвинутая группа", "type": "dir", "path": "disk:/Олимп/2026-2027/Золотое Сечение/История - Продвинутая группа"},
            ],
            "disk:/Олимп/2026-2027/Школа 1347": [
                {"name": "История - Начинающая группа", "type": "dir", "path": "disk:/Олимп/2026-2027/Школа 1347/История - Начинающая группа"},
            ],
        }

        class MockTreeDiskHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _send_json(self, code, payload):
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                req_path = (qs.get("path") or [""])[0].rstrip("/") or "/"
                if parsed.path == "/v1/disk/resources":
                    if req_path in tree_children:
                        items = tree_children[req_path]
                        self._send_json(200, {
                            "path": req_path,
                            "name": req_path.split("/")[-1],
                            "type": "dir",
                            "_embedded": {"total": len(items), "items": items},
                        })
                        return
                    self._send_json(404, {"error": "DiskNotFoundError"})
                    return
                if parsed.path == "/v1/disk/resources/upload":
                    target_p = (qs.get("path") or [""])[0]
                    host = self.headers.get("Host")
                    self._send_json(200, {
                        "href": f"http://{host}/upload_slot?path={target_p}",
                        "method": "PUT",
                    })
                    return
                self._send_json(404, {"message": "not found"})

            def do_PUT(self):
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                if parsed.path == "/v1/disk/resources":
                    d_path = (qs.get("path") or [""])[0]
                    state.created_dirs.append(d_path)
                    self._send_json(201, {"path": d_path})
                    return
                if parsed.path == "/v1/disk/resources/publish":
                    pub_path = (qs.get("path") or [""])[0]
                    state.published_paths.append(pub_path)
                    idx = len(state.published_paths)
                    self._send_json(200, {"href": f"/v1/disk/resources?path={pub_path}"})
                    # Сохраним индекс в заголовке или ответе; fetch_public_info ниже
                    return
                if parsed.path == "/upload_slot":
                    length = int(self.headers.get("Content-Length") or "0")
                    if length > 0:
                        self.rfile.read(length)
                    up_path = (qs.get("path") or [""])[0]
                    state.uploaded_paths.append(up_path)
                    self.send_response(201)
                    self.end_headers()
                    return
                self._send_json(404, {"message": "unknown put"})

        # Для publish нам нужен public_url при последующем GET — переопределим через tree_children
        class FullMockHandler(MockTreeDiskHandler):
            def do_GET(self):
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                req_path = (qs.get("path") or [""])[0]
                if parsed.path == "/v1/disk/resources" and req_path in state.published_paths:
                    idx = state.published_paths.index(req_path) + 1
                    self._send_json(200, {
                        "path": req_path,
                        "type": "dir",
                        "public_url": f"https://disk.yandex.ru/d/routed_{idx}",
                        "public_key": f"pk_{idx}",
                        "resource_id": f"rid_{idx}",
                    })
                    return
                super().do_GET()

        server = _ReusableTCPServer(("127.0.0.1", 0), FullMockHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        api_base = f"http://127.0.0.1:{port}/v1/disk"

        async def mock_download_all_artifacts(lecture_url, api_key, task_prefix="", artifacts_dir=None, **kwargs):
            out_dir = artifacts_dir or tempfile.gettempdir()
            os.makedirs(out_dir, exist_ok=True)
            v_path = os.path.join(out_dir, f"{task_prefix}_v.mp4")
            t_path = os.path.join(out_dir, f"{task_prefix}_t.txt")
            with open(v_path, "wb") as f:
                f.write(b"VIDEO" * 50)
            with open(t_path, "w", encoding="utf-8") as f:
                f.write("[00:00] Добрый день!")
            return {"video": v_path, "transcript": t_path, "summary": None, "video_error": None}

        async def run_archive_cases():
            await py_db.db.init()
            await py_db.db.save_yandex_disk_settings(
                {"diskFolder": "disk:/Олимп", "testingModePolicy": "production", "autoArchiveEnabled": True},
                app_server.SUPERADMIN_EMAIL,
            )

            cases = [
                {
                    "id": "les_route_exact",
                    "recordingKey": "rk_exact_1",
                    "ktalkUrl": "https://olymp.ktalk.ru/recordings/rk_exact_1",
                    "title": "Золотое Сечение:Экономика - Основная группа:Выбор потребителя",
                    "lessonDate": "2026-12-05T14:30:00Z",
                    "teacherName": "Анна Фокина",
                    "groupName": "Экономика - Основная группа",
                    "subject": "Экономика",
                },
                {
                    "id": "les_route_fuzzy",
                    "recordingKey": "rk_fuzzy_2",
                    "ktalkUrl": "https://olymp.ktalk.ru/recordings/rk_fuzzy_2",
                    "title": "Золотое Сечние : Истрия Продвинутая груупа : Петр Первый",
                    "lessonDate": "2026-12-05T16:00:00Z",
                    "teacherName": "Сергей Иванов",
                    "groupName": "История - Продвинутая группа",
                    "subject": "История",
                },
                {
                    "id": "les_route_unsorted",
                    "recordingKey": "rk_unsorted_3",
                    "ktalkUrl": "https://olymp.ktalk.ru/recordings/rk_unsorted_3",
                    "title": "Непонятная школа:Странная группа:Вводный вебинар",
                    "lessonDate": "2026-12-05T18:15:00Z",
                    "teacherName": "Ирина Петрова",
                    "groupName": "Без группы",
                    "subject": "Общее",
                },
            ]

            for c in cases:
                await py_db.db.upsert_lesson(
                    {
                        **c,
                        "sourceType": "ktalk",
                        "archiveStatus": "pending",
                        "archiveProgressPct": 0,
                        "isHidden": False,
                    },
                    sync_backup=False,
                )

            async def _fast_sleep(_sec):
                return None

            with patch.dict(os.environ, {
                "YANDEX_DISK_TOKEN": "tok_route_secret",
                "TALK_API_KEY": "talk_ok",
                "YANDEX_DISK_ALLOW_TEST_HTTP": "1",
            }), \
                 patch.object(yandex_disk_backend, "YANDEX_DISK_API_BASE", api_base), \
                 patch.object(yandex_disk_backend.asyncio, "sleep", side_effect=_fast_sleep), \
                 patch.object(fetch_talk, "download_all_artifacts_by_url", side_effect=mock_download_all_artifacts):
                for c in cases:
                    les = await py_db.db.get_lesson_by_id(c["id"])
                    await app_server._archive_single_lesson(les)

            exact_db = await py_db.db.get_lesson_by_id("les_route_exact")
            fuzzy_db = await py_db.db.get_lesson_by_id("les_route_fuzzy")
            unsorted_db = await py_db.db.get_lesson_by_id("les_route_unsorted")

            # Проверяем сохранение routingStatus и одинаковых имён подпапки и видеофайла (преподаватель -> название -> дата -> остальное)
            self.assertEqual(exact_db["routingStatus"], "exact")
            self.assertEqual(exact_db["matchedGroupFolder"], "Золотое Сечение")
            self.assertEqual(exact_db["matchedSubgroupFolder"], "Экономика - Основная группа")
            self.assertIn("disk:/Олимп/2026-2027/Золотое Сечение/Экономика - Основная группа/Анна_Фокина_Выбор_потребителя_2026-12-05_14-30_rk_exact", exact_db["yandexDiskFolderPath"])
            self.assertEqual(exact_db["yandexDiskFolderPath"].split("/")[-1] + ".mp4", exact_db["yandexVideoFile"])

            self.assertEqual(fuzzy_db["routingStatus"], "fuzzy")
            self.assertEqual(fuzzy_db["matchedGroupFolder"], "Золотое Сечение")
            self.assertEqual(fuzzy_db["matchedSubgroupFolder"], "История - Продвинутая группа")
            self.assertIn("disk:/Олимп/2026-2027/Золотое Сечение/История - Продвинутая группа/Сергей_Иванов_Петр_Первый_2026-12-05_16-00_rk_fuzzy", fuzzy_db["yandexDiskFolderPath"])
            self.assertEqual(fuzzy_db["yandexDiskFolderPath"].split("/")[-1] + ".mp4", fuzzy_db["yandexVideoFile"])

            self.assertEqual(unsorted_db["routingStatus"], "unsorted")
            self.assertIsNone(unsorted_db["matchedGroupFolder"])
            # Даже в unsorted обязательно создаётся подпапка лекции!
            self.assertIn("disk:/Олимп/2026-2027/unsorted/Ирина_Петрова_Вводный_вебинар_2026-12-05_18-15_rk_unsor", unsorted_db["yandexDiskFolderPath"])
            self.assertEqual(unsorted_db["yandexDiskFolderPath"].split("/")[-1] + ".mp4", unsorted_db["yandexVideoFile"])
            self.assertIn("disk:/Олимп/2026-2027/unsorted", state.created_dirs)

            await py_db.db.close()

        try:
            asyncio.run(run_archive_cases())

            # Теперь проверяем API маршруты в py_yd_admin_routes через TestClient
            with patch.dict(os.environ, {"YANDEX_DISK_TOKEN": "tok_route_secret"}), \
                 patch.object(yandex_disk_backend, "YANDEX_DISK_API_BASE", api_base), \
                 patch.object(app_server, "trigger_archive_queue", return_value=None):
                with TestClient(app_server.app) as client:
                    asyncio.run(py_db.db.insert_curator({
                        "id": "cur_reg_route",
                        "email": "reg.route@olympiadpractices.ru",
                        "fullName": "Regular",
                        "role": "curator",
                        "status": "active",
                        "addedBy": app_server.SUPERADMIN_EMAIL,
                    }))
                    reg_tok = app_server.create_session_token({
                        "id": "cur_reg_route",
                        "email": "reg.route@olympiadpractices.ru",
                        "fullName": "Regular",
                        "role": "curator",
                    })
                    senior_tok = app_server.create_session_token({
                        "id": "cur_superadmin",
                        "email": app_server.SUPERADMIN_EMAIL,
                        "fullName": "Admin",
                        "role": "senior_curator",
                    })
                    reg_h = {"Authorization": f"Bearer {reg_tok}"}
                    sen_h = {"Authorization": f"Bearer {senior_tok}"}

                    # Обычный куратор заблокирован (403)
                    self.assertEqual(client.get("/api/yandex-disk/admin/transferred", headers=reg_h).status_code, 403)
                    self.assertEqual(client.post("/api/yandex-disk/admin/folder-tree", headers=reg_h, json={}).status_code, 403)
                    self.assertEqual(client.post("/api/yandex-disk/admin/preview-match", headers=reg_h, json={"title": "x"}).status_code, 403)

                    # Реестр перенесённых лекций
                    tr_res = client.get("/api/yandex-disk/admin/transferred", headers=sen_h)
                    self.assertEqual(tr_res.status_code, 200)
                    tr_data = tr_res.json()
                    self.assertEqual(tr_data["summary"]["exact"], 1)
                    self.assertEqual(tr_data["summary"]["fuzzy"], 1)
                    self.assertEqual(tr_data["summary"]["unsorted"], 1)
                    self.assertEqual(tr_data["summary"]["total"], 3)

                    # Фильтр по fuzzy
                    fuzzy_only = client.get("/api/yandex-disk/admin/transferred?routingStatus=fuzzy", headers=sen_h).json()
                    self.assertEqual(len(fuzzy_only["transfers"]), 1)
                    self.assertEqual(fuzzy_only["transfers"][0]["id"], "les_route_fuzzy")

                    # Загрузка дерева папок
                    tree_res = client.post("/api/yandex-disk/admin/folder-tree", headers=sen_h, json={})
                    self.assertEqual(tree_res.status_code, 200)
                    tree_data = tree_res.json()
                    self.assertTrue(tree_data["success"])
                    self.assertEqual(tree_data["effectiveRoot"], "disk:/Олимп/2026-2027")
                    self.assertEqual(tree_data["totalGroups"], 2)
                    self.assertEqual(tree_data["totalSubgroups"], 3)
                    self.assertNotIn("tok_route_secret", tree_res.text)

                    # Предпросмотр подбора папки
                    pm_res = client.post(
                        "/api/yandex-disk/admin/preview-match",
                        headers=sen_h,
                        json={
                            "title": "Школа 1347 : Истрия Начнающая : Крещение Руси",
                            "teacherName": "Анна Фокина",
                            "lessonDate": "2026-12-05T19:00:00Z",
                        },
                    )
                    self.assertEqual(pm_res.status_code, 200)
                    pm_data = pm_res.json()
                    self.assertTrue(pm_data["success"])
                    self.assertEqual(pm_data["match"]["routingStatus"], "fuzzy")
                    self.assertEqual(pm_data["match"]["matchedGroupFolder"], "Школа 1347")
                    self.assertIn("Анна_Фокина_Крещение_Руси_2026-12-05_19-00", pm_data["lectureSubfolderPath"])
                    self.assertEqual(pm_data["lectureSubfolderName"] + ".mp4", pm_data["lectureVideoFile"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
