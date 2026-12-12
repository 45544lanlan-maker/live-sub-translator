# -*- coding: utf-8 -*-
"""
Gemini 原生音訊即時聽譯引擎（google-genai >= 3.8.0 Interactions API）。

直接將 16 kHz PCM 語音片段送入多模態 Gemini 模型（gemini-4-hydrogen / gemini-3.5-flash-lite），
單次呼叫同步完成「原音聽寫 + 結合前 4 句對話脈絡與專屬詞庫的台灣繁體中文翻譯」，
徹底消除傳統「Whisper 聽錯 -> 小模型錯上加錯」的雙重誤差；
若網路中斷或 API 配額不足，管線會自動將同一段音訊無縫交由本機 Whisper + Ollama 處理。
"""

import argparse
import base64
import io
import json
import os
import re
import sys
import wave
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from security import redact_secrets

DEFAULT_GEMINI_AUDIO_MODEL = "gemini-4-hydrogen"
FAST_GEMINI_AUDIO_MODEL = "gemini-3.5-flash-lite"

_LEGACY_PREFIXES = (
    "gemini-2.5",
    "gemini-2.0",
    "gemini-1.5",
    "gemini-1.0",
    "gemini-pro",
    "gemini-4-argon",
)

_MINIMAL_THINKING_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
)

_AUDIO_TRANS_SCHEMA = {
    "type": "object",
    "properties": {
        "is_speech": {
            "type": "boolean",
            "description": "True if the audio contains intelligible human speech; false if only silence, music, breathing, or noise.",
        },
        "lang": {
            "type": "string",
            "description": "Detected ISO 639-1 language code of the spoken utterance (e.g. ko, ja, en, zh).",
        },
        "src": {
            "type": "string",
            "description": "Verbatim transcript of the spoken utterance in its original language. Empty string if is_speech is false.",
        },
        "trn": {
            "type": "string",
            "description": "Natural, colloquial Taiwan Traditional Chinese (zh-TW) subtitle translation. Empty string if is_speech is false.",
        },
    },
    "required": ["is_speech", "lang", "src", "trn"],
}

_LANG_NAMES = {
    "ko": "韓語（韓國直播／綜藝口語）",
    "ja": "日語（日本直播／VTuber／動畫口語）",
    "en": "英語（歐美實況／訪談口語）",
}


def is_gemini_api_key(api_key: str) -> bool:
    key = (api_key or "").strip()
    return key.startswith(("AIza", "AQ."))


def normalize_gemini_model(model: str) -> Tuple[str, Optional[str]]:
    """將模型名稱正規化，若為已淘汰舊版 Gemini 模型（如 2.0/2.5）則自動升級為 gemini-4-hydrogen。"""
    cleaned = re.sub(r"[^A-Za-z0-9._\-]", "", (model or "").strip())
    if not cleaned or not cleaned.startswith("gemini"):
        return DEFAULT_GEMINI_AUDIO_MODEL, None
    lower = cleaned.lower()
    if any(lower.startswith(p) for p in _LEGACY_PREFIXES):
        return (
            DEFAULT_GEMINI_AUDIO_MODEL,
            f"偵測到舊版已淘汰模型 {cleaned}，已自動升級為 {DEFAULT_GEMINI_AUDIO_MODEL}",
        )
    return cleaned, None


def _thinking_level_for(model: str) -> str:
    lower = model.lower()
    if any(lower.startswith(m) for m in _MINIMAL_THINKING_MODELS):
        return "minimal"
    return "low"


def auto_normalize_audio(audio: np.ndarray, target_peak: float = 0.55, max_gain: float = 10.0) -> np.ndarray:
    """對偏小聲的虛擬音源（例如 VB-Cable 音量偏低）做溫和峰值正規化，不放大純靜音底噪。"""
    if audio.size == 0:
        return audio
    arr = np.asarray(audio, dtype=np.float32)
    peak = float(np.max(np.abs(arr)))
    if 0.002 <= peak < 0.25:
        gain = min(max_gain, target_peak / peak)
        arr = np.clip(arr * gain, -0.98, 0.98)
    else:
        arr = np.clip(arr, -0.98, 0.98)
    return arr


