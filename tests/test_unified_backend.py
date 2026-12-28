import asyncio
import gzip
import http.server
import json
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from fastapi.testclient import TestClient  # noqa: E402

import app_server  # noqa: E402
import fetch_talk  # noqa: E402
import py_db  # noqa: E402
import py_ktalk_sync  # noqa: E402
import yandex_disk_backend  # noqa: E402


class _ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


class _FolderMockState:
    def __init__(self, base_url_getter):
        self.base_url_getter = base_url_getter
        self.created_folders = []
        self.uploads = {}  # disk_path -> bytes
        self.published_paths = []
        self.op_polls = 0
        self.video_bytes = b"FAKE_MP4_LESSON_STREAM_" * 400
        self.transcript_text = "Преподаватель: Разберём задачу по комбинаторике.\nУченик: Понятно!"
        self.summary_text = "Итоги занятия: рассмотрен метод раскрасок."


def _make_folder_yd_handler(state: _FolderMockState):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, code, payload):
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_PUT(self):
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            base = state.base_url_getter()

            if parsed.path == "/v1/disk/resources":
                folder_p = (qs.get("path") or [""])[0]
                state.created_folders.append(folder_p)
                self._send_json(201, {"href": f"{base}/v1/disk/resources?path={folder_p}"})
                return

            if parsed.path.startswith("/upload-target"):
                disk_path = (qs.get("disk_path") or [""])[0]
                length = int(self.headers.get("Content-Length") or "0")
                state.uploads[disk_path] = self.rfile.read(length)
                self._send_json(202, {"operation_id": "op_folder_1"})
                return

            if parsed.path == "/v1/disk/resources/publish":
                pub_path = (qs.get("path") or [""])[0]
                state.published_paths.append(pub_path)
                self._send_json(200, {"href": f"{base}/v1/disk/resources?path={pub_path}"})
                return

            self._send_json(404, {"message": f"Unknown PUT {parsed.path}"})

        def do_GET(self):
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            base = state.base_url_getter()

            if parsed.path == "/v1/disk/resources/upload":
                target = (qs.get("path") or [""])[0]
                from urllib.parse import quote
                self._send_json(200, {
                    "href": f"{base}/upload-target?disk_path={quote(target)}",
                    "operation_id": "op_folder_1",
                    "method": "PUT",
                })
                return

            if parsed.path.startswith("/v1/disk/operations/"):
                state.op_polls += 1
                self._send_json(200, {"status": "success"})
                return

            if parsed.path == "/v1/disk/resources":
                req_path = (qs.get("path") or [""])[0]
                self._send_json(200, {
                    "path": req_path,
                    "name": req_path.split("/")[-1],
                    "type": "dir",
                    "public_url": "https://disk.yandex.ru/d/mock_lesson_folder_888",
                    "public_key": "pk_folder_888",
                    "resource_id": "res_folder_888",
                })
                return

            if parsed.path == "/v1/disk/public/resources":
                self._send_json(200, {
                    "type": "dir",
                    "name": "2026-12-01_Математика_Фокина",
                    "public_key": "pk_folder_888",
                    "resource_id": "res_folder_888",
                    "_embedded": {
                        "items": [
                            {
                                "type": "file",
                                "name": "lesson_video.mp4",
                                "path": "/lesson_video.mp4",
                                "mime_type": "video/mp4",
                                "media_type": "video",
                                "size": len(state.video_bytes),
                            },
                            {
                                "type": "file",
                                "name": "transcript.txt",
                                "path": "/transcript.txt",
                                "mime_type": "text/plain",
                                "size": len(state.transcript_text.encode("utf-8")),
                            },
                        ]
                    },
                })
                return

            if parsed.path == "/v1/disk/public/resources/download":
                item_path = (qs.get("path") or [""])[0]
                if "transcript" in item_path:
                    self._send_json(200, {"href": f"{base}/dl-transcript"})
                else:
                    self._send_json(200, {"href": f"{base}/dl-video"})
                return

            if parsed.path == "/dl-video":
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(len(state.video_bytes)))
                self.end_headers()
                self.wfile.write(state.video_bytes)
                return

            if parsed.path == "/dl-transcript":
                raw = state.transcript_text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if parsed.path == "/api/Domain/recordings":
                self._send_json(200, {
                    "recordings": [
                        {
                            "key": "rec_folder_sync_1",
                            "title": "Комбинаторика: 10 класс",
                            "description": "Инварианты и раскраски",
                            "createdDate": "2026-12-01T17:00:00Z",
                            "duration": 4500,
                            "createdBy": {
                                "firstname": "Анна",
                                "surname": "Фокина",
                                "login": "afokina",
                                "email": "fokina@olympiadpractices.ru",
                            },
                            "room": {"name": "Зал 1"},
                            "resolutions": ["900p"],
                            "hasTranscript": True,
                            "hasSummary": True,
                        }
                    ]
                })
                return

            if parsed.path == "/api/Domain/recordings/rec_folder_sync_1":
                self._send_json(200, {
                    "key": "rec_folder_sync_1",
                    "title": "Комбинаторика: 10 класс",
                    "description": "Инварианты и раскраски",
                    "createdDate": "2026-12-01T17:00:00Z",
                    "duration": 4500,
                    "createdBy": {
                        "firstname": "Анна",
                        "surname": "Фокина",
                        "login": "afokina",
                        "email": "fokina@olympiadpractices.ru",
                    },
                    "room": {"name": "Зал 1"},
                    "resolutions": ["900p"],
                    "hasTranscript": True,
                    "hasSummary": True,
                })
                return

            self._send_json(404, {"message": f"Unknown GET {parsed.path}"})

    return Handler


