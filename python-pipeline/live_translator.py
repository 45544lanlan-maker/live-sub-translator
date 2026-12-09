"""Live Sub Translator 即時語音辨識 + 雙語字幕翻譯管線。

流程：sounddevice 擷取音訊 -> Faster-Whisper 辨識 -> Ollama（或選用的線上 AI）翻譯
      -> 以原子寫入方式更新 windows-client/live-sub.json 供字幕視窗輪詢。
"""
import argparse
import concurrent.futures
import difflib
import glob
import html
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
# 由 --subject 聯網取得的詞庫（優先於上方預設詞庫）
SUBJECT_GLOSSARY = {}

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
# 聯網詞庫（--subject）
# ==============================================================================
_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}


def _wiki_snippets(wl: str, subject: str) -> list:
    out = []
    try:
        search_resp = WEB_HTTP.get(
            f"https://{wl}.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": subject, "srlimit": 2, "format": "json"},
            headers=_BROWSER_HEADERS,
            timeout=6,
        )
        hits = search_resp.json().get("query", {}).get("search", [])
        if not hits:
            return out
        title = hits[0]["title"]
        detail_resp = WEB_HTTP.get(
            f"https://{wl}.wikipedia.org/w/api.php",
            params={
                "action": "query", "prop": "extracts|langlinks", "exintro": 1, "explaintext": 1,
                "lllang": "zh", "redirects": 1, "titles": title, "format": "json",
            },
            headers=_BROWSER_HEADERS,
            timeout=6,
        )
        for page in detail_resp.json().get("query", {}).get("pages", {}).values():
            extract = (page.get("extract") or "").strip()
            llinks = page.get("langlinks") or []
            zh_title = llinks[0].get("*") if llinks else ""
            if zh_title:
                out.append(f"[{wl.upper()} Wiki 官方中文名] {title} -> {zh_title}")
            if extract:
                out.append(f"[{wl.upper()} Wiki 簡介] {extract[:600]}")
    except Exception:
        pass
    return out


