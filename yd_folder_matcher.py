#!/usr/bin/env python3
"""
yd_folder_matcher.py

T9-подобный разбор названий лекций и вероятностная маршрутизация в существующие папки
Яндекс.Диска (2026-2027 -> Группа -> Подгруппа -> подпапка конкретной лекции):
- Понимает строгий формат `Группа:Подгруппа:Название занятия` -> exact (зелёный)
- Восстанавливает опечатки, пропуски/перестановки букв, сокращения, лишние разделители,
  перепутанные местами группу/подгруппу и забытую раскладку клавиатуры (EN->RU Т9) -> fuzzy (жёлтый)
- При конфликте номеров школ, неоднозначности или отсутствии подходящей папки направляет
  в `2026-2027/unsorted` -> unsorted (красный)
- Для КАЖДОЙ лекции (в т.ч. в unsorted) формирует единое каноническое имя подпапки и файла:
  `<Преподаватель>_<Название встречи>_<YYYY-MM-DD_HH-MM>_<остальное>`
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from difflib import SequenceMatcher
import re
import time
from typing import Any, Dict, List, Optional, Tuple


# Пороги уверенности Т9-подбора
GROUP_FUZZY_THRESHOLD = 0.58
SUBGROUP_FUZZY_THRESHOLD = 0.56
GLOBAL_SUBGROUP_THRESHOLD = 0.68
PAIR_FUZZY_THRESHOLD = 0.60

_NOISE_WORDS = {
    "группа",
    "подгруппа",
    "г",
    "школа",
    "лицей",
    "ооо",
    "онлайн",
    "урок",
    "занятие",
    "лекция",
}

# Визуально похожие латинские буквы -> кириллица
_HOMOGLYPHS = str.maketrans({
    "ё": "е",
    "Ё": "е",
    "a": "а",
    "e": "е",
    "o": "о",
    "p": "р",
    "c": "с",
    "x": "х",
    "y": "у",
    "k": "к",
    "m": "м",
    "t": "т",
    "h": "н",
    "b": "в",
})

# Полная таблица раскладки клавиатуры EN (QWERTY) -> RU (ЙЦУКЕН) для Т9
_QWERTY_TO_RU = str.maketrans({
    "q": "й", "w": "ц", "e": "у", "r": "к", "t": "е", "y": "н", "u": "г",
    "i": "ш", "o": "щ", "p": "з", "[": "х", "]": "ъ", "a": "ф", "s": "ы",
    "d": "в", "f": "а", "g": "п", "h": "р", "j": "о", "k": "л", "l": "д",
    ";": "ж", "'": "э", "z": "я", "x": "ч", "c": "с", "v": "м", "b": "и",
    "n": "т", "m": "ь", ",": "б", ".": "ю", "`": "е",
    "Q": "й", "W": "ц", "E": "у", "R": "к", "T": "е", "Y": "н", "U": "г",
    "I": "ш", "O": "щ", "P": "з", "{": "х", "}": "ъ", "A": "ф", "S": "ы",
    "D": "в", "F": "а", "G": "п", "H": "р", "J": "о", "K": "л", "L": "д",
    ":": "ж", "\"": "э", "Z": "я", "X": "ч", "C": "с", "V": "м", "B": "и",
    "N": "т", "M": "ь", "<": "б", ">": "ю", "~": "е",
})

# Т9-словарь сокращений предметов, уровней и школ
_T9_TOKEN_EXPANSIONS: Dict[str, str] = {
    "эк": "экономика",
    "эко": "экономика",
    "экон": "экономика",
    "эконом": "экономика",
    "экономик": "экономика",
    "ист": "история",
    "истор": "история",
    "мат": "математика",
    "матем": "математика",
    "матеш": "математика",
    "физ": "физика",
    "хим": "химия",
    "инф": "информатика",
    "информ": "информатика",
    "общ": "обществознание",
    "обществ": "обществознание",
    "осн": "основная",
    "основ": "основная",
    "основн": "основная",
    "баз": "основная",
    "нач": "начинающая",
    "начин": "начинающая",
    "старт": "начинающая",
    "про": "продвинутая",
    "прод": "продвинутая",
    "продв": "продвинутая",
    "продвин": "продвинутая",
    "проф": "продвинутая",
    "сет": "сетевая",
    "сетев": "сетевая",
    "вл": "владимир",
    "влад": "владимир",
    "вольг": "вольгинский",
    "зс": "золотое сечение",
    "нп": "новое поколение",
    "казан": "казань",
}


@dataclass
class ParsedLectureTitle:
    rawTitle: str
    groupQuery: Optional[str]
    subgroupQuery: Optional[str]
    lessonTitle: str
    isStrictFormat: bool
    hasFormatDeviations: bool
    separatorUsed: str
    rawSegments: Tuple[str, ...] = ()


@dataclass
class FolderMatchResult:
    routingStatus: str  # "exact" | "fuzzy" | "unsorted"
    targetParentPath: str
    matchedGroupFolder: Optional[str]
    matchedSubgroupFolder: Optional[str]
    parsedGroup: Optional[str]
    parsedSubgroup: Optional[str]
    parsedLessonTitle: str
    confidence: float
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _decode_qwerty_layout(text: str) -> Optional[str]:
    """Если в строке есть латинские буквы, пробует декодировать её как набранную в русской раскладке."""
    raw = str(text or "")
    latin_cnt = len(re.findall(r"[A-Za-z]", raw))
    if latin_cnt < 2:
        return None
    converted = raw.translate(_QWERTY_TO_RU)
    return converted if converted != raw else None


def _phonetic_ru(text: str) -> str:
    """Фонетическая Т9-нормализация русских слов (о/а, двойные согласные, ь/ъ)."""
    s = str(text or "").lower().replace("ё", "е")
    s = s.replace("ь", "").replace("ъ", "")
    # Схлопываем двойные буквы (груупа -> група, сечние)
    s = re.sub(r"([а-я])\1+", r"\1", s)
    # Безударные о/а (эканомика == экономика, асновная == основная)
    s = s.replace("о", "а")
    return s


def _expand_t9_tokens(tokens: List[str]) -> List[str]:
    out: List[str] = []
    for tok in tokens:
        mapped = _T9_TOKEN_EXPANSIONS.get(tok)
        if mapped:
            out.extend(mapped.split())
        else:
            out.append(tok)
    return out


def normalize_match_text(text: str, strip_noise: bool = False, expand_t9: bool = True) -> str:
    """Нормализует текст для Т9-сравнения (регистр, ё->е, двойники, Т9-сокращения, знаки)."""
    s = str(text or "").strip().lower().translate(_HOMOGLYPHS)
    s = re.sub(r"[«»\"'`„“”№]", " ", s)
    s = re.sub(r"[—–−]+", "-", s)
    s = re.sub(r"[-_/\\.,:;()\[\]{}|]+", " ", s)
    tokens = [t for t in s.split() if t]
    if expand_t9 and tokens:
        tokens = _expand_t9_tokens(tokens)
    if strip_noise and tokens:
        filtered = [t for t in tokens if t not in _NOISE_WORDS]
        if filtered:
            tokens = filtered
    return " ".join(tokens)


def normalize_strict_label(text: str) -> str:
    """Мягкая нормализация для проверки точного совпадения: регистр, ё->е, кавычки, тире и пробелы."""
    s = str(text or "").strip().lower().replace("ё", "е")
    s = re.sub(r"[«»\"'`„“”]", "", s)
    s = re.sub(r"\s*[—–−-]\s*", " - ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _extract_numbers(text: str) -> List[str]:
    return re.findall(r"\d+", text or "")


def _damerau_levenshtein_ratio(a: str, b: str) -> float:
    """Отношение сходства Дамерау-Левенштейна (устойчиво к перестановке соседних букв и опечаткам)."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0

    la, lb = len(a), len(b)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j

    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(
                d[i - 1][j] + 1,
                d[i][j - 1] + 1,
                d[i - 1][j - 1] + cost,
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + cost)

    dist = d[la][lb]
    return max(0.0, 1.0 - dist / max(la, lb))


