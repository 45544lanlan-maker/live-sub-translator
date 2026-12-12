# -*- coding: utf-8 -*-
"""
Live Sub Translator — 音樂同步歌詞 & 影片官方字幕翻譯引擎 (music / video 模式)。

核心功能：
1. 🎬 看影片模式 (video)：
   - 嚴格驗證 YouTube 網址，優先抓取「官方手動字幕」（無手動字幕時才降級自動字幕）。
   - 若原字幕已是繁體中文直接顯示；簡體中文以 OpenCC s2twp 瞬間轉台灣繁中；
     韓／日／英官方字幕則以 Gemini（或本機 Ollama）分段批次帶上下文翻成自然台灣繁體中文。
   - 支援 Windows SMTC 自動跟隨瀏覽器播放進度，或使用內建時間軸＋微調偏移控制。
2. 🎵 聽音樂模式 (music)：
   - 若提供 YouTube / YouTube Music 網址，優先抓取官方手動字幕；
     若該音樂沒有官方字幕，或開啟「自動偵測正在播放的音樂（Windows SMTC）」，
     自動聯網從 LRCLIB 搜尋精準時間軸同步歌詞（LRC），批次翻譯整首成台灣繁中並即時跟隨！
   - 切歌自動切換歌詞、暫停自動暫停、拖曳進度條立即對齊。
"""

import argparse
import atexit
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlparse

import requests
from requests.adapters import HTTPAdapter

_THIS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = _THIS_DIR.parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from gemini_audio import (
    DEFAULT_GEMINI_AUDIO_MODEL,
    FAST_GEMINI_AUDIO_MODEL,
    GeminiAudioTranslator,
    is_gemini_api_key,
    normalize_gemini_model,
)
from security import (
    redact_secrets,
    restrict_file_acl_windows,
    sanitize_subject,
    validate_https_api_url,
    validate_ollama_url,
    validate_workspace_path,
    validate_youtube_url,
    write_security_audit,
)

# 簡轉繁（OpenCC s2tw 避免 s2twp 誤將歌詞「奔馳」翻成汽車品牌「賓士」）
_OPENCC = None
try:
    from opencc import OpenCC
    for _cfg in ("s2tw", "s2tw.json", "s2twp", "s2twp.json"):
        try:
            _OPENCC = OpenCC(_cfg)
            break
        except Exception:
            continue
except Exception:
    _OPENCC = None


def to_tw(text: str) -> str:
    if not text:
        return ""
    if _OPENCC is not None:
        return _OPENCC.convert(text)
    return text


def _make_session(trust_env: bool) -> requests.Session:
    sess = requests.Session()
    sess.trust_env = trust_env
    adapter = HTTPAdapter(pool_connections=6, pool_maxsize=12)
    sess.mount("http://", adapter)
    sess.mount("https://", adapter)
    return sess


LOCAL_HTTP = _make_session(trust_env=False)
WEB_HTTP = _make_session(trust_env=True)
_HTTP_HEADERS = {"User-Agent": "LiveSubTranslator/3.0 (desktop-media-subtitle-sync)"}

_WRITE_LOCK = threading.Lock()
_LAST_SUB_SIG = ""


def atomic_write_json(target_path: Path, payload: dict, dedup_sig: bool = False) -> None:
    global _LAST_SUB_SIG
    with _WRITE_LOCK:
        if dedup_sig:
            sig_obj = {k: v for k, v in payload.items() if k != "timestamp"}
            sig = json.dumps(sig_obj, ensure_ascii=False, sort_keys=True)
            if sig == _LAST_SUB_SIG and target_path.exists():
                return
            _LAST_SUB_SIG = sig
        target_path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(dir=str(target_path.parent), prefix="media-sub-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            for attempt in range(10):
                try:
                    os.replace(tmp_name, str(target_path))
                    return
                except PermissionError:
                    time.sleep(0.012 * (attempt + 1))
            with open(target_path, "wb") as out_f:
                out_f.write(data)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.remove(tmp_name)
                except OSError:
                    pass


def format_mmss(sec: float) -> str:
    s = max(0, int(sec))
    h, rem = divmod(s, 3600)
    m, ss = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{ss:02d}"
    return f"{m:02d}:{ss:02d}"


def format_srt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms_total, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_youtube_start_time(url: str) -> float:
    """從 YouTube 網址解析 &t=30s / &t=1m20s / &t=95 起始秒數。"""
    try:
        q = parse_qs(urlparse(url).query)
        raw = (q.get("t") or q.get("start") or [""])[0].strip().lower()
        if not raw:
            return 0.0
        if raw.isdigit():
            return float(int(raw))
        total = 0.0
        for num, unit in re.findall(r"(\d+)([hms])", raw):
            v = float(num)
            total += v * (3600 if unit == "h" else 60 if unit == "m" else 1)
        return total
    except Exception:
        return 0.0


# ==============================================================================
# Windows SMTC 背景監聽器（偵測 Spotify / YouTube / Chrome / Edge 播放進度）
# ==============================================================================
class SMTCMediaMonitor:
    def __init__(self, bridge_script: Path):
        self.bridge_script = bridge_script
        self._lock = threading.Lock()
        self._state: Dict[str, Any] = {"available": False, "active": False}
        self._proc: Optional[subprocess.Popen] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if os.name != "nt" or not self.bridge_script.exists():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def _run(self) -> None:
        cmd = [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(self.bridge_script),
        ]
        creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creation,
            )
            assert self._proc.stdout is not None
            for line in self._proc.stdout:
                if self._stop.is_set():
                    break
                line = line.strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    obj = json.loads(line)
                    obj["_recvMono"] = time.monotonic()
                    with self._lock:
                        self._state = obj
                except Exception:
                    continue
        except Exception as ex:
            print(f"[SMTC] 無法啟動 Windows 媒體偵測橋接: {ex}")

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            st = dict(self._state)
        # 若正在播放且 SMTC 有回報 positionSec，以經過時間平滑內插毫秒進度
        if st.get("active") and st.get("status") == "Playing":
            pos = float(st.get("positionSec") or 0.0)
            dur = float(st.get("durationSec") or 0.0)
            upd_ms = int(st.get("lastUpdatedMs") or 0)
            now_ms = int(time.time() * 1000)
            if upd_ms > 0 and 0 <= (now_ms - upd_ms) < 600_000:
                est = pos + (now_ms - upd_ms) / 1000.0
                if dur > 0:
                    est = min(est, dur)
                st["estimatedPosSec"] = max(0.0, est)
            else:
                st["estimatedPosSec"] = max(0.0, pos)
        else:
            st["estimatedPosSec"] = float(st.get("positionSec") or 0.0)
        return st


# ==============================================================================
# 歌名／歌手清洗與 LRC 時間軸解析
# ==============================================================================
_NOISE_BRACKETS_RE = re.compile(
    r"[\(\[\{【「『《]\s*(?:official\s*(?:m/?v|music\s*video|video|audio|lyric\s*video|visualizer)|"
    r"m/?v|mv|lyrics?|lyric\s*video|color\s*coded(?:\s*lyrics?)?|han/?rom/?eng|eng\s*sub|cc|"
    r"hd|4k|full\s*ver\.?|live|performance\s*video|stage\s*mix|teaser|audio|topic)\s*[\)\]\}】」』》]",
    re.IGNORECASE,
)
_NOISE_TAIL_RE = re.compile(
    r"\s*(?:\||｜|//)\s*(?:official|mv|m/v|lyrics|color coded|performance|live).*$",
    re.IGNORECASE,
)
_LRC_TS_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")