def _ddg_snippets(query: str) -> list:
    try:
        resp = WEB_HTTP.post("https://lite.duckduckgo.com/lite/", data={"q": query}, headers=_BROWSER_HEADERS, timeout=7)
        if resp.status_code != 200:
            return []
        page = resp.text
        titles = re.findall(r"class=['\"]result-link['\"][^>]*>(.*?)</a>", page, re.S)
        snippets = re.findall(r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>", page, re.S)
        items = []
        for raw in titles + snippets:
            txt = html.unescape(re.sub(r"<[^>]+>", " ", raw))
            txt = re.sub(r"\s+", " ", txt).strip()
            if txt:
                items.append(txt)
        if items:  # 只取搜尋結果標題與摘要，避免把導覽列、CSS 之類雜訊餵給 LLM
            return [f"[搜尋摘要: {query}] " + " | ".join(items)[:1100]]
        clean_txt = re.sub(r"<[^>]+>", " ", page)
        clean_txt = re.sub(r"\s+", " ", clean_txt).strip()
        return [f"[搜尋摘要: {query}] {clean_txt[:600]}"] if clean_txt else []
    except Exception:
        return []


def fetch_subject_glossary(subject: str, lang: str, ollama_url: str, model: str) -> dict:
    """聯網搜尋直播主／團體的官方譯名、綽號、口頭禪，並由本機 LLM 萃取為對照詞庫。"""
    subject = subject.strip()
    if not subject:
        return {}

    wiki_langs = []
    for l in [lang, "ko", "ja", "en", "zh"]:
        if l in ("ko", "ja", "en", "zh") and l not in wiki_langs:
            wiki_langs.append(l)

    if lang == "ko":
        queries = [f"{subject} 별명 유행어 나무위키", f"{subject} 방송 게임 멤버"]
    elif lang == "ja":
        queries = [f"{subject} 愛称 語録 配信", f"{subject} メンバー ゲーム"]
    else:
        queries = [f"{subject} streamer nicknames catchphrases", f"{subject} 實況主 綽號 梗"]

    # 所有查詢同時發出（原本是逐一等待，最壞要等數十秒）
    collected = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        futs = [pool.submit(_wiki_snippets, wl, subject) for wl in wiki_langs[:3]]
        futs += [pool.submit(_ddg_snippets, q) for q in queries]
        for fut in futs:
            try:
                collected.extend(fut.result(timeout=14))
            except Exception:
                continue

    if not collected:
        return {}

    raw_context = "\n".join(collected)[:3500]
    extract_prompt = (
        f"你現在要為即時語音字幕系統建立「{subject}」的專屬詞庫。\n"
        "請根據以下網路搜尋資料，萃取出 15 到 25 個在觀看此實況主／團體直播時最常出現的關鍵字，"
        "包含：本名與藝名、粉絲綽號、團體成員名、粉絲名、招牌口頭禪／流行梗、常玩的遊戲或專屬企劃名稱。\n"
        "輸出格式必須為純 JSON 物件（Key 為直播中的原文詞彙，Value 為對應的台灣繁體中文譯名或應保留的英文原名）。\n"
        "只輸出合法 JSON，不要加任何 markdown 標記或解釋文字。\n\n"
        f"【搜尋資料】\n{raw_context}"
    )
    try:
        content = ollama_chat(
            ollama_url, model,
            [{"role": "user", "content": extract_prompt}],
            {"temperature": 0.1, "num_predict": 500, "num_ctx": 3072},
            stream=False, json_mode=True, timeout=(5, 45),
        ).strip()
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            result = {}
            for k, v in parsed.items():
                ks = str(k).strip()
                vs = to_tw(str(v).strip())
                if 1 <= len(ks) <= 25 and 1 <= len(vs) <= 25:
                    result[ks] = vs
            return result
    except Exception as ex:
        print(f"[警告] 聯網詞庫萃取失敗（將沿用預設詞庫）: {ex}")
    return {}


# ==============================================================================
# 句子判斷與過濾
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


def is_complete_sentence(text: str, lang: str) -> bool:
    s = text.strip()
    if len(s) < 1:
        return False
    if s.endswith((",", "，", "、", "…", "...")):
        return False
    if s.endswith(TERMINAL_PUNCT):
        return True
    cleaned = re.sub(r'["\'」』）\)]+$', "", s)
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
    parts = re.split(r"(?<=[.?!。？！])\s*", s)
    parts = [p.strip() for p in parts if p.strip()]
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
    "감사합니다", "시청해주셔서감사합니다", "구독과좋아요", "mbc뉴스",
    "자막제공", "한글자막", "thankyouforwatching", "thanksforwatching", "subtitlesby",
    "pleasesubscribe", "ご視聴ありがとうございました", "チャンネル登録よろしくお願いします",
}
# 單字回應（附和）是真實對話，不應被當成雜訊濾掉
SHORT_REPLIES = {"네", "응", "예", "はい", "うん"}


def is_valid_speech_text(text: str) -> bool:
    cleaned = re.sub(_PUNCT_RE, "", text).lower()
    if len(cleaned) < 2:
        return cleaned in SHORT_REPLIES
    if cleaned in SILENCE_HALLUCINATIONS:
        return False
    if len(set(cleaned)) == 1 and len(cleaned) >= 3:  # 例如「아아아아」
        return False
    return True


def is_duplicate_utterance(candidate: str, recent_list) -> bool:
    if not is_valid_speech_text(candidate):
        return True
    norm_c = re.sub(_PUNCT_RE, "", candidate).lower()
    if not norm_c:
        return True
    for prev in recent_list:
        norm_p = re.sub(_PUNCT_RE, "", prev).lower()
        if not norm_p:
            continue
        if norm_c == norm_p or (len(norm_c) >= 4 and norm_c in norm_p):
            return True
        if min(len(norm_c), len(norm_p)) >= 4 and abs(len(norm_c) - len(norm_p)) <= 4:
            # 韓文音節種類少，原本逐字比對容易把不同句子誤判成重複，改用序列相似度
            if difflib.SequenceMatcher(None, norm_c, norm_p).ratio() >= 0.88:
                return True
    return False