def _ngram_dice(a: str, b: str, n: int = 3) -> float:
    sa = a.replace(" ", "")
    sb = b.replace(" ", "")
    if not sa or not sb:
        return 0.0
    if len(sa) < n or len(sb) < n:
        return _damerau_levenshtein_ratio(sa, sb)
    ga = {sa[i:i + n] for i in range(len(sa) - n + 1)}
    gb = {sb[i:i + n] for i in range(len(sb) - n + 1)}
    inter = len(ga & gb)
    return (2.0 * inter) / (len(ga) + len(gb))


def _core_t9_similarity(query: str, candidate: str) -> float:
    q_full = normalize_match_text(query, strip_noise=False, expand_t9=True)
    c_full = normalize_match_text(candidate, strip_noise=False, expand_t9=False)
    if not q_full or not c_full:
        return 0.0
    if q_full == c_full:
        return 1.0

    q_clean = normalize_match_text(query, strip_noise=True, expand_t9=True)
    c_clean = normalize_match_text(candidate, strip_noise=True, expand_t9=False)

    # Жёсткий контроль чисел: «Школа 1500» != «Школа 1347»
    q_nums = _extract_numbers(q_full)
    c_nums = _extract_numbers(c_full)
    if q_nums and c_nums and set(q_nums) != set(c_nums):
        return 0.12

    dl_full = _damerau_levenshtein_ratio(q_full, c_full)
    dl_clean = _damerau_levenshtein_ratio(q_clean, c_clean)
    dl_phon = _damerau_levenshtein_ratio(_phonetic_ru(q_clean), _phonetic_ru(c_clean))
    seq_ratio = SequenceMatcher(None, q_clean, c_clean).ratio()
    trigram = _ngram_dice(q_clean, c_clean, 3)

    q_tokens = q_clean.split()
    c_tokens = c_clean.split()
    if q_tokens and c_tokens:
        token_scores = []
        for qt in q_tokens:
            qt_ph = _phonetic_ru(qt)
            best_t = 0.0
            for ct in c_tokens:
                if qt == ct:
                    best_t = 1.0
                    break
                if len(qt) >= 3 and ct.startswith(qt):
                    best_t = max(best_t, 0.92)
                    continue
                ct_ph = _phonetic_ru(ct)
                if len(qt_ph) >= 3 and ct_ph.startswith(qt_ph):
                    best_t = max(best_t, 0.88)
                    continue
                best_t = max(
                    best_t,
                    _damerau_levenshtein_ratio(qt, ct),
                    0.96 * _damerau_levenshtein_ratio(qt_ph, ct_ph),
                )
            token_scores.append(best_t)
        avg_token = sum(token_scores) / len(token_scores)
        coverage = min(1.0, len(q_tokens) / max(1, len(c_tokens)))
        token_score = avg_token * (0.88 + 0.12 * coverage)
    else:
        token_score = 0.0

    nospace_ratio = _damerau_levenshtein_ratio(q_full.replace(" ", ""), c_full.replace(" ", ""))

    combined = max(
        0.52 * dl_clean + 0.48 * token_score,
        0.48 * seq_ratio + 0.52 * token_score,
        0.45 * dl_phon + 0.55 * token_score,
        0.45 * trigram + 0.55 * token_score,
        0.92 * nospace_ratio,
        dl_full,
    )
    return max(0.0, min(1.0, combined))