def clean_music_query(raw_title: str, raw_artist: str = "") -> Tuple[str, str]:
    """清洗 YouTube / Spotify 歌名中的 MV、Official Audio、- Topic 等雜訊並拆出 (artist, title)。"""
    title = html.unescape(raw_title or "").strip()
    artist = html.unescape(raw_artist or "").strip()
    artist = re.sub(r"\s*-\s*Topic\s*$", "", artist, flags=re.IGNORECASE).strip()
    artist = re.sub(r"\s*(?:Official|VEVO|Entertainment|Records)\s*$", "", artist, flags=re.IGNORECASE).strip()

    title = _NOISE_BRACKETS_RE.sub(" ", title)
    title = _NOISE_TAIL_RE.sub("", title)
    title = re.sub(r"\b(?:Official\s+M/?V|Official\s+Music\s+Video|Official\s+Audio|M/?V)\b", " ", title, flags=re.IGNORECASE)
    title = re.sub(r"[“”\"'‘’「」『』]", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" -–—|_")

    # 若未給歌手，嘗試從 "Artist - Song" 拆出
    if not artist:
        for sep in (" - ", " – ", " — "):
            if sep in title:
                parts = [p.strip() for p in title.split(sep, 1)]
                if len(parts) == 2 and parts[0] and parts[1]:
                    artist, title = parts[0], parts[1]
                    break
    else:
        # 若標題開頭重複了歌手名（例如 NMIXX DASH），留一份純歌名
        low_a = artist.lower()
        if title.lower().startswith(low_a + " "):
            stripped = title[len(artist):].strip(" -–—:")
            if len(stripped) >= 2:
                title = stripped
    return artist.strip(), title.strip()


def parse_lrc_text(lrc_text: str, total_duration: float = 0.0) -> List[Dict[str, Any]]:
    """將標準 [mm:ss.xx] LRC 歌詞解析為依時間排序的 cue 清單。"""
    cues: List[Dict[str, Any]] = []
    for raw_line in (lrc_text or "").splitlines():
        timestamps = _LRC_TS_RE.findall(raw_line)
        if not timestamps:
            continue
        lyric = _LRC_TS_RE.sub("", raw_line).strip()
        if not lyric:
            continue
        # 過濾常見製作人員標記行
        if re.match(r"^(?:作[詞曲編]|編曲|混音|製作|Lyrics\s*by|Composed\s*by|Arranged\s*by)\s*[:：]", lyric, re.IGNORECASE):
            continue
        for mm, ss, frac in timestamps:
            sec = int(mm) * 60 + int(ss)
            if frac:
                sec += int(frac) / (1000.0 if len(frac) == 3 else 100.0 if len(frac) == 2 else 10.0)
            cues.append({"start": round(sec, 3), "end": round(sec + 4.0, 3), "text": lyric})
    cues.sort(key=lambda c: c["start"])
    for i in range(len(cues)):
        if i + 1 < len(cues):
            nxt = cues[i + 1]["start"]
            cues[i]["end"] = round(max(cues[i]["start"] + 0.6, min(nxt, cues[i]["start"] + 8.0)), 3)
        elif total_duration > cues[i]["start"] + 0.5:
            cues[i]["end"] = round(min(total_duration, cues[i]["start"] + 6.0), 3)
    return cues


def build_plain_lyrics_cues(plain_text: str, total_duration: float = 0.0) -> List[Dict[str, Any]]:
    """找不到同步 LRC 時，將純文字歌詞依歌曲總時長均分估算時間軸（可搭配 ±0.5s 微調）。"""
    lines = [ln.strip() for ln in (plain_text or "").splitlines() if ln.strip()]
    if not lines:
        return []
    dur = total_duration if total_duration >= 30 else max(60.0, len(lines) * 3.8)
    start_pad = min(8.0, dur * 0.05)
    usable = max(10.0, dur - start_pad * 1.5)
    step = usable / len(lines)
    cues = []
    for idx, ln in enumerate(lines):
        st = start_pad + idx * step
        cues.append({"start": round(st, 3), "end": round(st + step, 3), "text": ln})
    return cues


def fetch_online_synced_lyrics(
    raw_title: str,
    raw_artist: str = "",
    duration_sec: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """聯網從 LRCLIB 搜尋同步時間軸歌詞（優先 syncedLyrics，退而求其次 plainLyrics）。"""
    artist, title = clean_music_query(raw_title, raw_artist)
    if not title and not artist:
        return None

    candidates: List[Dict[str, Any]] = []

    # 1. 若有明確歌手與歌名，先呼叫精準端點 /api/get
    if artist and title:
        try:
            url_get = "https://lrclib.net/api/get"
            validate_https_api_url(url_get)
            params: Dict[str, Any] = {"artist_name": artist, "track_name": title}
            if duration_sec >= 20:
                params["duration"] = int(round(duration_sec))
            r = WEB_HTTP.get(url_get, params=params, headers=_HTTP_HEADERS, timeout=8, allow_redirects=False)
            if r.status_code == 200:
                obj = r.json()
                if isinstance(obj, dict) and (obj.get("syncedLyrics") or obj.get("plainLyrics")):
                    candidates.append(obj)
        except Exception:
            pass

    # 2. 呼叫模糊搜尋 /api/search（嘗試「歌手 歌名」與「純歌名」）
    queries = []
    if artist and title:
        queries.append(f"{artist} {title}")
    if title:
        queries.append(title)
    if raw_title.strip() and raw_title.strip() not in queries:
        queries.append(raw_title.strip()[:80])

    seen_ids = {c.get("id") for c in candidates if c.get("id")}
    for q in queries[:2]:
        try:
            url_search = "https://lrclib.net/api/search"
            validate_https_api_url(url_search)
            r = WEB_HTTP.get(url_search, params={"q": q}, headers=_HTTP_HEADERS, timeout=8, allow_redirects=False)
            if r.status_code == 200:
                for item in r.json() or []:
                    if not isinstance(item, dict):
                        continue
                    cid = item.get("id")
                    if cid in seen_ids:
                        continue
                    if item.get("syncedLyrics") or item.get("plainLyrics"):
                        seen_ids.add(cid)
                        candidates.append(item)
        except Exception:
            continue
        if any(c.get("syncedLyrics") for c in candidates):
            break

    if not candidates:
        return None

    low_t = title.lower()
    low_a = artist.lower()

    def _score(item: Dict[str, Any]) -> float:
        sc = 0.0
        if item.get("syncedLyrics"):
            sc += 100.0
        if item.get("instrumental"):
            sc -= 80.0
        it_t = str(item.get("trackName") or "").lower()
        it_a = str(item.get("artistName") or "").lower()
        if low_t and (low_t == it_t or low_t in it_t or it_t in low_t):
            sc += 35.0
        if low_a and (low_a == it_a or low_a in it_a or it_a in low_a):
            sc += 30.0
        it_dur = float(item.get("duration") or 0.0)
        if duration_sec >= 20 and it_dur >= 20:
            diff = abs(it_dur - duration_sec)
            if diff <= 3:
                sc += 40.0
            elif diff <= 8:
                sc += 20.0
            elif diff > 30:
                sc -= 25.0
        return sc

    best = max(candidates, key=_score)
    best_dur = float(best.get("duration") or duration_sec or 0.0)
    synced = bool(best.get("syncedLyrics"))
    if synced:
        cues = parse_lrc_text(str(best["syncedLyrics"]), total_duration=best_dur)
    else:
        cues = build_plain_lyrics_cues(str(best.get("plainLyrics") or ""), total_duration=best_dur)
    if not cues:
        return None

    return {
        "title": str(best.get("trackName") or title or raw_title).strip(),
        "artist": str(best.get("artistName") or artist).strip(),
        "duration": best_dur,
        "synced": synced,
        "sourceLabel": "LRCLIB 同步歌詞" if synced else "LRCLIB 純歌詞(估算時間軸)",
        "lang": detect_text_language(" ".join(c["text"] for c in cues[:15])),
        "cues": cues,
    }


# ==============================================================================
# YouTube 官方字幕抓取器（手動官方字幕優先，支援 json3 / vtt）
# ==============================================================================
def detect_text_language(sample: str) -> str:
    s = sample or ""
    ko = len(re.findall(r"[\uac00-\ud7a3]", s))
    ja = len(re.findall(r"[\u3040-\u30ff]", s))
    zh = len(re.findall(r"[\u4e00-\u9fff]", s))
    en = len(re.findall(r"[A-Za-z]", s))
    if ko >= 4 and ko >= ja:
        return "ko"
    if ja >= 4:
        return "ja"
    if zh >= 6 and en < zh * 2:
        return "zh"
    if en >= 12:
        return "en"
    return "auto"


def _parse_json3_subtitles(raw_text: str) -> List[Dict[str, Any]]:
    data = json.loads(raw_text)
    cues: List[Dict[str, Any]] = []
    for ev in data.get("events") or []:
        segs = ev.get("segs") or []
        txt = "".join(str(s.get("utf8", "")) for s in segs).replace("\n", " ")
        txt = re.sub(r"\s+", " ", html.unescape(txt)).strip()
        if not txt or txt in ("♪", "♫", "[Music]", "[음악]", "(음악)"):
            continue
        start = float(ev.get("tStartMs", 0)) / 1000.0
        dur = float(ev.get("dDurationMs", 2500)) / 1000.0
        end = start + max(0.5, min(dur, 10.0))
        if cues and cues[-1]["text"] == txt and start - cues[-1]["start"] < 1.2:
            cues[-1]["end"] = max(cues[-1]["end"], end)
            continue
        cues.append({"start": round(start, 3), "end": round(end, 3), "text": txt})
    return cues


_VTT_TIME_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)