# ==============================================================================
# 字幕檔寫入
# ==============================================================================
def atomic_write_subtitle(target_path: Path, payload: dict):
    with WRITE_LOCK:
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
    """系統提示固定不變（詞庫改放使用者訊息），Ollama 才能重用前綴 KV cache，縮短首字延遲。"""
    cached = _PROMPT_CACHE.get(lang)
    if cached:
        return cached
    lang_hint = {
        "ko": "韓文（注意口語省略主語與語氣詞，如『다음 영상에서 만나요』翻為『下支影片見』，『한번 찾아볼까?』翻為『找找看吧？』）",
        "ja": "日文（注意口語語尾推測與動漫實況用語）",
        "en": "英文（保留專有名詞與品牌原稱）",
    }.get(lang, "多國語言")
    prompt = (
        f"你是專業的直播即時雙語字幕翻譯員，負責將{lang_hint}精準翻譯為自然流暢的「台灣繁體中文」。\n"
        "【嚴格輸出規則】\n"
        "1. 只輸出【請翻譯此句】的中文譯文（單行），絕對禁止重複、抄寫或改寫【前文脈絡】，也不要加任何解釋或前綴。\n"
        "2. 保持口語精簡自然，不贅字；笑聲、感嘆詞、附和就用簡短對應的語助詞，不要擴寫。\n"
        "3. 嚴禁自行腦補加入括號動作或情緒旁白（例如（嘆氣）、（笑）、（停頓））。\n"
        "4. 人名、團體名、品牌、遊戲名、英文縮寫不確定時保留原文，不要硬翻；【詞庫】出現的詞務必採用指定譯法。\n"
        "5. 一律使用台灣習慣用詞與繁體字（『見面、畫面、裡面』用『面』不用『麵』）。"
    )
    _PROMPT_CACHE[lang] = prompt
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
    return re.sub(_PUNCT_RE, "", text).lower()


# ==============================================================================
# Ollama / 線上 AI
# ==============================================================================
def ollama_chat(url, model, messages, options, *, stream=True, json_mode=False,
                on_chunk=None, cancel_check=None, timeout=(5, 60)) -> str:
    """統一的 Ollama 呼叫；串流時回傳完整文字，被 cancel_check 中止則回傳空字串。"""
    payload = {"model": model, "stream": stream, "keep_alive": "30m", "options": options, "messages": messages}
    if json_mode:
        payload["format"] = "json"
    endpoint = f"{url.rstrip('/')}/api/chat"
    if not stream:
        resp = LOCAL_HTTP.post(endpoint, json=payload, timeout=timeout)
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")

    resp = LOCAL_HTTP.post(endpoint, json=payload, stream=True, timeout=timeout)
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


def _gen_options(text: str, num_predict_cap: int = 200) -> dict:
    # 依原文長度限制輸出長度，並用換行當停止符：避免模型多話或複誦，也縮短生成時間。
    n_pred = max(32, min(num_predict_cap, int(len(text) * 1.6) + 24))
    return {
        "temperature": 0.05, "top_p": 0.85, "top_k": 20,
        "num_predict": n_pred, "num_ctx": 2048, "stop": ["\n"],
    }


def translate_local(url, model, lang, text, ctx_pairs, gloss_pairs, is_interim, on_partial, cancel_check) -> str:
    keep = [v for _, v in gloss_pairs]
    sys_prompt = build_system_prompt(lang)

    def run(ctx, emit):
        raw = ollama_chat(
            url, model,
            [{"role": "system", "content": sys_prompt},
             {"role": "user", "content": build_user_prompt(text, ctx, gloss_pairs, is_interim)}],
            _gen_options(text),
            on_chunk=(lambda full: emit(sanitize_translation(text, full, keep))) if emit else None,
            cancel_check=cancel_check,
        )
        return sanitize_translation(text, raw, keep)

    ctx_use = list(ctx_pairs)[-2:]
    result = run(ctx_use, on_partial)

    # 防複讀：定稿時若譯文幾乎等於上一句譯文（常見於短句），改用無脈絡模式重翻一次。
    if result and ctx_use and not is_interim and len(result) >= 4:
        last_src, last_trn = ctx_use[-1]
        if text.strip() != str(last_src).strip():
            if difflib.SequenceMatcher(None, result, str(last_trn)).ratio() >= 0.82:
                retry = run([], None)
                if retry:
                    result = retry
    return result


def _redact(msg: str, secret: str) -> str:
    return msg.replace(secret, "***") if secret else msg