def fuzzy_similarity(query: str, candidate: str) -> float:
    """
    Комбинированная Т9-метрика сходства (0..1):
    - Учитывает перестановку букв, фонетические опечатки, сокращения, пробелы и триграммы
    - Автоматически распознаёт забытую английскую раскладку (Pjkjnjt Ctxtybt -> Золотое Сечение)
    - Блокирует ложные совпадения при конфликте чисел (1500 vs 1347)
    """
    best = _core_t9_similarity(query, candidate)
    qwerty_decoded = _decode_qwerty_layout(query)
    if qwerty_decoded:
        # Небольшой дисконт 0.02, чтобы при совпадении с реальной кириллицей она имела приоритет,
        # а перепутанная раскладка уверенно попадала в yellow ("fuzzy").
        layout_score = max(0.0, _core_t9_similarity(qwerty_decoded, candidate) - 0.02)
        if layout_score > best:
            best = layout_score
    return best


def parse_lecture_title(raw_title: str) -> ParsedLectureTitle:
    """
    Разбирает название лекции формата `Группа:Подгруппа:Название занятия`.
    Устойчив к лишним пробелам, юникод-двоеточию `：`, 4+ частям через `:`,
    и альтернативным разделителям (`;`, `|`, `/`, ` - `, `,`) при отсутствии `:`.
    """
    original = str(raw_title or "").strip()
    if not original:
        return ParsedLectureTitle(
            rawTitle="",
            groupQuery=None,
            subgroupQuery=None,
            lessonTitle="Занятие",
            isStrictFormat=False,
            hasFormatDeviations=True,
            separatorUsed="",
            rawSegments=(),
        )

    unified = original.replace("：", ":")

    if ":" in unified:
        all_colon_parts = [p for p in unified.split(":")]
        clean_parts = [re.sub(r"\s+", " ", p).strip() for p in all_colon_parts]

        if len(clean_parts) == 3:
            g_raw, sg_raw, t_raw = all_colon_parts
            g_clean, sg_clean, t_clean = clean_parts

            extra_ws = (
                "  " in g_raw
                or "  " in sg_raw
                or "  " in t_raw
                or (len(g_raw) - len(g_raw.rstrip()) > 1)
                or (len(sg_raw) - len(sg_raw.lstrip()) > 1)
                or (len(sg_raw) - len(sg_raw.rstrip()) > 1)
            )
            strict_ok = bool(g_clean and sg_clean and t_clean and not extra_ws)
            return ParsedLectureTitle(
                rawTitle=original,
                groupQuery=g_clean or None,
                subgroupQuery=sg_clean or None,
                lessonTitle=t_clean or original,
                isStrictFormat=strict_ok,
                hasFormatDeviations=not strict_ok,
                separatorUsed=":",
                rawSegments=tuple(p for p in clean_parts if p),
            )

        if len(clean_parts) >= 4:
            # Например: «Золотое Сечение:Экономика:Основная группа:Выбор потребителя»
            # Сохраняем все непустые сегменты для Т9-анализа
            non_empty = [p for p in clean_parts if p]
            return ParsedLectureTitle(
                rawTitle=original,
                groupQuery=non_empty[0] if non_empty else None,
                subgroupQuery=" ".join(non_empty[1:3]) if len(non_empty) >= 4 else (non_empty[1] if len(non_empty) >= 2 else None),
                lessonTitle=":".join(non_empty[3:]) if len(non_empty) >= 4 else (non_empty[-1] if non_empty else original),
                isStrictFormat=False,
                hasFormatDeviations=True,
                separatorUsed=":",
                rawSegments=tuple(non_empty),
            )

        if len(clean_parts) == 2:
            left, right = clean_parts[0], clean_parts[1]
            return ParsedLectureTitle(
                rawTitle=original,
                groupQuery=None,
                subgroupQuery=left or None,
                lessonTitle=right or left or original,
                isStrictFormat=False,
                hasFormatDeviations=True,
                separatorUsed=":",
                rawSegments=tuple(p for p in (left, right) if p),
            )

    # Явный вертикальный разделитель '|' (при отсутствии ':') считаем структурным;
    # тире ('—', '–', '-') и точка с запятой (';') свободно встречаются внутри названий лекций и групп,
    # поэтому не обрезаем по ним lessonTitle заранее — проверяем их лишь как гипотезы при подборе папок.
    if "|" in unified and unified.count("|") >= 2:
        parts = [re.sub(r"\s+", " ", p).strip() for p in unified.split("|", 2)]
        if len(parts) == 3 and all(parts):
            return ParsedLectureTitle(
                rawTitle=original,
                groupQuery=parts[0],
                subgroupQuery=parts[1],
                lessonTitle=parts[2],
                isStrictFormat=False,
                hasFormatDeviations=True,
                separatorUsed="|",
                rawSegments=tuple(parts),
            )

    clean_full = re.sub(r"\s+", " ", original).strip()
    return ParsedLectureTitle(
        rawTitle=original,
        groupQuery=None,
        subgroupQuery=None,
        lessonTitle=clean_full,
        isStrictFormat=False,
        hasFormatDeviations=True,
        separatorUsed="",
        rawSegments=(clean_full,),
    )


