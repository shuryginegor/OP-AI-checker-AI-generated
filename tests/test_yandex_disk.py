import asyncio
import http.server
import json
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import types
import unittest
from urllib.parse import urlparse, parse_qs
from unittest.mock import patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import ai_gigachat
import fetch_talk
import file_processing
import ktalk_gigachat_pipeline
import yandex_disk_backend


class _ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


class _MockYandexDiskServerState:
    def __init__(self, base_url_getter):
        self.base_url_getter = base_url_getter
        self.uploaded_bytes = b""
        self.uploaded_path = None
        self.created_folders = []
        self.op_polls = 0
        self.fail_publish = False
        self.public_video_bytes = b"FAKE_MP4_VIDEO_DATA_" * 600
        self.public_res_type = "file"
        self.public_mime = "video/mp4"
        self.public_name = "Олимпиадная_математика_10кл.mp4"


def _make_yd_handler(state: _MockYandexDiskServerState):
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

            if parsed.path == "/upload-target":
                length = int(self.headers.get("Content-Length") or "0")
                state.uploaded_bytes = self.rfile.read(length)
                self._send_json(202, {"operation_id": "op_test_202"})
                return

            if parsed.path == "/v1/disk/resources/publish":
                if state.fail_publish:
                    self._send_json(500, {"message": "Publish failed"})
                    return
                self._send_json(200, {"href": f"{base}/v1/disk/resources"})
                return

            self._send_json(404, {"message": f"Unknown PUT {parsed.path}"})

        def do_GET(self):
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            base = state.base_url_getter()

            if parsed.path == "/v1/disk/resources/upload":
                state.uploaded_path = (qs.get("path") or [""])[0]
                self._send_json(200, {
                    "href": f"{base}/upload-target",
                    "operation_id": "op_test_202",
                    "method": "PUT",
                })
                return

            if parsed.path.startswith("/v1/disk/operations/"):
                state.op_polls += 1
                st = "in-progress" if state.op_polls == 1 else "success"
                self._send_json(200, {"status": st})
                return

            if parsed.path == "/v1/disk/resources":
                req_path = (qs.get("path") or [""])[0]
                self._send_json(200, {
                    "path": req_path,
                    "name": req_path.split("/")[-1],
                    "size": len(state.uploaded_bytes),
                    "public_url": "https://disk.yandex.ru/i/test_public_123",
                    "public_key": "pk_test_123",
                    "resource_id": "res_test_123",
                })
                return

            if parsed.path == "/v1/disk/public/resources":
                self._send_json(200, {
                    "type": state.public_res_type,
                    "name": state.public_name,
                    "mime_type": state.public_mime,
                    "media_type": "video" if state.public_mime.startswith("video/") else "unknown",
                    "size": len(state.public_video_bytes),
                })
                return

            if parsed.path == "/v1/disk/public/resources/download":
                self._send_json(200, {"href": f"{base}/download-binary"})
                return

            if parsed.path == "/download-binary":
                data = state.public_video_bytes
                total = len(data)
                rng = self.headers.get("Range")
                if not rng:
                    # Первая попытка отдаёт половину байт (проверяем Range-докачку!)
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Length", str(total))
                    self.end_headers()
                    self.wfile.write(data[: total // 2])
                    return
                start = int(rng.replace("bytes=", "").split("-")[0])
                rem = data[start:]
                self.send_response(206)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Range", f"bytes {start}-{total - 1}/{total}")
                self.send_header("Content-Length", str(len(rem)))
                self.end_headers()
                self.wfile.write(rem)
                return

            self._send_json(404, {"message": f"Unknown GET {parsed.path}"})

    return Handler


class TestYandexDiskIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="olymp_yd_test_")
        self._orig_data_dir = ktalk_gigachat_pipeline.DATA_DIR
        self._orig_settings_path = ai_gigachat.AI_SETTINGS_PATH
        ktalk_gigachat_pipeline.DATA_DIR = self.tmp_dir
        ai_gigachat.AI_SETTINGS_PATH = os.path.join(self.tmp_dir, "ai_settings.json")

    def tearDown(self):
        ktalk_gigachat_pipeline.DATA_DIR = self._orig_data_dir
        ai_gigachat.AI_SETTINGS_PATH = self._orig_settings_path
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_rich_filename_generation_and_sanitization(self):
        meta = {
            "recordingKey": "rec_998877",
            "title": "Олимпиадная комбинаторика: 10 класс",
            "description": "Разбор инвариантов и раскрасок",
            "createdDate": "2026-11-20T16:30:00Z",
            "duration": "1 ч 25 мин",
            "authorName": "Иван Петров",
            "authorLogin": "ipetrov",
            "authorEmail": "i.petrov@olympiadpractices.ru",
            "roomName": "Комната 10-А",
        }
        name = yandex_disk_backend.build_default_yandex_disk_filename(meta)
        sub_name = yandex_disk_backend.build_ktalk_subfolder_name(meta)
        self.assertTrue(name.endswith(".mp4"))
        self.assertEqual(name[:-4], sub_name)
        self.assertIn("2026-11-20_16-30", name)
        self.assertIn("Олимпиадная_комбинаторика", name)
        self.assertIn("Разбор_инвариантов_и_раскрасок", name)
        self.assertIn("Иван_Петров", name)
        self.assertIn("ipetrov", name)
        self.assertIn("Комната_10-А", name)
        self.assertIn("1ч25мин", name)

        # Строгий порядок: преподаватель -> название встречи -> дата -> остальное
        idx_teacher = name.index("Иван_Петров")
        idx_title = name.index("Олимпиадная_комбинаторика")
        idx_date = name.index("2026-11-20_16-30")
        idx_rest = name.index("Разбор_инвариантов_и_раскрасок")
        self.assertLess(idx_teacher, idx_title)
        self.assertLess(idx_title, idx_date)
        self.assertLess(idx_date, idx_rest)

        # Защита от path traversal и опасных символов
        evil = yandex_disk_backend.sanitize_filename("../../secret/folder\\Лекция <1>: тест?*..\x00.mkv")
        self.assertNotIn("..", evil)
        self.assertNotIn("/", evil)
        self.assertNotIn("\\", evil)
        self.assertNotIn("<", evil)
        self.assertNotIn(">", evil)
        self.assertTrue(evil.endswith(".mkv"))

    def test_modular_path_resolver_flat_folder(self):
        folder, full_path = yandex_disk_backend.resolve_target_disk_path(
            "disk:/Лекции КТалк/../Архив/",
            "2026-11-20_Разбор_задач.mp4",
            {"subject": "Математика"},
        )
        self.assertEqual(folder, "disk:/Лекции КТалк/Архив")
        self.assertEqual(full_path, "disk:/Лекции КТалк/Архив/2026-11-20_Разбор_задач.mp4")

    def test_url_validation_and_ssrf_protection(self):
        self.assertTrue(yandex_disk_backend.is_yandex_disk_url("https://disk.yandex.ru/i/AbCdEf123"))
        self.assertTrue(yandex_disk_backend.is_yandex_disk_url("https://yadi.sk/d/XYZ"))
        self.assertFalse(yandex_disk_backend.is_yandex_disk_url("https://olymp.ktalk.ru/recordings/123"))

        self.assertEqual(
            yandex_disk_backend.validate_yandex_disk_public_url("https://disk.yandex.ru/i/AbCdEf123"),
            "https://disk.yandex.ru/i/AbCdEf123",
        )
        with self.assertRaises(ValueError):
            yandex_disk_backend.validate_yandex_disk_public_url("http://disk.yandex.ru/i/AbCdEf123")
        with self.assertRaises(ValueError):
            yandex_disk_backend.validate_yandex_disk_public_url("https://evil.example.com/i/AbCdEf123")
        with self.assertRaises(ValueError):
            yandex_disk_backend.validate_yandex_disk_public_url("https://disk.yandex.ru/")

        with patch.dict(os.environ, {"YANDEX_DISK_ALLOW_TEST_HTTP": "0"}):
            for bad in ("http://127.0.0.1:8080/a", "https://127.0.0.1/a", "https://169.254.169.254/latest", "https://10.0.0.5/x"):
                with self.assertRaises(ValueError):
                    yandex_disk_backend.assert_safe_remote_url(bad, require_https=True)

    def test_repository_confirmed_flag_visibility_sync_and_docker_backup_hydration(self):
        async def run():
            repo = yandex_disk_backend.YandexDiskRepository(data_dir=self.tmp_dir)
            with patch.dict(os.environ, {"DB_TYPE": "sqlite"}):
                await repo.init_db()
                # Создаём ktalk_recordings для проверки видимости (new + submitted видны, hidden скрыта)
                with repo._db_lock:
                    repo.sqlite_conn.executescript(
                        """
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
                        """
                    )
                    repo.sqlite_conn.execute(
                        "INSERT INTO ktalk_recordings (recording_key, lecture_url, title, created_date, author_name, status) VALUES (?, ?, ?, ?, ?, ?)",
                        ("rec_visible_new", "https://olymp.ktalk.ru/recordings/rec_visible_new", "Новая лекция", "2026-11-20T10:00:00Z", "Иван Иванов", "new"),
                    )
                    repo.sqlite_conn.execute(
                        "INSERT INTO ktalk_recordings (recording_key, lecture_url, title, created_date, author_name, status) VALUES (?, ?, ?, ?, ?, ?)",
                        ("rec_visible_submitted", "https://olymp.ktalk.ru/recordings/rec_visible_submitted", "Проверенная ИИ лекция", "2026-11-20T12:00:00Z", "Анна Фокина", "submitted"),
                    )
                    repo.sqlite_conn.execute(
                        "INSERT INTO ktalk_recordings (recording_key, lecture_url, title, created_date, author_name, status) VALUES (?, ?, ?, ?, ?, ?)",
                        ("rec_hidden_meeting", "https://olymp.ktalk.ru/recordings/rec_hidden_meeting", "Созвон не лекция", "2026-11-20T14:00:00Z", "Админ", "hidden"),
                    )
                    repo.sqlite_conn.commit()

                # Запись в статусе uploading НЕ должна помечать карточку «На Яндекс.Диске»
                await repo.upsert_transfer({
                    "id": "yd_test_1",
                    "recordingKey": "rec_visible_new",
                    "sourceUrl": "https://olymp.ktalk.ru/recordings/rec_visible_new",
                    "fileName": "Новая_лекция.mp4",
                    "diskFolder": "disk:/Лекции КТалк",
                    "diskPath": "disk:/Лекции КТалк/Новая_лекция.mp4",
                    "status": "uploading",
                    "progressPct": 55,
                    "initiatorEmail": "curator@olympiadpractices.ru",
                })
                # Даже completed без public_url НЕ помечается как подтверждённая на Диске
                await repo.upsert_transfer({
                    "id": "yd_test_no_pub",
                    "recordingKey": "rec_visible_submitted",
                    "sourceUrl": "https://olymp.ktalk.ru/recordings/rec_visible_submitted",
                    "fileName": "Без_ссылки.mp4",
                    "diskFolder": "disk:/Лекции КТалк",
                    "diskPath": "disk:/Лекции КТалк/Без_ссылки.mp4",
                    "status": "completed",
                    "publicUrl": None,
                    "progressPct": 100,
                    "initiatorEmail": "curator@olympiadpractices.ru",
                })

                svc = yandex_disk_backend.YandexDiskService(repo)
                cards_before = await svc.get_cards_with_status()
                keys_before = {c["recordingKey"] for c in cards_before["recordings"]}
                self.assertEqual(keys_before, {"rec_visible_new", "rec_visible_submitted"})
                for card in cards_before["recordings"]:
                    self.assertFalse(card["onYandexDisk"])

                # Переводим yd_test_1 в completed с publicUrl -> карточка должна стать onYandexDisk=True
                await repo.update_transfer_status(
                    "yd_test_1",
                    "completed",
                    100,
                    public_url="https://disk.yandex.ru/i/confirmed_ok",
                    completed_at="2026-11-20T15:00:00Z",
                )
                cards_after = await svc.get_cards_with_status()
                c_new = next(c for c in cards_after["recordings"] if c["recordingKey"] == "rec_visible_new")
                self.assertTrue(c_new["onYandexDisk"])
                self.assertEqual(c_new["yandexPublicUrl"], "https://disk.yandex.ru/i/confirmed_ok")

                # Имитируем перезапуск контейнера с очищенной таблицей БД (бэкап остался на диске)
                with repo._db_lock:
                    repo.sqlite_conn.execute("DELETE FROM yandex_disk_transfers;")
                    repo.sqlite_conn.commit()
                self.assertEqual(await repo.get_all_transfers(), [])
                await repo.close()

                repo_restarted = yandex_disk_backend.YandexDiskRepository(data_dir=self.tmp_dir)
                await repo_restarted.init_db()
                restored_list = await repo_restarted.get_all_transfers()
                self.assertEqual(len(restored_list), 2)
                restored_ok = next(x for x in restored_list if x["id"] == "yd_test_1")
                self.assertTrue(restored_ok["onYandexDisk"])
                self.assertEqual(restored_ok["publicUrl"], "https://disk.yandex.ru/i/confirmed_ok")
                await repo_restarted.close()

        asyncio.run(run())

    def test_mocked_ktalk_to_yandex_disk_upload_poll_and_publish(self):
        state_holder = {}
        server_ref = {}

        def get_base():
            return f"http://127.0.0.1:{server_ref['port']}"

        state = _MockYandexDiskServerState(get_base)
        state_holder["state"] = state
        handler = _make_yd_handler(state)
        server = _ReusableTCPServer(("127.0.0.1", 0), handler)
        server_ref["port"] = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        sample_video = b"KTALK_WEBINAR_MP4_STREAM_" * 300

        async def mock_dl_ktalk(client, base_url, rec_key, api_key, output_path, quality="900p", error_out=None):
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            with open(output_path, "wb") as f:
                f.write(sample_video)
            return True

        async def mock_sleep(_sec):
            return None

        async def run():
            repo = yandex_disk_backend.YandexDiskRepository(data_dir=self.tmp_dir)
            with patch.dict(os.environ, {
                "DB_TYPE": "sqlite",
                "TALK_API_KEY": "test_talk_key",
                "YANDEX_DISK_TOKEN": "test_yd_token",
                "YANDEX_DISK_FOLDER": "disk:/Лекции Тест",
                "YANDEX_DISK_ALLOW_TEST_HTTP": "1",
            }):
                await repo.init_db()
                svc = yandex_disk_backend.YandexDiskService(repo, api_base=f"{get_base()}/v1/disk")
                with patch.object(fetch_talk, "download_talk_video", side_effect=mock_dl_ktalk), \
                     patch.object(yandex_disk_backend.asyncio, "sleep", side_effect=mock_sleep):
                    code, created = await svc.create_transfer_job(
                        source_url="https://olymp.ktalk.ru/recordings/rec_upload_test",
                        requested_file_name="2026-11-20_Физика_Фокина.mp4",
                        initiator_email="curator@olympiadpractices.ru",
                        recording_key="rec_upload_test",
                        client_metadata={"title": "Физика", "authorName": "Анна Фокина"},
                    )
                    self.assertEqual(code, 200)
                    self.assertTrue(created["success"])
                    # Не должна быть помечена до завершения загрузки и публикации
                    self.assertFalse(created["transfer"]["onYandexDisk"])

                    await svc.process_queue()
                    done = await repo.get_transfer_by_id(created["transfer"]["id"])
                    self.assertIsNotNone(done)
                    self.assertEqual(done["status"], "completed")
                    self.assertTrue(done["onYandexDisk"])
                    self.assertEqual(done["publicUrl"], "https://disk.yandex.ru/i/test_public_123")
                    self.assertEqual(state.uploaded_bytes, sample_video)
                    self.assertEqual(state.op_polls, 2)
                    self.assertIn("disk:/Лекции Тест", state.created_folders)
                    self.assertEqual(state.uploaded_path, "disk:/Лекции Тест/2026-11-20_Физика_Фокина.mp4")

                    # Проверяем, что временные видеофайлы удалены
                    yd_tmp = yandex_disk_backend.get_temp_videos_dir()
                    leftovers = [f for f in os.listdir(yd_tmp) if created["transfer"]["id"] in f]
                    self.assertEqual(leftovers, [])

                    # Если публикация падает — статус failed и onYandexDisk=False
                    state.fail_publish = True
                    code2, created2 = await svc.create_transfer_job(
                        source_url="https://olymp.ktalk.ru/recordings/rec_upload_fail",
                        requested_file_name="Fail_Test.mp4",
                        initiator_email="curator@olympiadpractices.ru",
                        recording_key="rec_upload_fail",
                    )
                    self.assertEqual(code2, 200)
                    await svc.process_queue()
                    failed = await repo.get_transfer_by_id(created2["transfer"]["id"])
                    self.assertEqual(failed["status"], "failed")
                    self.assertFalse(failed["onYandexDisk"])
                    self.assertIsNone(failed["publicUrl"])

                await repo.close()

        try:
            asyncio.run(run())
        finally:
            server.shutdown()
            server.server_close()

    def test_mocked_public_yandex_disk_download_and_ai_pipeline_without_talk_key(self):
        server_ref = {}

        def get_base():
            return f"http://127.0.0.1:{server_ref['port']}"

        state = _MockYandexDiskServerState(get_base)
        handler = _make_yd_handler(state)
        server = _ReusableTCPServer(("127.0.0.1", 0), handler)
        server_ref["port"] = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        fake_audio = os.path.join(self.tmp_dir, "yd_audio.mp3")
        fake_frame = os.path.join(self.tmp_dir, "yd_frame.jpg")
        with open(fake_audio, "wb") as f:
            f.write(b"ID3" + b"A" * 4096)
        with open(fake_frame, "wb") as f:
            f.write(b"F" * 1024)

        std_criteria, _ = ktalk_gigachat_pipeline.load_dynamic_criteria()
        scores = [
            {"id": i, "criterion": c["text"], "quote": "", "defect": "нет", "verdict": "идеально", "timecodes": [], "details": "Ок", "score": 0}
            for i, c in enumerate(std_criteria, start=1)
        ]

        class _MockGigaClient:
            async def aclose(self):
                return None

            async def aupload_file(self, file_tuple, purpose="general"):
                return types.SimpleNamespace(id_=f"fid_{file_tuple[0]}")

            async def adelete_file(self, fid):
                return None

            async def achat(self, chat_payload):
                return types.SimpleNamespace(
                    usage=types.SimpleNamespace(prompt_tokens=8000, completion_tokens=900, total_tokens=8900),
                    choices=[types.SimpleNamespace(
                        finish_reason="stop",
                        message=types.SimpleNamespace(content=json.dumps({
                            "is_critical": False,
                            "critical_details": [],
                            "criteria_scores": scores,
                            "point": 0,
                            "comment": "Лекция с Яндекс.Диска проверена успешно.",
                            "recommendations": ["Отличная подача", "Сохранить темп"],
                        }, ensure_ascii=False)),
                    )],
                )

        async def mock_extract_media(v_path):
            self.assertTrue(os.path.exists(v_path))
            with open(v_path, "rb") as vf:
                self.assertEqual(vf.read(), state.public_video_bytes)
            return fake_audio, [(0, fake_frame)]

        async def mock_upload_files(client, audio_path, img_paths, max_frames=30):
            return "fid_audio", [("00:00", "fid_frame_0", fake_frame)], 1

        async def mock_sleep(_sec):
            return None

        async def run():
            # 1. Проверяем скачивание напрямую (включая докачку 206 Partial Content)
            dl_dir = os.path.join(self.tmp_dir, "dl_artifacts")
            with patch.dict(os.environ, {"YANDEX_DISK_ALLOW_TEST_HTTP": "1"}), \
                 patch.object(yandex_disk_backend.asyncio, "sleep", side_effect=mock_sleep):
                res = await yandex_disk_backend.download_public_yandex_disk_video(
                    "https://disk.yandex.ru/i/lesson_video_ok",
                    task_prefix="test_dl",
                    artifacts_dir=dl_dir,
                    api_base=f"{get_base()}/v1/disk",
                )
                self.assertIsNone(res["video_error"])
                self.assertTrue(os.path.exists(res["video"]))
                with open(res["video"], "rb") as f:
                    self.assertEqual(f.read(), state.public_video_bytes)
                os.remove(res["video"])

                # Проверка отказа для ссылки на папку
                state.public_res_type = "dir"
                res_dir = await yandex_disk_backend.download_public_yandex_disk_video(
                    "https://disk.yandex.ru/d/folder_only",
                    task_prefix="test_dir",
                    artifacts_dir=dl_dir,
                    api_base=f"{get_base()}/v1/disk",
                )
                self.assertIsNone(res_dir["video"])
                self.assertIn("папку", res_dir["video_error"])
                state.public_res_type = "file"

            # 2. Полный ИИ-пайплайн по ссылке на Яндекс.Диск БЕЗ TALK_API_KEY
            real_yd_download = yandex_disk_backend.download_public_yandex_disk_video

            async def patched_yd_download(pub_url, task_prefix="", artifacts_dir=None):
                return await real_yd_download(
                    pub_url,
                    task_prefix=task_prefix,
                    artifacts_dir=dl_dir,
                    api_base=f"{get_base()}/v1/disk",
                )

            with patch.dict(os.environ, {
                "TALK_API_KEY": "",
                "GIGACHAT_CREDENTIALS": "test_giga",
                "YANDEX_DISK_ALLOW_TEST_HTTP": "1",
            }), \
                 patch.object(yandex_disk_backend, "download_public_yandex_disk_video", side_effect=patched_yd_download), \
                 patch.object(file_processing, "extract_media_async", side_effect=mock_extract_media), \
                 patch.object(file_processing, "_get_video_duration_seconds", return_value=600.0), \
                 patch.object(ai_gigachat, "get_gigachat_client", return_value=_MockGigaClient()), \
                 patch.object(ai_gigachat, "_upload_files_to_gigachat", side_effect=mock_upload_files), \
                 patch.object(yandex_disk_backend.asyncio, "sleep", side_effect=mock_sleep):
                task = await ktalk_gigachat_pipeline.execute_ktalk_gigachat_pipeline(
                    task_id="lec_yd_pipeline_1",
                    lecture_url="https://disk.yandex.ru/i/lesson_video_ok",
                    teacher_name="Анна Фокина",
                    subject="Олимпиадная математика",
                    group_name="10 класс",
                    curator_email="shurygin.egor2009@gmail.com",
                )

            self.assertEqual(task["status"], "completed")
            self.assertEqual(task["talkMetadata"]["source"], "yandex_disk")
            self.assertEqual(task["aiModel"], "GigaChat-2-Pro")
            # Проверяем очистку скачанного видеофайла и медиа по 152-ФЗ
            self.assertEqual(os.listdir(dl_dir), [])
            self.assertFalse(os.path.exists(fake_audio))
            self.assertFalse(os.path.exists(fake_frame))

        try:
            asyncio.run(run())
        finally:
            server.shutdown()
            server.server_close()

    def test_upload_file_to_disk_retries_and_verifies_after_read_timeout(self):
        import httpx

        tmp_video = os.path.join(self.tmp_dir, "sample_15m.mp4")
        payload_bytes = b"MP4_TEST_STREAM_" * 16384  # ~262 KB (> 2 chunks of 128 KB)
        with open(tmp_video, "wb") as vf:
            vf.write(payload_bytes)

        async def mock_sleep(_sec):
            return None

        # Сценарий 1: Попытка 1 падает по ReadTimeout до конца передачи, Попытка 2 проходит успешно с прогрессом
        put_calls_1 = {"n": 0}
        progress_events = []

        async def on_prog(sent, total):
            progress_events.append((sent, total))

        class _FakeResp:
            def __init__(self, status_code, json_data=None, text=""):
                self.status_code = status_code
                self._json = json_data or {}
                self.text = text

            def json(self):
                return self._json

        class _RetryMockClient:
            async def get(self, url, **kwargs):
                if url.endswith("/resources/upload"):
                    return _FakeResp(200, {"href": "https://uploader.example.org/put-target", "operation_id": "op_1"})
                if url.endswith("/resources"):
                    return _FakeResp(200, {"size": 0})
                return _FakeResp(404)

            async def put(self, url, content=None, **kwargs):
                put_calls_1["n"] += 1
                if put_calls_1["n"] == 1:
                    async for _chunk in content:
                        raise httpx.ReadTimeout("simulated stall on attempt 1")
                total_read = 0
                async for chunk in content:
                    total_read += len(chunk)
                self._last_uploaded = total_read
                return _FakeResp(201)

        async def run_retry_case():
            with patch.dict(os.environ, {"YANDEX_DISK_ALLOW_TEST_HTTP": "1"}), \
                 patch.object(yandex_disk_backend, "assert_safe_remote_url", side_effect=lambda u, **kw: u), \
                 patch.object(yandex_disk_backend.asyncio, "sleep", side_effect=mock_sleep):
                res = await yandex_disk_backend.upload_file_to_disk(
                    _RetryMockClient(),
                    "test_oauth_tok",
                    tmp_video,
                    "disk:/2026-2027/unsorted/sample_15m.mp4",
                    on_upload_progress_cb=on_prog,
                )
            self.assertEqual(put_calls_1["n"], 2)
            self.assertEqual(res["size"], len(payload_bytes))
            self.assertTrue(len(progress_events) >= 1)
            self.assertEqual(progress_events[-1], (len(payload_bytes), len(payload_bytes)))

        asyncio.run(run_retry_case())

        # Сценарий 2: ReadTimeout возникает после отправки 100% байт, но файл уже подтверждён на Диске
        put_calls_2 = {"n": 0}

        class _CommittedAfterTimeoutClient:
            async def get(self, url, **kwargs):
                if url.endswith("/resources/upload"):
                    return _FakeResp(200, {"href": "https://uploader.example.org/put-target2", "operation_id": "op_2"})
                if url.endswith("/resources"):
                    return _FakeResp(200, {"path": "disk:/2026-2027/unsorted/sample_15m.mp4", "size": len(payload_bytes)})
                return _FakeResp(404)

            async def put(self, url, content=None, **kwargs):
                put_calls_2["n"] += 1
                async for _chunk in content:
                    pass
                raise httpx.ReadTimeout("timeout waiting response headers after full body")

        async def run_committed_case():
            with patch.dict(os.environ, {"YANDEX_DISK_ALLOW_TEST_HTTP": "1"}), \
                 patch.object(yandex_disk_backend, "assert_safe_remote_url", side_effect=lambda u, **kw: u):
                res = await yandex_disk_backend.upload_file_to_disk(
                    _CommittedAfterTimeoutClient(),
                    "test_oauth_tok",
                    tmp_video,
                    "disk:/2026-2027/unsorted/sample_15m.mp4",
                )
            self.assertEqual(put_calls_2["n"], 1)
            self.assertEqual(res["size"], len(payload_bytes))

        asyncio.run(run_committed_case())


if __name__ == "__main__":
    unittest.main(verbosity=2)
