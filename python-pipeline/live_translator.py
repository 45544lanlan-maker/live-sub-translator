import argparse
import glob
import json
import os
import queue
import re
import sys
import tempfile
import threading
import time
from collections import deque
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

S2T = str.maketrans({
    "体": "體", "会": "會", "国": "國", "学": "學", "时": "時", "这": "這", "里": "裡", "后": "後",
    "发": "發", "现": "現", "实": "實", "经": "經", "过": "過", "还": "還", "进": "進", "种": "種",
    "样": "樣", "动": "動", "点": "點", "面": "麵", "开": "開", "关": "關", "门": "門", "问": "問",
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
    "变": "變", "换": "換", "修": "修", "设": "設", "计": "計", "划": "劃", "备": "備", "准": "準",
    "确": "確", "决": "決", "选": "選", "择": "擇", "舍": "捨", "弃": "棄", "带": "帶", "收": "收",
    "传": "傳", "递": "遞", "达": "達", "离": "離", "归": "歸", "退": "退", "内": "內", "侧": "側",
    "顶": "頂", "层": "層", "节": "節", "页": "頁", "双": "雙", "个": "個", "只": "隻", "条": "條",
    "张": "張", "块": "塊", "颗": "顆", "盘": "盤", "柜": "櫃", "灯": "燈", "镜": "鏡", "墙": "牆",
    "砖": "磚", "尘": "塵", "烟": "煙", "雾": "霧", "云": "雲", "红": "紅", "黄": "黃", "蓝": "藍",
    "绿": "綠", "银": "銀", "铜": "銅", "铁": "鐵", "钢": "鋼", "铝": "鋁", "锡": "錫", "铅": "鉛"
})

WRITE_LOCK = threading.Lock()

# ==============================================================================
# 【可自由編輯區】專有名詞與韓文慣用語對照表
# 格式： "原文（韓文/英文/日文）": "保留原文或指定台灣繁體中文譯名",
# ==============================================================================
CUSTOM_GLOSSARY = {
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


def fetch_subject_glossary(subject: str, lang: str, ollama_url: str, model: str) -> dict:
    """聯網搜尋直播主／團體的官方譯名、綽號、口頭禪與相關關鍵字，並由本機 LLM 萃取為對照詞庫。"""
    subject = subject.strip()
    if not subject:
        return {}

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }
    collected_snippets = []

    # 1. 查詢多語系 Wikipedia API（取得條目簡介與跨語言官方繁中名稱）
    wiki_langs = []
    for l in [lang, "ko", "ja", "en", "zh"]:
        if l in ("ko", "ja", "en", "zh") and l not in wiki_langs:
            wiki_langs.append(l)

    for wl in wiki_langs[:3]:
        try:
            search_resp = requests.get(
                f"https://{wl}.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": subject,
                    "srlimit": 2,
                    "format": "json",
                },
                headers=headers,
                timeout=6,
            )
            hits = search_resp.json().get("query", {}).get("search", [])
            if not hits:
                continue
            title = hits[0]["title"]
            detail_resp = requests.get(
                f"https://{wl}.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "prop": "extracts|langlinks",
                    "exintro": 1,
                    "explaintext": 1,
                    "lllang": "zh",
                    "redirects": 1,
                    "titles": title,
                    "format": "json",
                },
                headers=headers,
                timeout=6,
            )
            pages = detail_resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                extract = (page.get("extract") or "").strip()
                llinks = page.get("langlinks") or []
                zh_title = llinks[0].get("*") if llinks else ""
                if zh_title:
                    collected_snippets.append(f"[{wl.upper()} Wiki 官方中文名] {title} -> {zh_title}")
                if extract:
                    collected_snippets.append(f"[{wl.upper()} Wiki 簡介] {extract[:600]}")
        except Exception:
            continue

    # 2. 查詢網路搜尋摘要（抓取粉絲別稱、綽號、流行梗、常玩遊戲與合作成員）
    if lang == "ko":
        queries = [f"{subject} 별명 유행어 나무위키", f"{subject} 방송 게임 멤버"]
    elif lang == "ja":
        queries = [f"{subject} 愛称 語録 配信", f"{subject} メンバー ゲーム"]
    else:
        queries = [f"{subject} streamer nicknames catchphrases", f"{subject} 實況主 綽號 梗"]

    for q in queries:
        try:
            ddg_resp = requests.post(
                "https://lite.duckduckgo.com/lite/",
                data={"q": q},
                headers=headers,
                timeout=7,
            )
            if ddg_resp.status_code == 200:
                clean_txt = re.sub(r"<[^>]+>", " ", ddg_resp.text)
                clean_txt = re.sub(r"\s+", " ", clean_txt).strip()
                if clean_txt:
                    collected_snippets.append(f"[搜尋摘要: {q}] {clean_txt[:1100]}")
        except Exception:
            continue

    if not collected_snippets:
        return {}

    raw_context = "\n".join(collected_snippets)[:3500]
    extract_prompt = (
        f"你現在要為即時語音字幕系統建立「{subject}」的專屬詞庫。\n"
        "請根據以下網路搜尋資料，萃取出 15 到 25 個在觀看此實況主／團體直播時最常出現的關鍵字，"
        "包含：本名與藝名、粉絲綽號、團體成員名、粉絲名、招牌口頭禪／流行梗、常玩的遊戲或專屬企劃名稱。\n"
        "輸出格式必須為純 JSON 物件（Key 為直播中的原文詞彙，Value 為對應的台灣繁體中文譯名或應保留的英文原名）。\n"
        "只輸出合法 JSON，不要加任何 markdown 標記或解釋文字。\n\n"
        f"【搜尋資料】\n{raw_context}"
    )

    try:
        llm_resp = requests.post(
            f"{ollama_url.rstrip('/')}/api/chat",
            json={
                "model": model,
                "stream": False,
                "format": "json",
                "keep_alive": "30m",
                "options": {"temperature": 0.1, "num_predict": 500, "num_ctx": 3072},
                "messages": [{"role": "user", "content": extract_prompt}],
            },
            timeout=(5, 45),
        )
        llm_resp.raise_for_status()
        content = llm_resp.json().get("message", {}).get("content", "{}").strip()
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            result = {}
            for k, v in parsed.items():
                ks = str(k).strip()
                vs = str(v).strip().translate(S2T)
                if 1 <= len(ks) <= 25 and 1 <= len(vs) <= 25:
                    result[ks] = vs
            return result
    except Exception as ex:
        print(f"[警告] 聯網詞庫萃取失敗（將沿用預設詞庫）: {ex}")
    return {}