def _norm_root(path: str) -> str:
    p = str(path or "").strip().rstrip("/")
    return p if p.startswith("disk:") else ("disk:/" + p.lstrip("/"))


def resolve_unsorted_parent_path(root_folder: str, academic_year_root: Optional[str] = None) -> str:
    """
    Определяет путь папки unsorted:
    - Если academic_year_root уже найден (например, disk:/2026-2027 или disk:/2026/2027), -> <academic_year_root>/unsorted
    - Иначе если root_folder уже оканчивается на 2026-2027 / 2026/2027, -> <root_folder>/unsorted
    - Иначе -> <root_folder>/2026-2027/unsorted
    """
    base = _norm_root(academic_year_root or root_folder)
    parts = [p.lower() for p in base.rstrip("/").split("/") if p]
    tail = parts[-1] if parts else ""
    if re.search(r"2026[-_\s]?2027", tail) or re.search(r"2026[-_\s]?27", tail):
        return f"{base}/unsorted"
    if len(parts) >= 2 and parts[-2] == "2026" and parts[-1] == "2027":
        return f"{base}/unsorted"
    if academic_year_root:
        return f"{base}/unsorted"
    base_prefix = "disk:" if base == "disk:/" else base.rstrip("/")
    return f"{base_prefix}/2026-2027/unsorted"


def _has_numeric_conflict(query_text: str, candidate_text: str) -> bool:
    q_nums = _extract_numbers(query_text or "")
    c_nums = _extract_numbers(candidate_text or "")
    return bool(q_nums and c_nums and set(q_nums) != set(c_nums))