class TestUnifiedPythonBackend(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="olymp_unified_test_")
        self._orig_data_dir = os.environ.get("APP_DATA_DIR")
        self._orig_db_type = os.environ.get("DB_TYPE")
        os.environ["APP_DATA_DIR"] = self.tmp_dir
        os.environ["DB_TYPE"] = "sqlite"
        os.environ["TALK_API_KEY"] = ""
        os.environ["TALK_DOMAIN"] = ""
        os.environ["YANDEX_DISK_TOKEN"] = ""
        os.environ["YANDEX_DISK_FOLDER"] = "disk:/Олимпиадные Практики Тест"
        if py_db.db.initialized:
            asyncio.run(py_db.db.close())
        py_db.db.initialized = False
        py_db.db.sqlite_conn = None
        py_db.db.pg_pool = None

    def tearDown(self):
        yandex_disk_backend.set_runtime_disk_folder(None)
        if py_db.db.initialized:
            try:
                asyncio.run(py_db.db.close())
            except Exception:
                pass
        if self._orig_data_dir is None:
            os.environ.pop("APP_DATA_DIR", None)
        else:
            os.environ["APP_DATA_DIR"] = self._orig_data_dir
        if self._orig_db_type is None:
            os.environ.pop("DB_TYPE", None)
        else:
            os.environ["DB_TYPE"] = self._orig_db_type
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_ktalk_sync_creates_lessons_without_auto_ai_and_archives_subfolder(self):
        server_ref = {}

        def get_base():
            return f"http://127.0.0.1:{server_ref['port']}"

        state = _FolderMockState(get_base)
        server = _ReusableTCPServer(("127.0.0.1", 0), _make_folder_yd_handler(state))
        server_ref["port"] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        async def mock_download_all_artifacts(
            lecture_url,
            api_key,
            task_prefix="",
            artifacts_dir=None,
            **kwargs,
        ):
            out_dir = artifacts_dir or tempfile.gettempdir()
            os.makedirs(out_dir, exist_ok=True)
            v_path = os.path.join(out_dir, f"{task_prefix}_video.mp4")
            t_path = os.path.join(out_dir, f"{task_prefix}_transcript.txt")
            s_path = os.path.join(out_dir, f"{task_prefix}_summary.txt")
            with open(v_path, "wb") as vf:
                vf.write(state.video_bytes)
            with open(t_path, "w", encoding="utf-8") as tf:
                tf.write(state.transcript_text)
            with open(s_path, "w", encoding="utf-8") as sf:
                sf.write(state.summary_text)
            return {
                "video": v_path,
                "transcript": t_path,
                "summary": s_path,
                "video_error": None,
            }

        async def mock_sleep(_sec):
            return None

        async def run():
            db = py_db.db
            with patch.dict(os.environ, {"DB_TYPE": "sqlite"}):
                await db.init()

                sync_mgr = py_ktalk_sync.KtalkSyncManager()
                with patch.dict(os.environ, {"TALK_API_KEY": "test_talk_key", "TALK_DOMAIN": get_base()}):
                    res = await sync_mgr.sync_now()
                    self.assertTrue(res["success"], res)
                    self.assertEqual(res["addedCount"], 1)

                # ПРОВЕРКА №1: ИИ-проверки НЕ запускаются автоматически!
                self.assertEqual(await db.get_lecture_tasks(), [])

                lessons = await db.get_lessons(include_hidden=True)
                self.assertEqual(len(lessons), 1)
                les = lessons[0]
                self.assertEqual(les["recordingKey"], "rec_folder_sync_1")
                self.assertEqual(les["archiveStatus"], "pending")

                # ПРОВЕРКА №2: Автовыгрузка создаёт подпапку с видео + транскриптом + summary + metadata и публикует папку
                with patch.dict(os.environ, {
                    "TALK_API_KEY": "test_talk_key",
                    "YANDEX_DISK_TOKEN": "test_yd_token",
                    "YANDEX_DISK_FOLDER": "disk:/Олимпиадные Практики Тест",
                    "YANDEX_DISK_ALLOW_TEST_HTTP": "1",
                }), \
                     patch.object(fetch_talk, "download_all_artifacts_by_url", side_effect=mock_download_all_artifacts), \
                     patch.object(yandex_disk_backend.asyncio, "sleep", side_effect=mock_sleep):
                    arch_res = await yandex_disk_backend.archive_ktalk_lesson_to_yandex_disk(
                        les,
                        api_base=f"{get_base()}/v1/disk",
                    )

                self.assertEqual(arch_res["publicUrl"], "https://disk.yandex.ru/d/mock_lesson_folder_888")
                self.assertTrue(arch_res["hasTranscript"])
                # Проверяем, что создалась подпапка и в неё загружены все 4 файла
                self.assertTrue(any("2026-12-01" in p for p in state.created_folders))
                uploaded_names = {p.split("/")[-1] for p in state.uploads.keys()}
                self.assertIn("transcript.txt", uploaded_names)
                self.assertIn("summary.txt", uploaded_names)
                self.assertIn("ktalk_metadata.json", uploaded_names)
                self.assertTrue(any(n.endswith(".mp4") for n in uploaded_names))
                self.assertEqual(len(state.published_paths), 1)
                self.assertEqual(state.published_paths[0], arch_res["subfolderPath"])

                # ПРОВЕРКА №3: Скрытие урока («Не лекция») синхронизируется с ktalk_recordings и обратно
                await db.set_lesson_hidden(les["id"], True, "curator@olympiadpractices.ru")
                self.assertEqual(await db.get_unreviewed_ktalk_recordings(), [])
                hidden_recs = await db.get_hidden_ktalk_recordings()
                self.assertEqual(len(hidden_recs), 1)
                await db.mark_ktalk_recording_status("rec_folder_sync_1", "new")
                visible_lessons = await db.get_lessons(include_hidden=False)
                self.assertEqual(len(visible_lessons), 1)

                # ПРОВЕРКА №4: Ежедневный бэкап включает lessons, teachers и teacher_groups
                await db.ensure_teacher("Анна Фокина", subject="Комбинаторика")
                await db.ensure_teacher_group("Анна Фокина", "10 класс Всеросс", subject="Комбинаторика")
                b_res = await db.create_daily_full_backup()
                self.assertTrue(b_res["verified"])
                with gzip.open(b_res["snapshotPath"], "rb") as gz:
                    snap = json.loads(gz.read().decode("utf-8"))
                self.assertEqual(len(snap["lessons"]), 1)
                self.assertTrue(len(snap["teachers"]) >= 1)
                self.assertTrue(len(snap["teacherGroups"]) >= 1)
                await db.close()

        try:
            asyncio.run(run())
        finally:
            server.shutdown()
            server.server_close()

    def test_fastapi_lessons_external_filter_and_click_check_prioritizes_yandex_folder(self):
        server_ref = {}

        def get_base():
            return f"http://127.0.0.1:{server_ref['port']}"

        state = _FolderMockState(get_base)
        server = _ReusableTCPServer(("127.0.0.1", 0), _make_folder_yd_handler(state))
        server_ref["port"] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        orig_inspect = yandex_disk_backend.inspect_public_yandex_disk_resource

        async def mock_inspect(pub_url):
            return await orig_inspect(
                pub_url,
                api_base=f"{get_base()}/v1/disk",
            )

        try:
            with patch.dict(os.environ, {"YANDEX_DISK_ALLOW_TEST_HTTP": "1"}), \
                 patch.object(yandex_disk_backend, "inspect_public_yandex_disk_resource", side_effect=mock_inspect), \
                 patch.object(app_server, "trigger_ai_queue", return_value=None):
                with TestClient(app_server.app) as client:
                    senior_email = app_server.SUPERADMIN_EMAIL
                    token = app_server.create_session_token({
                        "id": "cur_superadmin",
                        "email": senior_email,
                        "fullName": "Admin",
                        "role": "senior_curator",
                    })
                    headers = {"Authorization": f"Bearer {token}"}

                    # Добавляем внешнее занятие (преподаватель выложил в папку вне Контур.Толка)
                    create_res = client.post(
                        "/api/lessons",
                        headers=headers,
                        json={
                            "yandexFolderUrl": "https://disk.yandex.ru/d/mock_lesson_folder_888",
                            "teacherName": "Анна Фокина",
                            "groupName": "10 класс Всеросс",
                            "subject": "Комбинаторика",
                            "lessonDate": "2026-12-01 18:00",
                        },
                    )
                    self.assertEqual(create_res.status_code, 200, create_res.text)
                    les = create_res.json()["lesson"]
                    self.assertEqual(les["sourceType"], "external")
                    self.assertTrue(les["hasVideo"])
                    self.assertTrue(les["hasTranscript"])

                    # Проверка фильтрации по преподавателю и группе
                    flt_res = client.get(
                        "/api/lessons",
                        headers=headers,
                        params={"teacherName": "Анна Фокина", "groupName": "10 класс Всеросс"},
                    )
                    self.assertEqual(flt_res.status_code, 200)
                    self.assertEqual(len(flt_res.json()["lessons"]), 1)

                    empty_flt = client.get(
                        "/api/lessons",
                        headers=headers,
                        params={"groupName": "Несуществующая группа"},
                    )
                    self.assertEqual(len(empty_flt.json()["lessons"]), 0)

                    # Запуск ИИ-проверки по клику — задача должна получить именно yandexFolderUrl!
                    chk_res = client.post(
                        f"/api/lessons/{les['id']}/check",
                        headers=headers,
                        json={
                            "teacherName": "Анна Фокина",
                            "groupName": "10 класс Всеросс",
                            "subject": "Комбинаторика",
                        },
                    )
                    self.assertEqual(chk_res.status_code, 200, chk_res.text)
                    task = chk_res.json()["task"]
                    self.assertEqual(task["lectureUrl"], "https://disk.yandex.ru/d/mock_lesson_folder_888")
                    self.assertEqual(task["lessonId"], les["id"])

                    # Аналитика по преподавателям и группам
                    an_res = client.get("/api/analytics/summary", headers=headers)
                    self.assertEqual(an_res.status_code, 200)
                    an_json = an_res.json()
                    self.assertEqual(an_json["totals"]["totalLessons"], 1)
                    self.assertEqual(an_json["totals"]["readyOnDisk"], 1)
                    self.assertEqual(an_json["groupStats"][0]["groupName"], "10 класс Всеросс")
        finally:
            server.shutdown()
            server.server_close()

    def test_testing_mode_archives_only_latest_ktalk_lecture_and_skips_older(self):
        archived_ids = []

        async def fake_archive(lesson, progress_cb=None):
            archived_ids.append(lesson["id"])
            return {
                "subfolderPath": f"disk:/Тест/{lesson['id']}",
                "publicUrl": f"https://disk.yandex.ru/d/{lesson['id']}",
                "publicKey": f"pk_{lesson['id']}",
                "resourceId": f"res_{lesson['id']}",
                "videoFile": "video.mp4",
                "transcriptFile": "transcript.txt",
                "hasVideo": True,
                "hasTranscript": True,
                "fileSizeBytes": 12345,
            }

        async def run():
            db = py_db.db
            await db.init()
            for lid, dt in [
                ("les_old_1", "2026-11-10T10:00:00Z"),
                ("les_mid_2", "2026-11-20T10:00:00Z"),
                ("les_new_3", "2026-12-05T10:00:00Z"),
            ]:
                await db.upsert_lesson(
                    {
                        "id": lid,
                        "sourceType": "ktalk",
                        "recordingKey": f"rk_{lid}",
                        "ktalkUrl": f"https://olymp.ktalk.ru/recordings/rk_{lid}",
                        "title": f"Лекция {lid}",
                        "lessonDate": dt,
                        "archiveStatus": "pending",
                        "archiveProgressPct": 0,
                        "isHidden": False,
                        "createdAt": dt,
                        "updatedAt": dt,
                    },
                    sync_backup=False,
                )

            with patch.dict(os.environ, {
                "TESTING_MODE": "true",
                "YANDEX_DISK_TOKEN": "tok_test",
                "TALK_API_KEY": "talk_test",
            }), patch.object(yandex_disk_backend, "archive_ktalk_lesson_to_yandex_disk", side_effect=fake_archive):
                await app_server._process_archive_queue_loop()

                # В режиме TESTING_MODE=true при старте и автосинхронизации ни одна лекция не уходит автоматически
                self.assertEqual(archived_ids, [])
                for lid in ("les_new_3", "les_mid_2", "les_old_1"):
                    les_cur = await db.get_lesson_by_id(lid)
                    self.assertEqual(les_cur["archiveStatus"], "skipped_test")
                    self.assertIn("TESTING_MODE=true", les_cur["archiveError"])

                # Ручной запуск конкретной пропущенной лекции работает даже в режиме TESTING_MODE=true
                les_old = await db.get_lesson_by_id("les_old_1")
                await db.upsert_lesson({**les_old, "archiveStatus": "pending", "archiveError": None}, sync_backup=False)
                app_server._archive_queue_force_once = True
                await app_server._process_archive_queue_loop()
                self.assertEqual(archived_ids, ["les_old_1"])
                les_old_after = await db.get_lesson_by_id("les_old_1")
                self.assertEqual(les_old_after["archiveStatus"], "ready")

            await db.close()

        asyncio.run(run())

    def test_production_mode_archives_all_pending_ktalk_lessons(self):
        archived_ids = []

        async def fake_archive(lesson, progress_cb=None):
            archived_ids.append(lesson["id"])
            return {
                "subfolderPath": f"disk:/Прод/{lesson['id']}",
                "publicUrl": f"https://disk.yandex.ru/d/{lesson['id']}",
                "publicKey": f"pk_{lesson['id']}",
                "resourceId": f"res_{lesson['id']}",
                "videoFile": "video.mp4",
                "transcriptFile": None,
                "hasVideo": True,
                "hasTranscript": False,
                "fileSizeBytes": 1000,
            }

        async def run():
            db = py_db.db
            await db.init()
            for lid, dt in [
                ("les_prod_1", "2026-11-10T10:00:00Z"),
                ("les_prod_2", "2026-11-20T10:00:00Z"),
                ("les_prod_3", "2026-12-05T10:00:00Z"),
            ]:
                await db.upsert_lesson(
                    {
                        "id": lid,
                        "sourceType": "ktalk",
                        "recordingKey": f"rk_{lid}",
                        "ktalkUrl": f"https://olymp.ktalk.ru/recordings/rk_{lid}",
                        "title": f"Лекция {lid}",
                        "lessonDate": dt,
                        "archiveStatus": "pending",
                        "archiveProgressPct": 0,
                        "isHidden": False,
                        "createdAt": dt,
                        "updatedAt": dt,
                    },
                    sync_backup=False,
                )

            with patch.dict(os.environ, {
                "TESTING_MODE": "false",
                "YANDEX_DISK_TOKEN": "tok_prod",
                "TALK_API_KEY": "talk_prod",
            }), patch.object(yandex_disk_backend, "archive_ktalk_lesson_to_yandex_disk", side_effect=fake_archive):
                await app_server._process_archive_queue_loop()

            self.assertEqual(archived_ids, ["les_prod_1", "les_prod_2", "les_prod_3"])
            for lid in ("les_prod_1", "les_prod_2", "les_prod_3"):
                les = await db.get_lesson_by_id(lid)
                self.assertEqual(les["archiveStatus"], "ready")
            await db.close()

        asyncio.run(run())

    def test_missing_yandex_token_surfaces_full_error_and_testing_mode_in_api(self):
        async def run():
            db = py_db.db
            await db.init()
            for lid, dt in [
                ("les_notok_old", "2026-11-01T10:00:00Z"),
                ("les_notok_new", "2026-12-05T12:00:00Z"),
            ]:
                await db.upsert_lesson(
                    {
                        "id": lid,
                        "sourceType": "ktalk",
                        "recordingKey": f"rk_{lid}",
                        "ktalkUrl": f"https://olymp.ktalk.ru/recordings/rk_{lid}",
                        "title": f"Урок {lid}",
                        "lessonDate": dt,
                        "archiveStatus": "pending",
                        "archiveProgressPct": 0,
                        "isHidden": False,
                        "createdAt": dt,
                        "updatedAt": dt,
                    },
                    sync_backup=False,
                )

            with patch.dict(os.environ, {
                "TESTING_MODE": "false",
                "YANDEX_DISK_TOKEN": "",
                "TALK_API_KEY": "talk_present",
            }):
                await app_server._process_archive_queue_loop()

            newest = await db.get_lesson_by_id("les_notok_new")
            older = await db.get_lesson_by_id("les_notok_old")
            self.assertEqual(newest["archiveStatus"], "failed")
            self.assertIn("YANDEX_DISK_TOKEN", newest["archiveError"])
            self.assertEqual(older["archiveStatus"], "failed")

            logs = await db.get_audit_logs(50)
            self.assertTrue(any(l["action"] == "LESSON_ARCHIVE_FAILED" and l["target"] == "les_notok_new" for l in logs))
            await db.close()

        asyncio.run(run())

        with patch.dict(os.environ, {"TESTING_MODE": "true", "YANDEX_DISK_TOKEN": ""}), \
             patch.object(app_server, "trigger_archive_queue", return_value=None):
            with TestClient(app_server.app) as client:
                cfg = client.get("/api/config").json()
                self.assertTrue(cfg["testingMode"])
                self.assertFalse(cfg["yandexDiskConfigured"])

                token = app_server.create_session_token({
                    "id": "cur_superadmin",
                    "email": app_server.SUPERADMIN_EMAIL,
                    "fullName": "Admin",
                    "role": "senior_curator",
                })
                res_les = client.get("/api/lessons", headers={"Authorization": f"Bearer {token}"}).json()
                self.assertTrue(res_les["testingMode"])
                self.assertFalse(res_les["yandexDiskConfigured"])

    def test_yandex_disk_long_error_body_is_preserved_in_archive_error(self):
        long_marker = "DETAILED_YD_MARKER_" + ("X" * 620) + "_END_OF_ERROR"

        class LongErrorHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                raw = json.dumps({"error": "DiskNotFoundError", "message": "Not found"}, ensure_ascii=False).encode("utf-8")
                self.send_response(404)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_PUT(self):
                raw = json.dumps({"error": "DiskError", "description": long_marker}, ensure_ascii=False).encode("utf-8")
                self.send_response(507)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = _ReusableTCPServer(("127.0.0.1", 0), LongErrorHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        async def mock_download_all_artifacts(lecture_url, api_key, task_prefix="", artifacts_dir=None, **kwargs):
            out_dir = artifacts_dir or tempfile.gettempdir()
            os.makedirs(out_dir, exist_ok=True)
            v_path = os.path.join(out_dir, f"{task_prefix}_v.mp4")
            with open(v_path, "wb") as f:
                f.write(b"VIDEO_BYTES" * 100)
            return {"video": v_path, "transcript": None, "summary": None, "video_error": None}

        async def run():
            db = py_db.db
            await db.init()
            les = await db.upsert_lesson(
                {
                    "id": "les_long_err_1",
                    "sourceType": "ktalk",
                    "recordingKey": "rk_long_err",
                    "ktalkUrl": "https://olymp.ktalk.ru/recordings/rk_long_err",
                    "title": "Урок с длинной ошибкой",
                    "lessonDate": "2026-12-05T12:00:00Z",
                    "archiveStatus": "pending",
                    "isHidden": False,
                },
                sync_backup=False,
            )

            with patch.dict(os.environ, {
                "YANDEX_DISK_TOKEN": "tok_ok",
                "TALK_API_KEY": "talk_ok",
                "YANDEX_DISK_FOLDER": "disk:/Тест",
            }), patch.object(fetch_talk, "download_all_artifacts_by_url", side_effect=mock_download_all_artifacts):
                try:
                    await yandex_disk_backend.archive_ktalk_lesson_to_yandex_disk(
                        les,
                        api_base=f"http://127.0.0.1:{port}/v1/disk",
                    )
                    self.fail("Ожидалась ошибка HTTP 507")
                except RuntimeError as exc:
                    msg = str(exc)
                    self.assertIn("END_OF_ERROR", msg)
                    self.assertGreater(len(msg), 650)

            await db.close()

        try:
            asyncio.run(run())
        finally:
            server.shutdown()
            server.server_close()

    def test_senior_yandex_disk_admin_settings_rbac_persistence_and_connection_check(self):
        class AdminYdMockHandler(http.server.BaseHTTPRequestHandler):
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
                if parsed.path == "/v1/disk/":
                    self._send_json(200, {
                        "user": {"login": "olymp.admin", "display_name": "Олимпиадные Практики"},
                        "total_space": 100 * 1024 * 1024 * 1024,
                        "used_space": 25 * 1024 * 1024 * 1024,
                        "trash_size": 512 * 1024 * 1024,
                        "is_paid": True,
                    })
                    return
                if parsed.path == "/v1/disk/resources":
                    req_path = (qs.get("path") or [""])[0]
                    self._send_json(200, {
                        "path": req_path,
                        "name": req_path.split("/")[-1],
                        "type": "dir",
                        "public_url": "https://disk.yandex.ru/d/shared_root_777",
                        "_embedded": {
                            "total": 2,
                            "items": [
                                {"name": "2026-12-05_Комбинаторика", "type": "dir", "path": f"{req_path}/2026-12-05_Комбинаторика"},
                                {"name": "readme.txt", "type": "file", "path": f"{req_path}/readme.txt", "size": 128},
                            ],
                        },
                    })
                    return
                self._send_json(404, {"message": f"Unknown GET {parsed.path}"})

        server = _ReusableTCPServer(("127.0.0.1", 0), AdminYdMockHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        orig_inspect_admin = yandex_disk_backend.inspect_admin_disk_and_folder

        async def mock_inspect_admin(folder_path=None, create_if_missing=False):
            return await orig_inspect_admin(
                folder_path=folder_path,
                create_if_missing=create_if_missing,
                api_base=f"http://127.0.0.1:{port}/v1/disk",
            )

        try:
            with patch.dict(os.environ, {"TESTING_MODE": "false", "YANDEX_DISK_TOKEN": "secret_yd_tok_123"}), \
                 patch.object(app_server, "trigger_archive_queue", return_value=None), \
                 patch.object(yandex_disk_backend, "inspect_admin_disk_and_folder", side_effect=mock_inspect_admin):
                with TestClient(app_server.app) as client:
                    # Создаём обычного куратора для проверки RBAC
                    asyncio.run(py_db.db.insert_curator({
                        "id": "cur_reg_yd_1",
                        "email": "regular.yd@olympiadpractices.ru",
                        "fullName": "Regular Curator",
                        "role": "curator",
                        "status": "active",
                        "addedBy": app_server.SUPERADMIN_EMAIL,
                    }))
                    reg_token = app_server.create_session_token({
                        "id": "cur_reg_yd_1",
                        "email": "regular.yd@olympiadpractices.ru",
                        "fullName": "Regular Curator",
                        "role": "curator",
                    })
                    senior_token = app_server.create_session_token({
                        "id": "cur_superadmin",
                        "email": app_server.SUPERADMIN_EMAIL,
                        "fullName": "Admin",
                        "role": "senior_curator",
                    })
                    reg_headers = {"Authorization": f"Bearer {reg_token}"}
                    senior_headers = {"Authorization": f"Bearer {senior_token}"}

                    # 1. Обычный куратор получает 403 Forbidden на все админские эндпоинты Яндекс.Диска
                    self.assertEqual(client.get("/api/yandex-disk/admin/settings", headers=reg_headers).status_code, 403)
                    self.assertEqual(client.put("/api/yandex-disk/admin/settings", headers=reg_headers, json={"diskFolder": "disk:/X"}).status_code, 403)
                    self.assertEqual(client.post("/api/yandex-disk/admin/test-connection", headers=reg_headers, json={}).status_code, 403)
                    self.assertEqual(client.post("/api/yandex-disk/admin/run-queue", headers=reg_headers, json={}).status_code, 403)

                    # 2. Защита от path traversal '..'
                    bad_res = client.put("/api/yandex-disk/admin/settings", headers=senior_headers, json={"diskFolder": "disk:/../etc"})
                    self.assertEqual(bad_res.status_code, 400)

                    # 3. Старший куратор обновляет корневую папку и включает тестовый мод
                    put_res = client.put(
                        "/api/yandex-disk/admin/settings",
                        headers=senior_headers,
                        json={
                            "diskFolder": "Общая папка/Архив 2026",
                            "testingModePolicy": "test",
                            "autoArchiveEnabled": True,
                        },
                    )
                    self.assertEqual(put_res.status_code, 200, put_res.text)
                    put_json = put_res.json()
                    self.assertEqual(put_json["settings"]["diskFolder"], "disk:/Общая папка/Архив 2026")
                    self.assertEqual(put_json["settings"]["testingModePolicy"], "test")
                    self.assertTrue(put_json["effectiveTestingMode"])
                    self.assertEqual(yandex_disk_backend.get_configured_disk_folder(), "disk:/Общая папка/Архив 2026")

                    # Проверяем отражение в /api/config и /api/lessons
                    cfg = client.get("/api/config").json()
                    self.assertEqual(cfg["yandexDiskFolder"], "disk:/Общая папка/Архив 2026")
                    self.assertTrue(cfg["testingMode"])

                    # 4. Проверяем диагностику подключения к Диску (секрет не утекает, квота и содержимое папки видны)
                    chk = client.post(
                        "/api/yandex-disk/admin/test-connection",
                        headers=senior_headers,
                        json={"diskFolder": "disk:/Общая папка/Архив 2026"},
                    )
                    self.assertEqual(chk.status_code, 200, chk.text)
                    chk_json = chk.json()
                    self.assertTrue(chk_json["success"])
                    self.assertTrue(chk_json["folderExists"])
                    self.assertEqual(chk_json["disk"]["login"], "olymp.admin")
                    self.assertEqual(len(chk_json["folderItems"]), 2)
                    self.assertNotIn("secret_yd_tok_123", chk.text)

                    # 5. Настройки сохраняются в ежедневном бэкапе
                    b_res = asyncio.run(py_db.db.create_daily_full_backup())
                    self.assertTrue(b_res["verified"])
                    with gzip.open(b_res["snapshotPath"], "rb") as gz:
                        snap = json.loads(gz.read().decode("utf-8"))
                    self.assertEqual(
                        snap["criteriaConfigs"]["yandex_disk_settings"]["diskFolder"],
                        "disk:/Общая папка/Архив 2026",
                    )
        finally:
            server.shutdown()
            server.server_close()

    def test_ktalk_none_tracks_and_chunks_do_not_drop_downloaded_video(self):
        # Проверяем, что None внутри transcriptionV2 / tracks / chunks / speaker / shortSummaryV2
        # не вызывает TypeError: 'NoneType' object is not iterable и не теряет скачанное видео.
        res_empty = fetch_talk.process_and_save_text_artifacts(
            {
                "transcriptionV2": {"tracks": None},
                "shortSummaryV2": {"chunks": None},
            },
            "rec_none_test",
            self.tmp_dir,
            file_prefix="arch",
        )
        self.assertEqual(res_empty, {"transcript": None, "summary": None})

        res_partial = fetch_talk.process_and_save_text_artifacts(
            {
                "transcriptionV2": {
                    "tracks": [
                        None,
                        {"speaker": None, "chunks": None},
                        {
                            "speaker": {"userInfo": None, "anonymousName": "Гость"},
                            "chunks": [
                                None,
                                {"startTimeOffsetInMillis": 12000, "text": "Разбираем задачу 1"},
                            ],
                        },
                    ]
                },
                "shortSummaryV2": None,
            },
            "rec_none_partial",
            self.tmp_dir,
            file_prefix="arch",
        )
        self.assertIsNotNone(res_partial["transcript"])
        self.assertIsNone(res_partial["summary"])
        with open(res_partial["transcript"], "r", encoding="utf-8") as tf:
            txt = tf.read()
        self.assertIn("Гость: Разбираем задачу 1", txt)

        async def mock_dl_video(_client, _base, _key, _api_key, output_path, **_kwargs):
            with open(output_path, "wb") as vf:
                vf.write(b"FAKE_VIDEO_DATA" * 50)
            return True

        async def mock_get_text(_client, _base, _key, _api_key):
            return {"transcriptionV2": {"tracks": None}, "shortSummaryV2": None}

        async def run_dl():
            with patch.object(fetch_talk, "download_talk_video", side_effect=mock_dl_video), \
                 patch.object(fetch_talk, "get_text_artifacts", side_effect=mock_get_text):
                return await fetch_talk.download_all_artifacts_by_url(
                    "https://olymp.ktalk.ru/recordings/rec_none_vid",
                    "fake_key",
                    task_prefix="arch",
                    artifacts_dir=self.tmp_dir,
                )

        dl_res = asyncio.run(run_dl())
        self.assertIsNotNone(dl_res["video"])
        self.assertTrue(os.path.exists(dl_res["video"]))
        self.assertIsNone(dl_res["video_error"])
        self.assertIsNone(dl_res["transcript"])
        self.assertIsNone(dl_res["summary"])

    def test_run_single_ai_pipeline_task_unpacks_wrapped_json_and_guards_missing_score(self):
        class _FakeStream:
            def __init__(self, data: bytes):
                self._buf = data
                self._done = False

            async def readline(self) -> bytes:
                if self._done or not self._buf:
                    return b""
                if b"\n" in self._buf:
                    head, rest = self._buf.split(b"\n", 1)
                    self._buf = rest
                    return head + b"\n"
                self._done = True
                return self._buf

            async def read(self, _n: int = -1) -> bytes:
                if self._done:
                    return b""
                self._done = True
                return self._buf

        class _FakeProc:
            def __init__(self, stdout_bytes: bytes, stderr_bytes: bytes = b"", returncode: int = 0):
                self.stdout = _FakeStream(stdout_bytes)
                self.stderr = _FakeStream(stderr_bytes)
                self.returncode = returncode

            async def wait(self):
                return self.returncode

        async def run():
            db = py_db.db
            await db.init()

            # 1. Успешный вложенный JSON {"success": true, "task": {...}}
            ok_task_id = "lec_unpack_ok"
            await db.insert_lecture_task({
                "id": ok_task_id,
                "lectureUrl": "https://disk.yandex.ru/d/ok_1",
                "teacherName": "Анна Фокина",
                "subject": "Экономика",
                "groupName": "10 класс",
                "status": "pending",
                "progressPct": 0,
                "curatorEmail": app_server.SUPERADMIN_EMAIL,
            })
            ok_payload = json.dumps({
                "success": True,
                "task": {
                    "id": ok_task_id,
                    "status": "completed",
                    "totalScore": 88,
                    "aiModel": "GigaChat-2-Pro",
                    "positiveHighlights": ["Сильный разбор"],
                    "recommendations": ["Держать темп"],
                    "criteria": [{"id": 1, "text": "К1", "passed": True, "score": 5}],
                    "criticalViolations": [],
                    "tokenUsage": {"totalTokens": 74500},
                    "applicableCount": 1,
                    "earnedPoints": 5,
                    "maxPoints": 5,
                    "framesUploaded": 18,
                    "framesPlanned": 20,
                },
            }, ensure_ascii=False).encode("utf-8")

            async def fake_spawn_ok(*args, **kwargs):
                return _FakeProc(ok_payload, b"", 0)

            with patch.object(asyncio, "create_subprocess_exec", side_effect=fake_spawn_ok):
                await app_server._run_single_ai_pipeline_task(await db.get_lecture_task_by_id(ok_task_id))

            ok_saved = await db.get_lecture_task_by_id(ok_task_id)
            self.assertEqual(ok_saved["status"], "completed")
            self.assertEqual(ok_saved["totalScore"], 88)
            self.assertEqual(ok_saved["aiModel"], "GigaChat-2-Pro")
            self.assertEqual(ok_saved["tokenUsage"]["totalTokens"], 74500)
            self.assertEqual(len(ok_saved["criteria"]), 1)

            # 2. Вложенный отказ {"success": true, "task": {"status": "failed", ...}}
            fail_task_id = "lec_unpack_fail"
            await db.insert_lecture_task({
                "id": fail_task_id,
                "lectureUrl": "https://disk.yandex.ru/d/fail_1",
                "teacherName": "Арслан Абдразаков",
                "subject": "Экономика",
                "groupName": "7-8 класс",
                "status": "pending",
                "progressPct": 0,
                "curatorEmail": app_server.SUPERADMIN_EMAIL,
            })
            fail_payload = json.dumps({
                "success": True,
                "task": {
                    "id": fail_task_id,
                    "status": "failed",
                    "errorMessage": "GigaChat-2-Pro: отказ по фильтру безопасности (blacklist)",
                    "isCorrupted": False,
                    "modelAttempts": [{"model": "GigaChat-2-Pro", "status": "refused"}],
                },
            }, ensure_ascii=False).encode("utf-8")

            async def fake_spawn_fail(*args, **kwargs):
                return _FakeProc(fail_payload, b"", 0)

            with patch.object(asyncio, "create_subprocess_exec", side_effect=fake_spawn_fail):
                await app_server._run_single_ai_pipeline_task(await db.get_lecture_task_by_id(fail_task_id))

            fail_saved = await db.get_lecture_task_by_id(fail_task_id)
            self.assertEqual(fail_saved["status"], "failed")
            self.assertIsNone(fail_saved["totalScore"])
            self.assertIn("blacklist", fail_saved["errorMessage"])

            # 3. Защита от пустого completed без totalScore
            empty_task_id = "lec_unpack_empty"
            await db.insert_lecture_task({
                "id": empty_task_id,
                "lectureUrl": "https://disk.yandex.ru/d/empty_1",
                "teacherName": "Георгий Кожин",
                "subject": "Экономика",
                "groupName": "7-8 класс",
                "status": "pending",
                "progressPct": 0,
                "curatorEmail": app_server.SUPERADMIN_EMAIL,
            })
            empty_payload = json.dumps({
                "success": True,
                "task": {"id": empty_task_id, "status": "completed", "totalScore": None, "criteria": []},
            }, ensure_ascii=False).encode("utf-8")

            async def fake_spawn_empty(*args, **kwargs):
                return _FakeProc(empty_payload, b"", 0)

            with patch.object(asyncio, "create_subprocess_exec", side_effect=fake_spawn_empty):
                await app_server._run_single_ai_pipeline_task(await db.get_lecture_task_by_id(empty_task_id))

            empty_saved = await db.get_lecture_task_by_id(empty_task_id)
            self.assertEqual(empty_saved["status"], "failed")
            self.assertTrue(empty_saved["isCorrupted"])
            self.assertIn("totalScore", empty_saved["errorMessage"])
            self.assertIn("lec_unpack_empty", empty_saved["rawBrokenResponse"])

            await db.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main(verbosity=2)