def build_glossary_prompt_text() -> str:
    if not CUSTOM_GLOSSARY:
        return ""
    nl = chr(10)
    lines = [f"  * {src} -> {dst}" for src, dst in CUSTOM_GLOSSARY.items()]
    return (
        nl + "【自訂專有名詞與慣用語對照表（最高優先級，出現時請務必採用右側指定譯法）】" + nl
        + nl.join(lines)
        + nl
    )


# 完整句判定規則：結尾標點 + 韓/日/英常見句尾終結詞
TERMINAL_PUNCT = (".", "?", "!", "。", "？", "！")
KO_ENDINGS = (
    "다", "요", "죠", "까", "네", "군", "구나", "잖아", "거든",
    "세요", "십시오", "할게", "할래", "했어", "됐어", "맞아", "아니야",
    "있어", "없어", "같아", "싶어", "봐", "줘", "해", "지"
)
JA_ENDINGS = (
    "です", "ます", "ました", "ません", "でした", "だ", "た",
    "ね", "よ", "よね", "か", "な", "わ", "ぞ", "ぜ", "かな"
)


def is_complete_sentence(text: str, lang: str) -> bool:
    s = text.strip()
    if len(s) < 1:
        return False
    # 若結尾是逗號或頓號，代表句子還沒講完
    if s.endswith((",", "，", "、", "…", "...")):
        return False
    if s.endswith(TERMINAL_PUNCT):
        return True
    cleaned = re.sub(r'["\'」』）\)]+$', '', s)
    if lang == "ko" and len(cleaned) >= 4:
        return cleaned.endswith(KO_ENDINGS)
    if lang == "ja" and len(cleaned) >= 4:
        return cleaned.endswith(JA_ENDINGS)
    return False


def split_completed_sentences(text: str, lang: str):
    """若單次累積音訊中包含多句完整話，拆分為已完成句列表與未完成尾巴。"""
    s = text.strip()
    if not s:
        return [], ""
    parts = re.split(r'(?<=[.?!。？！])\s*', s)
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) <= 1:
        if is_complete_sentence(s, lang):
            return [s], ""
        return [], s

    completed = []
    for p in parts[:-1]:
        completed.append(p)
    last = parts[-1]
    if is_complete_sentence(last, lang):
        completed.append(last)
        return completed, ""
    return completed, last


SILENCE_HALLUCINATIONS = {
    "감사합니다", "시청해주셔서감사합니다", "구독과좋아요", "mbc뉴스",
    "자막제공", "한글자막", "thankyouforwatching", "subtitlesby",
    "ご視聴ありがとうございました", "チャンネル登録よろしくお願いします",
}

def is_valid_speech_text(text: str) -> bool:
    cleaned = re.sub(r"[\s.,?!。？！、~～♪♫\[\]()（）\"'「」『』]+", "", text).lower()
    if len(cleaned) < 2:
        return False
    if cleaned in SILENCE_HALLUCINATIONS:
        return False
    # 過濾純重複單字（例如 "아아아아" 或 "ええええ"）
    if len(set(cleaned)) == 1 and len(cleaned) >= 3:
        return False
    return True


def is_duplicate_utterance(candidate: str, recent_list) -> bool:
    if not is_valid_speech_text(candidate):
        return True
    punct_pat = r"[\s.,?!。？！、\"'「」『』]+"
    norm_c = re.sub(punct_pat, "", candidate).lower()
    if len(norm_c) < 1:
        return True
    for prev in recent_list:
        norm_p = re.sub(punct_pat, "", prev).lower()
        if not norm_p:
            continue
        if norm_c == norm_p or (len(norm_c) >= 4 and norm_c in norm_p):
            return True
        shorter, longer = (norm_c, norm_p) if len(norm_c) <= len(norm_p) else (norm_p, norm_c)
        if len(shorter) >= 4:
            common = sum(1 for ch in shorter if ch in longer)
            if (common / len(shorter)) >= 0.85 and abs(len(longer) - len(shorter)) <= 4:
                return True
    return False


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


