"""Russian -> English translation for room / resort names.

Uses Google's free translate endpoint through `requests` (no API key, no extra
dependency). Successful translations are cached in memory for the life of the
process, so the same text is never translated twice. Any failure returns None
for that text and the caller falls back to other data - nothing raises.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

URL = "https://translate.googleapis.com/translate_a/single"
CYRILLIC = re.compile(r"[А-Яа-яЁё]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
MAX_CACHE = 20_000
_cache = {}


def has_cyrillic(text):
    return isinstance(text, str) and bool(CYRILLIC.search(text))


def _translate_one(text, timeout=8):
    r = requests.get(URL, params={"client": "gtx", "sl": "ru", "tl": "en", "dt": "t", "q": text},
                     timeout=timeout)
    r.raise_for_status()
    out = "".join(seg[0] for seg in r.json()[0] if seg and seg[0]).strip()
    # reject a translation that lost or changed a number (bed count, m², ...)
    if not out or sorted(NUMBER.findall(out)) != sorted(NUMBER.findall(text)):
        return None
    return out


def _safe(text):
    try:
        return _translate_one(text)
    except Exception:
        return None


def translate(texts):
    """{text: english or None}. Texts without Cyrillic are returned unchanged."""
    texts = {t for t in texts if isinstance(t, str) and t.strip()}
    result = {t: t for t in texts if not has_cyrillic(t)}
    todo = [t for t in texts if has_cyrillic(t) and t not in _cache]
    if todo:
        first = _safe(todo[0])          # if the service is down, don't wait on every text
        found = {todo[0]: first}
        if first is not None and len(todo) > 1:
            with ThreadPoolExecutor(max_workers=8) as pool:
                found.update(zip(todo[1:], pool.map(_safe, todo[1:])))
        if len(_cache) > MAX_CACHE:
            _cache.clear()
        _cache.update({t: v for t, v in found.items() if v is not None})   # never cache failures
    result.update({t: _cache.get(t) for t in texts if has_cyrillic(t)})
    return result


def add_english_columns(df):
    """Adds room_en, room_operator and location (English) next to the original
    Russian columns, which are left untouched. Returns (df, failed_count)."""
    if df.empty:
        return df, 0
    df = df.copy()
    operator_room = df.get("col_53", pd.Series(index=df.index, dtype=object))
    df["room_operator"] = operator_room.where(operator_room.map(
        lambda v: isinstance(v, str) and bool(v.strip()) and not has_cyrillic(v)))
    resort = df.get("col_19", pd.Series(index=df.index, dtype=object))
    found = translate(set(df["room"].dropna()) | set(resort.dropna()))
    failed = sum(v is None for v in found.values())

    en_room = df["room"].map(found)
    df["room_en"] = en_room.fillna(df["room_operator"]).fillna(df["room"])
    df["location"] = resort.map(found).fillna(resort)
    return df, failed
