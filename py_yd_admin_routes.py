#!/usr/bin/env python3
"""
py_yd_admin_routes.py

Отдельный FastAPI-роутер администрирования Яндекс.Диска (строго для старшего куратора):
- Настройки корневой папки и политики тестовой/боевой выгрузки
- Диагностика подключения к Яндекс.Диску и квоты
- Просмотр двухъярусного дерева папок Яндекс.Диска (2026-2027 -> Группа -> Подгруппа)
- Предпросмотр нечёткого подбора папки по названию лекции (exact / fuzzy / unsorted)
- Реестр всех перенесённых на Яндекс.Диск лекций с цветовой индикацией маршрутизации
- Ручной запуск / повтор очереди выгрузки
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
import httpx

import yandex_disk_backend
import yd_disk_client
import yd_folder_matcher


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for") or ""
    if fwd:
        return fwd.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def compute_yd_queue_summary(lessons: List[Dict[str, Any]], is_archiving: bool) -> Dict[str, Any]:
    counts = {
        "total": len(lessons),
        "ready": 0,
        "pending": 0,
        "archiving": 0,
        "failed": 0,
        "skippedTest": 0,
        "manual": 0,
    }
    problem_items: List[Dict[str, Any]] = []
    for les in lessons:
        st = str(les.get("archiveStatus") or "pending")
        if st == "ready":
            counts["ready"] += 1
        elif st == "pending":
            counts["pending"] += 1
        elif st in ("downloading", "uploading", "publishing"):
            counts["archiving"] += 1
        elif st == "failed":
            counts["failed"] += 1
            problem_items.append({
                "id": les.get("id"),
                "title": les.get("title") or "Занятие",
                "teacherName": les.get("teacherName") or "",
                "lessonDate": les.get("lessonDate") or "",
                "archiveStatus": st,
                "archiveError": les.get("archiveError") or "",
            })
        elif st == "skipped_test":
            counts["skippedTest"] += 1
        elif st == "manual":
            counts["manual"] += 1
    return {
        "counts": counts,
        "isArchiving": is_archiving,
        "failedLessons": problem_items[:15],
    }


def _resolve_effective_routing_status(lesson: Dict[str, Any]) -> str:
    raw = str(lesson.get("routingStatus") or "").strip().lower()
    if raw in ("exact", "fuzzy", "unsorted"):
        return raw
    folder_path = str(lesson.get("yandexDiskFolderPath") or "").strip().lower()
    if "/unsorted/" in folder_path or folder_path.endswith("/unsorted"):
        return "unsorted"
    return "other"


def create_yd_admin_router(
    *,
    db: Any,
    require_senior_curator: Callable[..., Awaitable[Dict[str, Any]]],
    get_effective_yd_runtime: Callable[[], Awaitable[Tuple[Dict[str, Any], bool]]],
    is_env_testing_mode: Callable[[], bool],
    trigger_archive_queue: Callable[..., None],
    is_archiving_locked: Callable[[], bool],
    get_env_default_folder: Callable[[], str],
    get_talk_configured: Callable[[], bool],
) -> APIRouter:
    router = APIRouter(prefix="/api/yandex-disk/admin", tags=["yandex-disk-admin"])

    @router.get("/settings")
    async def api_yd_admin_get_settings(_: Dict[str, Any] = Depends(require_senior_curator)):
        yd_cfg, eff_testing = await get_effective_yd_runtime()
        lessons = await db.get_lessons(include_hidden=False)
        queue_summary = compute_yd_queue_summary(lessons, is_archiving_locked())
        env_folder = yandex_disk_backend.normalize_disk_folder(get_env_default_folder())
        return {
            "success": True,
            "settings": yd_cfg,
            "tokenConfigured": bool(yandex_disk_backend.get_yandex_disk_token()),
            "talkConfigured": bool(get_talk_configured()),
            "envTestingMode": bool(is_env_testing_mode()),
            "effectiveTestingMode": eff_testing,
            "envDefaultFolder": env_folder,
            "archiveQueue": queue_summary,
            "treeCacheStatus": yd_disk_client.yd_tree_sync_manager.get_status(),
        }

    @router.put("/settings")
    async def api_yd_admin_save_settings(
        request: Request,
        senior: Dict[str, Any] = Depends(require_senior_curator),
    ):
        body = await request.json()
        cur = await db.get_yandex_disk_settings()

        updates: Dict[str, Any] = {}
        if "diskFolder" in body:
            raw_folder = str(body.get("diskFolder") or "").strip()
            if not raw_folder:
                raise HTTPException(
                    status_code=400,
                    detail={"success": False, "message": "Укажите путь корневой папки на Яндекс.Диске (например, disk:/Олимпиадные практики/2026-2027)."},
                )
            try:
                updates["diskFolder"] = yandex_disk_backend.normalize_disk_folder(raw_folder, strict=True)
            except ValueError as ve:
                raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

        if "testingModePolicy" in body:
            policy = str(body.get("testingModePolicy") or "").strip().lower()
            if policy not in ("env", "test", "production"):
                raise HTTPException(
                    status_code=400,
                    detail={"success": False, "message": "Режим выгрузки должен быть одним из: env, test, production."},
                )
            updates["testingModePolicy"] = policy

        if "autoArchiveEnabled" in body:
            if not isinstance(body.get("autoArchiveEnabled"), bool):
                raise HTTPException(
                    status_code=400,
                    detail={"success": False, "message": "Поле autoArchiveEnabled должно быть логическим значением (true/false)."},
                )
            updates["autoArchiveEnabled"] = body["autoArchiveEnabled"]

        saved = await db.save_yandex_disk_settings({**cur, **updates}, senior["email"])
        if "diskFolder" in updates and updates["diskFolder"] != cur.get("diskFolder"):
            yd_disk_client.yd_tree_sync_manager.invalidate()
        _, eff_testing = await get_effective_yd_runtime()

        await db.log_audit_event(
            senior["email"],
            senior["role"],
            "YANDEX_DISK_SETTINGS_UPDATED",
            "yandex_disk_settings",
            f"Папка: {saved['diskFolder']}, режим: {saved['testingModePolicy']} (effective_test={eff_testing}), автоархивация: {saved['autoArchiveEnabled']}",
            _client_ip(request),
        )

        return {
            "success": True,
            "message": f"Настройки Яндекс.Диска сохранены. Корневая папка: {saved['diskFolder']}.",
            "settings": saved,
            "effectiveTestingMode": eff_testing,
        }

    @router.post("/test-connection")
    async def api_yd_admin_test_connection(
        request: Request,
        senior: Dict[str, Any] = Depends(require_senior_curator),
    ):
        body: Dict[str, Any] = {}
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

        yd_cfg, _ = await get_effective_yd_runtime()
        raw_folder = body.get("diskFolder")
        create_if_missing = bool(body.get("createIfMissing", False))
        try:
            target_folder = (
                yandex_disk_backend.normalize_disk_folder(str(raw_folder), strict=True)
                if raw_folder is not None and str(raw_folder).strip()
                else yd_cfg["diskFolder"]
            )
        except ValueError as ve:
            raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

        try:
            res = await yandex_disk_backend.inspect_admin_disk_and_folder(
                folder_path=target_folder,
                create_if_missing=create_if_missing,
            )
        except Exception as exc:
            res = {
                "success": False,
                "tokenConfigured": bool(yandex_disk_backend.get_yandex_disk_token()),
                "targetFolder": target_folder,
                "httpStatus": None,
                "error": str(exc),
            }

        if res.get("folderCreated"):
            await db.log_audit_event(
                senior["email"],
                senior["role"],
                "YANDEX_DISK_FOLDER_CREATED",
                target_folder,
                f"Создана корневая папка на Яндекс.Диске: {target_folder}",
                _client_ip(request),
            )
        return res

    @router.post("/folder-tree")
    async def api_yd_admin_folder_tree(
        request: Request,
        _: Dict[str, Any] = Depends(require_senior_curator),
    ):
        body: Dict[str, Any] = {}
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

        yd_cfg, _ = await get_effective_yd_runtime()
        raw_folder = body.get("diskFolder")
        try:
            target_folder = (
                yandex_disk_backend.normalize_disk_folder(str(raw_folder), strict=True)
                if raw_folder is not None and str(raw_folder).strip()
                else yd_cfg["diskFolder"]
            )
        except ValueError as ve:
            raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

        token = yandex_disk_backend.get_yandex_disk_token()
        if not token:
            return {
                "success": False,
                "tokenConfigured": False,
                "rootFolder": target_folder,
                "effectiveRoot": target_folder,
                "unsortedPath": yd_folder_matcher.resolve_unsorted_parent_path(target_folder),
                "unsortedExists": False,
                "groups": [],
                "totalGroups": 0,
                "totalSubgroups": 0,
                "error": "Не задан YANDEX_DISK_TOKEN в .env на сервере.",
                "checkedAt": _now_iso(),
            }

        try:
            force_refresh = bool(body.get("forceRefresh", False))
            tree = await yd_disk_client.yd_tree_sync_manager.sync_now(
                target_folder,
                token=token,
                api_base=yandex_disk_backend.YANDEX_DISK_API_BASE,
                force=force_refresh,
            )
            groups = tree.get("groups") or []
            total_sub = sum(len(g.get("subgroups") or []) for g in groups)
            return {
                "success": True,
                "tokenConfigured": True,
                **tree,
                "totalGroups": len(groups),
                "totalSubgroups": total_sub,
                "checkedAt": tree.get("syncedAt") or _now_iso(),
                "treeCacheStatus": yd_disk_client.yd_tree_sync_manager.get_status(),
            }
        except Exception as exc:
            return {
                "success": False,
                "tokenConfigured": True,
                "rootFolder": target_folder,
                "effectiveRoot": target_folder,
                "unsortedPath": yd_folder_matcher.resolve_unsorted_parent_path(target_folder),
                "unsortedExists": False,
                "groups": [],
                "totalGroups": 0,
                "totalSubgroups": 0,
                "error": str(exc) or "Не удалось загрузить дерево папок Яндекс.Диска.",
                "checkedAt": _now_iso(),
            }

    @router.post("/preview-match")
    async def api_yd_admin_preview_match(
        request: Request,
        _: Dict[str, Any] = Depends(require_senior_curator),
    ):
        body: Dict[str, Any] = {}
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

        title = str(body.get("title") or "").strip()
        if not title:
            raise HTTPException(
                status_code=400,
                detail={"success": False, "message": "Введите название лекции для проверки подбора папки (например, Золотое Сечение:Экономика - Основная группа:Тема 1)."},
            )

        yd_cfg, _ = await get_effective_yd_runtime()
        raw_folder = body.get("diskFolder")
        try:
            target_folder = (
                yandex_disk_backend.normalize_disk_folder(str(raw_folder), strict=True)
                if raw_folder is not None and str(raw_folder).strip()
                else yd_cfg["diskFolder"]
            )
        except ValueError as ve:
            raise HTTPException(status_code=400, detail={"success": False, "message": str(ve)})

        token = yandex_disk_backend.get_yandex_disk_token()
        if not token:
            return {
                "success": False,
                "tokenConfigured": False,
                "error": "Не задан YANDEX_DISK_TOKEN в .env на сервере для чтения дерева папок Яндекс.Диска.",
            }

        try:
            tree = await yd_disk_client.yd_tree_sync_manager.get_tree_for_routing(
                target_folder,
                token=token,
                api_base=yandex_disk_backend.YANDEX_DISK_API_BASE,
            )

            match_res = yd_folder_matcher.match_lecture_to_disk_tree(
                raw_title=title,
                folder_tree=tree.get("groups") or [],
                root_folder=tree.get("rootFolder") or target_folder,
                academic_year_root=tree.get("effectiveRoot"),
                unsorted_path_override=tree.get("unsortedPath"),
                lecture_context={
                    "roomName": str(body.get("roomName") or "").strip(),
                    "groupName": str(body.get("groupName") or "").strip(),
                    "subject": str(body.get("subject") or "").strip(),
                },
            )
            teacher_name = str(body.get("teacherName") or "Преподаватель").strip()
            lesson_date = str(body.get("lessonDate") or _now_iso()).strip()
            subfolder_name = yd_folder_matcher.build_lecture_upload_subfolder_name(
                lesson_title=match_res.parsedLessonTitle,
                start_time_str=lesson_date,
                teacher_name=teacher_name,
                recording_key=str(body.get("recordingKey") or "").strip(),
                duration=str(body.get("duration") or "").strip(),
                room_name=str(body.get("roomName") or "").strip(),
            )
            resolved = yandex_disk_backend.resolve_lesson_subfolder_paths(
                match_res.targetParentPath,
                subfolder_name,
                f"{subfolder_name}.mp4",
            )
            return {
                "success": True,
                "tokenConfigured": True,
                "rootFolder": tree.get("rootFolder"),
                "effectiveRoot": tree.get("effectiveRoot"),
                "unsortedPath": tree.get("unsortedPath"),
                "match": match_res.to_dict(),
                "lectureSubfolderName": resolved["subfolderName"],
                "lectureSubfolderPath": resolved["subfolderPath"],
                "lectureVideoFile": resolved["videoFile"],
                "lectureVideoPath": resolved["videoPath"],
            }
        except Exception as exc:
            return {
                "success": False,
                "tokenConfigured": True,
                "error": str(exc) or "Ошибка проверки подбора папки.",
            }

    @router.get("/transferred")
    async def api_yd_admin_transferred(
        routingStatus: str = "all",
        _: Dict[str, Any] = Depends(require_senior_curator),
    ):
        filter_val = str(routingStatus or "all").strip().lower()
        if filter_val not in ("all", "exact", "fuzzy", "unsorted", "other"):
            raise HTTPException(
                status_code=400,
                detail={"success": False, "message": "Недопустимый фильтр routingStatus (допустимо: all, exact, fuzzy, unsorted, other)."},
            )

        all_lessons = await db.get_lessons(include_hidden=True)
        transferred_all: List[Dict[str, Any]] = []
        counts = {"total": 0, "exact": 0, "fuzzy": 0, "unsorted": 0, "other": 0}

        for les in all_lessons:
            arch_st = str(les.get("archiveStatus") or "").strip().lower()
            has_folder = bool(str(les.get("yandexFolderUrl") or "").strip() or str(les.get("yandexDiskFolderPath") or "").strip())
            if arch_st not in ("ready", "manual") and not (has_folder and arch_st != "failed"):
                continue

            eff_routing = _resolve_effective_routing_status(les)
            counts["total"] += 1
            if eff_routing in counts:
                counts[eff_routing] += 1

            parsed_info = yd_folder_matcher.parse_lecture_title(les.get("title") or "")
            item = {
                "id": les.get("id"),
                "title": les.get("title") or "Онлайн-занятие",
                "parsedLessonTitle": les.get("parsedLessonTitle") or parsed_info.lessonTitle,
                "parsedGroup": parsed_info.groupQuery,
                "parsedSubgroup": parsed_info.subgroupQuery,
                "lessonDate": les.get("lessonDate") or "",
                "duration": les.get("duration") or "",
                "teacherName": les.get("teacherName") or "",
                "organizerName": les.get("organizerName") or "",
                "groupName": les.get("groupName") or "",
                "subject": les.get("subject") or "",
                "sourceType": les.get("sourceType") or "ktalk",
                "archiveStatus": arch_st or "ready",
                "routingStatus": eff_routing,
                "routingDetails": les.get("routingDetails") or "",
                "matchedGroupFolder": les.get("matchedGroupFolder") or None,
                "matchedSubgroupFolder": les.get("matchedSubgroupFolder") or None,
                "yandexDiskFolderPath": les.get("yandexDiskFolderPath") or "",
                "yandexFolderUrl": les.get("yandexFolderUrl") or None,
                "yandexVideoFile": les.get("yandexVideoFile") or None,
                "yandexTranscriptFile": les.get("yandexTranscriptFile") or None,
                "hasVideo": bool(les.get("hasVideo")),
                "hasTranscript": bool(les.get("hasTranscript")),
                "isHidden": bool(les.get("isHidden")),
                "updatedAt": les.get("updatedAt") or les.get("createdAt") or "",
            }
            if filter_val == "all" or eff_routing == filter_val:
                transferred_all.append(item)

        transferred_all.sort(
            key=lambda x: (str(x.get("lessonDate") or ""), str(x.get("updatedAt") or ""), str(x.get("id") or "")),
            reverse=True,
        )

        return {
            "success": True,
            "summary": counts,
            "transfers": transferred_all,
        }

    @router.post("/run-queue")
    async def api_yd_admin_run_queue(
        request: Request,
        senior: Dict[str, Any] = Depends(require_senior_curator),
    ):
        body: Dict[str, Any] = {}
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

        retry_failed = bool(body.get("retryFailed", True))
        include_skipped = bool(body.get("includeSkippedTest", False))

        lessons = await db.get_lessons(include_hidden=False)
        requeued_count = 0
        for les in lessons:
            if les.get("sourceType") != "ktalk" or not les.get("ktalkUrl"):
                continue
            st = les.get("archiveStatus")
            if (retry_failed and st == "failed") or (include_skipped and st == "skipped_test"):
                await db.upsert_lesson(
                    {
                        **les,
                        "archiveStatus": "pending",
                        "archiveProgressPct": 0,
                        "archiveError": None,
                        "updatedAt": _now_iso(),
                    },
                    sync_backup=False,
                )
                requeued_count += 1

        if requeued_count > 0:
            await db.create_lessons_backup()

        await db.log_audit_event(
            senior["email"],
            senior["role"],
            "YANDEX_DISK_ADMIN_QUEUE_TRIGGERED",
            "archive_queue",
            f"Запуск очереди выгрузки администратором: возвращено в pending={requeued_count} (retryFailed={retry_failed}, includeSkipped={include_skipped})",
            _client_ip(request),
        )

        trigger_archive_queue(force_once=True)
        updated_lessons = await db.get_lessons(include_hidden=False)
        return {
            "success": True,
            "requeuedCount": requeued_count,
            "message": (
                f"В очередь выгрузки возвращено занятий: {requeued_count}. Обработка запущена."
                if requeued_count > 0
                else "Очередь выгрузки запущена."
            ),
            "archiveQueue": compute_yd_queue_summary(updated_lessons, is_archiving_locked()),
        }

    return router