def build_system_prompt(lang: str) -> str:
    lang_rules = ""
    if lang == "ko":
        lang_rules = (
            "\n【韓文專屬語意與聽寫修正規則】\n"
            "- 語音辨識常將韓文連音或同音字聽錯（例如 시드니 聽成 시디니/시대이、헤메 聽成 헤매、조식 聽成 쭛쯔）：請先依發音與前後文還原正確韓文原意再翻譯。\n"
            "- 對話問答人稱規則：對方問「언니 피곤해 보여요?（歐尼你看起來很累嗎？）」時，回答「아니요 안 피곤해요」是第一人稱「不，我不累」，切勿翻成第三人稱「她」。\n"
            "- 韓綜高頻縮寫：헤메/헤매＝妝髮、언니＝歐尼（或姐姐）。\n"
        )
    elif lang == "ja":
        lang_rules = (
            "\n【日文專屬語意與聽寫修正規則】\n"
            "- 語音辨識常混淆日文同音漢字或將助詞切錯：請先依前後文還原正確語意再翻譯。\n"
            "- 讀完整句再決定肯定或否定語氣，翻成自然台灣口語。\n"
        )

    return (
        "你是台灣專業即時字幕翻譯員。請將【請翻譯此句】的原文精準翻譯為自然流暢的台灣繁體中文。\n"
        "絕對嚴格規則：\n"
        "0. 【嚴禁串句與搬運前文】你只能翻譯【請翻譯此句】裡的那一句話！譯文長度必須與該句原文相當，絕對禁止把【前文脈絡】的內容抄進譯文裡，也禁止憑空腦補還沒出現的下一句。\n"
        "1. 【多人對話區隔】若同一句中包含明顯一問一答（不同人接話），可用全形斜線「／」自然區隔不同人的發言。\n"
        "2. 保留品牌、團體、英文縮寫與未有固定譯名之英文專有名詞（例如 TWICE、ONCE、Steam、LoL）；但韓文中的外來語食物或名詞（如 포켓、미트 파이、아사이볼）必須翻成繁體中文，嚴禁輸出日文片假名（如 ア、ッ）或羅馬拼音（如 Poketto）。\n"
        "3. 僅當原文明確出現笑聲（하하、크크、푸흡）或嘆氣（에휴）時，才可在句尾加一次（笑）或（嘆氣）；嚴禁在一般對話句尾無故重複加上（噗哧）等括號音效。\n"
        "4. 僅輸出繁體中文譯文，嚴禁輸出任何雙引號（\"），絕對不可輸出簡體字。"
        + lang_rules
        + build_glossary_prompt_text()
    )


def translate_with_cloud(
    api_key: str,
    cloud_model: str,
    lang: str,
    text: str,
    context_history: list,
    custom_task_prompt: str = "",
) -> str:
    """呼叫線上 AI（自動辨識 Google / Groq / OpenRouter / GitHub Models / OpenAI）進行高精準度翻譯。"""
    api_key = api_key.strip()
    if not api_key:
        return ""

    sys_prompt = custom_task_prompt if custom_task_prompt else build_system_prompt(lang)
    if custom_task_prompt:
        user_prompt = text
    elif context_history:
        ctx_lines = "\n".join(f"- {s} => {t}" for s, t in context_history)
        user_prompt = f"【前文脈絡（僅供語意連貫參考，勿重複輸出）】\n{ctx_lines}\n\n【請翻譯此句】\n{text}"
    else:
        user_prompt = f"【請翻譯此句】\n{text}"

    # 1. Google Gemini / Vertex AI Express (AIza 或 AQ. 開頭)
    if api_key.startswith(("AIza", "AQ.")):
        model_name = cloud_model if (cloud_model and cloud_model.startswith("gemini")) else "gemini-3-flash-preview"
        payload = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 220},
        }
        endpoints = (
            [
                f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model_name}:generateContent?key={api_key}",
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}",
            ]
            if api_key.startswith("AQ.")
            else [
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}",
                f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model_name}:generateContent?key={api_key}",
            ]
        )
        resp = None
        last_err = None
        for url in endpoints:
            try:
                r = requests.post(url, json=payload, timeout=(4, 12))
                if r.status_code in (400, 401, 403, 404):
                    last_err = requests.HTTPError(f"HTTP {r.status_code}: {r.text[:160]}")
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
        raw_out = "".join(p.get("text", "") for p in parts)

    # 2. OpenAI 相容雲端端點（Groq / OpenRouter / GitHub Models / OpenAI）
    else:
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

        resp = requests.post(
            base_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": oai_model,
                "temperature": 0.1,
                "max_tokens": 220,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=(4, 12),
        )
        resp.raise_for_status()
        choices = resp.json().get("choices") or []
        raw_out = choices[0].get("message", {}).get("content", "") if choices else ""

    cleaned = raw_out.strip().strip('"「『」』').translate(S2T)
    return cleaned.splitlines()[0].strip() if cleaned else ""