def _vtt_to_sec(h, m, s, ms) -> float:
    return (int(h) * 3600 if h else 0) + int(m) * 60 + int(s) + int(ms) / 1000.0


def _parse_vtt_subtitles(raw_text: str) -> List[Dict[str, Any]]:
    cues: List[Dict[str, Any]] = []
    blocks = re.split(r"\r?\n\r?\n+", raw_text.strip())
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        m = None
        text_start = 0
        for idx, ln in enumerate(lines):
            m = _VTT_TIME_RE.search(ln)
            if m:
                text_start = idx + 1
                break
        if not m:
            continue
        st = _vtt_to_sec(m.group(1), m.group(2), m.group(3), m.group(4))
        en = _vtt_to_sec(m.group(5), m.group(6), m.group(7), m.group(8))
        txt = " ".join(lines[text_start:])
        txt = re.sub(r"<[^>]+>", "", txt)
        txt = re.sub(r"\s+", " ", html.unescape(txt)).strip()
        if not txt or txt in ("♪", "♫", "[Music]", "[음악]"):
            continue
        if cues and (cues[-1]["text"] == txt or (len(cues[-1]["text"]) >= 4 and txt.startswith(cues[-1]["text"]) and st - cues[-1]["start"] < 2.5)):
            cues[-1]["text"] = txt
            cues[-1]["end"] = max(cues[-1]["end"], en)
            continue
        cues.append({"start": round(st, 3), "end": round(max(en, st + 0.5), 3), "text": txt})
    return cues


def _pick_track_key(tracks: Dict[str, Any], preferred_langs: Sequence[str]) -> Optional[str]:
    if not tracks:
        return None
    for pref in preferred_langs:
        if pref in tracks:
            return pref
        for k in tracks:
            if k.lower() == pref.lower() or k.lower().startswith(pref.lower() + "-"):
                return k
    return None


def fetch_youtube_official_subtitles(
    url: str,
    preferred_lang: str = "",
    allow_auto_fallback: bool = True,
) -> Dict[str, Any]:
    """透過 yt-dlp 抓取 YouTube 影片資訊與官方時間軸字幕（嚴格白名單 URL 驗證）。"""
    import yt_dlp

    vid, safe_url = validate_youtube_url(url)
    start_sec = parse_youtube_start_time(url)
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(safe_url, download=False)

    title = str(info.get("title") or vid).strip()
    track = str(info.get("track") or "").strip()
    artist = str(info.get("artist") or info.get("uploader") or info.get("channel") or "").strip()
    duration = float(info.get("duration") or 0.0)
    manual_subs = info.get("subtitles") or {}
    auto_subs = info.get("automatic_captions") or {}

    # 1. 官方手動字幕挑選順位：先看是否已有官方繁中，再看指定語言／原文語言
    zh_tw_prefs = ["zh-TW", "zh-Hant", "zh-HK"]
    zh_cn_prefs = ["zh-Hans", "zh-CN", "zh"]
    orig_lang = str(info.get("language") or "").split("-")[0].lower()

    chosen_dict = manual_subs
    is_manual = True
    chosen_key = None

    # 若官方本來就提供繁體中文手動字幕，直接使用最準確且零延遲！
    zh_tw_key = _pick_track_key(manual_subs, zh_tw_prefs)
    if preferred_lang:
        # 使用者明確指定來源語言（例如 ko/ja/en）：若官方有該語言手動字幕優先抓取（方便看雙語原文＋繁中！）
        chosen_key = _pick_track_key(manual_subs, [preferred_lang])
        if not chosen_key and zh_tw_key:
            chosen_key = zh_tw_key
    else:
        search_order = zh_tw_prefs + ([orig_lang] if orig_lang else []) + ["ko", "ja", "en"] + zh_cn_prefs
        chosen_key = _pick_track_key(manual_subs, search_order)
        if not chosen_key and manual_subs:
            chosen_key = next(iter(manual_subs.keys()))

    if not chosen_key and allow_auto_fallback and auto_subs:
        is_manual = False
        chosen_dict = auto_subs
        auto_order = ([preferred_lang] if preferred_lang else []) + ([orig_lang] if orig_lang else []) + ["ko", "ja", "en"] + zh_tw_prefs + zh_cn_prefs
        chosen_key = _pick_track_key(auto_subs, auto_order)

    cues: List[Dict[str, Any]] = []
    if chosen_key:
        fmts = chosen_dict.get(chosen_key) or []
        ordered_fmts = []
        for want_ext in ("json3", "vtt"):
            for f in fmts:
                if f.get("ext") == want_ext and f.get("url"):
                    ordered_fmts.append(f)
                    break
        for sub_fmt in ordered_fmts:
            try:
                sub_url = str(sub_fmt["url"])
                validate_https_api_url(sub_url)
                r = WEB_HTTP.get(sub_url, headers=_HTTP_HEADERS, timeout=15, allow_redirects=True)
                r.raise_for_status()
                cues = _parse_json3_subtitles(r.text) if sub_fmt["ext"] == "json3" else _parse_vtt_subtitles(r.text)
                if cues:
                    break
            except Exception as dl_ex:
                print(f"[字幕下載] 嘗試 {sub_fmt.get('ext')} 失敗，嘗試下一格式: {dl_ex}")

    # 順便抓取官方繁中軌（若有雙語對照可用）
    zh_tw_cues: List[Dict[str, Any]] = []
    if zh_tw_key and chosen_key and zh_tw_key != chosen_key:
        try:
            fmts_tw = manual_subs.get(zh_tw_key) or []
            fmt_tw = next((f for f in fmts_tw if f.get("ext") == "json3" and f.get("url")), None)
            if not fmt_tw:
                fmt_tw = next((f for f in fmts_tw if f.get("ext") == "vtt" and f.get("url")), None)
            if fmt_tw:
                validate_https_api_url(str(fmt_tw["url"]))
                rtw = WEB_HTTP.get(str(fmt_tw["url"]), headers=_HTTP_HEADERS, timeout=12, allow_redirects=True)
                rtw.raise_for_status()
                zh_tw_cues = _parse_json3_subtitles(rtw.text) if fmt_tw["ext"] == "json3" else _parse_vtt_subtitles(rtw.text)
        except Exception:
            zh_tw_cues = []

    return {
        "videoId": vid,
        "url": safe_url,
        "title": title,
        "track": track,
        "artist": artist,
        "duration": duration,
        "startSec": start_sec,
        "subLang": chosen_key or "",
        "isManual": is_manual,
        "cues": cues,
        "zhTwCues": zh_tw_cues,
    }