def cloud_chat(api_key: str, cloud_model: str, system: str, user: str, max_tokens: int = 220) -> str:
    """呼叫線上 AI（Google / Groq / OpenRouter / GitHub Models / OpenAI 相容端點），回傳原始文字。"""
    api_key = api_key.strip()
    if not api_key:
        return ""
    try:
        if api_key.startswith(("AIza", "AQ.")):
            model_name = cloud_model if (cloud_model and cloud_model.startswith("gemini")) else "gemini-2.0-flash"
            gen_cfg = {"temperature": 0.1, "maxOutputTokens": max_tokens}
            if "2.5" in model_name:
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}  # 翻譯不需要思考，省下數秒延遲
            payload = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": gen_cfg,
            }
            # API key 放標頭而不是網址，錯誤訊息就不會把金鑰印到終端機。
            headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
            endpoints = [
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model_name}:generateContent",
            ]
            resp = None
            last_err = None
            for ep in endpoints:
                try:
                    r = WEB_HTTP.post(ep, json=payload, headers=headers, timeout=(4, 10))
                    if r.status_code in (400, 401, 403, 404):
                        last_err = RuntimeError(f"HTTP {r.status_code}: {r.text[:160]}")
                        continue
                    r.raise_for_status()
                    resp = r
                    break
                except Exception as ex:
                    last_err = ex
            if resp is None:
                raise last_err or RuntimeError("Google Gemini 端點連線失敗")
            candidates = resp.json().get("candidates") or []
            if not candidates:
                return ""
            parts = candidates[0].get("content", {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts)

        if api_key.startswith("gsk_"):
            base_url = "https://api.groq.com/openai/v1/chat/completions"
            oai_model = cloud_model if (cloud_model and not cloud_model.startswith("gemini")) else "llama-3.3-70b-versatile"
        elif api_key.startswith("sk-or-"):
            base_url = "https://openrouter.ai/api/v1/chat/completions"
            oai_model = "google/gemini-2.0-flash-exp:free"
        elif api_key.startswith(("github_pat_", "ghp_")):
            base_url = "https://models.inference.ai.azure.com/chat/completions"
            oai_model = "gpt-4o-mini"
        else:
            base_url = os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1/chat/completions")
            oai_model = cloud_model if (cloud_model and not cloud_model.startswith("gemini")) else "gpt-4o-mini"
        resp = WEB_HTTP.post(
            base_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": oai_model, "temperature": 0.1, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=(4, 10),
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
    if not refined or len(refined) > max(len(prev_trn) * 2 + 12, 60):
        return prev_trn
    return refined


# ==============================================================================
# 逐字稿
# ==============================================================================
class TranscriptLogger:
    """即時儲存逐字稿。新增句子只做附加寫入；只有語意校準覆寫時才重寫雙語檔。"""

    def __init__(self, log_dir: Path):
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.bilingual_path = log_dir / f"transcript_{stamp}.txt"
        self.source_only_path = log_dir / f"source_only_{stamp}.txt"
        self.records = []
        self._lock = threading.Lock()
        self.bilingual_path.write_text("", encoding="utf-8")
        self.source_only_path.write_text("", encoding="utf-8")

    @staticmethod
    def _fmt(r) -> str:
        return f"[{r['time']}] [{r['seg_tag']}] ({r['lang']}) {r['src']}\n    -> {r['trn']}\n"

    def append_sentence(self, seg_tag: str, lang: str, src: str, trn: str):
        rec = {"seg_tag": seg_tag, "time": datetime.now().strftime("%H:%M:%S"), "lang": lang, "src": src, "trn": trn}
        with self._lock:
            self.records.append(rec)
            with open(self.bilingual_path, "a", encoding="utf-8") as f:
                f.write(self._fmt(rec))
            with open(self.source_only_path, "a", encoding="utf-8") as f:
                f.write(src + "\n")

    def update_sentence_translation(self, seg_tag: str, new_trn: str):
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
    def __init__(self, ollama_url, llm_model, sub_path, logger, api_key="", cloud_model="gemini-2.0-flash",
                 interim_interval=0.6, refine=True):
        super().__init__(daemon=True)
        self.ollama_url = ollama_url
        self.llm_model = llm_model
        self.sub_path = sub_path
        self.logger = logger
        self.api_key = api_key.strip()
        self.cloud_model = cloud_model.strip() or "gemini-2.0-flash"
        self.interim_interval = interim_interval
        self.refine = refine

        self.lock = threading.Lock()
        self.event = threading.Event()
        self.pending_finals = deque()
        self.latest_interim = None
        self.refine_job = None
        self.latest_seq = 0
        self.next_interim_at = 0.0
        self.context_history = deque(maxlen=4)  # (seg_tag, src, trn)
        self.live_src = {}
        self.live_trn = {}
        self.interim_cache = OrderedDict()      # norm(src) -> 已完整產生的即時譯文
        self.display_seg = ""
        self.cloud_off_until = 0.0
        self._cloud_warned = False

    # ---- 字幕封包 ------------------------------------------------------------
    def _history_items(self, exclude_seg: str = "", limit: int = 3) -> list:
        with self.lock:
            items = [{"segmentId": t, "sourceText": s, "translatedText": tr}
                     for t, s, tr in self.context_history if t != exclude_seg]
        return items[-limit:]

    def _write(self, seg_tag, state, lang, src, trn, history, engine=None, label=None):
        payload = {
            "type": "subtitle", "segmentId": seg_tag, "state": state,
            "sourceLang": lang, "targetLang": "zh-TW",
            "sourceText": src, "translatedText": trn, "history": history,
            "timestamp": int(time.time() * 1000),
        }
        if engine:
            payload["engine"] = engine
            payload["engineLabel"] = label or ""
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
            job = {"seq": self.latest_seq, "seg_tag": seg_tag, "lang": lang, "src": src_text, "is_final": is_final}
            if is_final:
                self.latest_interim = None
                self.pending_finals.append(job)
            else:
                self.latest_interim = job
            self.event.set()

    def _has_pending_finals(self) -> bool:
        with self.lock:
            return bool(self.pending_finals)

    def _cloud_ready(self) -> bool:
        return bool(self.api_key) and time.monotonic() >= self.cloud_off_until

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
                    time.sleep(min(wait, 0.1))  # 即時翻譯節流：兩次之間至少隔 interim_interval
                else:
                    self.event.wait()
                continue

            try:
                if job is not None:
                    self._process_job(job)
                else:
                    self._do_refine(refine_job)
            except Exception as ex:
                print(f"[翻譯錯誤] {_redact(str(ex), self.api_key)}", file=sys.stderr)
            finally:
                if job is not None and not job["is_final"]:
                    self.next_interim_at = time.monotonic() + self.interim_interval

    def _process_job(self, job):
        seg_tag, lang, src, is_final = job["seg_tag"], job["lang"], job["src"], job["is_final"]
        with self.lock:
            ctx_pairs = [(s, t) for _, s, t in self.context_history][-2:]
        gloss_pairs = select_glossary(src)
        keep = [v for _, v in gloss_pairs]
        key = norm_key(src)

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

        if is_final:
            if not self._cloud_ready():
                # 即時翻譯已對「同一段文字」完整翻完時直接沿用，省下一次 LLM 呼叫。
                with self.lock:
                    trn = self.interim_cache.get(key, "")
                if trn:
                    label += " · 沿用即時翻譯"
            else:
                try:
                    raw = cloud_chat(
                        self.api_key, self.cloud_model, build_system_prompt(lang),
                        build_user_prompt(src, ctx_pairs, gloss_pairs, False),
                    )
                    trn = sanitize_translation(src, raw, keep)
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
                while len(self.interim_cache) > 8:
                    self.interim_cache.popitem(last=False)
            on_partial(trn)
            return

        with self.lock:
            prev_entry = self.context_history[-1] if self.context_history else None
            older_pairs = [(s, t) for _, s, t in list(self.context_history)[:-1]]
            self.live_trn[seg_tag] = trn
            hist_trn = re.sub(r"[（(][^）)]{1,8}[）)]\s*$", "", trn).strip() or trn
            self.context_history.append((seg_tag, src, hist_trn))
            while len(self.live_src) > 30:
                oldest = next(iter(self.live_src))
                self.live_src.pop(oldest, None)
                self.live_trn.pop(oldest, None)

        self.logger.append_sentence(seg_tag, lang, src, trn)
        self._write(seg_tag, "final", lang, src, trn, self._history_items(seg_tag), engine, label)
        who = "☁ 線上 AI" if engine == "cloud" else "💻 本機 Ollama"
        print(f"[{seg_tag}] [{who}] ({lang}) {src}\n    => {trn}")

        if self.refine and prev_entry is not None:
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
    def __init__(self, model_name: str, lang: str, prompt, beam: int):
        self.model_name = model_name
        self.fixed_lang = lang or None
        self.prompt = prompt
        self.beam = max(1, beam)
        self.lang_cache = None
        self.device = "cpu"
        self.model = self._load()

    def _load(self):
        for dev, ctype in (("cuda", "float16"), ("cuda", "int8_float16"), ("cpu", "int8")):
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
        kwargs = dict(
            language=lang,
            initial_prompt=self.prompt,
            beam_size=self.beam if final else 1,
            best_of=2,
            temperature=(0.0, 0.2) if final else 0.0,   # 定稿時辨識品質不佳才升溫重試
            repetition_penalty=1.05,                    # 過高(1.15)+no_repeat_ngram 會吃掉真實的疊字與附和
            compression_ratio_threshold=2.4,
            log_prob_threshold=-1.0,
            no_speech_threshold=0.6,
            condition_on_previous_text=False,
            vad_filter=final,
            vad_parameters=dict(min_silence_duration_ms=240, speech_pad_ms=120) if final else None,
        )
        for attempt in range(2):
            try:
                segments, info = self.model.transcribe(audio, **kwargs)
                segs = [
                    Seg(s.start, s.end, s.text)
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
        text = "".join(s.text for s in segs).strip()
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
    return len(re.sub(_PUNCT_RE, "", text))


class LivePipeline:
    def __init__(self, rec: Recognizer, worker: TranslationWorker, vad_threshold: float, max_seg_sec: float):
        self.rec = rec
        self.worker = worker
        self.thr = vad_threshold
        self.max_blocks = max(16, int(max_seg_sec / BLOCK_SEC))
        self.seg_id = 1
        self.recent_finals = deque(maxlen=3)
        self.preroll = []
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
            if len(self.preroll) > 5:
                self.preroll.pop(0)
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

        if backlog > BACKLOG_LIMIT:
            now = time.monotonic()
            if now - self._warned_backlog > 10:
                self._warned_backlog = now
                print(f"[效能] 辨識速度跟不上音訊（積壓 {backlog * BLOCK_SEC:.1f} 秒），暫時略過即時預覽。"
                      "可改用較小的 --asr-model 或降低 --asr-beam。")

        if (self.silence < SHORT_PAUSE_BLOCKS and self.since_eval >= EVAL_EVERY_BLOCKS
                and len(self.blocks) >= 8 and backlog <= BACKLOG_LIMIT):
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
    parser.add_argument("--asr-model", default="large-v3-turbo", help="Whisper 模型: large-v3-turbo, large-v3, medium, small")
    parser.add_argument("--asr-beam", type=int, default=3, help="定稿辨識的 beam size（越小越快，預設 3）")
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
    parser.add_argument("--api-key", default=os.getenv("ONLINE_AI_API_KEY", ""), help="線上 AI API Key（建議改用環境變數）")
    parser.add_argument("--cloud-model", default=os.getenv("ONLINE_AI_MODEL", "gemini-2.0-flash"), help="線上 AI 模型名稱")
    args = parser.parse_args()

    sub_path = Path(args.sub_path).resolve()
    log_dir = Path("logs").resolve()
    logger = TranscriptLogger(log_dir)

    dev_idx = args.device_index if args.device_index is not None else find_input_device("cable output")
    if dev_idx is not None:
        print(f"使用虛擬音源裝置: [{dev_idx}] {sd.query_devices(dev_idx)['name']}")
    else:
        print("未偵測到 CABLE Output，改用系統預設輸入裝置")
    print(f"逐字稿自動存檔位置:\n  - 雙語紀錄: {logger.bilingual_path}\n  - 純原文檔: {logger.source_only_path}")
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
        cache_file = log_dir / "last_streamer_glossary.json"
        terms = {}
        if not args.refresh_glossary and cache_file.exists():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if cached.get("subject") == subj and time.time() - cache_file.stat().st_mtime < 7 * 86400:
                    terms = cached.get("terms") or {}
                    print(f"[OK] 使用 7 天內的「{subj}」詞庫快取（{len(terms)} 組；--refresh-glossary 可重新抓取）")
            except Exception:
                terms = {}
        if not terms:
            status("status-websearch", "loading", f"正在聯網搜尋「{subj}」的綽號、成員與常用梗...",
                   f"正在自動載入「{subj}」專屬關鍵字詞庫...")
            print(f"正在聯網搜尋「{subj}」的相關關鍵字與譯名...")
            terms = fetch_subject_glossary(subj, args.lang, args.ollama_url, args.llm)
            if terms:
                cache_file.write_text(json.dumps({"subject": subj, "terms": terms}, ensure_ascii=False, indent=2), encoding="utf-8")
        if terms:
            SUBJECT_GLOSSARY.update(terms)
            preview = ", ".join(f"{k}->{v}" for k, v in list(terms.items())[:6])
            print(f"[OK] 已載入 {len(terms)} 組「{subj}」關鍵字: {preview} ...")
        else:
            print(f"[提示] 未取得「{subj}」額外詞條，將直接使用預設詞庫。")

    # Whisper 提示詞：主題詞庫優先，再接預設詞庫
    if args.prompt:
        whisper_prompt = args.prompt
    else:
        keys = list(SUBJECT_GLOSSARY.keys()) + [k for k in CUSTOM_GLOSSARY if k not in SUBJECT_GLOSSARY]
        prefix = "한국어 일상 대화, 방송 리액션, 감탄사(아이고, 헐, 헉, 우와, 하하), 의성어와 자연스러운 띄어쓰기, 문장부호. " if args.lang == "ko" else ""
        whisper_prompt = (prefix + ", ".join(keys[:35])) or None

    print(f"正在載入 Faster-Whisper ({args.asr_model}) 與暖機 Ollama ({args.llm})...")
    rec = Recognizer(args.asr_model, args.lang, whisper_prompt, args.asr_beam)
    rec.warmup()

    status("status-warmup", "loading", f"語音模型就緒 · 正在暖機翻譯模型 ({args.llm})...", "正在暖機 LLM 顯存，即將完成...")
    try:
        # 用真正的系統提示暖機，Ollama 會先把這段前綴算好並快取，第一句翻譯更快
        ollama_chat(
            args.ollama_url, args.llm,
            [{"role": "system", "content": build_system_prompt(args.lang)}, {"role": "user", "content": "hi"}],
            {"num_predict": 1, "num_ctx": 2048}, stream=False, timeout=(5, 90),
        )
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            print(f"[警告] Ollama 找不到模型 {args.llm}，請先執行: ollama pull {args.llm}")
        else:
            print(f"[警告] Ollama 暖機失敗: {e}")
    except Exception as e:
        print(f"[警告] Ollama 暖機失敗: {e}")

    worker = TranslationWorker(
        args.ollama_url, args.llm, sub_path, logger, api_key=args.api_key, cloud_model=args.cloud_model,
        interim_interval=args.interim_interval, refine=not args.no_refine,
    )
    worker.start()

    audio_q = queue.Queue()

    def audio_callback(indata, frames, time_info, st):
        audio_q.put(np.clip(indata[:, 0] * args.gain, -0.98, 0.98))

    pipeline = LivePipeline(rec, worker, args.vad_threshold, args.max_seg_sec)

    status("status-ready", "ready", f"模型皆已載入完成 ({args.asr_model} + {args.llm})", "準備好了！請開始播放影片")
    print("完整句偵測換行＋語音內文存檔＋跨句語意校準已啟動！按 Ctrl + C 結束。\n")

    with sd.InputStream(samplerate=SAMPLE_RATE, blocksize=BLOCK_SIZE, channels=1, dtype="float32",
                        device=dev_idx, callback=audio_callback):
        while True:
            block = audio_q.get()
            pipeline.on_block(block, audio_q.qsize())




# ==============================================================================
# 譯文純淨度防護：偵測譯文是否意外殘留韓文諺文，若殘留則強制要求純繁體中文重譯一次
# ==============================================================================
import re as _guard_re

if "_orig_translate_once" not in globals() and "translate_once" in globals():
    _orig_translate_once = translate_once

    def translate_once(*args, **kwargs):
        res = _orig_translate_once(*args, **kwargs)
        if isinstance(res, str) and _guard_re.search(r"[가-힣]{2,}", res):
            # 若模型把不認識的音譯詞用韓文吐回，追加強制指令再試一次
            kw2 = dict(kwargs)
            args_list = list(args)
            if len(args_list) >= 2 and isinstance(args_list[1], str):
                args_list[1] = args_list[1] + " (請全部翻譯成台灣繁體中文，不可保留任何韓文字母)"
            elif "src" in kw2 and isinstance(kw2["src"], str):
                kw2["src"] = kw2["src"] + " (請全部翻譯成台灣繁體中文，不可保留任何韓文字母)"
            retry_res = _orig_translate_once(*args_list, **kw2)
            if isinstance(retry_res, str) and not _guard_re.search(r"[가-힣]{2,}", retry_res):
                return retry_res
        return res




# ==============================================================================
# 防斷頭與防上下文串句後處理
# ==============================================================================
_LAST_FINAL_TGT = ""

if "_orig_process_job_bleed" not in globals() and hasattr(TranslationWorker, "_process_job"):
    _orig_process_job_bleed = TranslationWorker._process_job

    def _safe_process_job_bleed(self, job):
        global _LAST_FINAL_TGT
        _orig_process_job_bleed(self, job)
        if job.get("is_final"):
            with self.lock:
                if self.context_history:
                    _, _, last_t = self.context_history[-1]
                    _LAST_FINAL_TGT = last_t

    TranslationWorker._process_job = _safe_process_job_bleed

if "_orig_do_refine_safe" not in globals() and hasattr(TranslationWorker, "_do_refine"):
    _orig_do_refine_safe = TranslationWorker._do_refine

    def _guarded_do_refine(self, refine_job):
        # 記錄校準前的原譯文，若校準結果變成 "..." 斷頭或變短太多則還原
        old_tgt = refine_job.get("old_tgt", "")
        _orig_do_refine_safe(self, refine_job)
        with self.lock:
            for idx, (tag, s, t) in enumerate(self.context_history):
                if tag == refine_job.get("seg_tag"):
                    if t.endswith("...") or t.endswith("…") or (old_tgt and len(t) < len(old_tgt) * 0.6):
                        self.context_history[idx] = (tag, s, old_tgt)
                    break

    TranslationWorker._do_refine = _guarded_do_refine




# ==============================================================================
# 無人聲 / 純 BGM 幻覺過濾器（阻擋 Whisper 在背景音樂下腦補的片尾字幕與雜訊）
# ==============================================================================
_HALLUCINATION_PATTERNS = [
    r"시청해\s*주셔서\s*감사합니다",
    r"구독과\s*좋아요",
    r"MBC\s*뉴스",
    r"KBS\s*뉴스",
    r"SBS\s*뉴스",
    r"자막\s*제공",
    r"번역\s*제공",
    r"^[\s\W_]+$",
]

def _is_asr_hallucination(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    for pat in _HALLUCINATION_PATTERNS:
        if re.search(pat, t, flags=re.IGNORECASE):
            return True
    return False




# ==============================================================================
# 串流譯文純淨度防護：若 translate_stream 輸出仍混雜 2 個以上韓文字母（如「海원은」），自動強制純繁中重譯
# ==============================================================================
import re as _sguard_re

if "_orig_translate_stream_clean" not in globals() and "translate_stream" in globals():
    _orig_translate_stream_clean = translate_stream

    def translate_stream(*args, **kwargs):
        res = _orig_translate_stream_clean(*args, **kwargs)
        if isinstance(res, str) and _sguard_re.search(r"[\uac00-\ud7a3]{2,}", res):
            args_list = list(args)
            kw2 = dict(kwargs)
            if len(args_list) >= 2 and isinstance(args_list[1], str):
                args_list[1] = args_list[1] + " (全部翻譯成台灣繁體中文，不可殘留韓文字母)"
            elif "src" in kw2 and isinstance(kw2["src"], str):
                kw2["src"] = kw2["src"] + " (全部翻譯成台灣繁體中文，不可殘留韓文字母)"
            retry = _orig_translate_stream_clean(*args_list, **kw2)
            if isinstance(retry, str) and not _sguard_re.search(r"[\uac00-\ud7a3]{2,}", retry):
                return retry
        return res


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已停止 Python 即時翻譯管線，完整逐字稿已保存於 logs 資料夾。")
