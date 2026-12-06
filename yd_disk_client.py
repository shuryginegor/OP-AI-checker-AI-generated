#!/usr/bin/env python3
"""
yd_disk_client.py

Выделенный клиент REST API Яндекс.Диска (v1) и почасовой кэш дерева папок:
- Автоматическое распознавание рабочей папки учебного года (2026-2027 и вложенная 2026/2027)
- Загрузка всей структуры существующих папок (Школа/Группа -> Подгруппа) с пагинацией
- Почасовая фоновая синхронизация дерева папок (раз в 3600 сек) с сохранением в БД
- Защита от попадания подпапок уже выгруженных лекций в список целевых групп/подгрупп
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import os
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx


DEFAULT_YANDEX_DISK_API_BASE = "https://cloud-api.yandex.net/v1/disk"
TREE_SYNC_INTERVAL_SEC = 3600  # Раз в час

YEAR_FOLDER_RE = re.compile(r"^2026[-_\s]?2027$|^2026[-_\s]?27$", re.IGNORECASE)
UPLOADED_LECTURE_SUBFOLDER_RE = re.compile(r"(?:^|_)\d{4}-\d{2}-\d{2}_\d{2}-\d{2}(?:_|$)")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _iso_from_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _auth_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"OAuth {token}",
        "Accept": "application/json",
    }


def _normalize_root(raw_folder: Optional[str]) -> str:
    val = str(raw_folder or "").replace("\x00", "").replace("\\", "/").strip()
    if not val or val in ("/", "disk:", "disk:/"):
        return "disk:/"
    if ".." in val.split("/"):
        raise ValueError("Недопустимый путь папки: переходы '..' запрещены.")
    if val.startswith("disk:/"):
        cleaned = val[len("disk:/"):].strip("/")
    elif val.startswith("disk:"):
        cleaned = val[len("disk:"):].strip("/")
    else:
        cleaned = val.strip("/")
    parts = [p.strip() for p in cleaned.split("/") if p.strip() and p.strip() not in (".", "..")]
    return "disk:/" if not parts else ("disk:/" + "/".join(parts))


def _is_academic_year_tail(path_str: str) -> bool:
    clean = str(path_str or "").strip().rstrip("/")
    parts = [p.lower() for p in clean.split("/") if p]
    if not parts:
        return False
    if YEAR_FOLDER_RE.match(parts[-1]):
        return True
    if len(parts) >= 2 and parts[-2] == "2026" and parts[-1] == "2027":
        return True
    return False


def _looks_like_uploaded_lecture_dir(dir_name: str) -> bool:
    return bool(UPLOADED_LECTURE_SUBFOLDER_RE.search(str(dir_name or "").strip()))


async def _list_dir_children(
    client: httpx.AsyncClient,
    token: str,
    dir_path: str,
    api_base: str = DEFAULT_YANDEX_DISK_API_BASE,
    limit: int = 200,
) -> Optional[Dict[str, Any]]:
    all_items: List[Dict[str, Any]] = []
    offset = 0
    first_meta: Optional[Dict[str, Any]] = None

    while True:
        resp = await client.get(
            f"{api_base}/resources",
            headers=_auth_headers(token),
            params={"path": dir_path, "limit": limit, "offset": offset},
            timeout=20.0,
        )
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise RuntimeError(
                f"Яндекс.Диск вернул ошибку при чтении папки '{dir_path}' (HTTP {resp.status_code}): {resp.text.strip()[:2000]}"
            )
        data = resp.json() if resp.content else {}
        if not isinstance(data, dict):
            return {}
        if first_meta is None:
            first_meta = dict(data)
        emb = data.get("_embedded") if isinstance(data.get("_embedded"), dict) else {}
        page_items = [it for it in (emb.get("items") or []) if isinstance(it, dict)]
        all_items.extend(page_items)

        total = emb.get("total")
        if len(page_items) < limit or (isinstance(total, int) and offset + len(page_items) >= total):
            break
        offset += len(page_items)
        if offset >= 5000:
            break

    if first_meta is None:
        return {}
    emb_out = dict(first_meta.get("_embedded") or {})
    emb_out["items"] = all_items
    emb_out["total"] = len(all_items) if "total" not in emb_out else emb_out["total"]
    first_meta["_embedded"] = emb_out
    return first_meta


async def fetch_disk_folder_tree(
    client: httpx.AsyncClient,
    token: str,
    root_folder: str,
    api_base: str = DEFAULT_YANDEX_DISK_API_BASE,
) -> Dict[str, Any]:
    """
    Загружает структуру существующих папок Яндекс.Диска в рабочей папке 2026-2027 (или 2026/2027):
      effectiveRoot / <Группа> / <Подгруппа>

    Учитывает все три варианта расположения каталога:
    1) root_folder сам является `2026-2027` или `2026/2027`
    2) внутри root_folder лежит папка `2026-2027` (или вложенная `2026/2027`)
    3) root_folder уже содержит папки школ/групп напрямую
    """
    norm_root = _normalize_root(root_folder)
    root_data = await _list_dir_children(client, token, norm_root, api_base=api_base)

    effective_root = norm_root
    top_items: List[Dict[str, Any]] = []
    root_exists = root_data is not None

    if root_data is not None:
        emb = root_data.get("_embedded") if isinstance(root_data.get("_embedded"), dict) else {}
        top_items = [it for it in (emb.get("items") or []) if isinstance(it, dict)]

        if not _is_academic_year_tail(norm_root):
            # Ищем прямую папку 2026-2027
            year_dir = next(
                (
                    it for it in top_items
                    if str(it.get("type") or "").lower() == "dir"
                    and YEAR_FOLDER_RE.match(str(it.get("name") or "").strip())
                ),
                None,
            )
            if year_dir and year_dir.get("path"):
                effective_root = str(year_dir["path"]).rstrip("/")
                year_data = await _list_dir_children(client, token, effective_root, api_base=api_base)
                if year_data is not None:
                    y_emb = year_data.get("_embedded") if isinstance(year_data.get("_embedded"), dict) else {}
                    top_items = [it for it in (y_emb.get("items") or []) if isinstance(it, dict)]
            else:
                # Проверяем вложенную структуру 2026/2027
                dir_2026 = next(
                    (
                        it for it in top_items
                        if str(it.get("type") or "").lower() == "dir"
                        and str(it.get("name") or "").strip() == "2026"
                    ),
                    None,
                )
                if dir_2026 and dir_2026.get("path"):
                    d2026_data = await _list_dir_children(client, token, str(dir_2026["path"]).rstrip("/"), api_base=api_base)
                    if d2026_data is not None:
                        d26_items = [
                            it for it in ((d2026_data.get("_embedded") or {}).get("items") or [])
                            if isinstance(it, dict)
                        ]
                        dir_2027 = next(
                            (
                                it for it in d26_items
                                if str(it.get("type") or "").lower() == "dir"
                                and str(it.get("name") or "").strip() == "2027"
                            ),
                            None,
                        )
                        if dir_2027 and dir_2027.get("path"):
                            effective_root = str(dir_2027["path"]).rstrip("/")
                            y_data = await _list_dir_children(client, token, effective_root, api_base=api_base)
                            if y_data is not None:
                                top_items = [
                                    it for it in ((y_data.get("_embedded") or {}).get("items") or [])
                                    if isinstance(it, dict)
                                ]

    dir_items = [it for it in top_items if str(it.get("type") or "").lower() == "dir"]
    unsorted_item = next((d for d in dir_items if str(d.get("name") or "").strip().lower() == "unsorted"), None)

    if unsorted_item and unsorted_item.get("path"):
        unsorted_path = str(unsorted_item["path"]).rstrip("/")
        unsorted_exists = True
    elif _is_academic_year_tail(effective_root) or any(
        str(d.get("name") or "").strip().lower() != "unsorted" and not _looks_like_uploaded_lecture_dir(str(d.get("name") or ""))
        for d in dir_items
    ):
        base_prefix = "disk:" if effective_root == "disk:/" else effective_root.rstrip("/")
        unsorted_path = f"{base_prefix}/unsorted"
        unsorted_exists = False
    else:
        base_prefix = "disk:" if effective_root == "disk:/" else effective_root.rstrip("/")
        unsorted_path = f"{base_prefix}/2026-2027/unsorted"
        unsorted_exists = False

    group_dirs = [
        d for d in dir_items
        if str(d.get("name") or "").strip().lower() != "unsorted"
        and not _looks_like_uploaded_lecture_dir(str(d.get("name") or ""))
    ]

    sem = asyncio.Semaphore(6)

    async def _load_group_subfolders(g_item: Dict[str, Any]) -> Dict[str, Any]:
        g_name = str(g_item.get("name") or "").strip()
        eff_prefix = "disk:" if effective_root == "disk:/" else effective_root.rstrip("/")
        g_path = str(g_item.get("path") or f"{eff_prefix}/{g_name}").rstrip("/")
        subgroups: List[Dict[str, Any]] = []
        async with sem:
            try:
                g_data = await _list_dir_children(client, token, g_path, api_base=api_base)
            except Exception:
                g_data = None
        if isinstance(g_data, dict):
            g_emb = g_data.get("_embedded") if isinstance(g_data.get("_embedded"), dict) else {}
            for sub in (g_emb.get("items") or []):
                if not isinstance(sub, dict):
                    continue
                if str(sub.get("type") or "").lower() != "dir":
                    continue
                sub_name = str(sub.get("name") or "").strip()
                if not sub_name or sub_name.lower() == "unsorted" or _looks_like_uploaded_lecture_dir(sub_name):
                    continue
                sub_path = str(sub.get("path") or f"{g_path}/{sub_name}").rstrip("/")
                subgroups.append({
                    "name": sub_name,
                    "path": sub_path,
                    "publicUrl": sub.get("public_url") or None,
                })
        subgroups = sorted(subgroups, key=lambda x: str(x.get("name") or "").lower())
        return {
            "name": g_name,
            "path": g_path,
            "publicUrl": g_item.get("public_url") or None,
            "subgroups": subgroups,
        }

    groups = await asyncio.gather(*[_load_group_subfolders(g) for g in group_dirs]) if group_dirs else []
    groups = sorted(groups, key=lambda x: str(x.get("name") or "").lower())
    total_sub = sum(len(g.get("subgroups") or []) for g in groups)

    now_ts = time.time()
    return {
        "rootFolder": norm_root,
        "rootExists": root_exists,
        "effectiveRoot": effective_root,
        "unsortedPath": unsorted_path,
        "unsortedExists": unsorted_exists,
        "groups": groups,
        "totalGroups": len(groups),
        "totalSubgroups": total_sub,
        "syncedAt": _iso_from_ts(now_ts),
        "syncedTs": now_ts,
        "nextSyncAt": _iso_from_ts(now_ts + TREE_SYNC_INTERVAL_SEC),
        "lastError": None,
    }


class YandexDiskTreeCacheManager:
    """
    Хранит кэшированное дерево папок Яндекс.Диска и обновляет его раз в час
    (или по принудительному запросу).
    """

    def __init__(self, interval_sec: int = TREE_SYNC_INTERVAL_SEC):
        self.interval_sec = int(interval_sec)
        self._lock = asyncio.Lock()
        self._cache: Optional[Dict[str, Any]] = None
        self._last_error: Optional[str] = None
        self._load_cb: Optional[Callable[[], Awaitable[Optional[Dict[str, Any]]]]] = None
        self._save_cb: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None

    def set_persistence_callbacks(
        self,
        load_cb: Optional[Callable[[], Awaitable[Optional[Dict[str, Any]]]]],
        save_cb: Optional[Callable[[Dict[str, Any]], Awaitable[None]]],
    ) -> None:
        self._load_cb = load_cb
        self._save_cb = save_cb

    async def hydrate_from_db(self) -> Optional[Dict[str, Any]]:
        if self._load_cb is None:
            return self._cache
        try:
            loaded = await self._load_cb()
            if isinstance(loaded, dict) and isinstance(loaded.get("groups"), list):
                self._cache = loaded
        except Exception:
            pass
        return self._cache

    def invalidate(self) -> None:
        self._cache = None
        self._last_error = None

    def _is_cache_fresh(self, norm_root: str) -> bool:
        c = self._cache
        if not isinstance(c, dict):
            return False
        if _normalize_root(c.get("rootFolder")) != norm_root:
            return False
        synced_ts = float(c.get("syncedTs") or 0)
        if synced_ts <= 0:
            return False
        return (time.time() - synced_ts) < self.interval_sec

    async def sync_now(
        self,
        root_folder: str,
        token: Optional[str] = None,
        api_base: str = DEFAULT_YANDEX_DISK_API_BASE,
        force: bool = False,
    ) -> Dict[str, Any]:
        norm_root = _normalize_root(root_folder)
        async with self._lock:
            if not force and self._is_cache_fresh(norm_root) and self._cache is not None:
                return dict(self._cache)

            yd_token = (token if token is not None else os.getenv("YANDEX_DISK_TOKEN", "")).strip()
            if not yd_token:
                self._last_error = "Не задан YANDEX_DISK_TOKEN в .env на сервере."
                raise ValueError(self._last_error)

            try:
                timeout = httpx.Timeout(connect=15.0, read=45.0, write=15.0, pool=15.0)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    tree = await fetch_disk_folder_tree(client, yd_token, norm_root, api_base=api_base)
                self._cache = tree
                self._last_error = None
                if self._save_cb is not None:
                    try:
                        await self._save_cb(tree)
                    except Exception:
                        pass
                return dict(tree)
            except Exception as exc:
                self._last_error = str(exc) or "Не удалось обновить дерево папок Яндекс.Диска."
                raise

    async def get_tree_for_routing(
        self,
        root_folder: str,
        token: Optional[str] = None,
        api_base: str = DEFAULT_YANDEX_DISK_API_BASE,
        client: Optional[httpx.AsyncClient] = None,
    ) -> Dict[str, Any]:
        norm_root = _normalize_root(root_folder)
        if self._cache is None and self._load_cb is not None:
            await self.hydrate_from_db()
        if self._is_cache_fresh(norm_root) and self._cache is not None:
            return dict(self._cache)

        # Если передан уже открытый клиент (например, при выгрузке урока), обновляем кэш через него
        yd_token = (token if token is not None else os.getenv("YANDEX_DISK_TOKEN", "")).strip()
        if not yd_token:
            raise ValueError("Не задан YANDEX_DISK_TOKEN в .env на сервере.")

        async with self._lock:
            if self._is_cache_fresh(norm_root) and self._cache is not None:
                return dict(self._cache)
            if client is not None:
                tree = await fetch_disk_folder_tree(client, yd_token, norm_root, api_base=api_base)
            else:
                timeout = httpx.Timeout(connect=15.0, read=45.0, write=15.0, pool=15.0)
                async with httpx.AsyncClient(timeout=timeout) as own_client:
                    tree = await fetch_disk_folder_tree(own_client, yd_token, norm_root, api_base=api_base)
            self._cache = tree
            self._last_error = None
            if self._save_cb is not None:
                try:
                    await self._save_cb(tree)
                except Exception:
                    pass
            return dict(tree)

    def get_status(self) -> Dict[str, Any]:
        c = self._cache or {}
        groups = c.get("groups") if isinstance(c.get("groups"), list) else []
        synced_ts = float(c.get("syncedTs") or 0)
        is_fresh = bool(synced_ts > 0 and (time.time() - synced_ts) < self.interval_sec)
        return {
            "hasCache": bool(c and isinstance(c.get("groups"), list)),
            "isFresh": is_fresh,
            "intervalSeconds": self.interval_sec,
            "rootFolder": c.get("rootFolder") or None,
            "effectiveRoot": c.get("effectiveRoot") or None,
            "unsortedPath": c.get("unsortedPath") or None,
            "unsortedExists": bool(c.get("unsortedExists")),
            "totalGroups": int(c.get("totalGroups") or len(groups)),
            "totalSubgroups": int(c.get("totalSubgroups") or sum(len(g.get("subgroups") or []) for g in groups)),
            "syncedAt": c.get("syncedAt") or None,
            "nextSyncAt": c.get("nextSyncAt") or None,
            "lastError": self._last_error,
        }


yd_tree_sync_manager = YandexDiskTreeCacheManager()