def match_lecture_to_disk_tree(
    raw_title: str,
    folder_tree: List[Dict[str, Any]],
    root_folder: str,
    academic_year_root: Optional[str] = None,
    unsorted_path_override: Optional[str] = None,
    lecture_context: Optional[Dict[str, Any]] = None,
) -> FolderMatchResult:
    """
    Т9-классификатор: подбирает из всех существующих на Диске папок (Группа -> Подгруппа)
    наиболее вероятную целевую папку, куда преподаватель хотел сохранить лекцию.

    Возвращает:
    - routingStatus = "exact" (зелёный): формат Группа:Подгруппа:Название соблюдён и обе папки совпали точно
    - routingStatus = "fuzzy" (жёлтый): сработал Т9-подбор (опечатки, раскладка, пробелы, сокращения, нестандартный формат)
    - routingStatus = "unsorted" (красный): папка не распознана или конфликтно неоднозначна -> в 2026-2027/unsorted
    """
    parsed = parse_lecture_title(raw_title)
    unsorted_parent = unsorted_path_override or resolve_unsorted_parent_path(root_folder, academic_year_root)

    candidate_groups = [
        g for g in (folder_tree or [])
        if str(g.get("name") or "").strip().lower() != "unsorted"
    ]

    if not candidate_groups:
        return FolderMatchResult(
            routingStatus="unsorted",
            targetParentPath=unsorted_parent,
            matchedGroupFolder=None,
            matchedSubgroupFolder=None,
            parsedGroup=parsed.groupQuery,
            parsedSubgroup=parsed.subgroupQuery,
            parsedLessonTitle=parsed.lessonTitle,
            confidence=0.0,
            reason="На Яндекс.Диске не найдено ни одной папки групп в каталоге 2026-2027 — лекция направлена в unsorted.",
        )

    # 1. Быстрая проверка строгого формата и прямого разбора Группа + Подгруппа
    if parsed.groupQuery and parsed.subgroupQuery:
        strict_q_group = normalize_strict_label(parsed.groupQuery)
        exact_group = next(
            (g for g in candidate_groups if normalize_strict_label(g.get("name") or "") == strict_q_group),
            None,
        )

        best_group: Optional[Dict[str, Any]] = None
        best_group_score = 0.0
        group_was_exact = False

        if exact_group is not None:
            best_group = exact_group
            best_group_score = 1.0
            group_was_exact = True
        else:
            for g in candidate_groups:
                g_name = str(g.get("name") or "")
                if _has_numeric_conflict(parsed.groupQuery, g_name):
                    continue
                sc = fuzzy_similarity(parsed.groupQuery, g_name)
                if sc > best_group_score:
                    best_group_score = sc
                    best_group = g

        if best_group is not None and best_group_score >= GROUP_FUZZY_THRESHOLD:
            subgroups = best_group.get("subgroups") or []
            if subgroups:
                strict_q_sub = normalize_strict_label(parsed.subgroupQuery)
                exact_sub = next(
                    (sg for sg in subgroups if normalize_strict_label(sg.get("name") or "") == strict_q_sub),
                    None,
                )
                best_sub: Optional[Dict[str, Any]] = None
                best_sub_score = 0.0
                sub_was_exact = False
                second_sub_score = 0.0

                if exact_sub is not None:
                    best_sub = exact_sub
                    best_sub_score = 1.0
                    sub_was_exact = True
                else:
                    scored_subs: List[Tuple[float, Dict[str, Any]]] = []
                    for sg in subgroups:
                        sg_name = str(sg.get("name") or "")
                        if _has_numeric_conflict(parsed.subgroupQuery, sg_name):
                            continue
                        sc = fuzzy_similarity(parsed.subgroupQuery, sg_name)
                        scored_subs.append((sc, sg))
                    scored_subs.sort(key=lambda x: x[0], reverse=True)
                    if scored_subs:
                        best_sub_score, best_sub = scored_subs[0]
                        if len(scored_subs) > 1:
                            second_sub_score = scored_subs[1][0]

                # Защита от случайного гадания при нескольких неразличимых подгруппах
                ambiguous_sub = (
                    not sub_was_exact
                    and len(subgroups) > 1
                    and best_sub_score < 0.65
                    and (best_sub_score - second_sub_score) < 0.03
                )
                if best_sub is not None and best_sub_score >= SUBGROUP_FUZZY_THRESHOLD and not ambiguous_sub:
                    conf = round(0.45 * best_group_score + 0.55 * best_sub_score, 3)
                    g_name_actual = str(best_group.get("name") or "")
                    sg_name_actual = str(best_sub.get("name") or "")
                    is_perfect = (
                        parsed.isStrictFormat
                        and group_was_exact
                        and sub_was_exact
                        and normalize_strict_label(parsed.groupQuery) == normalize_strict_label(g_name_actual)
                        and normalize_strict_label(parsed.subgroupQuery) == normalize_strict_label(sg_name_actual)
                    )
                    if is_perfect:
                        return FolderMatchResult(
                            routingStatus="exact",
                            targetParentPath=str(best_sub["path"]),
                            matchedGroupFolder=g_name_actual,
                            matchedSubgroupFolder=sg_name_actual,
                            parsedGroup=parsed.groupQuery,
                            parsedSubgroup=parsed.subgroupQuery,
                            parsedLessonTitle=parsed.lessonTitle,
                            confidence=1.0,
                            reason=f"Точное совпадение по формату: «{g_name_actual}» → «{sg_name_actual}».",
                        )
                    return FolderMatchResult(
                        routingStatus="fuzzy",
                        targetParentPath=str(best_sub["path"]),
                        matchedGroupFolder=g_name_actual,
                        matchedSubgroupFolder=sg_name_actual,
                        parsedGroup=parsed.groupQuery,
                        parsedSubgroup=parsed.subgroupQuery,
                        parsedLessonTitle=parsed.lessonTitle,
                        confidence=conf,
                        reason=(
                            f"Т9-подбор по названию: «{g_name_actual}» → «{sg_name_actual}» "
                            f"(вероятность {int(round(conf * 100))}%)."
                        ),
                    )
            else:
                # У группы на Диске нет подпапок — сохраняем прямо в папку группы
                is_flat_exact = parsed.isStrictFormat and group_was_exact
                return FolderMatchResult(
                    routingStatus="exact" if is_flat_exact else "fuzzy",
                    targetParentPath=str(best_group["path"]),
                    matchedGroupFolder=str(best_group["name"]),
                    matchedSubgroupFolder=None,
                    parsedGroup=parsed.groupQuery,
                    parsedSubgroup=parsed.subgroupQuery,
                    parsedLessonTitle=parsed.lessonTitle,
                    confidence=round(best_group_score, 3),
                    reason=f"Подобрана папка группы «{best_group['name']}» (подпапки отсутствуют).",
                )

    # 2. Многогипотезный Т9-поиск по всем существующим папкам на Диске:
    #    - перепутаны местами Группа и Подгруппа («Экономика - Основная:Золотое Сечение:Тема»)
    #    - указана только подгруппа («Сетевая школа по истории: Тема»)
    #    - разделители заменены пробелами/тире/запятыми («Золотое Сечение Эконом осн Тема»)
    #    - дополнительный контекст из комнаты/описания КТалк
    ctx = lecture_context or {}
    ctx_parts = [
        str(ctx.get("roomName") or "").strip(),
        str(ctx.get("groupName") or "").strip(),
        str(ctx.get("subject") or "").strip(),
    ]
    ctx_text = " ".join(p for p in ctx_parts if p)

    # Если явно задана группа (с номером или названием), запрещаем кросс-матч с другой школой
    explicit_group_nums = _extract_numbers(parsed.groupQuery or "")
    all_title_nums = _extract_numbers(parsed.rawTitle)

    hypotheses: List[Tuple[Optional[str], Optional[str], Optional[str]]] = []
    if parsed.groupQuery and parsed.subgroupQuery:
        hypotheses.append((parsed.groupQuery, parsed.subgroupQuery, None))
        # Гипотеза перестановки Группа <-> Подгруппа
        hypotheses.append((parsed.subgroupQuery, parsed.groupQuery, None))
    elif parsed.subgroupQuery:
        # 2-сегментный формат: <Подгруппа>:<Тема> ИЛИ <Группа>:<Подгруппа/Тема>
        hypotheses.append((None, parsed.subgroupQuery, None))
        if len(parsed.rawSegments) >= 2:
            hypotheses.append((parsed.rawSegments[0], parsed.rawSegments[1], None))
            hypotheses.append((parsed.rawSegments[1], parsed.rawSegments[0], None))

    # Альтернативные разделители (; / — –) и разбор без двоеточий:
    # проверяем только как гипотезы подбора, не ломая исходное название лекции при fallback в unsorted.
    # Учитываем также случаи, когда '—' или ';' входят внутрь имени самой группы (напр., «Школа 1 — корпус А ; Экономика ; Тема»).
    if not parsed.groupQuery and not parsed.separatorUsed:
        raw_clean = re.sub(r"\s+", " ", parsed.rawTitle).strip()
        for alt_sep in (";", " / ", "/", " — ", " – "):
            if raw_clean.count(alt_sep) >= 2:
                sep_parts = [re.sub(r"\s+", " ", p).strip() for p in raw_clean.split(alt_sep) if p and p.strip()]
                if len(sep_parts) >= 3:
                    hypotheses.append((sep_parts[0], sep_parts[1], alt_sep.strip().join(sep_parts[2:]).strip() if len(sep_parts) > 3 else sep_parts[2]))
                    hypotheses.append((sep_parts[1], sep_parts[0], sep_parts[2]))
                if len(sep_parts) >= 4:
                    # Группа содержит разделитель (seg0 + alt_sep + seg1), далее подгруппа и тема
                    hypotheses.append((f"{sep_parts[0]}{alt_sep}{sep_parts[1]}", sep_parts[2], sep_parts[3]))
                    hypotheses.append((sep_parts[0], f"{sep_parts[1]}{alt_sep}{sep_parts[2]}", sep_parts[3]))

        alt_chunks = [
            re.sub(r"\s+", " ", c).strip()
            for c in re.split(r"\s*[;,|()\[\]]\s*|\s+[-—–]\s+", raw_clean)
            if c and c.strip()
        ]
        if len(alt_chunks) >= 2:
            hypotheses.append((alt_chunks[0], " ".join(alt_chunks[1:3]), None))
            hypotheses.append((None, " ".join(alt_chunks[:2]), None))

    title_blob = normalize_match_text(parsed.rawTitle, strip_noise=False, expand_t9=True)
    qwerty_raw = _decode_qwerty_layout(parsed.rawTitle)
    if qwerty_raw:
        q_parts = [p.strip() for p in qwerty_raw.replace("：", ":").split(":") if p.strip()]
        if len(q_parts) >= 2:
            hypotheses.append((q_parts[0], q_parts[1], None))
            hypotheses.append((q_parts[1], q_parts[0], None))
        elif not parsed.groupQuery:
            hypotheses.append((None, qwerty_raw, None))

    best_candidate: Optional[Tuple[Dict[str, Any], Optional[Dict[str, Any]], float, str, Optional[str]]] = None
    second_candidate_score = 0.0

    scored_all: List[Tuple[float, Dict[str, Any], Optional[Dict[str, Any]], str, Optional[str]]] = []

    for g in candidate_groups:
        g_name = str(g.get("name") or "")
        c_grp_nums = _extract_numbers(g_name)

        # Защита от подмены номера школы (например, «Школа 1500» != «Школа 1347» и != «Золотое Сечение»)
        if explicit_group_nums:
            has_same_num = bool(c_grp_nums and set(explicit_group_nums) == set(c_grp_nums))
            swapped_group_hit = bool(
                parsed.subgroupQuery
                and not _has_numeric_conflict(parsed.subgroupQuery, g_name)
                and fuzzy_similarity(parsed.subgroupQuery, g_name) >= 0.72
            )
            if not has_same_num and not swapped_group_hit:
                continue
        elif parsed.groupQuery and _has_numeric_conflict(parsed.groupQuery, g_name):
            if not (parsed.subgroupQuery and not _has_numeric_conflict(parsed.subgroupQuery, g_name) and fuzzy_similarity(parsed.subgroupQuery, g_name) >= 0.72):
                continue

        # Контекстный буст из roomName / groupName (слабый, до +0.08)
        ctx_g_boost = 0.08 * fuzzy_similarity(ctx_text, g_name) if ctx_text else 0.0

        subgroups = g.get("subgroups") or []
        if not subgroups:
            g_scores: List[Tuple[float, Optional[str]]] = []
            if not parsed.groupQuery or not _has_numeric_conflict(parsed.groupQuery, g_name):
                g_scores.append((fuzzy_similarity(parsed.groupQuery or parsed.rawTitle, g_name), None))
            for h_g, h_sg, h_title in hypotheses:
                if h_g and not _has_numeric_conflict(h_g, g_name):
                    g_scores.append((fuzzy_similarity(h_g, g_name), h_title))
                if h_sg and not parsed.groupQuery and not _has_numeric_conflict(h_sg, g_name):
                    g_scores.append((0.85 * fuzzy_similarity(h_sg, g_name), h_title))
            if g_scores:
                best_g_only_sc, best_g_title = max(g_scores, key=lambda x: x[0])
                best_g_only = min(1.0, best_g_only_sc + ctx_g_boost)
                if not _has_numeric_conflict(parsed.rawTitle, g_name):
                    scored_all.append((best_g_only, g, None, f"группа «{g_name}»", best_g_title))
            continue

        for sg in subgroups:
            sg_name = str(sg.get("name") or "")
            if all_title_nums and c_grp_nums and set(all_title_nums).isdisjoint(set(c_grp_nums)):
                continue

            pair_best = 0.0
            pair_best_title: Optional[str] = None
            # Проверяем каждую гипотезу разбиения
            for h_g, h_sg, h_title in hypotheses:
                if h_g and h_sg:
                    if _has_numeric_conflict(h_g, g_name) or _has_numeric_conflict(h_sg, sg_name):
                        continue
                    g_sc = fuzzy_similarity(h_g, g_name)
                    sg_sc = fuzzy_similarity(h_sg, sg_name)
                    # Если оба сегмента заданы, оба должны иметь разумное сходство
                    if g_sc < 0.45 or sg_sc < SUBGROUP_FUZZY_THRESHOLD:
                        continue
                    sc = 0.45 * g_sc + 0.55 * sg_sc
                elif h_sg:
                    # Только подгруппа (например, уникальная «Сетевая школа по истории»)
                    sg_sc = fuzzy_similarity(h_sg, sg_name)
                    sc = sg_sc * 0.94
                else:
                    sc = 0.0
                if sc > pair_best:
                    pair_best = sc
                    pair_best_title = h_title

            # Полный Т9-скан заголовка без разделителей по комбинации «Группа + Подгруппа»
            # Запускаем ТОЛЬКО если в заголовке не было двоеточия/разделителя
            if not parsed.separatorUsed:
                title_tokens = title_blob.split()
                if len(title_tokens) >= 2:
                    max_prefix_len = min(len(title_tokens), 8)
                    for split_end in range(2, max_prefix_len + 1):
                        prefix_phrase = " ".join(title_tokens[:split_end])
                        if _has_numeric_conflict(prefix_phrase, g_name):
                            continue
                        comb_sc = fuzzy_similarity(prefix_phrase, f"{g_name} {sg_name}")
                        if comb_sc > pair_best:
                            pair_best = comb_sc
                            pair_best_title = None

            # Общее сравнение контекста с путём «Группа Подгруппа» (только если уже есть базовый сигнал)
            if ctx_text and pair_best >= 0.40:
                ctx_sg_sc = fuzzy_similarity(ctx_text, sg_name)
                pair_best = min(1.0, pair_best + ctx_g_boost + (0.06 * ctx_sg_sc))

            if pair_best > 0:
                scored_all.append((pair_best, g, sg, f"«{g_name}» → «{sg_name}»", pair_best_title))

    scored_all.sort(key=lambda item: item[0], reverse=True)
    if scored_all:
        best_sc, best_g, best_sg, label, matched_title = scored_all[0]
        second_candidate_score = scored_all[1][0] if len(scored_all) > 1 else 0.0
        threshold = PAIR_FUZZY_THRESHOLD if parsed.groupQuery else GLOBAL_SUBGROUP_THRESHOLD

        # Проверка, что это не случайная ничья между несколькими разными подгруппами одной школы
        is_tie_ambiguity = (
            len(scored_all) > 1
            and (best_sc - second_candidate_score) < 0.025
            and best_sc < 0.78
            and scored_all[0][1].get("name") == scored_all[1][1].get("name")
        )
        if best_sc >= threshold and not is_tie_ambiguity:
            best_candidate = (best_g, best_sg, best_sc, label, matched_title)

    if best_candidate is not None:
        g, sg, sc, _, matched_title = best_candidate
        conf = round(sc, 3)
        g_name = str(g["name"])
        sg_name = str(sg["name"]) if sg else None
        target_path = str(sg["path"] if sg else g["path"])
        return FolderMatchResult(
            routingStatus="fuzzy",
            targetParentPath=target_path,
            matchedGroupFolder=g_name,
            matchedSubgroupFolder=sg_name,
            parsedGroup=parsed.groupQuery,
            parsedSubgroup=parsed.subgroupQuery,
            parsedLessonTitle=matched_title or parsed.lessonTitle,
            confidence=conf,
            reason=(
                f"Т9-подбор по лекции и дереву папок: «{g_name}»"
                + (f" → «{sg_name}»" if sg_name else "")
                + f" (вероятность {int(round(conf * 100))}%)."
            ),
        )

    # 3. Не удалось уверенно подобрать существующую папку -> 2026-2027/unsorted
    return FolderMatchResult(
        routingStatus="unsorted",
        targetParentPath=unsorted_parent,
        matchedGroupFolder=None,
        matchedSubgroupFolder=None,
        parsedGroup=parsed.groupQuery,
        parsedSubgroup=parsed.subgroupQuery,
        parsedLessonTitle=parsed.lessonTitle,
        confidence=0.0,
        reason=(
            f"Не удалось уверенно подобрать существующую папку для «{parsed.rawTitle}» — "
            f"лекция направлена в «{unsorted_parent}»."
        ),
    )