def translate_stream(
    ollama_url: str,
    model: str,
    lang: str,
    text: str,
    context_history: list,
    is_interim: bool,
    on_chunk,
    cancel_check=None,
):
    sys_prompt = build_system_prompt(lang)
    if context_history:
        ctx_lines = "\n".join(f"- {s} => {t}" for s, t in context_history)
        stage_note = "（講者仍在累積此句中，請先就目前半句給出暫時翻譯）" if is_interim else "（完整句子已結束換行，請結合前文脈絡給出最準確的整句譯文）"
        user_prompt = f"【前文脈絡（僅供語意連貫參考，勿重複輸出）】\n{ctx_lines}\n\n【請翻譯此句】{stage_note}\n{text}"
    else:
        user_prompt = f"【請翻譯此句】\n{text}"

    resp = requests.post(
        f"{ollama_url.rstrip('/')}/api/chat",
        json={
            "model": model,
            "stream": True,
            "keep_alive": "30m",
            "options": {"temperature": 0.05, "top_p": 0.85, "num_predict": 160, "num_ctx": 2048},
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
        stream=True,
        timeout=(5, 60),
    )
    resp.raise_for_status()
    full = ""
    last_emit = 0.0
    for line in resp.iter_lines(decode_unicode=True):
        if cancel_check and cancel_check():
            resp.close()
            return ""
        if not line:
            continue
        obj = json.loads(line)
        token = obj.get("message", {}).get("content", "")
        if token:
            full += token
            now = time.time()
            if now - last_emit >= 0.08:
                last_emit = now
                cleaned = full.strip().strip('"「『」』').translate(S2T)
                if cleaned:
                    on_chunk(cleaned)
    return full.strip().strip('"「『」』').translate(S2T)


def refine_previous_with_next(
    ollama_url: str,
    model: str,
    lang: str,
    older_context: list,
    prev_src: str,
    prev_trn: str,
    curr_src: str,
    curr_trn: str,
) -> str:
    """結合剛完成的下一句語境，回頭校準前一句的翻譯語意。"""
    sys_prompt = (
        build_system_prompt(lang)
        + "\n【跨句語意回溯校準任務】\n"
        "你現在同時看到【前一句】與緊接在後的【下一句】。"
        "請根據下一句揭露的完整語境，修正【前一句】可能省略的主語、代名詞、時態或同音誤譯；但若明顯是【另一位講者】的接話或回答，請保持前一句原本的說話者視角，切勿強行竄改。"
        "只輸出修正後的【前一句】繁體中文譯文（單行純文字），不要輸出下一句的翻譯，也不要加任何解釋。"
    )
    ctx_block = ""
    if older_context:
        ctx_block = "【更早脈絡】\n" + "\n".join(f"- {s} => {t}" for s, t in older_context) + "\n\n"

    user_prompt = (
        f"{ctx_block}"
        f"【前一句原文】{prev_src}\n"
        f"【前一句初版譯文】{prev_trn}\n"
        f"【緊接的下一句原文】{curr_src}\n"
        f"【緊接的下一句譯文】{curr_trn}\n\n"
        "請輸出語意校準後的【前一句】繁體中文譯文："
    )
    resp = requests.post(
        f"{ollama_url.rstrip('/')}/api/chat",
        json={
            "model": model,
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.05, "top_p": 0.85, "num_predict": 140, "num_ctx": 2048},
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
        timeout=(5, 45),
    )
    resp.raise_for_status()
    refined = resp.json().get("message", {}).get("content", "").strip().strip('"「『」』').translate(S2T)
    # 防止模型異常輸出多行或過長內容
    refined = refined.splitlines()[0].strip() if refined else ""
    if not refined or len(refined) > max(len(prev_trn) * 2 + 12, 60):
        return prev_trn
    return refined


class TranscriptLogger:
    """即時儲存完整語音原文逐字稿與雙語對照紀錄（支援回溯語意修正覆寫）。"""
    def __init__(self, log_dir: Path):
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.bilingual_path = log_dir / f"transcript_{stamp}.txt"
        self.source_only_path = log_dir / f"source_only_{stamp}.txt"
        self.records = []  # list of dict: {seg_tag, time, lang, src, trn}
        self._flush_files()

    def append_sentence(self, seg_tag: str, lang: str, src: str, trn: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.records.append({
            "seg_tag": seg_tag,
            "time": ts,
            "lang": lang,
            "src": src,
            "trn": trn,
        })
        self._flush_files()

    def update_sentence_translation(self, seg_tag: str, new_trn: str):
        for rec in reversed(self.records):
            if rec["seg_tag"] == seg_tag:
                rec["trn"] = new_trn
                break
        self._flush_files()

    def _flush_files(self):
        bilingual_lines = [
            f"[{r['time']}] [{r['seg_tag']}] ({r['lang']}) {r['src']}\n    -> {r['trn']}"
            for r in self.records
        ]
        source_lines = [r["src"] for r in self.records]
        self.bilingual_path.write_text("\n".join(bilingual_lines) + ("\n" if bilingual_lines else ""), encoding="utf-8")
        self.source_only_path.write_text("\n".join(source_lines) + ("\n" if source_lines else ""), encoding="utf-8")


class TranslationWorker(threading.Thread):
    def __init__(self, ollama_url: str, llm_model: str, sub_path: Path, logger: TranscriptLogger, api_key: str = "", cloud_model: str = "gemini-2.0-flash"):
        super().__init__(daemon=True)
        self.ollama_url = ollama_url
        self.llm_model = llm_model
        self.sub_path = sub_path
        self.logger = logger
        self.api_key = api_key.strip()
        self.cloud_model = cloud_model.strip() or "gemini-2.0-flash"
        self._cloud_warned = False
        self.lock = threading.Lock()
        self.event = threading.Event()
        self.pending_finals = deque()
        self.latest_interim = None
        self.latest_seq = 0
        self.context_history = deque(maxlen=4)  # list of (seg_tag, src, trn)
        self.latest_src_by_seg = {}
        self.latest_trn_by_seg = {}

    def _get_history_locked(self, exclude_seg: str = "", limit: int = 3) -> list:
        items = [
            {"segmentId": tag, "sourceText": s, "translatedText": t}
            for tag, s, t in self.context_history
            if tag != exclude_seg
        ]
        return items[-limit:]

    def update_live_source(self, seg_tag: str, detected_lang: str, src_text: str):
        with self.lock:
            self.latest_src_by_seg[seg_tag] = src_text
            current_trn = self.latest_trn_by_seg.get(seg_tag, "聆聽完整句中...")
            history_items = self._get_history_locked(exclude_seg=seg_tag)
        atomic_write_subtitle(self.sub_path, {
            "type": "subtitle",
            "segmentId": seg_tag,
            "state": "interim",
            "sourceLang": detected_lang,
            "targetLang": "zh-TW",
            "sourceText": src_text,
            "translatedText": current_trn,
            "history": history_items,
            "timestamp": int(time.time() * 1000),
        })

    def submit(self, seg_tag: str, detected_lang: str, src_text: str, is_final: bool):
        with self.lock:
            self.latest_seq += 1
            seq = self.latest_seq
            self.latest_src_by_seg[seg_tag] = src_text
            job = {
                "seq": seq,
                "seg_tag": seg_tag,
                "lang": detected_lang,
                "src": src_text,
                "is_final": is_final,
            }
            if is_final:
                self.latest_interim = None
                self.pending_finals.append(job)
            else:
                self.latest_interim = job
            self.event.set()

    def _has_newer_work(self, my_seq: int, is_final: bool) -> bool:
        if is_final:
            return False
        with self.lock:
            return self.latest_seq > my_seq or len(self.pending_finals) > 0

    def run(self):
        while True:
            self.event.wait()
            with self.lock:
                if self.pending_finals:
                    job = self.pending_finals.popleft()
                elif self.latest_interim is not None:
                    job = self.latest_interim
                    self.latest_interim = None
                else:
                    self.event.clear()
                    continue

            seg_tag = job["seg_tag"]
            detected_lang = job["lang"]
            src_text = job["src"]
            is_final = job["is_final"]
            seq = job["seq"]

            with self.lock:
                ctx_pairs = [(s, t) for _, s, t in self.context_history]

            try:
                def on_partial(partial_trn: str):
                    with self.lock:
                        self.latest_trn_by_seg[seg_tag] = partial_trn
                        live_src = self.latest_src_by_seg.get(seg_tag, src_text)
                        history_items = self._get_history_locked(exclude_seg=seg_tag)
                    atomic_write_subtitle(self.sub_path, {
                        "type": "subtitle",
                        "segmentId": seg_tag,
                        "state": "interim",
                        "sourceLang": detected_lang,
                        "targetLang": "zh-TW",
                        "sourceText": live_src,
                        "translatedText": partial_trn,
                        "history": history_items,
                        "timestamp": int(time.time() * 1000),
                    })

                final_trn = ""
                used_engine = "local"
                used_engine_label = f"本機 Ollama ({self.llm_model})"
                if is_final and getattr(self, "api_key", ""):
                    try:
                        final_trn = translate_with_cloud(
                            self.api_key,
                            self.cloud_model,
                            detected_lang,
                            src_text,
                            ctx_pairs,
                        )
                        if final_trn:
                            used_engine = "cloud"
                            used_engine_label = f"線上 AI ({self.cloud_model})"
                    except Exception as cloud_ex:
                        if not getattr(self, "_cloud_warned", False):
                            self._cloud_warned = True
                            print(f"[提示] 線上 AI 暫時無法連線（自動切換本機備援）: {cloud_ex}")
                if not final_trn:
                    used_engine = "local"
                    used_engine_label = f"本機 Ollama ({self.llm_model})"
                    final_trn = translate_stream(
                        self.ollama_url,
                        self.llm_model,
                        detected_lang,
                        src_text,
                        ctx_pairs,
                        is_interim=not is_final,
                        on_chunk=on_partial,
                        cancel_check=lambda: self._has_newer_work(seq, is_final),
                    )

                if not final_trn:
                    continue

                if is_final:
                    with self.lock:
                        prev_entry = self.context_history[-1] if self.context_history else None
                        older_pairs = [(s, t) for _, s, t in list(self.context_history)[:-1]]
                        self.latest_trn_by_seg[seg_tag] = final_trn
                        clean_hist_trn = re.sub(r"[（(][^）)]{1,8}[）)]\s*$", "", final_trn).strip() or final_trn
                        self.context_history.append((seg_tag, src_text, clean_hist_trn))
                        if len(self.latest_src_by_seg) > 30:
                            oldest = next(iter(self.latest_src_by_seg))
                            self.latest_src_by_seg.pop(oldest, None)
                            self.latest_trn_by_seg.pop(oldest, None)

                    # 儲存並換行印出完整句
                    self.logger.append_sentence(seg_tag, detected_lang, src_text, final_trn)
                    with self.lock:
                        history_items = self._get_history_locked(exclude_seg=seg_tag)
                    atomic_write_subtitle(self.sub_path, {
                        "type": "subtitle",
                        "segmentId": seg_tag,
                        "state": "final",
                            "engine": used_engine,
                            "engineLabel": used_engine_label,
                        "sourceLang": detected_lang,
                        "targetLang": "zh-TW",
                        "sourceText": src_text,
                        "translatedText": final_trn,
                        "history": history_items,
                        "timestamp": int(time.time() * 1000),
                    })
                    print(f"[{seg_tag}] [{"☁ 線上 AI" if used_engine == "cloud" else "💻 本機 Ollama"}] ({detected_lang}) {src_text}\n    => {final_trn}")

                    # 若目前沒有堆積待翻句，順勢結合本句語境回頭校準前一句的翻譯語意并同步更新視窗
                    with self.lock:
                        queue_idle = len(self.pending_finals) == 0
                    if prev_entry is not None and queue_idle:
                        prev_tag, prev_src, prev_trn = prev_entry
                        refined_prev = refine_previous_with_next(
                            self.ollama_url,
                            self.llm_model,
                            detected_lang,
                            older_pairs,
                            prev_src,
                            prev_trn,
                            src_text,
                            final_trn,
                        )
                        if refined_prev and refined_prev != prev_trn:
                            with self.lock:
                                for idx in range(len(self.context_history)):
                                    if self.context_history[idx][0] == prev_tag:
                                        self.context_history[idx] = (prev_tag, prev_src, refined_prev)
                                        break
                                updated_history = self._get_history_locked(exclude_seg=seg_tag)
                            self.logger.update_sentence_translation(prev_tag, refined_prev)
                            atomic_write_subtitle(self.sub_path, {
                                "type": "subtitle",
                                "segmentId": seg_tag,
                                "state": "final",
                            "engine": used_engine,
                            "engineLabel": used_engine_label,
                                "sourceLang": detected_lang,
                                "targetLang": "zh-TW",
                                "sourceText": src_text,
                                "translatedText": final_trn,
                                "history": updated_history,
                                "timestamp": int(time.time() * 1000),
                            })
                            print(f"    [語意校準 {prev_tag}] => {refined_prev}")
                else:
                    on_partial(final_trn)

            except Exception as ex:
                print(f"[翻譯錯誤] {ex}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--asr-model", default="large-v3-turbo", help="Whisper 模型: large-v3-turbo, large-v3, medium, small")
    parser.add_argument("--lang", default="", help="來源語言代碼: ja, ko, en（留空自動偵測）")
    parser.add_argument("--llm", default=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"))
    parser.add_argument("--ollama-url", default=os.getenv("OLLAMA_API_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--device-index", type=int, default=None)
    parser.add_argument("--gain", type=float, default=1.5)
    parser.add_argument("--sub-path", default="windows-client/live-sub.json")
    parser.add_argument("--prompt", default="", help="Whisper 專有名詞提示詞")
    parser.add_argument("--subject", default="", help="正在觀看的直播主或團體名稱（自動聯網抓詞庫）")
    parser.add_argument("--api-key", default=os.getenv("ONLINE_AI_API_KEY", ""), help="線上 AI API Key")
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
    atomic_write_subtitle(sub_path, {
        "type": "status",
        "segmentId": "status-init",
        "state": "loading",
        "sourceLang": args.lang or "auto",
        "targetLang": "zh-TW",
        "sourceText": f"正在載入語音辨識模型 ({args.asr_model})...",
        "translatedText": "系統載入中，請稍候...",
        "history": [],
        "timestamp": int(time.time() * 1000),
    })
    if args.subject.strip():
        subj_name = args.subject.strip()
        atomic_write_subtitle(sub_path, {
            "type": "status",
            "segmentId": "status-websearch",
            "state": "loading",
            "sourceLang": args.lang or "auto",
            "targetLang": "zh-TW",
            "sourceText": f"正在聯網搜尋「{subj_name}」的綽號、成員與常用梗...",
            "translatedText": f"正在自動載入「{subj_name}」專屬關鍵字詞庫...",
            "history": [],
            "timestamp": int(time.time() * 1000),
        })
        print(f"正在聯網搜尋「{subj_name}」的相關關鍵字與譯名...")
        fetched_terms = fetch_subject_glossary(subj_name, args.lang, args.ollama_url, args.llm)
        if fetched_terms:
            CUSTOM_GLOSSARY.update(fetched_terms)
            cache_file = log_dir / "last_streamer_glossary.json"
            cache_file.write_text(json.dumps({"subject": subj_name, "terms": fetched_terms}, ensure_ascii=False, indent=2), encoding="utf-8")
            preview = ", ".join(f"{k}->{v}" for k, v in list(fetched_terms.items())[:6])
            print(f"[OK] 已自動載入 {len(fetched_terms)} 組「{subj_name}」關鍵字: {preview} ...")
        else:
            print(f"[提示] 未抓到「{subj_name}」額外網路詞條，將直接使用預設詞庫。")

    print(f"正在載入 Faster-Whisper ({args.asr_model}) 與暖機 Ollama ({args.llm})...")
    asr = None
    for dev, ctype in [("cuda", "int8_float16"), ("cuda", "float16"), ("cpu", "int8")]:
        try:
            asr = WhisperModel(args.asr_model, device=dev, compute_type=ctype)
            print(f"  -> Whisper ({args.asr_model}) 已載入 [{dev.upper()} / {ctype}]")
            break
        except Exception:
            continue
    if asr is None:
        raise RuntimeError(f"無法載入 Whisper 模型: {args.asr_model}")

    atomic_write_subtitle(sub_path, {
        "type": "status",
        "segmentId": "status-warmup",
        "state": "loading",
        "sourceLang": args.lang or "auto",
        "targetLang": "zh-TW",
        "sourceText": f"語音模型就緒 · 正在暖機翻譯模型 ({args.llm})...",
        "translatedText": "正在暖機 LLM 顯存，即將完成...",
        "history": [],
        "timestamp": int(time.time() * 1000),
    })
    try:
        requests.post(
            f"{args.ollama_url.rstrip('/')}/api/chat",
            json={"model": args.llm, "stream": False, "keep_alive": "30m", "options": {"num_predict": 1}, "messages": [{"role": "user", "content": "hi"}]},
            timeout=(5, 45),
        )
    except Exception as e:
        print(f"[警告] Ollama 暖機失敗: {e}")

    worker = TranslationWorker(args.ollama_url, args.llm, sub_path, logger, api_key=args.api_key, cloud_model=args.cloud_model)
    worker.start()

    audio_q = queue.Queue()
    sample_rate = 16000
    block_size = 1024  # 64ms

    def audio_callback(indata, frames, time_info, status):
        chunk = np.clip(indata[:, 0] * args.gain, -0.98, 0.98).copy()
        audio_q.put(chunk)

    default_prompt = (
        args.prompt
        if args.prompt
        else (
            ("한국어 일상 대화, 방송 리액션, 감탄사(아이고, 헐, 헉, 우와, 하하), 의성어와 자연스러운 띄어쓰기, 문장부호. " if args.lang == "ko" else "")
            + ", ".join(list(CUSTOM_GLOSSARY.keys())[:35])
        ) or None
    )

    def run_asr(audio_np: np.ndarray, use_vad: bool, is_final_pass: bool = False):
        nonlocal asr
        dyn_prompt = default_prompt

        kwargs = dict(
            language=args.lang or None,
            initial_prompt=dyn_prompt,
            beam_size=4 if is_final_pass else 1,
            best_of=4 if is_final_pass else 1,
            temperature=0.0,
            repetition_penalty=1.15,
            no_repeat_ngram_size=3,
            compression_ratio_threshold=2.2,
            no_speech_threshold=0.65,
            vad_filter=use_vad,
            condition_on_previous_text=False,
        )
        if use_vad:
            kwargs["vad_parameters"] = {"min_silence_duration_ms": 240}
        try:
            segments, info = asr.transcribe(audio_np, **kwargs)
            return "".join(s.text for s in segments).strip(), (args.lang or info.language)
        except RuntimeError as rt_err:
            if "cublas" in str(rt_err).lower() or "cudnn" in str(rt_err).lower():
                print(f"[警告] CUDA 執行庫異常 ({rt_err})，切換至 CPU INT8...")
                asr = WhisperModel(args.asr_model, device="cpu", compute_type="int8")
                segments, info = asr.transcribe(audio_np, **kwargs)
                return "".join(s.text for s in segments).strip(), (args.lang or info.language)
            raise

    atomic_write_subtitle(sub_path, {
        "type": "status",
        "segmentId": "status-ready",
        "state": "ready",
        "sourceLang": args.lang or "auto",
        "targetLang": "zh-TW",
        "sourceText": f"模型皆已載入完成 ({args.asr_model} + {args.llm})",
        "translatedText": "準備好了！請開始播放影片",
        "history": [],
        "timestamp": int(time.time() * 1000),
    })
    print("完整句偵測換行＋語音內文存檔＋跨句語意校準已啟動！按 Ctrl + C 結束。\n")
    seg_id = 1
    in_speech = False
    sentence_blocks = []
    preroll = []
    silence_blocks = 0
    blocks_since_eval = 0
    last_interim_src = ""
    recent_final_srcs = deque(maxlen=3)

    with sd.InputStream(samplerate=sample_rate, blocksize=block_size, channels=1, dtype="float32", device=dev_idx, callback=audio_callback):
        while True:
            block = audio_q.get()
            rms = float(np.sqrt(np.mean(block ** 2)))
            is_voice = rms >= 0.003

            if not in_speech:
                preroll.append(block)
                if len(preroll) > 5:
                    preroll.pop(0)
                if is_voice:
                    in_speech = True
                    sentence_blocks = list(preroll)
                    preroll.clear()
                    silence_blocks = 0
                    blocks_since_eval = 0
                    last_interim_src = ""
                continue

            sentence_blocks.append(block)
            blocks_since_eval += 1
            silence_blocks = 0 if is_voice else (silence_blocks + 1)

            seg_tag = f"seg-{seg_id:04d}"

            # 1. 講話進行中：每 ~0.45 秒更新即時預覽
            if silence_blocks < 4 and blocks_since_eval >= 7 and len(sentence_blocks) >= 8:
                blocks_since_eval = 0
                audio_np = np.concatenate(sentence_blocks)
                src_text, detected_lang = run_asr(audio_np, use_vad=False, is_final_pass=False)
                if src_text and src_text != last_interim_src:
                    last_interim_src = src_text
                    # 若多人連續接話超過 ~1.5 秒且已出現完整句，不等長停頓直接先行結算已完成的句子
                    if len(sentence_blocks) >= 24:
                        comp_now, rem_now = split_completed_sentences(src_text, detected_lang)
                        if comp_now and rem_now:
                            for comp_sent in comp_now:
                                if is_duplicate_utterance(comp_sent, recent_final_srcs):
                                    continue
                                recent_final_srcs.append(comp_sent)
                                cur_tag = f"seg-{seg_id:04d}"
                                worker.update_live_source(cur_tag, detected_lang, comp_sent)
                                worker.submit(cur_tag, detected_lang, comp_sent, is_final=True)
                                seg_id += 1
                            # 僅保留極短 0.25 秒（4 blocks）銜接，徹底避免重聽上一句尾巴
                            sentence_blocks = sentence_blocks[-4:]
                            last_interim_src = rem_now
                            worker.update_live_source(f"seg-{seg_id:04d}", detected_lang, rem_now)
                            continue

                    worker.update_live_source(seg_tag, detected_lang, src_text)
                    worker.submit(seg_tag, detected_lang, src_text, is_final=False)

            # 2. 偵測短停頓（~0.26秒）、長停頓（~0.9秒）或多人連續講滿 ~5.1 秒（80 blocks）時結算
            should_check_boundary = (silence_blocks == 4) or (silence_blocks >= 14) or (len(sentence_blocks) >= 80)
            if should_check_boundary:
                audio_np = np.concatenate(sentence_blocks)
                src_text, detected_lang = run_asr(audio_np, use_vad=True, is_final_pass=True)

                if not src_text:
                    if silence_blocks >= 14:
                        in_speech = False
                        sentence_blocks = []
                        silence_blocks = 0
                    continue

                completed_list, remainder = split_completed_sentences(src_text, detected_lang)
                force_flush = (silence_blocks >= 14) or (len(sentence_blocks) >= 80)

                if completed_list or force_flush:
                    if force_flush and remainder:
                        completed_list.append(remainder)
                        remainder = ""

                    for comp_sent in completed_list:
                        if is_duplicate_utterance(comp_sent, recent_final_srcs):
                            continue
                        recent_final_srcs.append(comp_sent)
                        cur_tag = f"seg-{seg_id:04d}"
                        worker.update_live_source(cur_tag, detected_lang, comp_sent)
                        worker.submit(cur_tag, detected_lang, comp_sent, is_final=True)
                        seg_id += 1

                    if remainder and not force_flush and not is_duplicate_utterance(remainder, recent_final_srcs):
                        # 僅保留極短 0.25 秒（4 blocks）銜接下一位講者，不重聽前一句尾音
                        sentence_blocks = sentence_blocks[-4:]
                        silence_blocks = 0
                        blocks_since_eval = 0
                        last_interim_src = remainder
                        next_tag = f"seg-{seg_id:04d}"
                        worker.update_live_source(next_tag, detected_lang, remainder)
                        worker.submit(next_tag, detected_lang, remainder, is_final=False)
                    else:
                        in_speech = False
                        sentence_blocks = []
                        silence_blocks = 0
                        blocks_since_eval = 0
                        last_interim_src = ""
                else:
                    if src_text != last_interim_src:
                        last_interim_src = src_text
                        worker.update_live_source(seg_tag, detected_lang, src_text)
                        worker.submit(seg_tag, detected_lang, src_text, is_final=False)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已停止 Python 即時翻譯管線，完整逐字稿已保存於 logs 資料夾。")