def _align_official_zh_cues(src_cues: List[Dict[str, Any]], zh_cues: List[Dict[str, Any]]) -> bool:
    """若影片同時有官方原文與官方繁中字幕，依時間重疊對齊並直接填入 trn（零翻譯延遲且 100% 官方譯文）。"""
    if not src_cues or not zh_cues:
        return False
    matched = 0
    for c in src_cues:
        mid = 0.5 * (c["start"] + c["end"])
        best_zh = ""
        best_dist = 999.0
        for z in zh_cues:
            if z["start"] - 0.6 <= mid <= z["end"] + 0.6:
                dist = abs(0.5 * (z["start"] + z["end"]) - mid)
                if dist < best_dist:
                    best_dist = dist
                    best_zh = z["text"]
        if best_zh:
            c["trn"] = to_tw(best_zh)
            matched += 1
    return matched >= max(3, int(len(src_cues) * 0.6))


# ==============================================================================
# 批次上下文翻譯器（Gemini 優先，自動降級本機 Ollama）
# ==============================================================================
_BATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "translations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "i": {"type": "integer"},
                    "t": {"type": "string"},
                },
                "required": ["i", "t"],
            },
        }
    },
    "required": ["translations"],
}


class BatchSubtitleTranslator:
    def __init__(
        self,
        *,
        mode: str,
        api_key: str,
        cloud_model: str,
        ollama_url: str,
        ollama_model: str,
        glossary: Optional[Dict[str, str]] = None,
        subject_title: str = "",
    ):
        self.mode = mode  # "music" or "video"
        self.api_key = (api_key or "").strip()
        self.ollama_url = ollama_url
        self.ollama_model = self._resolve_batch_ollama_model(ollama_url, ollama_model)
        self.glossary = glossary or {}
        self.subject_title = subject_title
        self.gemini: Optional[GeminiAudioTranslator] = None
        self.engine_name = f"Ollama ({self.ollama_model})"
        self._cloud_cooldown_until = 0.0

        if is_gemini_api_key(self.api_key):
            norm_m, _ = normalize_gemini_model(cloud_model or FAST_GEMINI_AUDIO_MODEL)
            self.gemini = GeminiAudioTranslator(api_key=self.api_key, model=norm_m)
            self.engine_name = f"Gemini ({self.gemini.model})"

    @staticmethod
    def _resolve_batch_ollama_model(url: str, requested: str) -> str:
        """批次字幕／歌詞翻譯優先選用較大通用模型（qwen2.5:7b / gemma2:9b），避免 3B 單行微調模型忽略編號。"""
        try:
            r = LOCAL_HTTP.get(f"{url.rstrip('/')}/api/tags", timeout=3, allow_redirects=False)
            if r.status_code != 200:
                return requested
            installed = [str(m.get("name", "")).strip() for m in r.json().get("models", []) if m.get("name")]
            if not installed:
                return requested
            low = (requested or "").lower()
            need_switch = (
                "sub-tw" in low or ":3b" in low or "translategemma" in low
                or (requested not in installed and f"{requested}:latest" not in installed)
            )
            if need_switch:
                for pref in ("qwen2.5:7b", "gemma2:9b", "qwen2.5-sub-tw:3b", "qwen2.5:3b"):
                    if pref in installed:
                        return pref
                return installed[0]
            return requested
        except Exception:
            return requested

    def _build_system_prompt(self, src_lang: str) -> str:
        style = (
            "你是專業的歌曲歌詞繁體中文譯者。請兼顧整首歌的情感、意境、語氣與口語流暢度，"
            "使用自然優美的台灣繁體中文（zh-TW），英文副歌或歌詞中常見的英文詞可自然翻成繁中並保留應有的韻味。"
            if self.mode == "music"
            else
            "你是專業的影視與綜藝字幕繁體中文譯者。請結合前後句對話脈絡，"
            "譯出自然流暢、符合台灣口語習慣的繁體中文（zh-TW）字幕（台灣用語：影片、超讚、直播、留言、真的假的）。"
        )
        gloss_block = ""
        if self.glossary:
            items = [f"{k} -> {v}" for k, v in list(self.glossary.items())[:35]]
            gloss_block = "\n【專屬詞庫（請嚴格遵守譯名）】\n" + "\n".join(items)
        title_note = f"\n【作品／歌曲名稱】{self.subject_title}" if self.subject_title else ""
        return (
            f"{style}{title_note}\n"
            f"來源語言提示：{src_lang or 'auto'}{gloss_block}\n"
            "【嚴格規則】\n"
            "1. 必須使用台灣繁體中文，嚴禁簡體字、嚴禁殘留未翻譯的韓文諺文或日文假名。\n"
            "2. 每一行編號 i 必須精準對應輸入中的同一編號，不可合併或漏行，不可加入解釋或註解。"
        )

    def translate_batch(
        self,
        lines: List[str],
        src_lang: str,
        context_before: Sequence[str] = (),
    ) -> List[str]:
        if not lines:
            return []

        # 已是中文的快捷處理
        if src_lang.lower().startswith(("zh-tw", "zh-hant", "zh-hk")):
            return [to_tw(x) for x in lines]
        if src_lang.lower().startswith(("zh-cn", "zh-hans", "zh")):
            return [to_tw(x) for x in lines]

        # 1. 優先使用 Gemini Interactions API 結構化批次翻譯（最快且最準）
        if self.gemini is not None and time.monotonic() >= self._cloud_cooldown_until:
            try:
                res = self._translate_batch_gemini(lines, src_lang, context_before)
                if len(res) == len(lines):
                    self.engine_name = f"Gemini ({self.gemini.model})"
                    return res
            except Exception as ex:
                msg = redact_secrets(str(ex), (self.api_key,))
                print(f"[批次翻譯] Gemini 暫時失敗，自動改用本機 Ollama: {msg[:180]}")
                self._cloud_cooldown_until = time.monotonic() + (300 if ("401" in msg or "403" in msg) else 30)

        # 2. 本機 Ollama 批次備援
        self.engine_name = f"Ollama ({self.ollama_model})"
        return self._translate_batch_ollama(lines, src_lang, context_before)

    def _translate_batch_gemini(
        self,
        lines: List[str],
        src_lang: str,
        context_before: Sequence[str],
    ) -> List[str]:
        assert self.gemini is not None
        blocks = []
        if context_before:
            blocks.append("【前文參考（僅供語境連貫，切勿翻譯輸出）】\n" + "\n".join(context_before[-2:]))
        numbered = "\n".join(f"[{idx}] {txt}" for idx, txt in enumerate(lines))
        blocks.append(f"【待翻譯清單（共 {len(lines)} 行，請回傳完全對應的 JSON translations 陣列）】\n{numbered}")

        interaction = self.gemini._create_interaction(
            system_instruction=self._build_system_prompt(src_lang),
            input="\n\n".join(blocks),
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": _BATCH_SCHEMA,
            },
            generation_config={
                "temperature": 0.15 if self.mode == "music" else 0.1,
                "max_output_tokens": max(512, len(lines) * 48),
                "thinking_level": "minimal" if "3.5" in self.gemini.model or "3.1" in self.gemini.model else "low",
            },
            store=False,
            timeout=25.0,
        )
        raw = (interaction.output_text or "").strip()
        obj = json.loads(raw)
        mapped: Dict[int, str] = {}
        for item in obj.get("translations") or []:
            idx = int(item.get("i", -1))
            if 0 <= idx < len(lines):
                mapped[idx] = to_tw(str(item.get("t") or "").strip())
        if len(mapped) < len(lines):
            # 補齊極少數漏行
            return [mapped.get(i) or lines[i] for i in range(len(lines))]
        return [mapped[i] for i in range(len(lines))]

    def _translate_batch_ollama(
        self,
        lines: List[str],
        src_lang: str,
        context_before: Sequence[str],
    ) -> List[str]:
        out = [""] * len(lines)
        sys_p = self._build_system_prompt(src_lang)
        # Ollama 每次翻 10 行最穩，不漏行
        step = 10
        for start in range(0, len(lines), step):
            sub = lines[start:start + step]
            numbered = "\n".join(f"[{i}] {txt}" for i, txt in enumerate(sub))
            prompt = (
                f"請將以下 {len(sub)} 行逐行翻譯為台灣繁體中文，嚴格保留開頭的 [編號] 格式，一行一句，不要加任何解釋：\n"
                f"{numbered}"
            )
            try:
                r = LOCAL_HTTP.post(
                    f"{self.ollama_url}/api/chat",
                    json={
                        "model": self.ollama_model,
                        "stream": False,
                        "keep_alive": "20m",
                        "messages": [
                            {"role": "system", "content": sys_p},
                            {"role": "user", "content": prompt},
                        ],
                        "options": {"temperature": 0.1, "num_ctx": 3072, "num_predict": max(240, len(sub) * 45)},
                    },
                    timeout=(5, 45),
                    allow_redirects=False,
                )
                r.raise_for_status()
                content = r.json().get("message", {}).get("content", "")
                parsed: Dict[int, str] = {}
                for ln in content.splitlines():
                    m = re.match(r"^\s*\[?(\d+)\]?[\s.:：\-]+(.+)$", ln.strip())
                    if m:
                        idx = int(m.group(1))
                        if 0 <= idx < len(sub):
                            parsed[idx] = to_tw(m.group(2).strip())
                for i in range(len(sub)):
                    out[start + i] = parsed.get(i) or self._translate_single_ollama(sub[i], sys_p)
            except Exception as ex:
                print(f"[Ollama 批次備援] 降級逐句翻譯: {ex}")
                for i in range(len(sub)):
                    out[start + i] = self._translate_single_ollama(sub[i], sys_p)
        return out

    def _translate_single_ollama(self, text: str, sys_p: str) -> str:
        try:
            r = LOCAL_HTTP.post(
                f"{self.ollama_url}/api/chat",
                json={
                    "model": self.ollama_model,
                    "stream": False,
                    "keep_alive": "20m",
                    "messages": [
                        {"role": "system", "content": sys_p},
                        {"role": "user", "content": f"直接翻成一句自然台灣繁體中文，不要加任何說明：\n{text}"},
                    ],
                    "options": {"temperature": 0.05, "num_predict": 120, "stop": ["\n"]},
                },
                timeout=(5, 25),
                allow_redirects=False,
            )
            r.raise_for_status()
            return to_tw(r.json().get("message", {}).get("content", "").strip()) or text
        except Exception:
            return text