def format_lesson_start_datetime_for_folder(raw_date: str) -> str:
    """Извлекает дату и время начала занятия для имени подпапки, напр. '2026-12-05_14-30'."""
    s = str(raw_date or "").strip()
    if not s:
        return time.strftime("%Y-%m-%d_%H-%M", time.gmtime())

    m = re.search(r"(\d{4})-(\d{2})-(\d{2})[T\s_](\d{2}):(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}_{m.group(4)}-{m.group(5)}"

    m_ru = re.search(r"(\d{2})\.(\d{2})\.(\d{4})[T\s_]+(\d{2}):(\d{2})", s)
    if m_ru:
        return f"{m_ru.group(3)}-{m_ru.group(2)}-{m_ru.group(1)}_{m_ru.group(4)}-{m_ru.group(5)}"

    m_date_only = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m_date_only:
        return f"{m_date_only.group(1)}-{m_date_only.group(2)}-{m_date_only.group(3)}"

    return re.sub(r"[^a-zA-Zа-яА-Я0-9_-]+", "_", s).strip("_")[:24]


def _sanitize_folder_segment(raw_name: str, max_len: int = 135) -> str:
    txt = str(raw_name or "").replace("\x00", " ").replace("\\", "/").strip()
    txt = txt.split("/")[-1].replace("..", " ")
    txt = re.sub(r'[<>:"/\\|?*\r\n\t]+', " ", txt)
    txt = re.sub(r"\s+", "_", txt).strip(" .-_")
    txt = re.sub(r"_+", "_", txt).strip(" .-_")
    if not txt:
        txt = f"Занятие_{int(time.time())}"
    if len(txt) > max_len:
        txt = txt[:max_len].rstrip("._-")
    return txt or f"Занятие_{int(time.time())}"


_UUID_LIKE_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def build_lecture_canonical_base_name(
    *,
    teacher_name: str = "",
    lesson_title: str = "",
    start_time_str: str = "",
    description: str = "",
    duration: str = "",
    author_login: str = "",
    author_email: str = "",
    room_name: str = "",
    recording_key: str = "",
    max_len: int = 165,
) -> str:
    """
    Формирует единое базовое имя для подпапки лекции и видеофайла на Яндекс.Диске
    в строгом порядке:
      1. Преподаватель
      2. Название встречи
      3. Дата (YYYY-MM-DD_HH-MM)
      4. Остальное (описание, длительность, комната, логин/email, короткий ключ записи)
    """
    teacher_clean = re.sub(r"\s+", " ", str(teacher_name or "")).strip()
    if teacher_clean.lower() in ("не указан", "не указан(а)", "unknown", "—", "-"):
        teacher_clean = ""

    clean_title = re.sub(r"\s+", " ", str(lesson_title or "")).strip()
    dt_part = format_lesson_start_datetime_for_folder(start_time_str) if str(start_time_str or "").strip() else ""
    desc_clean = re.sub(r"\s+", " ", str(description or "")).strip()
    room_clean = re.sub(r"\s+", " ", str(room_name or "")).strip()
    dur_clean = re.sub(r"\s+", "", str(duration or "").strip())
    login_clean = str(author_login or "").strip()
    email_clean = str(author_email or "").strip()
    rec_key = str(recording_key or "").strip()

    parts: List[str] = []

    # 1. Преподаватель
    if teacher_clean:
        parts.append(teacher_clean[:45])

    # 2. Название встречи
    if clean_title:
        parts.append(clean_title[:65])

    # 3. Дата
    if dt_part:
        parts.append(dt_part)

    # 4. Остальное
    if desc_clean and desc_clean.lower() not in (clean_title.lower(), room_clean.lower()):
        parts.append(desc_clean[:45])

    if dur_clean:
        parts.append(dur_clean[:20])

    if room_clean and room_clean.lower() != clean_title.lower():
        parts.append(room_clean[:30])

    ident = ""
    if login_clean and login_clean.lower() not in teacher_clean.lower():
        if not (teacher_clean and _UUID_LIKE_RE.match(login_clean)):
            ident = login_clean[:30]
    elif email_clean:
        email_local = email_clean.split("@")[0].strip()
        if email_local and email_local.lower() not in teacher_clean.lower():
            ident = email_local[:30]
    if ident:
        parts.append(ident)

    if rec_key:
        short_key = re.sub(r"[^a-zA-Z0-9_-]", "", rec_key)[:8]
        joined_low = " ".join(parts).lower()
        if short_key and short_key.lower() not in joined_low:
            parts.append(short_key)

    if not parts:
        suffix = re.sub(r"[^a-zA-Z0-9_-]", "", rec_key)[:12] if rec_key else str(int(time.time()))
        parts.append(f"Лекция_КТалк_{suffix}")

    return _sanitize_folder_segment("_".join(parts), max_len=max_len)


def build_lecture_upload_subfolder_name(
    lesson_title: str,
    start_time_str: str,
    teacher_name: str,
    recording_key: str = "",
    *,
    description: str = "",
    duration: str = "",
    author_login: str = "",
    author_email: str = "",
    room_name: str = "",
    max_len: int = 165,
) -> str:
    """
    Формирует имя подпапки для конкретной лекции внутри целевой папки (в т.ч. в unsorted):
    `<Преподаватель>_<Название встречи>_<YYYY-MM-DD_HH-MM>_<остальное>`.
    """
    effective_dt = str(start_time_str or "").strip() or time.strftime("%Y-%m-%d_%H-%M", time.gmtime())
    return build_lecture_canonical_base_name(
        teacher_name=teacher_name,
        lesson_title=lesson_title or "Занятие",
        start_time_str=effective_dt,
        description=description,
        duration=duration,
        author_login=author_login,
        author_email=author_email,
        room_name=room_name,
        recording_key=recording_key,
        max_len=max_len,
    )
