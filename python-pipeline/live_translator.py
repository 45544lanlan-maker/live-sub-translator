"""Live Sub Translator 即時語音辨識 + 雙語字幕翻譯管線。

流程：sounddevice 擷取音訊 -> Faster-Whisper 辨識 -> Ollama（或選用的線上 AI）翻譯
      -> 以原子寫入方式更新 windows-client/live-sub.json 供字幕視窗輪詢。
"""
import argparse
import atexit
import concurrent.futures
import difflib
import glob
import json
import os
import queue
import re
import sys
import tempfile
import threading
import time
from collections import OrderedDict, deque, namedtuple
from datetime import datetime
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = _THIS_DIR.parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from gemini_audio import (
    DEFAULT_GEMINI_AUDIO_MODEL,
    GeminiAudioTranslator,
    auto_normalize_audio,
    is_gemini_api_key,
    normalize_gemini_model,
)
from security import (
    redact_secrets,
    restrict_file_acl_windows,
    sanitize_subject,
    validate_asr_model,
    validate_https_api_url,
    validate_ollama_url,
    validate_workspace_path,
    write_security_audit,
)
from subject_glossary import get_or_fetch_subject_glossary

# 自動掛載虛擬環境中的 NVIDIA CUDA 12 DLL
if os.name == "nt":
    _venv_site = Path(sys.prefix).resolve() / "Lib" / "site-packages" / "nvidia"
    if _venv_site.exists():
        for _bin_dir in glob.glob(str(_venv_site / "*" / "bin")):
            os.environ["PATH"] = _bin_dir + os.pathsep + os.environ.get("PATH", "")
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(_bin_dir)
                except OSError:
                    pass

import numpy as np
import requests
import sounddevice as sd
from faster_whisper import WhisperModel
from requests.adapters import HTTPAdapter

# 選用：安裝 opencc-python-reimplemented 後，簡轉繁會改用詞組級轉換（s2twp，含台灣慣用詞）。
_OPENCC = None
try:
    from opencc import OpenCC

    for _cfg in ("s2twp", "s2twp.json"):
        try:
            _OPENCC = OpenCC(_cfg)
            break
        except Exception:
            continue
except Exception:
    _OPENCC = None


# ==============================================================================
# 網路連線：重用連線（省去每次翻譯的 TCP 握手），本機 Ollama 不經系統 Proxy
# ==============================================================================
def _make_session(trust_env: bool) -> requests.Session:
    sess = requests.Session()
    sess.trust_env = trust_env
    adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8)
    sess.mount("http://", adapter)
    sess.mount("https://", adapter)
    return sess


LOCAL_HTTP = _make_session(trust_env=False)  # Ollama (127.0.0.1)
WEB_HTTP = _make_session(trust_env=True)     # 線上 AI / 聯網詞庫


# ==============================================================================
# 簡轉繁（台灣用語）
# ==============================================================================
# 後備對照表（未安裝 OpenCC 時使用）。已移除會誤傷常用字的項目：
# 只->隻（只有/只要）、舍->捨（宿舍）、里->裡 與 后->後 改由下方詞組修正還原。
S2T = str.maketrans({
    "体": "體", "会": "會", "国": "國", "学": "學", "时": "時", "这": "這", "里": "裡", "后": "後",
    "发": "發", "现": "現", "实": "實", "经": "經", "过": "過", "还": "還", "进": "進", "种": "種",
    "样": "樣", "动": "動", "点": "點", "开": "開", "关": "關", "门": "門", "问": "問",
    "间": "間", "听": "聽", "说": "說", "话": "話", "请": "請", "让": "讓", "认": "認", "为": "為",
    "对": "對", "将": "將", "应": "應", "该": "該", "当": "當", "从": "從", "来": "來", "没": "沒",
    "见": "見", "觉": "覺", "着": "著", "吗": "嗎", "谁": "誰", "么": "麼", "儿": "兒", "边": "邊",
    "头": "頭", "爱": "愛", "难": "難", "长": "長", "旧": "舊", "气": "氣", "风": "風", "电": "電",
    "脑": "腦", "机": "機", "网": "網", "络": "絡", "视": "視", "频": "頻", "乐": "樂", "戏": "戲",
    "游": "遊", "买": "買", "卖": "賣", "钱": "錢", "车": "車", "场": "場", "饭": "飯", "鱼": "魚",
    "树": "樹", "鸟": "鳥", "猫": "貓", "马": "馬", "猪": "豬", "鸡": "雞", "龙": "龍", "凤": "鳳",
    "书": "書", "语": "語", "写": "寫", "读": "讀", "画": "畫", "图": "圖", "号": "號", "码": "碼",
    "数": "數", "级": "級", "类": "類", "组": "組", "队": "隊", "师": "師", "亲": "親", "妈": "媽",
    "们": "們", "别": "別", "与": "與", "于": "於", "给": "給", "帮": "幫", "护": "護", "续": "續",
    "断": "斷", "终": "終", "败": "敗", "胜": "勝", "负": "負", "赢": "贏", "输": "輸", "赛": "賽",
    "较": "較", "极": "極", "专": "專", "业": "業", "务": "務", "厂": "廠", "众": "眾", "党": "黨",
    "军": "軍", "规": "規", "则": "則", "权": "權", "责": "責", "论": "論", "证": "證", "据": "據",
    "验": "驗", "艺": "藝", "术": "術", "医": "醫", "药": "藥", "伤": "傷", "运": "運", "转": "轉",
    "变": "變", "换": "換", "设": "設", "计": "計", "划": "劃", "备": "備", "准": "準",
    "确": "確", "决": "決", "选": "選", "择": "擇", "弃": "棄", "带": "帶",
    "传": "傳", "递": "遞", "达": "達", "离": "離", "归": "歸", "内": "內", "侧": "側",
    "顶": "頂", "层": "層", "节": "節", "页": "頁", "双": "雙", "个": "個", "条": "條",
    "张": "張", "块": "塊", "颗": "顆", "盘": "盤", "柜": "櫃", "灯": "燈", "镜": "鏡", "墙": "牆",
    "砖": "磚", "尘": "塵", "烟": "煙", "雾": "霧", "云": "雲", "红": "紅", "黄": "黃", "蓝": "藍",
    "绿": "綠", "银": "銀", "铜": "銅", "铁": "鐵", "钢": "鋼", "铝": "鋁", "锡": "錫", "铅": "鉛",
})

# 轉換後的詞組修正：還原被單字對照誤轉的詞、並替換大陸用語為台灣用語。
TW_FIXES = (
    # 麵/面
    ("見麵", "見面"), ("畫麵", "畫面"), ("裡麵", "裡面"), ("外麵", "外面"),
    ("上麵", "上面"), ("下麵", "下面"), ("前麵", "前面"), ("後麵", "後面"),
    ("方麵", "方面"), ("表麵", "表面"), ("正麵", "正面"), ("反麵", "反面"),
    ("側麵", "側面"), ("界麵", "介面"), ("頁麵", "頁面"), ("桌麵", "桌面"),
    # 單字對照造成的多音字誤轉
    ("頭發", "頭髮"), ("染發", "染髮"), ("白發", "白髮"), ("理發", "理髮"), ("吹風", "吹風"),
    ("皇後", "皇后"), ("公裡", "公里"), ("千裡", "千里"), ("萬裡", "萬里"), ("裡程", "里程"),
    ("鄰裡", "鄰里"),
    # 台灣慣用詞
    ("視頻", "影片"), ("軟件", "軟體"), ("硬件", "硬體"), ("默認", "預設"), ("網絡", "網路"),
    ("信息", "資訊"), ("質量", "品質"), ("服務器", "伺服器"), ("內存", "記憶體"), ("鼠標", "滑鼠"),
    ("鏈接", "連結"), ("菜單", "選單"), ("打印", "列印"), ("登錄", "登入"), ("賬號", "帳號"),
    ("屏幕", "螢幕"), ("出租車", "計程車"), ("優盤", "隨身碟"), ("U盤", "隨身碟"),
)


def to_tw(text: str) -> str:
    if not text:
        return ""
    out = _OPENCC.convert(text) if _OPENCC is not None else text.translate(S2T)
    for bad, good in TW_FIXES:
        if bad in out:
            out = out.replace(bad, good)
    return out


WRITE_LOCK = threading.Lock()

