#!/usr/bin/env python3
"""
Синхронизация проведённых записей встреч Контур.Толк на Python.
Загружает записи из Контур.Толка, создаёт карточки занятий в БД (`lessons` + `ktalk_recordings`)
и ставит их в очередь выгрузки на Яндекс.Диск. Автоматическую ИИ-проверку НЕ запускает.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import os
import re
from typing import Any, Callable, Coroutine, Dict, List, Optional

import httpx

from py_db import db


def _raw_domain_env() -> str:
    return (
        os.getenv("TALK_DOMAIN")
        or os.getenv("KTALK_DOMAIN")
        or os.getenv("KTALK_BASE_URL")
        or ""
    ).strip()


def get_ktalk_domain_host() -> str:
    raw = _raw_domain_env()
    if not raw:
        return ""
    cleaned = raw.rstrip("/")
    cleaned = re.sub(r"/api$", "", cleaned, flags=re.IGNORECASE)
    if not re.match(r"^https?://", cleaned, flags=re.IGNORECASE):
        cleaned = f"https://{cleaned}"
    return cleaned


def is_ktalk_sync_configured() -> bool:
    api_key = (os.getenv("TALK_API_KEY") or "").strip()
    return bool(api_key and get_ktalk_domain_host())


class KtalkSyncManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.last_synced_at: Optional[str] = None
        self.last_error: Optional[str] = None
        self.last_added_count: int = 0
        self.last_fetched_count: int = 0
        self.on_synced_callback: Optional[Callable[[], Coroutine[Any, Any, None]]] = None

    def get_status(self) -> Dict[str, Any]:
        return {
            "configured": is_ktalk_sync_configured(),
            "domain": get_ktalk_domain_host(),
            "isSyncing": self._lock.locked(),
            "lastSyncedAt": self.last_synced_at,
            "lastError": self.last_error,
            "lastAddedCount": self.last_added_count,
            "lastFetchedCount": self.last_fetched_count,
        }

    @staticmethod
    def _format_duration(raw_duration: Any) -> str:
        if raw_duration is None or raw_duration == "":
            return ""
        if isinstance(raw_duration, (int, float)):
            total_sec = round(raw_duration / 1000) if raw_duration > 86400 else round(raw_duration)
            if total_sec <= 0:
                return ""
            hrs = total_sec // 3600
            mins = (total_sec % 3600) // 60
            secs = total_sec % 60
            if hrs > 0:
                return f"{hrs} ч {mins:02d} мин"
            if mins > 0:
                return f"{mins} мин {secs} сек" if secs > 0 else f"{mins} мин"
            return f"{secs} сек"

        s = str(raw_duration).strip()
        m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$", s, re.IGNORECASE)
        if m:
            hrs = int(m.group(1) or 0)
            mins = int(m.group(2) or 0)
            secs = round(float(m.group(3) or 0))
            if hrs > 0:
                return f"{hrs} ч {mins:02d} мин"
            if mins > 0:
                return f"{mins} мин {secs} сек" if secs > 0 else f"{mins} мин"
            return f"{secs} сек"
        return s

    @staticmethod
    def _extract_recordings_array(payload: Any) -> List[Dict[str, Any]]:
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]
        if isinstance(payload, dict):
            for key in ("recordings", "items", "data", "result"):
                val = payload.get(key)
                if isinstance(val, list):
                    return [x for x in val if isinstance(x, dict)]
        return []

    def _normalize_recording(
        self,
        base_host: str,
        item: Dict[str, Any],
        detail: Optional[Dict[str, Any]],
        synced_at: str,
    ) -> Optional[Dict[str, Any]]:
        merged = {**(item or {}), **(detail or {})}
        rec_key = str(merged.get("key") or merged.get("recordingKey") or merged.get("id") or merged.get("recordingId") or "").strip()
        if not rec_key:
            return None

        cb = merged.get("createdBy") or merged.get("author") or merged.get("owner") or {}
        if not isinstance(cb, dict):
            cb = {}
        fn = str(cb.get("firstname") or cb.get("firstName") or "").strip()
        sn = str(cb.get("surname") or cb.get("lastName") or "").strip()
        full_parts = f"{fn} {sn}".strip()
        author_name = (
            full_parts
            or str(cb.get("name") or cb.get("fullName") or cb.get("displayName") or merged.get("authorName") or "").strip()
            or "Не указан"
        )
        author_login = str(cb.get("login") or cb.get("username") or "").strip()
        author_email = str(cb.get("email") or "").strip()

        room_obj = merged.get("room") or merged.get("conference") or merged.get("space") or {}
        if not isinstance(room_obj, dict):
            room_obj = {}
        room_name = str(
            merged.get("roomName")
            or room_obj.get("name")
            or room_obj.get("title")
            or merged.get("spaceName")
            or merged.get("conferenceName")
            or ""
        ).strip()

        title = str(
            merged.get("title")
            or merged.get("topic")
            or merged.get("name")
            or room_name
            or f"Встреча {rec_key[:8]}"
        ).strip()

        raw_date = merged.get("createdDate") or merged.get("createdAt") or merged.get("startTime") or merged.get("startedAt") or merged.get("date") or ""
        created_date = ""
        if raw_date:
            try:
                dt = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
                created_date = dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            except Exception:
                created_date = str(raw_date)

        duration_source = merged.get("duration") or merged.get("durationSeconds") or merged.get("durationInSeconds") or merged.get("durationMs") or merged.get("length")
        if not duration_source and merged.get("startTime") and merged.get("endTime"):
            try:
                s_dt = datetime.fromisoformat(str(merged["startTime"]).replace("Z", "+00:00"))
                e_dt = datetime.fromisoformat(str(merged["endTime"]).replace("Z", "+00:00"))
                diff = round((e_dt - s_dt).total_seconds())
                if diff > 0:
                    duration_source = diff
            except Exception:
                pass

        duration = self._format_duration(duration_source)

        resolutions: List[str] = []
        if isinstance(merged.get("resolutions"), list):
            for r in merged["resolutions"]:
                val = r if isinstance(r, str) else (r.get("name") or r.get("qualityName") or "" if isinstance(r, dict) else "")
                if val:
                    resolutions.append(str(val))
        elif isinstance(merged.get("files"), list):
            for f in merged["files"]:
                if isinstance(f, dict):
                    val = str(f.get("qualityName") or f.get("resolution") or "").strip()
                    if val:
                        resolutions.append(val)

        raw_url = str(merged.get("url") or merged.get("recordingUrl") or merged.get("link") or "").strip()
        lecture_url = raw_url if raw_url.startswith("http") else f"{base_host}/recordings/{rec_key}"

        has_transcript = bool(merged.get("hasTranscript") or merged.get("transcriptionStatus") == "ready" or merged.get("transcription"))
        has_summary = bool(merged.get("hasSummary") or merged.get("summaryStatus") == "ready" or merged.get("summary"))

        return {
            "recordingKey": rec_key,
            "lectureUrl": lecture_url,
            "title": title,
            "createdDate": created_date,
            "duration": duration,
            "authorName": author_name,
            "authorLogin": author_login,
            "authorEmail": author_email,
            "roomName": room_name,
            "resolutions": resolutions,
            "hasTranscript": has_transcript,
            "hasSummary": has_summary,
            "syncedAt": synced_at,
            "rawMetadata": merged,
        }

    async def sync_now(self) -> Dict[str, Any]:
        if self._lock.locked():
            return {
                "success": True,
                "addedCount": 0,
                "fetchedCount": self.last_fetched_count,
                "error": None,
            }

        async with self._lock:
            api_key = (os.getenv("TALK_API_KEY") or "").strip()
            base_host = get_ktalk_domain_host()
            if not api_key or not base_host:
                msg = (
                    "Не задан TALK_DOMAIN в .env для подключения к Контур.Толку."
                    if not base_host
                    else "Не задан TALK_API_KEY в .env для подключения к Контур.Толку."
                )
                self.last_error = msg
                return {"success": False, "addedCount": 0, "fetchedCount": 0, "error": msg}

            api_base = f"{base_host}/api"
            headers = {"X-Auth-Token": api_key, "Accept": "application/json"}
            raw_list: Optional[List[Dict[str, Any]]] = None
            last_http_err = ""

            timeout_cfg = httpx.Timeout(connect=10.0, read=15.0, write=10.0, pool=10.0)
            async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                for base_ep in (f"{api_base}/Domain/recordings", f"{api_base}/recordings"):
                    seen_keys = set()
                    collected: List[Dict[str, Any]] = []
                    base_ok = False

                    for page in range(3):
                        skip = page * 100
                        url = f"{base_ep}?top=100" if page == 0 else f"{base_ep}?top=100&skip={skip}"
                        try:
                            resp = await client.get(url, headers=headers)
                            if resp.status_code != 200:
                                if page == 0:
                                    fb = await client.get(base_ep, headers=headers)
                                    if fb.status_code == 200:
                                        collected.extend(self._extract_recordings_array(fb.json()))
                                        base_ok = True
                                    else:
                                        last_http_err = f"HTTP {fb.status_code} ({base_ep}): {fb.text.strip()[:1000]}"
                                break
                            base_ok = True
                            arr = self._extract_recordings_array(resp.json())
                            new_on_page = 0
                            for item in arr:
                                k = str(item.get("key") or item.get("recordingKey") or item.get("id") or item.get("recordingId") or "").strip()
                                if not k or k in seen_keys:
                                    continue
                                seen_keys.add(k)
                                collected.append(item)
                                new_on_page += 1
                            if len(arr) < 100 or new_on_page == 0:
                                break
                        except Exception as exc:
                            if page == 0:
                                last_http_err = f"{url}: {exc}"
                            break

                    if base_ok:
                        raw_list = collected
                        break

                if raw_list is None:
                    self.last_error = f"Не удалось получить список записей из Контур.Толк. {last_http_err}"
                    print(f"[KTalk Sync] ⚠️ {self.last_error}", flush=True)
                    return {"success": False, "addedCount": 0, "fetchedCount": 0, "error": self.last_error}

                def _sort_ts(item: Dict[str, Any]) -> float:
                    raw_d = item.get("createdDate") or item.get("createdAt") or item.get("startTime") or item.get("startedAt") or ""
                    if not raw_d:
                        return 0.0
                    try:
                        return datetime.fromisoformat(str(raw_d).replace("Z", "+00:00")).timestamp()
                    except Exception:
                        return 0.0

                raw_list.sort(key=_sort_ts, reverse=True)
                synced_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                existing_map = {r["recordingKey"]: r for r in await db.get_all_ktalk_recordings()}

                sliced = raw_list[:60]
                normalized: List[Dict[str, Any]] = []

                for i in range(0, len(sliced), 5):
                    batch = sliced[i : i + 5]

                    async def _fetch_detail(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
                        k = str(item.get("key") or item.get("recordingKey") or item.get("id") or item.get("recordingId") or "").strip()
                        if not k:
                            return None
                        cached = existing_map.get(k)
                        already_triaged = cached and cached.get("status") != "new"
                        needs_detail = not already_triaged and (
                            not cached or not cached.get("authorName") or cached.get("authorName") == "Не указан" or not cached.get("duration")
                        )
                        detail = None
                        if needs_detail:
                            try:
                                dr = await client.get(f"{api_base}/Domain/recordings/{k}", headers=headers, timeout=8.0)
                                if dr.status_code == 200:
                                    detail = dr.json()
                            except Exception:
                                pass
                        return self._normalize_recording(base_host, item, detail, synced_at)

                    results = await asyncio.gather(*[_fetch_detail(it) for it in batch])
                    for res in results:
                        if res:
                            normalized.append(res)

            counts = await db.upsert_ktalk_recordings(normalized)
            self.last_synced_at = synced_at
            self.last_error = None
            self.last_added_count = counts["addedCount"]
            self.last_fetched_count = len(normalized)

            if self.on_synced_callback is not None:
                try:
                    await self.on_synced_callback()
                except Exception as cb_err:
                    print(f"[KTalk Sync] Предупреждение callback архивации: {cb_err}", flush=True)

            print(
                f"[KTalk Sync] ✅ Синхронизация с {base_host} завершена: получено {len(normalized)}, новых {counts['addedCount']}.",
                flush=True,
            )
            return {
                "success": True,
                "addedCount": counts["addedCount"],
                "fetchedCount": len(normalized),
                "error": None,
            }


ktalk_sync_manager = KtalkSyncManager()