def pcm_float32_to_wav_bytes(audio: np.ndarray, sample_rate: int = 16000) -> bytes:
    """將 float32 單聲道音訊打包為記憶體內 16-bit PCM WAV 位元組（無磁碟 I/O）。"""
    normed = auto_normalize_audio(audio)
    pcm16 = (normed * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def _parse_json_object(raw: str) -> dict:
    txt = (raw or "").strip()
    if not txt:
        return {}
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", txt)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            pass
    return {}


def _friendly_error(err: Exception, api_key: str) -> str:
    raw = redact_secrets(str(err), (api_key,) if api_key else ())
    low = raw.lower()
    if "403" in low or "permission_denied" in low or "has not been used" in low:
        return (
            "HTTP 403 權限拒絕：此金鑰未啟用 Gemini Developer API。"
            "請確認為 Google AI Studio 建立的 Gemini API Key（AIza... 或 AQ.... 開頭）。"
        )
    if "401" in low or "api_key_invalid" in low or "unauthenticated" in low:
        return "HTTP 401 金鑰無效：請檢查 Google AI Studio Gemini API Key 是否正確複製。"
    if "429" in low or "resource_exhausted" in low or "quota" in low:
        return "HTTP 429 配額已達上限（將暫時切換本機 Whisper+Ollama 備援，稍後自動重試）。"
    if "404" in low or "not_found" in low:
        return f"HTTP 404 模型不可用：{raw[:180]}"
    return raw[:220]


class GeminiAudioTranslator:
    """使用官方 google-genai SDK (Interactions API) 進行原生音訊直譯與文字翻譯。"""

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_AUDIO_MODEL):
        self.api_key = (api_key or "").strip()
        self.model, self.migration_note = normalize_gemini_model(model)
        self._client = None

    def _get_client(self):
        if self._client is None:
            from google import genai
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _create_interaction(self, **kwargs):
        """呼叫 Interactions API；若主力模型暫時 503 高峰滿載，自動無縫切換至 gemini-3.5-flash-lite 避免斷訊。"""
        client = self._get_client()
        try:
            return client.interactions.create(model=self.model, **kwargs)
        except Exception as ex:
            low = str(ex).lower()
            if (
                self.model != FAST_GEMINI_AUDIO_MODEL
                and ("503" in low or "service_unavailable" in low or "high demand" in low or "overloaded" in low)
            ):
                fb_kwargs = dict(kwargs)
                gc = dict(fb_kwargs.get("generation_config") or {})
                gc["thinking_level"] = _thinking_level_for(FAST_GEMINI_AUDIO_MODEL)
                fb_kwargs["generation_config"] = gc
                res = client.interactions.create(model=FAST_GEMINI_AUDIO_MODEL, **fb_kwargs)
                print(f"[自動切換] {self.model} 暫時滿載 (503)，已自動切換為 {FAST_GEMINI_AUDIO_MODEL}")
                self.model = FAST_GEMINI_AUDIO_MODEL
                return res
            raise

    def probe(self, timeout: float = 8.0) -> Tuple[bool, str]:
        """開機快速驗證 API Key 與模型可用性，避免直播中途才發現 401/403。"""
        if not self.api_key:
            return False, "未提供 Gemini API Key"
        try:
            interaction = self._create_interaction(
                input="Reply with OK",
                generation_config={
                    "temperature": 0.0,
                    "max_output_tokens": 8,
                    "thinking_level": _thinking_level_for(self.model),
                },
                store=False,
                timeout=timeout,
            )
            _ = interaction.output_text
            return True, f"已連線 Gemini 原生音訊引擎 ({self.model})"
        except Exception as ex:
            return False, _friendly_error(ex, self.api_key)

    def _build_audio_system_prompt(self, lang_hint: str, subject_info: Optional[Dict[str, str]]) -> str:
        lang_desc = _LANG_NAMES.get(lang_hint, "自動偵測口語（韓語／日語／英語等）")
        subject_block = ""
        if subject_info and subject_info.get("subject"):
            s_name = subject_info["subject"]
            s_sum = (subject_info.get("summary") or "").strip()
            subject_block = f"\n【目前直播對象】{s_name}"
            if s_sum:
                subject_block += f"（背景：{s_sum[:220]}）"

        return (
            "你是頂尖的即時直播字幕口譯員，直接聆聽音訊並同步產出「原文聽寫 (src)」與「台灣繁體中文口語字幕 (trn)」。\n"
            f"主要語言提示：{lang_desc}{subject_block}\n\n"
            "【嚴格規則】\n"
            "1. 直接依據音訊實際語音、語氣、笑聲與上下文精準聽寫與翻譯，絕對不可捏造未說出的內容。\n"
            "2. 若音訊只有背景音樂、靜音、呼吸、掌聲、雜訊而無清晰人聲，設 is_speech=false，src 與 trn 皆為空字串。\n"
            "3. trn 必須使用自然流暢的台灣繁體中文口語（台灣用語：影片、超讚、直播、留言、聊天室、真的假的），嚴禁簡體字、嚴禁殘留未翻譯的韓文／日文假名，也不加「字幕：」等前綴或解釋。\n"
            "4. 務必參考【近期對話脈絡】判斷省略的主語、代名詞與多義詞（例如韓文 다리=腿或橋、배=肚子或船、언니=姊姊、오빠=哥哥、간지럽다=癢、~는 줄 알다=我以為...），但只翻譯「這一段新音訊」，絕不重複輸出前一句內容。\n"
            "5. 若音訊中出現【專屬詞庫】的人名、團名、粉絲名或術語，src 需正確拼寫原名，trn 必須嚴格採用詞庫指定的台灣譯名。\n"
            "6. 多人搶話或簡短感嘆詞（아이고、헐、대박、진짜、에이、わぁ、マジ）請翻出自然生動的口語反應。"
        )

    def translate_audio(
        self,
        audio: np.ndarray,
        lang_hint: str = "",
        ctx_pairs: Sequence[Tuple[str, str]] = (),
        gloss_pairs: Sequence[Tuple[str, str]] = (),
        subject_info: Optional[Dict[str, str]] = None,
        timeout: float = 10.0,
    ) -> Tuple[str, str, str, bool]:
        """直接送音訊片段給 Gemini，單次回傳 (src, trn, detected_lang, is_speech)。"""
        wav_bytes = pcm_float32_to_wav_bytes(audio, sample_rate=16000)
        b64_wav = base64.b64encode(wav_bytes).decode("ascii")

        sections: List[str] = []
        if gloss_pairs:
            # 最多附帶 45 組高相關詞條，兼顧人名精準度與低延遲
            g_lines = [f"- {k} -> {v}" for k, v in list(gloss_pairs)[:45]]
            sections.append("【專屬詞庫（請嚴格遵守譯名）】\n" + "\n".join(g_lines))
        if ctx_pairs:
            c_lines = [f"- {s} => {t}" for s, t in list(ctx_pairs)[-4:]]
            sections.append("【近期對話脈絡（僅供判斷語境與多義詞，切勿重複輸出）】\n" + "\n".join(c_lines))
        sections.append("請聆聽這段最新語音片段，依照 JSON Schema 輸出聽寫與台灣繁體中文字幕：")

        try:
            interaction = self._create_interaction(
                system_instruction=self._build_audio_system_prompt(lang_hint, subject_info),
                input=[
                    {"type": "text", "text": "\n\n".join(sections)},
                    {
                        "type": "audio",
                        "data": b64_wav,
                        "mime_type": "audio/wav",
                    },
                ],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": _AUDIO_TRANS_SCHEMA,
                },
                generation_config={
                    "temperature": 0.1,
                    "max_output_tokens": 260,
                    "thinking_level": _thinking_level_for(self.model),
                },
                store=False,
                timeout=timeout,
            )
            raw = interaction.output_text or ""
            data = _parse_json_object(raw)
            if not data:
                return "", "", lang_hint or "auto", False
            is_speech = bool(data.get("is_speech", True))
            src = str(data.get("src") or "").strip()
            trn = str(data.get("trn") or "").strip()
            lang = str(data.get("lang") or lang_hint or "auto").strip().lower()[:8]
            if not is_speech or (not src and not trn):
                return "", "", lang, False
            return src, trn, lang, True
        except Exception as ex:
            raise RuntimeError(_friendly_error(ex, self.api_key)) from None

    def translate_text(
        self,
        system: str,
        user: str,
        max_tokens: int = 220,
        timeout: float = 8.0,
    ) -> str:
        """文字模式呼叫 Gemini Interactions API（用於文字精修或關鍵字詞庫萃取）。"""
        try:
            interaction = self._create_interaction(
                system_instruction=system,
                input=user,
                generation_config={
                    "temperature": 0.1,
                    "max_output_tokens": max_tokens,
                    "thinking_level": _thinking_level_for(self.model),
                },
                store=False,
                timeout=timeout,
            )
            return (interaction.output_text or "").strip()
        except Exception as ex:
            raise RuntimeError(_friendly_error(ex, self.api_key)) from None


def main():
    parser = argparse.ArgumentParser(description="測試 Gemini 原生音訊翻譯 API 連線")
    parser.add_argument("--model", default=DEFAULT_GEMINI_AUDIO_MODEL)
    parser.add_argument("--test-key", action="store_true")
    args = parser.parse_args()

    api_key = os.environ.pop("ONLINE_AI_API_KEY", "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()
    if args.test_key:
        if not api_key:
            print(json.dumps({"ok": False, "message": "請先輸入 Gemini API Key（AIza... 開頭）。"}, ensure_ascii=False))
            sys.exit(1)
        if not is_gemini_api_key(api_key):
            print(json.dumps({"ok": False, "message": "目前金鑰非 Gemini 格式（AIza...），將走文字雲端模式而非原生音訊直譯。"}, ensure_ascii=False))
            sys.exit(0)
        tr = GeminiAudioTranslator(api_key=api_key, model=args.model)
        ok, msg = tr.probe(timeout=10.0)
        if tr.migration_note:
            msg = f"{msg}（{tr.migration_note}）"
        print(json.dumps({"ok": ok, "model": tr.model, "message": msg}, ensure_ascii=False))
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