# ==============================================================================
# 【可自由編輯區】專有名詞與韓文慣用語對照表
# 格式： "原文（韓文/英文/日文）": "保留原文或指定台灣繁體中文譯名",
# 翻譯時只會把「本句實際出現」的詞條放進提示詞（短詞須為獨立詞首才算命中），
# 因此詞庫可以放心擴充，不會拖慢翻譯。
# ==============================================================================
CUSTOM_GLOSSARY = {
    "블루잉": "藍色系（Bluing）",
    # --- 專有名詞／團體／遊戲／平台 ---
    "TWICE": "TWICE",
    "스팀": "Steam",
    "디스코드": "Discord",
    "유튜브": "YouTube",
    "치지직": "CHZZK",

    # --- 韓綜／偶像巡演 Vlog 高頻縮寫與旅遊詞彙 ---
    "헤메": "妝髮",
    "헤매": "妝髮",
    "헤메코": "妝髮造型",
    "시드니": "雪梨",
    "시디니": "雪梨",
    "시대이": "雪梨",
    "인형": "玩偶",
    "조식": "早餐",
    "아사이볼": "巴西莓碗",
    "포켓": "口袋餅",
    "비프 포켓": "牛肉口袋餅",
    "미트 파이": "肉餡餅",
    "공연장": "演唱會場館",
    "맛있던데요": "很好吃耶",

    # --- 韓國 YouTube / Vlog 常見外來語 ---
    "썸네일": "縮圖",
    "브이로그": "Vlog",
    "컨텐츠": "企劃內容",
    "리액션": "反應",
    "자막": "字幕",
    "편집": "剪輯",
    "구독": "訂閱",
    "좋아요": "按讚",

    # --- 語助詞／感嘆詞／動作與擬聲詞 ---
    "아이고": "哎唷",
    "헐": "天啊",
    "헉": "（倒抽一口氣）",
    "어머": "天哪",
    "에이": "唉唷少來了",
    "으악": "啊呀",
    "우와": "哇塞",
    "와우": "哇嗚",
    "에휴": "唉（嘆氣）",
    "하하": "哈哈",
    "하하하": "哈哈哈",
    "히히": "嘻嘻",
    "푸흡": "噗哧",
    "크크": "科科",
    "짝짝짝": "（拍手）",
    "쪽": "啾",
    "쾅": "碰！",
    "えっ": "咦",
    "うわっ": "哇啊",
    "あっ": "啊",
    "ふふ": "呵呵",
    "はぁ": "唉（嘆氣）",
    "パチパチ": "（拍手）",

    # --- 韓文流行語／實況慣用語 ---
    "레전드": "超神",
    "텐션": "氣氛",
    "어그로": "引戰",
    "멘붕": "崩潰",
    "캐리": "帶飛",
    "억까": "硬黑",
    "뇌절": "硬要玩梗",
    "갑분싸": "突然冷場",
    "인정": "認同",
    "꿀잼": "超有趣",
    "노잼": "超無聊",
    "킹받네": "超惹火",
    "오히려 좋아": "反而更好",
}
# 由 --subject 聯網取得的詞庫與主題簡介（優先於上方預設詞庫）
SUBJECT_GLOSSARY = {}
SUBJECT_INFO = {"subject": "", "summary": ""}

_GLOSS_RE = {}


def _gloss_pattern(key: str):
    pat = _GLOSS_RE.get(key)
    if pat is None:
        pat = re.compile(r"(?<!\w)" + re.escape(key), re.IGNORECASE)
        _GLOSS_RE[key] = pat
    return pat


def select_glossary(*texts, limit: int = 12) -> list:
    """回傳在給定文字中實際出現的詞條 [(原文, 譯名)]，主題詞庫優先、長詞優先。"""
    hay = " ".join(t for t in texts if t)
    if not hay:
        return []
    hits = {}
    for table in (SUBJECT_GLOSSARY, CUSTOM_GLOSSARY):
        for key, val in table.items():
            if key not in hits and _gloss_pattern(key).search(hay):
                hits[key] = val
    ordered = sorted(hits.items(), key=lambda kv: len(kv[0]), reverse=True)
    return ordered[:limit]


# ==============================================================================
# 句子判斷與過濾（預編譯正規表達式，避免每個音訊區塊重複編譯）
# ==============================================================================
TERMINAL_PUNCT = (".", "?", "!", "。", "？", "！")
KO_ENDINGS = (
    "다", "요", "죠", "까", "네", "군", "구나", "잖아", "거든",
    "세요", "십시오", "할게", "할래", "했어", "됐어", "맞아", "아니야",
    "있어", "없어", "같아", "싶어", "봐", "줘", "해", "지",
)
JA_ENDINGS = (
    "です", "ます", "ました", "ません", "でした", "だ", "た",
    "ね", "よ", "よね", "か", "な", "わ", "ぞ", "ぜ", "かな",
)
_PUNCT_RE = r"[\s.,?!。？！、~～♪♫\[\]()（）\"'「」『』…]+"
_PUNCT_RE_OBJ = re.compile(_PUNCT_RE)
_TRAILING_QUOTE_RE = re.compile(r'["\'」』）\)]+$')
_SENT_SPLIT_RE = re.compile(r"(?<=[.?!。？！])\s*")
_HALLUCINATION_RE = re.compile(
    r"(?:시청해\s*주셔서\s*감사합니다|구독과\s*좋아요|(?:MBC|KBS|SBS)\s*뉴스|자막\s*제공|번역\s*제공|"
    r"thank\s*you\s*for\s*watching|thanks\s*for\s*watching|subtitles?\s*by|please\s*subscribe|"
    r"ご視聴ありがとうございました|チャンネル登録よろしくお願いします)",
    re.IGNORECASE,
)
_HANGUL_LEAK_RE = re.compile(r"[\uac00-\ud7a3]+")
_KANA_LEAK_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]{2,}")


def is_complete_sentence(text: str, lang: str) -> bool:
    s = text.strip()
    if len(s) < 1:
        return False
    if s.endswith((",", "，", "、", "…", "...")):
        return False
    if s.endswith(TERMINAL_PUNCT):
        return True
    cleaned = _TRAILING_QUOTE_RE.sub("", s)
    if lang == "ko" and len(cleaned) >= 4:
        return cleaned.endswith(KO_ENDINGS)
    if lang == "ja" and len(cleaned) >= 4:
        return cleaned.endswith(JA_ENDINGS)
    return False


def split_completed_sentences(text: str, lang: str):
    """把一次累積的辨識結果拆成「已完成句列表」與「未完成尾巴」。"""
    s = text.strip()
    if not s:
        return [], ""
    parts = [p.strip() for p in _SENT_SPLIT_RE.split(s) if p.strip()]
    if len(parts) <= 1:
        if is_complete_sentence(s, lang):
            return [s], ""
        return [], s
    completed = list(parts[:-1])
    last = parts[-1]
    if is_complete_sentence(last, lang):
        completed.append(last)
        return completed, ""
    return completed, last


SILENCE_HALLUCINATIONS = {
    "감사합니다", "시청해주셔서감사합니다", "구독과좋아요", "mbc뉴스", "kbs뉴스", "sbs뉴스",
    "자막제공", "번역제공", "한글자막", "thankyouforwatching", "thanksforwatching", "subtitlesby",
    "pleasesubscribe", "ご視聴ありがとうございました", "チャンネル登録よろしくお願いします",
}
# 單字回應（附和）是真實對話，不應被當成雜訊濾掉
SHORT_REPLIES = {"네", "응", "예", "はい", "うん"}