# ==============================================================================
# 主同步播放器：管理快取、背景分段翻譯、SMTC 跟隨與即時控制指令
# ==============================================================================
class MediaSyncRunner:
    def __init__(self, args, log_dir: Path, sub_path: Path):
        self.args = args
        self.log_dir = log_dir
        self.sub_path = sub_path
        self.cache_dir = log_dir / "media_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ctrl_path = log_dir / "media_ctrl.json"
        self.state_path = log_dir / "media_state.json"

        self.smtc = SMTCMediaMonitor(PROJECT_ROOT / "windows-client" / "smtc_bridge.ps1")
        self.cues_lock = threading.Lock()
        self.cues: List[Dict[str, Any]] = []
        self.meta: Dict[str, Any] = {}
        self.offset_sec: float = float(args.offset or 0.0)
        self.manual_paused: bool = False
        self.clock_pos: float = 0.0
        self.clock_mono: float = time.monotonic()
        self.use_smtc_clock: bool = False
        self._last_ctrl_ts: int = 0
        self._current_track_sig: str = ""
        self._translate_stop = threading.Event()
        self._translate_thread: Optional[threading.Thread] = None

        # 載入全域或主題詞庫（若有）
        self.glossary = self._load_subject_glossary(args.subject)
        self.translator = BatchSubtitleTranslator(
            mode=args.mode,
            api_key=args.api_key,
            cloud_model=args.cloud_model,
            ollama_url=args.ollama_url,
            ollama_model=args.llm,
            glossary=self.glossary,
            subject_title=args.query or args.subject or "",
        )

    def _load_subject_glossary(self, subject: str) -> Dict[str, str]:
        clean = sanitize_subject(subject or "")
        if not clean:
            return {}
        try:
            from subject_glossary import load_cached_glossary
            bundle = load_cached_glossary(self.log_dir, clean, max_age_days=30.0)
            return dict(bundle.get("terms") or {})
        except Exception:
            return {}

    def _write_status(self, seg_id: str, state: str, src: str, trn: str, label: str = "") -> None:
        atomic_write_json(self.sub_path, {
            "type": "status",
            "segmentId": seg_id,
            "state": state,
            "sourceLang": self.args.lang or "auto",
            "targetLang": "zh-TW",
            "sourceText": src,
            "translatedText": trn,
            "engine": "cloud" if self.translator.gemini is not None else "local",
            "engineLabel": label or ("🎵 聽音樂模式" if self.args.mode == "music" else "🎬 看影片模式"),
            "history": [],
            "timestamp": int(time.time() * 1000),
        }, dedup_sig=True)

    def _cache_file(self, cache_key: str) -> Path:
        h = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:16]
        return self.cache_dir / f"{self.args.mode}_{h}.json"

    def _save_cache(self, cache_key: str) -> None:
        if self.args.no_save_transcript:
            return
        with self.cues_lock:
            payload = {"meta": self.meta, "cues": self.cues}
        cf = self._cache_file(cache_key)
        atomic_write_json(cf, payload, dedup_sig=False)
        restrict_file_acl_windows(cf)

    def _load_cache(self, cache_key: str) -> Optional[Dict[str, Any]]:
        if self.args.refresh:
            return None
        cf = self._cache_file(cache_key)
        if not cf.exists():
            return None
        try:
            data = json.loads(cf.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("cues"):
                return data
        except Exception:
            return None
        return None

    def _start_background_translation(self, cache_key: str, src_lang: str, start_sec: float = 0.0) -> None:
        """優先翻譯目前播放位置附近的段落（1~2 秒內立刻出字幕），其餘批次在背景靜默翻完並存快取。"""
        self._translate_stop.set()
        if self._translate_thread is not None and self._translate_thread.is_alive():
            self._translate_thread.join(timeout=1.5)
        self._translate_stop = threading.Event()
        stop_ev = self._translate_stop

        def _worker():
            batch_size = 24 if self.args.mode == "music" else 20
            with self.cues_lock:
                total = len(self.cues)
                # 找出目前播放秒數所屬的起始索引
                start_idx = 0
                for idx, c in enumerate(self.cues):
                    if c["end"] >= start_sec:
                        start_idx = idx
                        break

            # 依播放點排序所有需要翻譯的批次（先翻當前與後面，再補前面）
            all_starts = list(range(0, total, batch_size))
            cur_bucket = (start_idx // batch_size) * batch_size
            ordered_starts = [s for s in all_starts if s >= cur_bucket] + [s for s in all_starts if s < cur_bucket]

            for b_start in ordered_starts:
                if stop_ev.is_set():
                    return
                with self.cues_lock:
                    slice_cues = self.cues[b_start:b_start + batch_size]
                    need_idxs = [i for i, c in enumerate(slice_cues) if not c.get("trn")]
                    if not need_idxs:
                        continue
                    lines_to_trn = [slice_cues[i]["text"] for i in need_idxs]
                    ctx_before = [self.cues[j]["text"] for j in range(max(0, b_start - 2), b_start)]

                translated = self.translator.translate_batch(lines_to_trn, src_lang, context_before=ctx_before)
                if stop_ev.is_set():
                    return
                with self.cues_lock:
                    for rel_i, trn_text in zip(need_idxs, translated):
                        self.cues[b_start + rel_i]["trn"] = trn_text
                self._save_cache(cache_key)
                done_cnt = sum(1 for c in self.cues if c.get("trn"))
                print(f"[翻譯進度] {done_cnt}/{total} 句已完成 ({self.translator.engine_name})")

        self._translate_thread = threading.Thread(target=_worker, daemon=True)
        self._translate_thread.start()

    def _load_media_item(self, *, url: str = "", title_query: str = "", artist_query: str = "", duration_sec: float = 0.0) -> bool:
        """載入歌曲或影片的官方字幕／網路同步歌詞，並立即啟動優先批次翻譯。"""
        mode = self.args.mode
        cache_key = f"{mode}|{url.strip()}|{artist_query.strip().lower()}|{title_query.strip().lower()}|{self.args.lang}"
        cached = self._load_cache(cache_key)
        if cached:
            with self.cues_lock:
                self.meta = dict(cached.get("meta") or {})
                self.cues = list(cached.get("cues") or [])
            start_s = float(self.meta.get("startSec") or 0.0)
            self.clock_pos = start_s
            self.clock_mono = time.monotonic()
            print(f"[快取命中] 已秒載「{self.meta.get('displayTitle')}」({len(self.cues)} 句)")
            if any(not c.get("trn") for c in self.cues):
                self._start_background_translation(cache_key, str(self.meta.get("lang") or self.args.lang), start_s)
            return True

        cues: List[Dict[str, Any]] = []
        meta: Dict[str, Any] = {}
        start_s = 0.0

        if url.strip():
            self._write_status("media-fetch", "loading", f"正在抓取官方字幕...", "正在連線 YouTube 檢查官方時間軸字幕...")
            print(f"[抓取] 正在解析 YouTube 網址與官方字幕: {url}")
            yt = fetch_youtube_official_subtitles(
                url,
                preferred_lang=self.args.lang,
                allow_auto_fallback=(mode == "video"),
            )
            start_s = yt["startSec"]
            self.translator.subject_title = yt["title"]
            if yt["cues"]:
                cues = yt["cues"]
                src_lang = yt["subLang"] or detect_text_language(" ".join(c["text"] for c in cues[:12]))
                # 若同時有官方繁中軌，直接時間對齊填入
                aligned_official = _align_official_zh_cues(cues, yt.get("zhTwCues") or [])
                if src_lang.lower().startswith(("zh-tw", "zh-hant", "zh-hk")):
                    for c in cues:
                        c["trn"] = to_tw(c["text"])
                    source_tag = "YouTube 官方繁中字幕"
                elif aligned_official:
                    source_tag = "YouTube 官方雙語字幕"
                else:
                    source_tag = "YouTube 官方手動字幕" if yt["isManual"] else "YouTube 自動字幕"
                meta = {
                    "displayTitle": yt["title"],
                    "artist": yt["artist"],
                    "duration": yt["duration"],
                    "startSec": start_s,
                    "lang": src_lang,
                    "sourceLabel": source_tag,
                }
                print(f"[OK] 成功取得 {source_tag} ({src_lang})：共 {len(cues)} 句 | {yt['title']}")
            elif mode == "music":
                # 音樂沒有官方字幕 -> 立刻自動改由網路搜尋同步歌詞！
                print(f"[音樂] 此 YouTube 影片沒有官方字幕，改為聯網搜尋同步歌詞: {yt['artist']} - {yt['track'] or yt['title']}")
                self._write_status("media-lyrics", "loading", f"此音樂無官方字幕，正在網搜同步歌詞...", f"搜尋中：{yt['track'] or yt['title']}")
                lyr = fetch_online_synced_lyrics(yt["track"] or yt["title"], yt["artist"], yt["duration"])
                if lyr:
                    cues = lyr["cues"]
                    meta = {
                        "displayTitle": f"{lyr['artist']} - {lyr['title']}" if lyr["artist"] else lyr["title"],
                        "artist": lyr["artist"],
                        "duration": lyr["duration"] or yt["duration"],
                        "startSec": start_s,
                        "lang": lyr["lang"],
                        "sourceLabel": lyr["sourceLabel"],
                    }
                    self.translator.subject_title = meta["displayTitle"]
                    print(f"[OK] 已從網路找到 {lyr['sourceLabel']}：共 {len(cues)} 行 | {meta['displayTitle']}")
                else:
                    self._write_status("media-miss", "ready", f"找不到「{yt['title']}」的官方字幕或網路歌詞", "建議切換回「🔴 直播模式」直接以 Gemini 聽音訊翻譯")
                    print(f"[提示] 找不到「{yt['title']}」的官方字幕或網路同步歌詞。")
                    return False
            else:
                self._write_status("media-miss", "ready", f"此影片沒有可用字幕：{yt['title']}", "可切換回「🔴 直播模式」使用 Gemini 原生聽音訊直譯")
                print(f"[提示] 此影片沒有官方字幕或自動字幕：{yt['title']}")
                return False
        else:
            # 音樂模式（SMTC 自動偵測 或 使用者手動輸入歌名／歌手）
            q_display = f"{artist_query} - {title_query}".strip(" -")
            self._write_status("media-lyrics", "loading", f"正在網搜「{q_display}」同步歌詞...", "搜尋 LRCLIB 時間軸歌詞中...")
            print(f"[歌詞搜尋] 正在搜尋同步歌詞: {q_display} (dur={duration_sec:.0f}s)")
            lyr = fetch_online_synced_lyrics(title_query, artist_query, duration_sec)
            if not lyr:
                self._write_status("media-miss", "ready", f"找不到「{q_display}」的網路同步歌詞", "等待切歌，或改貼 YouTube 網址／切換直播模式聽譯")
                print(f"[提示] 找不到「{q_display}」的同步歌詞。")
                return False
            cues = lyr["cues"]
            meta = {
                "displayTitle": f"{lyr['artist']} - {lyr['title']}" if lyr["artist"] else lyr["title"],
                "artist": lyr["artist"],
                "duration": lyr["duration"] or duration_sec,
                "startSec": 0.0,
                "lang": lyr["lang"],
                "sourceLabel": lyr["sourceLabel"],
            }
            self.translator.subject_title = meta["displayTitle"]
            print(f"[OK] 已找到 {lyr['sourceLabel']}：共 {len(cues)} 行 | {meta['displayTitle']}")

        with self.cues_lock:
            self.meta = meta
            self.cues = cues
        self.clock_pos = start_s
        self.clock_mono = time.monotonic()

        # 先同步翻譯當前播放點的第一批（讓第 1 句就立刻有繁中，避免計時器跑過頭顯示「翻譯中」）
        if any(not c.get("trn") for c in cues):
            self._write_status(
                "media-trn", "loading",
                f"已取得 {meta['sourceLabel']}（{len(cues)} 句）",
                f"正在由 {self.translator.engine_name} 翻譯首段繁體中文...",
            )
            first_batch = 24 if mode == "music" else 20
            start_idx = 0
            for idx, c in enumerate(cues):
                if c["end"] >= start_s:
                    start_idx = idx
                    break
            b0 = (start_idx // first_batch) * first_batch
            slice0 = cues[b0:b0 + first_batch]
            need0 = [i for i, c in enumerate(slice0) if not c.get("trn")]
            if need0:
                lines0 = [slice0[i]["text"] for i in need0]
                trn0 = self.translator.translate_batch(lines0, str(meta.get("lang") or self.args.lang))
                with self.cues_lock:
                    for rel_i, trn_text in zip(need0, trn0):
                        self.cues[b0 + rel_i]["trn"] = trn_text
                self._save_cache(cache_key)
                print(f"[首段翻譯完成] {len(need0)}/{len(cues)} 句就緒 ({self.translator.engine_name})")
            # 重設內建計時器起點，讓字幕從第 1 句準時開始
            self.clock_pos = start_s
            self.clock_mono = time.monotonic()
            if any(not c.get("trn") for c in self.cues):
                self._start_background_translation(cache_key, str(meta.get("lang") or self.args.lang), start_s)
        else:
            self._save_cache(cache_key)
        return True

    def _export_srt(self) -> Optional[Path]:
        with self.cues_lock:
            if not self.cues:
                return None
            cues_copy = [dict(c) for c in self.cues]
            title = str(self.meta.get("displayTitle") or "subtitles")
        safe = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff\uac00-\ud7a3\u3040-\u30ff_-]+", "_", title).strip("_")[:48] or "subtitles"
        out_path = self.log_dir / f"{safe}_zhTW.srt"
        lines: List[str] = []
        for idx, c in enumerate(cues_copy, 1):
            lines.append(str(idx))
            lines.append(f"{format_srt_ts(c['start'])} --> {format_srt_ts(c['end'])}")
            trn = (c.get("trn") or "").strip()
            src = (c.get("text") or "").strip()
            if trn and trn != src:
                lines.append(trn)
                lines.append(src)
            else:
                lines.append(trn or src)
            lines.append("")
        out_path.write_text("\n".join(lines), encoding="utf-8-sig")
        restrict_file_acl_windows(out_path)
        print(f"[SRT 匯出] 已儲存雙語字幕檔: {out_path}")
        return out_path

    def _poll_controls(self) -> None:
        if not self.ctrl_path.exists():
            return
        try:
            obj = json.loads(self.ctrl_path.read_text(encoding="utf-8"))
        except Exception:
            return
        ts = int(obj.get("tsMs") or 0)
        if ts <= self._last_ctrl_ts:
            return
        self._last_ctrl_ts = ts
        action = str(obj.get("action") or "")
        if action == "offset_delta":
            self.offset_sec = round(self.offset_sec + float(obj.get("value") or 0.0), 2)
            print(f"[同步微調] 時間偏移更新為 {self.offset_sec:+.2f} 秒")
        elif action == "offset_reset":
            self.offset_sec = 0.0
            print("[同步微調] 時間偏移已重設為 0.00 秒")
        elif action == "toggle_pause":
            self.manual_paused = not self.manual_paused
            self.clock_mono = time.monotonic()
            print(f"[播放控制] {'已暫停時間軸' if self.manual_paused else '已繼續時間軸'}")
        elif action == "seek":
            self.clock_pos = max(0.0, float(obj.get("value") or 0.0))
            self.clock_mono = time.monotonic()
            print(f"[播放控制] 時間軸跳轉至 {format_mmss(self.clock_pos)}")
        elif action == "export_srt":
            self._export_srt()

    def _current_playback_sec(self, smtc_snap: Dict[str, Any]) -> Tuple[float, bool, str]:
        """計算目前播放秒數，優先採用 Windows SMTC 回報進度，否則使用高精度內建計時器。"""
        now = time.monotonic()
        dt = now - self.clock_mono
        self.clock_mono = now

        smtc_active = bool(smtc_snap.get("active"))
        smtc_pos = float(smtc_snap.get("estimatedPosSec") or 0.0)
        smtc_dur = float(smtc_snap.get("durationSec") or 0.0)
        smtc_playing = smtc_snap.get("status") == "Playing"

        # 只要 SMTC 有有效總時長與進度，優先跟隨系統播放器（Spotify / Chrome YouTube / Apple Music）
        if smtc_active and (smtc_dur > 5.0 or smtc_pos > 0.5) and not self.args.no_smtc:
            self.use_smtc_clock = True
            self.clock_pos = smtc_pos
            playing = smtc_playing and not self.manual_paused
            return max(0.0, smtc_pos + self.offset_sec), playing, "SMTC 自動同步"

        self.use_smtc_clock = False
        if not self.manual_paused:
            self.clock_pos += dt
        return max(0.0, self.clock_pos + self.offset_sec), (not self.manual_paused), "內建時間軸"

    def run(self) -> None:
        if not self.args.no_smtc:
            self.smtc.start()
        atexit.register(self.smtc.stop)

        fixed_url = (self.args.url or "").strip()
        fixed_query = (self.args.query or "").strip()

        if fixed_url:
            self._load_media_item(url=fixed_url)
        elif fixed_query:
            self._load_media_item(title_query=fixed_query, artist_query=(self.args.artist or "").strip())
        else:
            self._write_status(
                "media-wait", "ready",
                "🎧 等待偵測正在播放的音樂（Spotify / YouTube Music / 瀏覽器）...",
                "請直接播放音樂，系統會自動抓取網路同步歌詞並翻譯跟隨！",
            )
            print("[聽音樂模式] 等待 Windows SMTC 偵測目前播放的歌曲...")

        last_state_write = 0.0
        last_cue_idx = -2

        while True:
            self._poll_controls()
            smtc_snap = self.smtc.snapshot() if not self.args.no_smtc else {}

            # 聽音樂自動偵測模式（未固定網址與歌名）：切歌立即自動搜歌詞＋翻譯！
            if self.args.mode == "music" and not fixed_url and not fixed_query:
                if smtc_snap.get("active"):
                    s_title = str(smtc_snap.get("title") or "").strip()
                    s_artist = str(smtc_snap.get("artist") or "").strip()
                    s_dur = float(smtc_snap.get("durationSec") or 0.0)
                    track_sig = f"{s_artist.lower()}|{s_title.lower()}"
                    if s_title and track_sig != self._current_track_sig:
                        self._current_track_sig = track_sig
                        self.offset_sec = 0.0
                        last_cue_idx = -2
                        print(f"\n[SMTC 偵測新歌] {s_artist} - {s_title} ({format_mmss(s_dur)})")
                        self._load_media_item(title_query=s_title, artist_query=s_artist, duration_sec=s_dur)

            cur_sec, is_playing, sync_mode = self._current_playback_sec(smtc_snap)

            with self.cues_lock:
                cues = self.cues
                meta = dict(self.meta)

            if cues:
                # 找出目前秒數對應的字幕／歌詞行
                active_idx = -1
                for i, c in enumerate(cues):
                    if c["start"] <= cur_sec <= c["end"] + 0.35:
                        active_idx = i
                    elif c["start"] > cur_sec:
                        break
                if active_idx == -1:
                    # 間奏期：保留剛唱過不久的上一句或提示前奏
                    prev_idx = -1
                    for i, c in enumerate(cues):
                        if c["start"] <= cur_sec:
                            prev_idx = i
                        else:
                            break
                    if prev_idx >= 0 and (cur_sec - cues[prev_idx]["end"]) <= 2.5:
                        active_idx = prev_idx

                dur = float(meta.get("duration") or (cues[-1]["end"] if cues else 0.0))
                icon = "🎵" if self.args.mode == "music" else "🎬"
                pause_tag = " ⏸" if not is_playing else ""
                off_tag = f" ({self.offset_sec:+.1f}s)" if abs(self.offset_sec) >= 0.05 else ""
                short_title = str(meta.get("displayTitle") or "")[:28]
                hud_label = f"{icon} {format_mmss(cur_sec)}/{format_mmss(dur)}{pause_tag}{off_tag} · {meta.get('sourceLabel', '')} · {short_title}"

                if active_idx >= 0:
                    cur_c = cues[active_idx]
                    src_txt = cur_c["text"]
                    trn_txt = cur_c.get("trn") or "（繁體中文翻譯中...）"
                    hist = []
                    for h_i in range(max(0, active_idx - 2), active_idx):
                        hc = cues[h_i]
                        hist.append({
                            "segmentId": f"cue-{h_i:04d}",
                            "sourceText": hc["text"],
                            "translatedText": hc.get("trn") or hc["text"],
                        })
                    atomic_write_json(self.sub_path, {
                        "type": "subtitle",
                        "segmentId": f"cue-{active_idx:04d}",
                        "state": "final" if cur_c.get("trn") else "interim",
                        "sourceLang": str(meta.get("lang") or self.args.lang or "auto"),
                        "targetLang": "zh-TW",
                        "sourceText": src_txt,
                        "translatedText": trn_txt,
                        "history": hist,
                        "engine": "cloud" if self.translator.gemini is not None else "local",
                        "engineLabel": hud_label,
                        "timestamp": int(time.time() * 1000),
                    }, dedup_sig=True)
                    if active_idx != last_cue_idx:
                        last_cue_idx = active_idx
                        print(f"[{format_mmss(cur_sec)}] {src_txt}\n    => {trn_txt}")
                else:
                    # 前奏或長間奏
                    next_preview = cues[0]["text"] if cur_sec < cues[0]["start"] else "♪ 間奏中..."
                    self._write_status(
                        "media-interlude", "ready",
                        f"{icon} {meta.get('displayTitle', '')}",
                        f"♪ {next_preview[:40]}" if cur_sec < cues[0]["start"] else "♪ 間奏中...",
                        label=hud_label,
                    )

            now = time.monotonic()
            if now - last_state_write >= 0.5:
                last_state_write = now
                done_n = sum(1 for c in cues if c.get("trn"))
                atomic_write_json(self.state_path, {
                    "mode": self.args.mode,
                    "title": str(meta.get("displayTitle") or ""),
                    "sourceLabel": str(meta.get("sourceLabel") or ""),
                    "syncMode": sync_mode,
                    "playing": is_playing,
                    "positionSec": round(cur_sec, 1),
                    "durationSec": round(float(meta.get("duration") or 0.0), 1),
                    "offsetSec": self.offset_sec,
                    "translatedCount": done_n,
                    "totalCount": len(cues),
                    "engine": self.translator.engine_name,
                    "tsMs": int(time.time() * 1000),
                }, dedup_sig=False)

            time.sleep(0.12)


def main():
    parser = argparse.ArgumentParser(description="Live Sub Translator 音樂同步歌詞 & 影片官方字幕翻譯管線")
    parser.add_argument("--mode", required=True, choices=["music", "video"], help="運作模式：music（聽音樂跟隨歌詞）或 video（看影片官方字幕）")
    parser.add_argument("--url", default="", help="YouTube / YouTube Music 影片網址")
    parser.add_argument("--query", default="", help="手動輸入歌名（可含歌手，如 NMIXX DASH）")
    parser.add_argument("--artist", default="", help="歌手名稱（選填）")
    parser.add_argument("--lang", default="", help="偏好來源語言代碼：ko, ja, en（留空自動偵測）")
    parser.add_argument("--subject", default="", help="選用：套用既有直播主／團體詞庫")
    parser.add_argument("--llm", default=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"))
    parser.add_argument("--ollama-url", default=os.getenv("OLLAMA_API_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--cloud-model", default=os.getenv("ONLINE_AI_MODEL", FAST_GEMINI_AUDIO_MODEL))
    parser.add_argument("--sub-path", default="windows-client/live-sub.json")
    parser.add_argument("--offset", type=float, default=0.0, help="初始時間軸偏移秒數")
    parser.add_argument("--no-smtc", action="store_true", help="停用 Windows SMTC 自動進度同步，改用內建計時器")
    parser.add_argument("--refresh", action="store_true", help="忽略本機翻譯快取，強制重新抓取並翻譯")
    parser.add_argument("--no-save-transcript", action="store_true", help="隱私無痕模式：不寫入快取檔")
    parser.add_argument("--allow-remote-ollama", action="store_true")
    args = parser.parse_args()

    log_dir = validate_workspace_path(Path("logs"), PROJECT_ROOT)
    try:
        args.ollama_url = validate_ollama_url(args.ollama_url, allow_remote=args.allow_remote_ollama)
        sub_path = validate_workspace_path(Path(args.sub_path), PROJECT_ROOT, required_suffix=".json")
        if args.url.strip():
            validate_youtube_url(args.url.strip())
    except ValueError as sec_err:
        write_security_audit(log_dir, "BLOCKED_MEDIA_START", str(sec_err))
        print(f"[資安阻擋] {sec_err}", file=sys.stderr)
        sys.exit(2)

    args.api_key = os.environ.pop("ONLINE_AI_API_KEY", "").strip()
    args.subject = sanitize_subject(args.subject)

    def _cleanup():
        for p in (sub_path, log_dir / "media_state.json", log_dir / "media_ctrl.json"):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

    atexit.register(_cleanup)

    write_security_audit(
        log_dir,
        "MEDIA_SESSION_START",
        f"mode={args.mode} has_url={bool(args.url.strip())} llm={args.llm} cloud={'on' if bool(args.api_key) else 'off'}",
    )

    runner = MediaSyncRunner(args, log_dir, sub_path)
    runner.run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已停止音樂／影片字幕同步翻譯。")