def is_valid_speech_text(text: str) -> bool:
    raw = (text or "").replace("\ufffd", "").strip()
    if not raw:
        return False
    if _HALLUCINATION_RE.search(raw):
        return False
    cleaned = _PUNCT_RE_OBJ.sub("", raw).lower()
    if len(cleaned) < 2:
        return cleaned in SHORT_REPLIES
    if cleaned in SILENCE_HALLUCINATIONS:
        return False
    if len(set(cleaned)) == 1 and len(cleaned) >= 3:  # 例如「아아아아」
        return False
    # 阻擋 Whisper 靜音／音樂時的單詞或片語鬼打牆重複（如「오매덫동, 열매 오매덫동, 열매...」）
    words = [w.lower().strip(".,!?~") for w in raw.split() if w.strip(".,!?~")]
    if len(words) >= 4 and len(set(words)) == 1:
        return False
    if len(words) >= 8 and len(set(words)) <= max(2, len(words) // 4):
        return False
    if re.search(r"(.{2,14}?)(?:[\s,、。!?]+\1){3,}", raw):
        return False
    return True


def is_duplicate_utterance(candidate: str, recent_list) -> bool:
    if not is_valid_speech_text(candidate):
        return True
    norm_c = _PUNCT_RE_OBJ.sub("", candidate).lower()
    if not norm_c:
        return True
    for prev in recent_list:
        norm_p = _PUNCT_RE_OBJ.sub("", prev).lower()
        if not norm_p:
            continue
        if norm_c == norm_p or (len(norm_c) >= 4 and norm_c in norm_p):
            return True
        if min(len(norm_c), len(norm_p)) >= 4 and abs(len(norm_c) - len(norm_p)) <= 4:
            # 韓文音節種類少，原本逐字比對容易把不同句子誤判成重複，改用序列相似度
            if difflib.SequenceMatcher(None, norm_c, norm_p).ratio() >= 0.88:
                return True
    return False


def lookup_exact_glossary(text: str) -> str:
    """若整句（去標點空白）精準命中詞庫，直接回傳譯名（0ms 免呼叫 LLM）。"""
    stripped = text.strip().strip(".,?!。？！~～ ")
    if not stripped or len(stripped) > 12:
        return ""
    for table in (SUBJECT_GLOSSARY, CUSTOM_GLOSSARY):
        if stripped in table:
            return to_tw(table[stripped])
    return ""


# ==============================================================================
# 字幕檔寫入（自動跳過重複內容，減少磁碟 I/O 與 UI 重繪）
# ==============================================================================
_LAST_WRITTEN_SIG = ""


def atomic_write_subtitle(target_path: Path, payload: dict):
    global _LAST_WRITTEN_SIG
    sig_payload = {k: v for k, v in payload.items() if k != "timestamp"}
    sig = json.dumps(sig_payload, ensure_ascii=False, sort_keys=True)
    with WRITE_LOCK:
        if sig == _LAST_WRITTEN_SIG and target_path.exists():
            return
        _LAST_WRITTEN_SIG = sig
        target_path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(dir=str(target_path.parent), prefix="live-sub-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            for attempt in range(12):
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


def find_input_device(keyword: str = "cable output"):
    devices = sd.query_devices()
    print("=== 可用音訊輸入裝置 ===")
    selected = None
    for idx, dev in enumerate(devices):
        if dev["max_input_channels"] > 0:
            print(f"[{idx}] {dev['name']}")
            if selected is None and keyword in dev["name"].lower():
                selected = idx
    print("========================")
    return selected


# ==============================================================================
# 提示詞
# ==============================================================================
_PROMPT_CACHE = {}


def build_system_prompt(lang: str) -> str:
    """系統提示於整場直播固定不變（含已載入的主題核心背景與專有名詞），讓 Ollama 重用 KV cache 並大幅提升專詞準確度。"""
    subj_name = SUBJECT_INFO.get("subject", "")
    cache_key = (lang, subj_name, len(SUBJECT_GLOSSARY))
    cached = _PROMPT_CACHE.get(cache_key)
    if cached:
        return cached
    lang_hint = {
        "ko": "韓文（注意口語省略主語與語氣詞，如『다음 영상에서 만나요』翻為『下支影片見』，『한번 찾아볼까?』翻為『找找看吧？』）",
        "ja": "日文（注意口語語尾推測與動漫實況用語）",
        "en": "英文（保留專有名詞與品牌原稱）",
    }.get(lang, "多國語言")
    subject_block = ""
    if subj_name:
        summary = SUBJECT_INFO.get("summary", "")
        core_terms = [f"{k}={v}" for k, v in list(SUBJECT_GLOSSARY.items())[:18]]
        lines = [f"\n【目前直播主題】{subj_name}" + (f"（{summary}）" if summary else "")]
        if core_terms:
            lines.append("【本場核心專有名詞（語音同音誤辨時請主動對照校正）】" + "、".join(core_terms))
        subject_block = "\n".join(lines) + "\n"
    prompt = (
        f"你是專業的直播即時雙語字幕翻譯員，負責將{lang_hint}精準翻譯為自然流暢的「台灣繁體中文」。\n"
        f"{subject_block}"
        "【嚴格輸出規則】\n"
        "1. 只輸出【請翻譯此句】的中文譯文（單行），絕對禁止重複、抄寫或改寫【前文脈絡】，也不要加任何解釋或前綴。\n"
        "2. 保持口語精簡自然，不贅字；笑聲、感嘆詞、附和就用簡短對應的語助詞，不要擴寫。\n"
        "3. 嚴禁自行腦補加入括號動作或情緒旁白（例如（嘆氣）、（笑）、（停頓））。\n"
        "4. 人名、團體名、品牌、遊戲名、英文縮寫不確定時保留原文，不要硬翻；【本場核心專有名詞】與【詞庫】出現的詞務必採用指定譯法。\n"
        "5. 一律使用台灣習慣用詞與繁體字（『見面、畫面、裡面』用『面』不用『麵』）。"
    )
    _PROMPT_CACHE[cache_key] = prompt
    return prompt


def build_user_prompt(text: str, ctx_pairs: list, gloss_pairs: list, is_interim: bool = False) -> str:
    parts = []
    if gloss_pairs:
        parts.append("【詞庫（出現時必須採用右側譯法）】\n" + "\n".join(f"{k} -> {v}" for k, v in gloss_pairs))
    if ctx_pairs:
        parts.append("【前文脈絡（僅供語意連貫參考，勿重複輸出）】\n" + "\n".join(f"- {s} => {t}" for s, t in ctx_pairs))
    if is_interim:
        note = "（講者還沒說完，這只是前半句：只翻譯已出現的部分，不要猜測或補完後文）"
    else:
        note = "（完整句，請結合前文脈絡給出最準確的整句譯文）" if ctx_pairs else ""
    parts.append(f"【請翻譯此句】{note}\n{text}")
    return "\n\n".join(parts)


# ==============================================================================
# 譯文清理
# ==============================================================================
_QUOTE_PAIRS = {'"': '"', "「": "」", "『": "』", "“": "”"}
_LABEL_RE = re.compile(r"^(?:譯文|翻譯|中文|繁體中文|Translation)\s*[:：]\s*", re.IGNORECASE)
_PAREN_RE = re.compile(r"[（(][^）)]{1,10}[）)]")


def clean_llm_output(raw: str) -> str:
    """取第一個非空行、去掉標籤與「整句被引號包住」的外框，再轉成台灣繁體。"""
    for line in (raw or "").strip().splitlines():
        line = _LABEL_RE.sub("", line.strip()).strip()
        if not line:
            continue
        if len(line) > 2 and line[0] in _QUOTE_PAIRS and line.endswith(_QUOTE_PAIRS[line[0]]):
            inner = line[1:-1]
            if line[0] not in inner and _QUOTE_PAIRS[line[0]] not in inner:
                line = inner.strip()
        return to_tw(line)
    return ""


def sanitize_translation(src_text: str, raw: str, keep=()) -> str:
    out = clean_llm_output(raw)
    if not out:
        return ""
    # 原文沒有括號時，移除模型腦補的（嘆氣）（笑）等旁白；詞庫刻意指定的括號譯名（如（拍手））保留。
    if "(" not in src_text and "（" not in src_text:
        def _drop(m):
            return m.group(0) if any(m.group(0) in k for k in keep) else ""
        stripped = _PAREN_RE.sub(_drop, out).strip()
        if stripped:  # 全被刪光表示整句就是詞庫譯名，保留原樣而不是丟掉整句
            out = stripped
    return out


def norm_key(text: str) -> str:
    return _PUNCT_RE_OBJ.sub("", text).lower()


def has_untranslated_leak(out: str, lang: str, keep=()) -> bool:
    """偵測譯文是否殘留未翻完的韓文諺文或日文假名（詞庫刻意保留者除外）。"""
    if not out:
        return False
    check = out
    for k in keep:
        if k:
            check = check.replace(k, "")
    if lang == "ko":
        return bool(_HANGUL_LEAK_RE.search(check))
    if lang == "ja":
        return bool(_KANA_LEAK_RE.search(check))
    return False


# ==============================================================================
# Ollama / 線上 AI
# ==============================================================================
def resolve_ollama_model(url: str, requested: str) -> str:
    """檢查 Ollama 已安裝模型；若指定模型不存在（404），自動切換至最佳可用模型避免整場翻譯失效。"""
    try:
        r = LOCAL_HTTP.get(f"{url.rstrip('/')}/api/tags", timeout=3, allow_redirects=False)
        if r.status_code != 200:
            return requested
        names = [str(m.get("name", "")).strip() for m in r.json().get("models", []) if m.get("name")]
        if not names:
            return requested
        if requested in names or f"{requested}:latest" in names:
            return requested
        for pref in ("qwen2.5-sub-tw:3b", "qwen2.5:7b", "qwen2.5:3b", "translategemma:4b", "gemma2:9b"):
            if pref in names:
                print(f"[自動切換] Ollama 未安裝 {requested}，已自動切換為本機可用模型: {pref}")
                return pref
        print(f"[自動切換] Ollama 未安裝 {requested}，已自動切換為本機可用模型: {names[0]}")
        return names[0]
    except Exception:
        return requested


def ollama_chat(url, model, messages, options, *, stream=True, json_mode=False,
                on_chunk=None, cancel_check=None, timeout=(5, 60)) -> str:
    """統一的 Ollama 呼叫；串流時回傳完整文字，被 cancel_check 中止則回傳空字串。"""
    payload = {
        "model": model, "stream": stream, "keep_alive": "30m",
        "options": options, "messages": messages,
    }
    if any(k in (model or "").lower() for k in ("qwen3", "deepseek-r1", "qwq", "thinking")):
        payload["think"] = False
    if json_mode:
        payload["format"] = "json"
    endpoint = f"{url.rstrip('/')}/api/chat"
    if not stream:
        resp = LOCAL_HTTP.post(endpoint, json=payload, timeout=timeout, allow_redirects=False)
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")

    resp = LOCAL_HTTP.post(endpoint, json=payload, stream=True, timeout=timeout, allow_redirects=False)
    try:
        resp.raise_for_status()
        full = ""
        last_emit = 0.0
        for line in resp.iter_lines():
            if cancel_check is not None and cancel_check():
                return ""
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("error"):
                raise RuntimeError(obj["error"])
            token = obj.get("message", {}).get("content", "")
            if token:
                full += token
                if on_chunk is not None:
                    now = time.monotonic()
                    if now - last_emit >= 0.08:
                        last_emit = now
                        on_chunk(full)
            if obj.get("done"):
                break
        return full
    finally:
        resp.close()


def _gen_options(text: str, num_predict_cap: int = 180) -> dict:
    # 依原文長度限制輸出長度，並用換行當停止符：避免模型多話或複誦，也縮短生成時間。
    n_pred = max(28, min(num_predict_cap, int(len(text) * 1.5) + 20))
    return {
        "temperature": 0.05, "top_p": 0.85, "top_k": 20, "repeat_penalty": 1.08,
        "num_predict": n_pred, "num_ctx": 2048, "stop": ["\n"],
    }


def translate_local(url, model, lang, text, ctx_pairs, gloss_pairs, is_interim, on_partial, cancel_check) -> str:
    keep = [v for _, v in gloss_pairs]
    sys_prompt = build_system_prompt(lang)

    def run(ctx, emit, extra_hint: str = ""):
        user_msg = build_user_prompt(text, ctx, gloss_pairs, is_interim)
        if extra_hint:
            user_msg += f"\n（{extra_hint}）"
        raw = ollama_chat(
            url, model,
            [{"role": "system", "content": sys_prompt},
             {"role": "user", "content": user_msg}],
            _gen_options(text),
            on_chunk=(lambda full: emit(sanitize_translation(text, full, keep))) if emit else None,
            cancel_check=cancel_check,
        )
        return sanitize_translation(text, raw, keep)

    ctx_use = [(s, t) for s, t in ctx_pairs if len(str(s).strip()) >= 4][-4:]
    result = run(ctx_use, on_partial)

    if not is_interim and result:
        # 1. 防複讀：定稿時若譯文幾乎等於上一句譯文（常見於短句），改用無脈絡模式重翻一次。
        if ctx_use and len(result) >= 4:
            last_src, last_trn = ctx_use[-1]
            if text.strip() != str(last_src).strip():
                if difflib.SequenceMatcher(None, result, str(last_trn)).ratio() >= 0.82:
                    retry = run([], None)
                    if retry:
                        result = retry
        # 2. 譯文純淨度防護：偵測殘留未翻譯的韓文／假名，強制要求純繁體中文重譯一次。
        if has_untranslated_leak(result, lang, keep):
            retry = run([], None, "請全部翻譯成自然流暢的台灣繁體中文，不可殘留任何原文外文字母")
            if retry and not has_untranslated_leak(retry, lang, keep):
                result = retry
    return result


def _redact(msg: str, secret: str) -> str:
    return redact_secrets(msg, (secret,) if secret else ())


def cloud_chat(api_key: str, cloud_model: str, system: str, user: str, max_tokens: int = 220) -> str:
    """呼叫線上 AI（Google Gemini Interactions API / Groq / OpenRouter / GitHub Models / OpenAI 相容端點），強制 HTTPS 並禁止憑證重導向。"""
    api_key = api_key.strip()
    if not api_key:
        return ""
    try:
        if is_gemini_api_key(api_key):
            tr = GeminiAudioTranslator(api_key=api_key, model=cloud_model or DEFAULT_GEMINI_AUDIO_MODEL)
            return tr.translate_text(system=system, user=user, max_tokens=max_tokens, timeout=8.0)

        if api_key.startswith("gsk_"):
            base_url = "https://api.groq.com/openai/v1/chat/completions"
            oai_model = cloud_model if (cloud_model and not cloud_model.startswith("gemini")) else "llama-3.3-70b-versatile"
        elif api_key.startswith("sk-or-"):
            base_url = "https://openrouter.ai/api/v1/chat/completions"
            oai_model = cloud_model if (cloud_model and "/" in cloud_model) else "openai/gpt-4o-mini"
        elif api_key.startswith(("github_pat_", "ghp_")):
            base_url = "https://models.inference.ai.azure.com/chat/completions"
            oai_model = cloud_model if (cloud_model and not cloud_model.startswith("gemini") and "/" not in cloud_model) else "gpt-4o-mini"
        else:
            base_url = os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1/chat/completions")
            oai_model = cloud_model if (cloud_model and not cloud_model.startswith("gemini")) else "gpt-4o-mini"
        validate_https_api_url(base_url, resolve_dns=True)
        resp = WEB_HTTP.post(
            base_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": oai_model, "temperature": 0.1, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=(3, 6),
            allow_redirects=False,
        )
        resp.raise_for_status()
        choices = resp.json().get("choices") or []
        return choices[0].get("message", {}).get("content", "") if choices else ""
    except Exception as ex:
        raise RuntimeError(_redact(str(ex), api_key)) from None


def refine_previous_with_next(url, model, lang, older_context, gloss_pairs, prev_src, prev_trn,
                              curr_src, curr_trn, cancel_check=None) -> str:
    """結合剛完成的下一句語境，回頭校準前一句的翻譯語意（可被新句子中斷）。"""
    sys_prompt = (
        build_system_prompt(lang)
        + "\n【跨句語意回溯校準任務】\n"
        "你現在同時看到【前一句】與緊接在後的【下一句】。"
        "請根據下一句揭露的完整語境，修正【前一句】可能省略的主語、代名詞、時態或同音誤譯；"
        "但若明顯是【另一位講者】的接話或回答，請保持前一句原本的說話者視角，切勿強行竄改。"
        "若前一句已經正確就原樣輸出。只輸出修正後的【前一句】繁體中文譯文（單行純文字），不要輸出下一句的翻譯，也不要加任何解釋。"
    )
    blocks = []
    if gloss_pairs:
        blocks.append("【詞庫】\n" + "\n".join(f"{k} -> {v}" for k, v in gloss_pairs))
    if older_context:
        blocks.append("【更早脈絡】\n" + "\n".join(f"- {s} => {t}" for s, t in older_context))
    blocks.append(
        f"【前一句原文】{prev_src}\n【前一句初版譯文】{prev_trn}\n"
        f"【緊接的下一句原文】{curr_src}\n【緊接的下一句譯文】{curr_trn}\n\n"
        "請輸出語意校準後的【前一句】繁體中文譯文："
    )
    opts = _gen_options(prev_src, 140)
    raw = ollama_chat(
        url, model,
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": "\n\n".join(blocks)}],
        opts, cancel_check=cancel_check, timeout=(5, 45),
    )
    refined = sanitize_translation(prev_src, raw, [v for _, v in gloss_pairs])
    if (
        not refined
        or refined.endswith(("...", "…"))
        or len(refined) < max(2, int(len(prev_trn) * 0.55))
        or len(refined) > max(len(prev_trn) * 2 + 12, 60)
        or has_untranslated_leak(refined, lang, [v for _, v in gloss_pairs])
    ):
        return prev_trn
    return refined


# ==============================================================================
# 逐字稿
# ==============================================================================
class TranscriptLogger:
    """即時儲存逐字稿（支援隱私無痕模式與 Windows 單一使用者檔案權限鎖定）。"""

    def __init__(self, log_dir: Path, enabled: bool = True):
        self.enabled = enabled
        self.records = []
        self._lock = threading.Lock()
        self._seen_distill = set()
        if not self.enabled:
            self.bilingual_path = None
            self.source_only_path = None
            self.distill_path = None
            return
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.bilingual_path = log_dir / f"transcript_{stamp}.txt"
        self.source_only_path = log_dir / f"source_only_{stamp}.txt"
        self.distill_path = log_dir / "gemini_distill_pairs.jsonl"
        self.bilingual_path.write_text("", encoding="utf-8")
        self.source_only_path.write_text("", encoding="utf-8")
        restrict_file_acl_windows(self.bilingual_path)
        restrict_file_acl_windows(self.source_only_path)

    def append_distill_pair(
        self,
        *,
        lang: str,
        src: str,
        trn: str,
        model: str,
        subject: str = "",
        prev_src: str = "",
        prev_trn: str = "",
    ):
        """將線上 Gemini 的高品質翻譯自動累積為蒸餾訓練語料（僅限雲端 Gemini 輸出，不混入本機舊錯譯）。"""
        if not self.enabled or self.distill_path is None:
            return
        s = (src or "").strip()
        t = (trn or "").strip()
        if len(s) < 3 or len(t) < 2:
            return
        dedup_key = norm_key(s)
        if not dedup_key:
            return
        with self._lock:
            if dedup_key in self._seen_distill:
                return
            self._seen_distill.add(dedup_key)
            is_new = not self.distill_path.exists()
            item = {
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "model": model,
                "subject": subject,
                "lang": lang,
                "src": s,
                "tgt": t,
                "prev_src": (prev_src or "").strip(),
                "prev_tgt": (prev_trn or "").strip(),
            }
            with open(self.distill_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
            if is_new:
                restrict_file_acl_windows(self.distill_path)

    @staticmethod
    def _fmt(r) -> str:
        return f"[{r['time']}] [{r['seg_tag']}] ({r['lang']}) {r['src']}\n    -> {r['trn']}\n"

    def append_sentence(self, seg_tag: str, lang: str, src: str, trn: str):
        if not self.enabled:
            return
        rec = {"seg_tag": seg_tag, "time": datetime.now().strftime("%H:%M:%S"), "lang": lang, "src": src, "trn": trn}
        with self._lock:
            self.records.append(rec)
            with open(self.bilingual_path, "a", encoding="utf-8") as f:
                f.write(self._fmt(rec))
            with open(self.source_only_path, "a", encoding="utf-8") as f:
                f.write(src + "\n")

    def update_sentence_translation(self, seg_tag: str, new_trn: str):
        if not self.enabled:
            return
        with self._lock:
            for rec in reversed(self.records):
                if rec["seg_tag"] == seg_tag:
                    rec["trn"] = new_trn
                    break
            self.bilingual_path.write_text("".join(self._fmt(r) for r in self.records), encoding="utf-8")


# ==============================================================================
# 翻譯工作執行緒
# ==============================================================================
class TranslationWorker(threading.Thread):
    def __init__(self, ollama_url, llm_model, sub_path, logger, api_key="", cloud_model=DEFAULT_GEMINI_AUDIO_MODEL,
                 interim_interval=0.6, refine=True, gemini_audio=None, fallback_rec=None):
        super().__init__(daemon=True)
        self.ollama_url = ollama_url
        self.llm_model = llm_model
        self.sub_path = sub_path
        self.logger = logger
        self.api_key = api_key.strip()
        self.cloud_model = cloud_model.strip() or DEFAULT_GEMINI_AUDIO_MODEL
        self.interim_interval = interim_interval
        self.refine = refine
        self.gemini_audio = gemini_audio
        self.fallback_rec = fallback_rec

        self.lock = threading.Lock()
        self.event = threading.Event()
        self.pending_finals = deque()
        self.latest_interim = None
        self.refine_job = None
        self.latest_seq = 0
        self.next_interim_at = 0.0
        self.context_history = deque(maxlen=6)  # (seg_tag, src, trn)
        self.recent_audio_srcs = deque(maxlen=4)
        self.live_src = {}
        self.live_trn = {}
        self.interim_cache = OrderedDict()      # norm(src) -> 已完整產生的即時譯文
        self.final_cache = OrderedDict()        # (lang, norm(src)) -> 高頻短句定稿快取（0ms 秒翻）
        self.display_seg = ""
        self.cloud_off_until = 0.0
        self._cloud_warned = False

    # ---- 字幕封包 ------------------------------------------------------------
    def _history_items(self, exclude_seg: str = "", limit: int = 3) -> list:
        with self.lock:
            items = [{"segmentId": t, "sourceText": s, "translatedText": tr}
                     for t, s, tr in self.context_history if t != exclude_seg]
        return items[-limit:]

    def _write(self, seg_tag, state, lang, src, trn, history, engine=None, label=None, latency_ms=None):
        payload = {
            "type": "subtitle", "segmentId": seg_tag, "state": state,
            "sourceLang": lang, "targetLang": "zh-TW",
            "sourceText": src, "translatedText": trn, "history": history,
            "timestamp": int(time.time() * 1000),
        }
        if engine:
            payload["engine"] = engine
            payload["engineLabel"] = label or ""
        if latency_ms is not None:
            payload["latencyMs"] = int(latency_ms)
        with self.lock:
            self.display_seg = seg_tag
        atomic_write_subtitle(self.sub_path, payload)

    def update_live_source(self, seg_tag: str, lang: str, src_text: str):
        with self.lock:
            self.live_src[seg_tag] = src_text
            current_trn = self.live_trn.get(seg_tag, "聆聽完整句中...")
        self._write(seg_tag, "interim", lang, src_text, current_trn, self._history_items(seg_tag))

    # ---- 佇列 ----------------------------------------------------------------
    def submit(self, seg_tag: str, lang: str, src_text: str, is_final: bool):
        if not is_final and self.interim_interval <= 0:
            return
        with self.lock:
            self.latest_seq += 1
            self.live_src[seg_tag] = src_text
            job = {"kind": "text", "seq": self.latest_seq, "seg_tag": seg_tag, "lang": lang, "src": src_text, "is_final": is_final}
            if is_final:
                self.latest_interim = None
                self.pending_finals.append(job)
            else:
                self.latest_interim = job
            self.event.set()

    def submit_audio(self, seg_tag: str, lang_hint: str, audio: np.ndarray):
        """直接送交原始 16kHz 語音片段給 Gemini 原生聽譯（失敗時自動降級本機 Whisper+Ollama）。"""
        with self.lock:
            self.latest_seq += 1
            self.latest_interim = None
            job = {"kind": "audio", "seq": self.latest_seq, "seg_tag": seg_tag, "lang": lang_hint, "audio": audio, "is_final": True}
            # 若網路延遲導致堆積超過 4 段，丟棄最舊段落避免字幕無限落後
            while len(self.pending_finals) >= 4:
                self.pending_finals.popleft()
            self.pending_finals.append(job)
            self.event.set()

    def _has_pending_finals(self) -> bool:
        with self.lock:
            return bool(self.pending_finals)

    def _cloud_ready(self) -> bool:
        return bool(self.api_key) and time.monotonic() >= self.cloud_off_until

    def direct_audio_ready(self) -> bool:
        return self.gemini_audio is not None and self._cloud_ready()

    # ---- 主迴圈 --------------------------------------------------------------
    def run(self):
        while True:
            job = None
            refine_job = None
            wait = None
            with self.lock:
                if self.pending_finals:
                    job = self.pending_finals.popleft()
                elif self.latest_interim is not None:
                    gap = self.next_interim_at - time.monotonic()
                    if gap <= 0:
                        job = self.latest_interim
                        self.latest_interim = None
                    else:
                        wait = gap
                elif self.refine_job is not None:
                    refine_job = self.refine_job
                    self.refine_job = None
                else:
                    self.event.clear()

            if job is None and refine_job is None:
                if wait is not None:
                    # 使用 event.wait 取代 sleep：若有定稿句抵達立即 0ms 喚醒
                    self.event.wait(timeout=min(wait, 0.1))
                else:
                    self.event.wait()
                continue

            try:
                if job is not None:
                    if job.get("kind") == "audio":
                        self._process_audio_job(job)
                    else:
                        self._process_job(job)
                else:
                    self._do_refine(refine_job)
            except Exception as ex:
                print(f"[翻譯錯誤] {_redact(str(ex), self.api_key)}", file=sys.stderr)
            finally:
                if job is not None and not job["is_final"]:
                    self.next_interim_at = time.monotonic() + self.interim_interval

    def _all_active_glossary(self) -> list:
        merged = OrderedDict()
        for k, v in SUBJECT_GLOSSARY.items():
            merged[k] = v
        for k, v in CUSTOM_GLOSSARY.items():
            if k not in merged:
                merged[k] = v
        return list(merged.items())[:45]

    def _process_audio_job(self, job):
        """原生音訊直譯通道：優先由 Gemini 直接聆聽音訊輸出雙語字幕；失敗即無縫以本機 Whisper+Ollama 接手。"""
        t0 = time.monotonic()
        seg_tag, lang_hint, audio = job["seg_tag"], job["lang"], job["audio"]
        with self.lock:
            ctx_pairs = [(s, t) for _, s, t in self.context_history if len(s.strip()) >= 3][-4:]
        gloss_pairs = self._all_active_glossary()
        keep = [v for _, v in gloss_pairs]

        if self.direct_audio_ready():
            try:
                src, trn, det_lang, is_speech = self.gemini_audio.translate_audio(
                    audio=audio,
                    lang_hint=lang_hint,
                    ctx_pairs=ctx_pairs,
                    gloss_pairs=gloss_pairs,
                    subject_info=SUBJECT_INFO,
                    timeout=10.0,
                )
                if not is_speech:
                    return
                src = src.replace("\ufffd", "").strip()
                trn = sanitize_translation(src, trn, keep)
                if not trn or (src and not is_valid_speech_text(src)):
                    return
                if src and is_duplicate_utterance(src, self.recent_audio_srcs):
                    return
                if src:
                    self.recent_audio_srcs.append(src)
                lang = det_lang or lang_hint or "auto"
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                label = f"🎙 Gemini 原生聽譯 ({self.gemini_audio.model})"
                with self.lock:
                    self.live_src[seg_tag] = src
                    self.live_trn[seg_tag] = trn
                    self.context_history.append((seg_tag, src, trn))
                    while len(self.live_src) > 30:
                        oldest = next(iter(self.live_src))
                        self.live_src.pop(oldest, None)
                        self.live_trn.pop(oldest, None)
                self.logger.append_sentence(seg_tag, lang, src, trn)
                if not has_untranslated_leak(trn, lang, keep):
                    p_src, p_trn = ctx_pairs[-1] if ctx_pairs else ("", "")
                    self.logger.append_distill_pair(
                        lang=lang, src=src, trn=trn, model=self.gemini_audio.model,
                        subject=SUBJECT_INFO.get("subject", ""), prev_src=p_src, prev_trn=p_trn,
                    )
                self._write(seg_tag, "final", lang, src, trn, self._history_items(seg_tag), "cloud", label, latency_ms=elapsed_ms)
                print(f"[{seg_tag}] [🎙 Gemini 聽譯 {elapsed_ms}ms] ({lang}) {src}\n    => {trn}")
                return
            except Exception as g_ex:
                msg = str(g_ex)
                # 401/403 為金鑰權限問題，延長冷卻 5 分鐘避免每句卡住；其餘暫時性錯誤冷卻 30 秒
                cooldown = 300 if ("401" in msg or "403" in msg) else 30
                self.cloud_off_until = time.monotonic() + cooldown
                if not self._cloud_warned:
                    self._cloud_warned = True
                    print(f"[提示] Gemini 原生音訊暫時無法連線（已無縫切換本機 Whisper+Ollama 備援，{cooldown} 秒後重試）: {msg}")

        # 零遺漏本機熱備援：直接用本機 Whisper + Ollama 接手同一段音訊
        if self.fallback_rec is not None:
            text, lang, _ = self.fallback_rec.transcribe(audio, final=True)
            if text and is_valid_speech_text(text) and not is_duplicate_utterance(text, self.recent_audio_srcs):
                self.recent_audio_srcs.append(text)
                self._process_job({"kind": "text", "seq": job["seq"], "seg_tag": seg_tag, "lang": lang, "src": text, "is_final": True})

    def _process_job(self, job):
        t0 = time.monotonic()
        seg_tag, lang, src, is_final = job["seg_tag"], job["lang"], job["src"], job["is_final"]
        with self.lock:
            ctx_pairs = [(s, t) for _, s, t in self.context_history if len(s.strip()) >= 4][-4:]
        gloss_pairs = select_glossary(src)
        keep = [v for _, v in gloss_pairs]
        key = norm_key(src)
        cache_key = (lang, key)

        def on_partial(partial: str):
            if not partial:
                return
            with self.lock:
                self.live_trn[seg_tag] = partial
                live_src = self.live_src.get(seg_tag, src)
            self._write(seg_tag, "interim", lang, live_src, partial, self._history_items(seg_tag))

        trn = ""
        engine = "local"
        label = f"本機 Ollama ({self.llm_model})"

        # 極速通道 1：精準命中詞庫（如 감탄사 / 專詞），0ms 直接輸出
        exact_hit = lookup_exact_glossary(src)
        if exact_hit:
            trn = exact_hit
            label = "⚡ 詞庫秒翻"

        # 極速通道 2：高頻短句快取命中（如 안녕하세요 / 맞죠? / 죄송합니다），免呼叫 LLM
        if not trn and is_final and len(key) <= 12:
            with self.lock:
                cached_trn = self.final_cache.get(cache_key, "")
                if cached_trn:
                    self.final_cache.move_to_end(cache_key)
            if cached_trn:
                trn = cached_trn
                label = "⚡ 快取秒翻"

        if not trn and is_final:
            if not self._cloud_ready():
                # 即時翻譯已對「同一段文字」完整翻完時直接沿用，省下一次 LLM 呼叫。
                with self.lock:
                    trn = self.interim_cache.get(key, "")
                if trn:
                    label += " · 沿用即時"
            else:
                try:
                    raw = cloud_chat(
                        self.api_key, self.cloud_model, build_system_prompt(lang),
                        build_user_prompt(src, ctx_pairs, gloss_pairs, False),
                    )
                    trn = sanitize_translation(src, raw, keep)
                    if trn and has_untranslated_leak(trn, lang, keep):
                        raw2 = cloud_chat(
                            self.api_key, self.cloud_model, build_system_prompt(lang),
                            build_user_prompt(src, [], gloss_pairs, False) + "\n（請全部翻成台灣繁體中文，勿保留外文字母）",
                        )
                        trn2 = sanitize_translation(src, raw2, keep)
                        if trn2 and not has_untranslated_leak(trn2, lang, keep):
                            trn = trn2
                    if trn:
                        engine = "cloud"
                        label = f"線上 AI ({self.cloud_model})"
                except Exception as cloud_ex:
                    # 失敗後 30 秒內直接走本機，避免每句都等逾時
                    self.cloud_off_until = time.monotonic() + 30
                    if not self._cloud_warned:
                        self._cloud_warned = True
                        print(f"[提示] 線上 AI 暫時無法連線（自動切換本機備援，30 秒後重試）: {cloud_ex}")

        if not trn:
            engine = "local"
            label = f"本機 Ollama ({self.llm_model})"
            trn = translate_local(
                self.ollama_url, self.llm_model, lang, src, ctx_pairs, gloss_pairs,
                is_interim=not is_final, on_partial=on_partial,
                cancel_check=None if is_final else self._has_pending_finals,
            )
        if not trn:
            return

        if not is_final:
            with self.lock:
                self.interim_cache[key] = trn
                while len(self.interim_cache) > 12:
                    self.interim_cache.popitem(last=False)
            on_partial(trn)
            return

        elapsed_ms = int((time.monotonic() - t0) * 1000)

        with self.lock:
            prev_entry = self.context_history[-1] if self.context_history else None
            older_pairs = [(s, t) for _, s, t in list(self.context_history)[:-1]]
            self.live_trn[seg_tag] = trn
            hist_trn = re.sub(r"[（(][^）)]{1,8}[）)]\s*$", "", trn).strip() or trn
            self.context_history.append((seg_tag, src, hist_trn))
            if len(key) <= 12 and not has_untranslated_leak(trn, lang, keep):
                self.final_cache[cache_key] = trn
                while len(self.final_cache) > 128:
                    self.final_cache.popitem(last=False)
            while len(self.live_src) > 30:
                oldest = next(iter(self.live_src))
                self.live_src.pop(oldest, None)
                self.live_trn.pop(oldest, None)

        self.logger.append_sentence(seg_tag, lang, src, trn)
        if engine == "cloud" and self.cloud_model.lower().startswith("gemini") and not has_untranslated_leak(trn, lang, keep):
            p_src, p_trn = ctx_pairs[-1] if ctx_pairs else ("", "")
            self.logger.append_distill_pair(
                lang=lang, src=src, trn=trn, model=self.cloud_model,
                subject=SUBJECT_INFO.get("subject", ""), prev_src=p_src, prev_trn=p_trn,
            )
        self._write(seg_tag, "final", lang, src, trn, self._history_items(seg_tag), engine, label, latency_ms=elapsed_ms)
        who = "☁ 線上 AI" if engine == "cloud" else ("⚡ 秒翻" if label.startswith("⚡") else "💻 本機 Ollama")
        print(f"[{seg_tag}] [{who} {elapsed_ms}ms] ({lang}) {src}\n    => {trn}")

        # 僅在前一句足夠長且目前沒有待翻新句時排程語意校準，避免與即時翻譯搶 GPU
        if self.refine and prev_entry is not None and len(prev_entry[1].strip()) >= 6 and not self._has_pending_finals():
            with self.lock:
                self.refine_job = (prev_entry, older_pairs, seg_tag, lang, src, trn, engine, label)
                self.event.set()

    def _do_refine(self, rj):
        prev_entry, older_pairs, cur_tag, lang, cur_src, cur_trn, engine, label = rj
        prev_tag, prev_src, prev_trn = prev_entry
        refined = refine_previous_with_next(
            self.ollama_url, self.llm_model, lang, older_pairs, select_glossary(prev_src, cur_src),
            prev_src, prev_trn, cur_src, cur_trn, cancel_check=self._has_pending_finals,
        )
        if not refined or refined == prev_trn:
            return
        with self.lock:
            for idx, (tag, s, t) in enumerate(self.context_history):
                if tag == prev_tag and t == prev_trn:
                    self.context_history[idx] = (tag, s, refined)
                    break
            else:
                return
            still_current = self.display_seg == cur_tag
        self.logger.update_sentence_translation(prev_tag, refined)
        # 只有畫面上仍是這一句時才重寫字幕檔，避免把已開始顯示的新句子蓋回舊內容。
        if still_current:
            self._write(cur_tag, "final", lang, cur_src, cur_trn, self._history_items(cur_tag), engine, label)
        print(f"    [語意校準 {prev_tag}] => {refined}")


# ==============================================================================
# 語音辨識
# ==============================================================================
Seg = namedtuple("Seg", "start end text")


class Recognizer:
    def __init__(self, model_name: str, lang: str, prompt, beam: int, compute_type: str = "auto"):
        candidate = Path(model_name)
        if not candidate.is_absolute():
            proj_candidate = Path(__file__).resolve().parent.parent / candidate
            if proj_candidate.exists():
                model_name = str(proj_candidate)
        self.model_name = model_name
        self.fixed_lang = lang or None
        self.prompt = prompt
        self.beam = max(1, beam)
        self.compute_type_pref = (compute_type or "auto").strip().lower()
        self.lang_cache = None
        self.device = "cpu"
        self.model = self._load()

    def _load(self):
        # int8_float16 在 8GB 顯卡（如 RTX 5050）上顯存減半且實測速度顯著更快，避免與 Ollama 搶顯存
        if self.compute_type_pref != "auto":
            candidates = (("cuda", self.compute_type_pref), ("cuda", "int8_float16"), ("cuda", "float16"), ("cpu", "int8"))
        else:
            candidates = (("cuda", "int8_float16"), ("cuda", "float16"), ("cpu", "int8"))
        seen = set()
        for dev, ctype in candidates:
            if (dev, ctype) in seen:
                continue
            seen.add((dev, ctype))
            try:
                model = WhisperModel(self.model_name, device=dev, compute_type=ctype)
                self.device = dev
                print(f"  -> Whisper ({self.model_name}) 已載入 [{dev.upper()} / {ctype}]")
                return model
            except Exception as ex:
                print(f"  [Whisper] {dev}/{ctype} 載入失敗: {str(ex)[:200]}")
        raise RuntimeError(f"無法載入 Whisper 模型: {self.model_name}")

    def warmup(self):
        """先跑一次空轉，讓 CUDA kernel 在開始播放前就初始化完，第一句不會卡頓。"""
        try:
            segs, _ = self.model.transcribe(
                np.zeros(16000, dtype=np.float32), language=self.fixed_lang or "en", beam_size=1,
                condition_on_previous_text=False,
            )
            list(segs)
        except Exception as ex:
            print(f"[警告] Whisper 暖機失敗: {ex}")

    def transcribe(self, audio: np.ndarray, final: bool):
        """回傳 (全文, 語言, [Seg])。final=True 使用 beam search + VAD，final=False 為快速預覽。"""
        lang = self.fixed_lang or (None if final else self.lang_cache)
        audio_in = auto_normalize_audio(audio)
        kwargs = dict(
            language=lang,
            initial_prompt=self.prompt,
            beam_size=self.beam if final else 1,
            best_of=min(2, self.beam) if final else 1,
            temperature=(0.0, 0.2) if final else 0.0,   # 定稿時辨識品質不佳才升溫重試
            repetition_penalty=1.12,                    # 防止直播背景音觸發重複詞鬼打牆
            no_repeat_ngram_size=3,
            compression_ratio_threshold=2.0,
            log_prob_threshold=-0.95,
            no_speech_threshold=0.6,
            condition_on_previous_text=False,
            vad_filter=final,
            vad_parameters=dict(min_silence_duration_ms=220, speech_pad_ms=110) if final else None,
        )
        for attempt in range(2):
            try:
                segments, info = self.model.transcribe(audio_in, **kwargs)
                segs = [
                    Seg(s.start, s.end, s.text.replace("\ufffd", ""))
                    for s in segments
                    if not (s.no_speech_prob > 0.8 and s.avg_logprob < -1.0)  # 靜音幻聽
                ]
                break
            except RuntimeError as err:
                msg = str(err).lower()
                if attempt == 0 and self.device == "cuda" and any(k in msg for k in ("cublas", "cudnn", "cuda")):
                    print(f"[警告] CUDA 執行庫異常 ({err})，切換至 CPU INT8...")
                    self.model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
                    self.device = "cpu"
                    continue
                raise
        detected = self.fixed_lang or info.language
        if final and not self.fixed_lang and getattr(info, "language_probability", 0) >= 0.8:
            self.lang_cache = info.language
        text = "".join(s.text for s in segs).replace("\ufffd", "").strip()
        return text, detected, segs


# ==============================================================================
# 即時分句管線
# ==============================================================================
SAMPLE_RATE = 16000
BLOCK_SIZE = 1024                   # 64 ms
BLOCK_SEC = BLOCK_SIZE / SAMPLE_RATE
SHORT_PAUSE_BLOCKS = 4              # ~0.26 秒：檢查是否已有完整句
LONG_PAUSE_BLOCKS = 14              # ~0.9 秒：視為講完，全部結算
EVAL_EVERY_BLOCKS = 7               # ~0.45 秒：更新一次即時預覽
MIDSPEECH_SPLIT_BLOCKS = 24         # ~1.5 秒：連續講話時提前切出已完成的句子
BACKLOG_LIMIT = 12                  # 音訊佇列積壓超過 ~0.8 秒就暫停即時預覽，優先追上進度


def _norm_len(text: str) -> int:
    return len(_PUNCT_RE_OBJ.sub("", text))


class LivePipeline:
    def __init__(self, rec: Recognizer, worker: TranslationWorker, vad_threshold: float, max_seg_sec: float):
        self.rec = rec
        self.worker = worker
        self.thr = vad_threshold
        self.max_blocks = max(16, int(max_seg_sec / BLOCK_SEC))
        self.seg_id = 1
        self.recent_finals = deque(maxlen=4)
        self.preroll = deque(maxlen=5)
        self._reset()
        self._stat_t0 = time.monotonic()
        self._stat_sum = 0.0
        self._stat_n = 0
        self._stat_peak = 0.0
        self._warned_backlog = 0.0

    # ---- 狀態 ----------------------------------------------------------------
    def _reset(self):
        self.in_speech = False
        self.blocks = []
        self.silence = 0
        self.since_eval = 0
        self.last_interim = ""

    def _tag(self) -> str:
        return f"seg-{self.seg_id:04d}"

    def _emit_final(self, sentence: str, lang: str):
        if is_duplicate_utterance(sentence, self.recent_finals):
            return
        self.recent_finals.append(sentence)
        tag = self._tag()
        self.worker.update_live_source(tag, lang, sentence)
        self.worker.submit(tag, lang, sentence, is_final=True)
        self.seg_id += 1

    def _cut_time(self, segs, done_sentences) -> float:
        """依 Whisper 的時間戳，找出「已完成句」結束的秒數，用來保留尚未講完的尾巴音訊。"""
        target = _norm_len("".join(done_sentences))
        acc = 0
        for seg in segs:
            n = _norm_len(seg.text)
            if n and acc + n >= target - 1:
                if acc + n - target > 2:  # 句子邊界落在片段中間：片段內按字數比例估算
                    frac = max(0.0, (target - acc) / n)
                    return seg.start + (seg.end - seg.start) * frac
                return seg.end
            acc += n
        total = max(acc, 1)
        return len(self.blocks) * BLOCK_SEC * min(1.0, target / total)

    def _apply_cut(self, cut_sec: float):
        """丟掉 cut_sec 之前的音訊（略微提早 0.15 秒避免切掉下一個字的字頭）。"""
        start = max(0, int((cut_sec - 0.15) / BLOCK_SEC))
        start = min(start, max(0, len(self.blocks) - 4))
        self.blocks = self.blocks[start:]

    # ---- 統計 ----------------------------------------------------------------
    def _track_level(self, rms: float):
        self._stat_sum += rms
        self._stat_n += 1
        self._stat_peak = max(self._stat_peak, rms)
        now = time.monotonic()
        if now - self._stat_t0 >= 5.0:
            avg = self._stat_sum / max(self._stat_n, 1)
            hint = "  <-- 音量低於門檻，請確認播放音訊已路由至 CABLE Input" if self._stat_peak < self.thr else ""
            print(f"[音訊] RMS 平均 {avg:.4f} / 峰值 {self._stat_peak:.4f} / 語音門檻 {self.thr}{hint}")
            self._stat_t0, self._stat_sum, self._stat_n, self._stat_peak = now, 0.0, 0, 0.0

    # ---- 主處理 --------------------------------------------------------------
    def on_block(self, block: np.ndarray, backlog: int = 0):
        rms = float(np.sqrt(np.mean(block ** 2)))
        self._track_level(rms)
        is_voice = rms >= self.thr

        if not self.in_speech:
            self.preroll.append(block)
            if is_voice:
                self.in_speech = True
                self.blocks = list(self.preroll)
                self.preroll.clear()
                self.silence = 0
                self.since_eval = 0
                self.last_interim = ""
            return

        self.blocks.append(block)
        self.since_eval += 1
        self.silence = 0 if is_voice else self.silence + 1

        # Gemini 原生音訊直譯模式：跳過本機 Whisper 預覽，語句停頓（~0.38s）或達上限即送出整段乾淨音訊
        if self.worker.direct_audio_ready():
            at_max = len(self.blocks) >= self.max_blocks
            direct_pause = SHORT_PAUSE_BLOCKS + 2  # ~0.38 秒自然停頓
            if (self.silence >= direct_pause and len(self.blocks) >= 6) or at_max:
                audio_clip = np.concatenate(self.blocks)
                tag = self._tag()
                self.seg_id += 1
                self.worker.submit_audio(tag, self.rec.fixed_lang or "", audio_clip)
                self._reset()
            return

        if backlog > BACKLOG_LIMIT:
            now = time.monotonic()
            if now - self._warned_backlog > 10:
                self._warned_backlog = now
                print(f"[效能] 辨識速度跟不上音訊（積壓 {backlog * BLOCK_SEC:.1f} 秒），暫時略過即時預覽。"
                      "可改用較小的 --asr-model 或降低 --asr-beam。")

        if (self.silence < SHORT_PAUSE_BLOCKS and self.since_eval >= EVAL_EVERY_BLOCKS
                and len(self.blocks) >= 8 and backlog <= 4):
            self.since_eval = 0
            if self._interim():
                return

        at_max = len(self.blocks) >= self.max_blocks
        if self.silence == SHORT_PAUSE_BLOCKS or self.silence >= LONG_PAUSE_BLOCKS or at_max:
            self._boundary(at_max)

    def _interim(self) -> bool:
        """講話進行中的快速預覽。若已出現完整句且講得夠久，提前切出已完成的句子。回傳是否切過緩衝區。"""
        text, lang, segs = self.rec.transcribe(np.concatenate(self.blocks), final=False)
        if not text or text == self.last_interim:
            return False
        self.last_interim = text
        tag = self._tag()
        if len(self.blocks) >= MIDSPEECH_SPLIT_BLOCKS:
            done, rem = split_completed_sentences(text, lang)
            if done and rem:
                cut = self._cut_time(segs, done)
                for sent in done:
                    self._emit_final(sent, lang)
                self._apply_cut(cut)  # 只丟掉已完成句的音訊；未完成的尾巴保留，下一輪才辨識得完整
                self.last_interim = rem
                self.worker.update_live_source(self._tag(), lang, rem)
                return True
        self.worker.update_live_source(tag, lang, text)
        self.worker.submit(tag, lang, text, is_final=False)
        return False

    def _boundary(self, at_max: bool):
        text, lang, segs = self.rec.transcribe(np.concatenate(self.blocks), final=True)
        speaking_on = self.silence < LONG_PAUSE_BLOCKS
        force = self.silence >= LONG_PAUSE_BLOCKS or at_max

        if not text:
            if force:  # 原本在 at_max 且辨不出內容時不會重置，緩衝區會無限膨脹並每個 block 重跑辨識
                self._reset()
            return

        done, rem = split_completed_sentences(text, lang)
        cut = None
        if at_max and speaking_on and not done and len(segs) >= 2:
            # 講太久沒有完整句：在 Whisper 的片段邊界切開，最後一段留到下一輪
            done = ["".join(s.text for s in segs[:-1]).strip()]
            rem = segs[-1].text.strip()
            cut = segs[-2].end

        if not done and not force:  # 短暫停頓但句子還沒完：只更新預覽
            if text != self.last_interim:
                self.last_interim = text
                tag = self._tag()
                self.worker.update_live_source(tag, lang, text)
                self.worker.submit(tag, lang, text, is_final=False)
            return

        carry = bool(rem) and speaking_on and bool(done)
        if rem and not carry:
            done.append(rem)
            rem = ""
        if carry and cut is None:
            cut = self._cut_time(segs, done)

        for sent in done:
            self._emit_final(sent, lang)

        if carry and not is_duplicate_utterance(rem, self.recent_finals):
            self._apply_cut(cut)
            self.silence = 0
            self.since_eval = 0
            self.last_interim = rem
            tag = self._tag()
            self.worker.update_live_source(tag, lang, rem)
            self.worker.submit(tag, lang, rem, is_final=False)
        else:
            self._reset()


# ==============================================================================
# 主程式
# ==============================================================================
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--asr-model", default="large-v3-turbo",
                        help="Whisper 模型: large-v3-turbo, large-v3, medium, small 或本機 CTranslate2 模型目錄")
    parser.add_argument("--asr-beam", type=int, default=2, help="定稿辨識的 beam size（越小越快，預設 2）")
    parser.add_argument("--compute-type", default="auto", help="Faster-Whisper 精度: auto (預設 int8_float16), int8_float16, float16, int8")
    parser.add_argument("--lang", default="", help="來源語言代碼: ja, ko, en（留空自動偵測）")
    parser.add_argument("--llm", default=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"))
    parser.add_argument("--ollama-url", default=os.getenv("OLLAMA_API_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--device-index", type=int, default=None)
    parser.add_argument("--gain", type=float, default=1.5)
    parser.add_argument("--vad-threshold", type=float, default=0.008, help="語音 RMS 門檻")
    parser.add_argument("--max-seg-sec", type=float, default=6.0, help="連續講話超過此秒數就強制結算一段")
    parser.add_argument("--interim-interval", type=float, default=0.6,
                        help="講話中即時翻譯的最短間隔秒數；設為 0 可關閉即時翻譯（只翻定稿，最省 GPU）")
    parser.add_argument("--no-refine", action="store_true", help="停用「用下一句回頭校準前一句」")
    parser.add_argument("--sub-path", default="windows-client/live-sub.json")
    parser.add_argument("--prompt", default="", help="Whisper 專有名詞提示詞")
    parser.add_argument("--subject", default="", help="正在觀看的直播主或團體名稱（自動聯網抓詞庫）")
    parser.add_argument("--refresh-glossary", action="store_true", help="忽略 7 天內的詞庫快取，重新聯網抓取")
    parser.add_argument("--api-key", default="", help="（不建議透過命令列傳入）請改用環境變數 ONLINE_AI_API_KEY")
    parser.add_argument("--cloud-model", default=os.getenv("ONLINE_AI_MODEL", DEFAULT_GEMINI_AUDIO_MODEL), help="線上 AI 模型名稱")
    parser.add_argument("--audio-engine", default="auto", choices=["auto", "gemini", "local"],
                        help="語音翻譯管線架構: auto（有 Gemini Key 時啟用原生音訊直譯＋本機備援）、gemini、local")
    parser.add_argument("--allow-remote-ollama", action="store_true", help="明確允許連線至非本機的 HTTPS Ollama 伺服器")
    parser.add_argument("--no-save-transcript", action="store_true", help="隱私無痕模式：不將逐字稿寫入硬碟")
    args = parser.parse_args()

    log_dir = validate_workspace_path(Path("logs"), PROJECT_ROOT)
    # 嚴格資安邊界驗證：防路徑穿越、防 SSRF、防任意模型目錄讀取
    try:
        ollama_url = validate_ollama_url(args.ollama_url, allow_remote=args.allow_remote_ollama)
        sub_path = validate_workspace_path(Path(args.sub_path), PROJECT_ROOT, required_suffix=".json")
        asr_model = validate_asr_model(args.asr_model, PROJECT_ROOT)
    except ValueError as sec_err:
        write_security_audit(log_dir, "BLOCKED_STARTUP", str(sec_err))
        print(f"[資安阻擋] {sec_err}", file=sys.stderr)
        sys.exit(2)

    # 優先由環境變數讀取 API Key 並立即從環境變數移除，避免子程序繼承或命令列暴露
    api_key = os.environ.pop("ONLINE_AI_API_KEY", "").strip()
    if args.api_key.strip():
        print("[資安提醒] 偵測到透過 --api-key 命令列參數傳入憑證，建議改由環境變數或主控台 DPAPI 加密儲存。")
        if not api_key:
            api_key = args.api_key.strip()

    args.ollama_url = ollama_url
    args.asr_model = asr_model
    args.api_key = api_key
    args.subject = sanitize_subject(args.subject)
    args.llm = resolve_ollama_model(args.ollama_url, args.llm)

    def _cleanup_runtime_sub():
        try:
            if sub_path.exists():
                sub_path.unlink()
        except OSError:
            pass

    atexit.register(_cleanup_runtime_sub)

    logger = TranscriptLogger(log_dir, enabled=not args.no_save_transcript)
    write_security_audit(
        log_dir,
        "SESSION_START",
        f"asr={Path(asr_model).name} llm={args.llm} cloud={'on' if bool(api_key) else 'off'} "
        f"privacy_no_log={args.no_save_transcript} ollama={ollama_url}",
    )

    dev_idx = args.device_index if args.device_index is not None else find_input_device("cable output")
    if dev_idx is not None:
        print(f"使用虛擬音源裝置: [{dev_idx}] {sd.query_devices(dev_idx)['name']}")
    else:
        print("未偵測到 CABLE Output，改用系統預設輸入裝置")
    if logger.enabled:
        print(f"逐字稿自動存檔位置（已鎖定目前使用者權限）:\n  - 雙語紀錄: {logger.bilingual_path}\n  - 純原文檔: {logger.source_only_path}")
    else:
        print("🔒 隱私無痕模式已啟用：本次對話不會寫入任何逐字稿檔案至硬碟。")
    print(f"簡轉繁引擎: {'OpenCC s2twp' if _OPENCC is not None else '內建對照表（pip install opencc-python-reimplemented 可提升準確度）'}")

    def status(seg, state, src, trn):
        atomic_write_subtitle(sub_path, {
            "type": "status", "segmentId": seg, "state": state,
            "sourceLang": args.lang or "auto", "targetLang": "zh-TW",
            "sourceText": src, "translatedText": trn, "history": [],
            "timestamp": int(time.time() * 1000),
        })

    status("status-init", "loading", f"正在載入語音辨識模型 ({args.asr_model})...", "系統載入中，請稍候...")

    if args.subject.strip():
        subj = args.subject.strip()
        status("status-websearch", "loading", f"正在載入／聯網搜尋「{subj}」的成員、綽號與常用梗...",
               f"正在透過網路與 Ollama 準備「{subj}」專屬詞庫...")
        print(f"正在載入／聯網萃取「{subj}」的專屬關鍵字詞庫...")
        bundle = get_or_fetch_subject_glossary(
            log_dir=log_dir,
            subject=subj,
            lang=args.lang,
            ollama_url=args.ollama_url,
            llm_model=args.llm,
            refresh=args.refresh_glossary,
            allow_remote_ollama=args.allow_remote_ollama,
        )
        terms = bundle.get("terms") or {}
        summary = bundle.get("summary") or ""
        SUBJECT_INFO["subject"] = subj
        SUBJECT_INFO["summary"] = summary
        if terms:
            SUBJECT_GLOSSARY.update(terms)
            _PROMPT_CACHE.clear()
            src_note = "本機快取" if bundle.get("cached") else f"聯網+Ollama ({', '.join(bundle.get('sources') or [])})"
            preview = ", ".join(f"{k}->{v}" for k, v in list(terms.items())[:8])
            print(f"[OK] 已載入 {len(terms)} 組「{subj}」專屬關鍵字 [{src_note}]: {preview} ...")
            if summary:
                print(f"  -> 主題簡介: {summary}")
        else:
            print(f"[提示] 未取得「{subj}」額外詞條，將直接使用預設詞庫。")

    # Whisper 提示詞：主題詞庫（優先符合當前語系文字）優先，再接預設詞庫
    if args.prompt:
        whisper_prompt = args.prompt
    else:
        subj_keys = list(SUBJECT_GLOSSARY.keys())
        if args.lang == "ko":
            subj_keys.sort(key=lambda s: (0 if re.search(r"[\uac00-\ud7a3]", s) else 1, len(s)))
        elif args.lang == "ja":
            subj_keys.sort(key=lambda s: (0 if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s) else 1, len(s)))
        keys = subj_keys + [k for k in CUSTOM_GLOSSARY if k not in SUBJECT_GLOSSARY]
        prefix = "한국어 일상 대화, 방송 리액션, 감탄사(아이고, 헐, 헉, 우와, 하하), 의성어와 자연스러운 띄어쓰기, 문장부호. " if args.lang == "ko" else ""
        whisper_prompt = (prefix + ", ".join(keys[:40])) or None

    print(f"正在並行載入 Faster-Whisper ({args.asr_model}) 與暖機 Ollama ({args.llm})...")
    status("status-warmup", "loading", f"正在並行載入語音模型 ({Path(args.asr_model).name}) 與暖機翻譯引擎 ({args.llm})...", "雙引擎並行暖機中，即將完成...")

    def _warmup_ollama():
        try:
            ollama_chat(
                args.ollama_url, args.llm,
                [{"role": "system", "content": build_system_prompt(args.lang)}, {"role": "user", "content": "hi"}],
                {"num_predict": 1, "num_ctx": 2048}, stream=False, timeout=(5, 90),
            )
            print(f"  -> Ollama ({args.llm}) 顯存與系統提示快取已暖機完成")
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                print(f"[警告] Ollama 找不到模型 {args.llm}，請先執行: ollama pull {args.llm}")
            else:
                print(f"[警告] Ollama 暖機失敗: {e}")
        except Exception as e:
            print(f"[警告] Ollama 暖機失敗: {e}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as boot_pool:
        ollama_fut = boot_pool.submit(_warmup_ollama)
        rec = Recognizer(args.asr_model, args.lang, whisper_prompt, args.asr_beam, compute_type=args.compute_type)
        rec.warmup()
        ollama_fut.result()

    gemini_audio_engine = None
    if args.audio_engine != "local" and is_gemini_api_key(args.api_key):
        cand_model, mig_note = normalize_gemini_model(args.cloud_model)
        if mig_note:
            print(f"[模型升級] {mig_note}")
        args.cloud_model = cand_model
        cand_engine = GeminiAudioTranslator(api_key=args.api_key, model=cand_model)
        ok_probe, probe_msg = cand_engine.probe(timeout=8.0)
        if ok_probe:
            gemini_audio_engine = cand_engine
            print(f"[OK] {probe_msg}（已啟用「原生聽音訊直譯」模式，本機 Whisper+Ollama 待命熱備援）")
        else:
            print(f"[警告] Gemini 原生音訊驗證失敗，本次將自動使用本機 Whisper+Ollama：{probe_msg}")
            if "401" in probe_msg or "403" in probe_msg:
                # 金鑰權限無效時直接關閉雲端重試，避免每句重複 403
                args.api_key = ""

    worker = TranslationWorker(
        args.ollama_url, args.llm, sub_path, logger, api_key=args.api_key, cloud_model=args.cloud_model,
        interim_interval=args.interim_interval, refine=not args.no_refine,
        gemini_audio=gemini_audio_engine, fallback_rec=rec,
    )
    worker.start()

    audio_q = queue.Queue(maxsize=240)

    def audio_callback(indata, frames, time_info, st):
        chunk = np.clip(indata[:, 0] * args.gain, -0.98, 0.98)
        try:
            audio_q.put_nowait(chunk)
        except queue.Full:
            try:
                audio_q.get_nowait()
            except queue.Empty:
                pass
            try:
                audio_q.put_nowait(chunk)
            except queue.Full:
                pass

    pipeline = LivePipeline(rec, worker, args.vad_threshold, args.max_seg_sec)

    asr_short = Path(args.asr_model).name
    if gemini_audio_engine is not None:
        status("status-ready", "ready", f"🎙 Gemini 原生聽譯 ({gemini_audio_engine.model}) · 本機備援就緒", "準備好了！播放影片即可進行高精準原音直譯")
    else:
        status("status-ready", "ready", f"模型已就緒 ({asr_short} + {args.llm})", "準備好了！播放影片即可自動即時翻譯")
    print("完整句偵測換行＋語音內文存檔＋跨句語意校準已啟動！按 Ctrl + C 結束。\n")

    with sd.InputStream(samplerate=SAMPLE_RATE, blocksize=BLOCK_SIZE, channels=1, dtype="float32",
                        device=dev_idx, callback=audio_callback):
        while True:
            block = audio_q.get()
            pipeline.on_block(block, audio_q.qsize())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已停止 Python 即時翻譯管線，完整逐字稿已保存於 logs 資料夾。")
