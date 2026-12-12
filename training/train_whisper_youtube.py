# -*- coding: utf-8 -*-
r"""
從 YouTube 影片或播放清單自動擷取音訊與字幕，切分資料集並以 LoRA 微調（或接續微調）Whisper 模型，
最後合併權重並轉換為 Faster-Whisper (CTranslate2) 格式供本專案直接使用。

使用範例：
    .\.venv\Scripts\python.exe training\train_whisper_youtube.py --url "https://www.youtube.com/watch?v=59B2efMXk14" --lang ko
    .\.venv\Scripts\python.exe training\train_whisper_youtube.py --url-file list.json --lang ko --manual-only --resume-lora --cleanup-raw
"""

import argparse
import glob
import inspect
import json
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 自動掛載虛擬環境中的 NVIDIA CUDA 12 DLL（供 Faster-Whisper / CTranslate2 使用）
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
from scipy.io import wavfile

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_PIPELINE_DIR = PROJECT_ROOT / "python-pipeline"
if str(_PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_DIR))

from security import validate_hf_model_id, validate_workspace_path, validate_youtube_url

DATASET_DIR = PROJECT_ROOT / "asr_dataset"
RAW_DIR = DATASET_DIR / "raw"
CLIPS_DIR = DATASET_DIR / "clips"
MANIFEST_PATH = DATASET_DIR / "manifest.jsonl"
OUTPUTS_DIR = PROJECT_ROOT / "outputs_whisper"
DEFAULT_LORA_DIR = PROJECT_ROOT / "models" / "whisper_lora_adapter"
DEFAULT_CT2_DIR = PROJECT_ROOT / "models" / "whisper-large-v3-turbo-ko-ct2"

SAMPLE_RATE = 16000

LANG_NAME_MAP = {
    "ko": "Korean",
    "ja": "Japanese",
    "en": "English",
    "zh": "Chinese",
}

NON_SPEECH_RE = re.compile(
    r"^\s*[\[\(（【]?\s*(음악|박수|웃음|한숨|콧방귀|환호|함성|노래|music|applause|laughter|sigh|[♪♫]+)\s*[\]\)）】]?\s*$",
    re.IGNORECASE,
)
BRACKET_TAG_RE = re.compile(r"\[[^\]]{1,28}\]|>>+|[♪♫]+")
SPEAKER_PREFIX_RE = re.compile(r"^\s*[-–—]\s*")


def extract_video_id(url: str) -> str:
    vid, _ = validate_youtube_url(url)
    return vid


def find_exe(name: str) -> str:
    venv_candidate = PROJECT_ROOT / ".venv" / "Scripts" / f"{name}.exe"
    if venv_candidate.exists():
        return str(venv_candidate)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"找不到執行檔: {name}")


def download_youtube(url: str, lang: str, force: bool = False, manual_only: bool = False) -> Tuple[str, Path, Path, Optional[Path]]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    vid = extract_video_id(url)
    clean_url = f"https://www.youtube.com/watch?v={vid}"

    wav_path = RAW_DIR / f"{vid}_16k.wav"
    if manual_only:
        sub_candidates = [
            RAW_DIR / f"{vid}.{lang}.srt",
            RAW_DIR / f"{vid}.{lang}.vtt",
            RAW_DIR / f"{vid}.{lang}.json3",
        ]
    else:
        sub_candidates = [
            RAW_DIR / f"{vid}.{lang}.srt",
            RAW_DIR / f"{vid}.{lang}.json3",
            RAW_DIR / f"{vid}.{lang}-orig.json3",
            RAW_DIR / f"{vid}.{lang}.vtt",
        ]
    existing_sub = next((p for p in sub_candidates if p.exists()), None)
    existing_audio = next(
        (p for p in RAW_DIR.glob(f"{vid}.*") if p.suffix.lower() in {".webm", ".m4a", ".opus", ".mp3", ".ogg", ".mp4"}),
        None,
    )

    if force or existing_sub is None or (not wav_path.exists() and existing_audio is None):
        yt_dlp = find_exe("yt-dlp")
        cmd = [
            yt_dlp,
            "--no-playlist",
            "--write-subs",
            "--sub-langs",
            lang if manual_only else f"{lang},{lang}-orig",
            "--sub-format",
            "srt/vtt/json3" if manual_only else "json3/srt/vtt",
            "-f",
            "bestaudio",
            "-o",
            str(RAW_DIR / "%(id)s.%(ext)s"),
        ]
        if not manual_only:
            cmd.append("--write-auto-subs")
        if shutil.which("node"):
            cmd.extend(["--js-runtimes", "node"])
        cmd.append(clean_url)
        print(f"[下載] 正在抓取影片音訊與 {lang} {'手動' if manual_only else ''}字幕: {vid}")
        subprocess.run(cmd, check=True)

        existing_sub = next((p for p in sub_candidates if p.exists()), None)
        if existing_sub is None:
            matches = (
                sorted(RAW_DIR.glob(f"{vid}.{lang}*.srt"))
                + sorted(RAW_DIR.glob(f"{vid}.{lang}*.vtt"))
                + sorted(RAW_DIR.glob(f"{vid}.{lang}*.json3"))
            )
            if matches:
                existing_sub = matches[0]
        existing_audio = next(
            (p for p in RAW_DIR.glob(f"{vid}.*") if p.suffix.lower() in {".webm", ".m4a", ".opus", ".mp3", ".ogg", ".mp4"}),
            None,
        )

    if existing_sub is None:
        raise FileNotFoundError(f"找不到影片 {vid} 的 {lang} 字幕檔。")

    if force or not wav_path.exists():
        if existing_audio is None:
            raise FileNotFoundError(f"找不到影片 {vid} 的音訊檔。")
        ffmpeg = find_exe("ffmpeg")
        print(f"[轉檔] 轉換為 16kHz 單聲道 WAV: {wav_path.name}")
        subprocess.run(
            [ffmpeg, "-y", "-i", str(existing_audio), "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(wav_path), "-loglevel", "error"],
            check=True,
        )

    return vid, wav_path, existing_sub, existing_audio


def clean_caption_text(text: str) -> str:
    text = text.replace("\n", " ").replace("\r", " ")
    text = BRACKET_TAG_RE.sub(" ", text)
    text = SPEAKER_PREFIX_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_json3_subtitles(sub_path: Path) -> List[Dict[str, Any]]:
    data = json.loads(sub_path.read_text(encoding="utf-8"))
    raw_events = []
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        raw_text = "".join(s.get("utf8", "") for s in segs)
        if NON_SPEECH_RE.match(raw_text.strip()):
            continue
        text = clean_caption_text(raw_text)
        if not text or NON_SPEECH_RE.match(text):
            continue
        start_ms = int(ev.get("tStartMs", 0))
        dur_ms = int(ev.get("dDurationMs", 0))
        offsets = [int(s.get("tOffsetMs", 0)) for s in segs if s.get("utf8", "").strip()]
        max_offset = max(offsets) if offsets else 0
        last_word = next((s.get("utf8", "").strip() for s in reversed(segs) if s.get("utf8", "").strip()), "")
        raw_events.append({
            "start_ms": start_ms,
            "last_word_start_ms": start_ms + max_offset,
            "last_word_len": len(last_word),
            "display_end_ms": start_ms + dur_ms if dur_ms > 0 else start_ms + max_offset + 1000,
            "text": text,
        })

    raw_events.sort(key=lambda x: x["start_ms"])

    utterances = []
    for i, ev in enumerate(raw_events):
        next_start = raw_events[i + 1]["start_ms"] if i + 1 < len(raw_events) else None
        last_word_dur = max(550, min(1400, 180 * ev["last_word_len"] + 320))
        est_end = ev["last_word_start_ms"] + last_word_dur
        if ev["display_end_ms"] > ev["last_word_start_ms"]:
            est_end = min(est_end, ev["display_end_ms"] + 300)
        if next_start is not None and next_start > ev["start_ms"] + 250:
            est_end = min(est_end, next_start)
        est_end = max(est_end, ev["start_ms"] + 300)
        utterances.append({
            "start_ms": ev["start_ms"],
            "end_ms": est_end,
            "text": ev["text"],
        })
    return utterances


def _ts_to_ms(ts: str) -> int:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) == 3:
        h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
    elif len(parts) == 2:
        h, m, s = 0, int(parts[0]), float(parts[1])
    else:
        return 0
    return int(round((h * 3600 + m * 60 + s) * 1000))


def parse_srt_or_vtt(sub_path: Path) -> List[Dict[str, Any]]:
    content = sub_path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"\r?\n\r?\n+", content)
    utterances = []
    time_re = re.compile(r"(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{2}:\d{2}[.,]\d{3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{2}:\d{2}[.,]\d{3})")
    for block in blocks:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        ts_idx = next((i for i, l in enumerate(lines) if time_re.search(l)), None)
        if ts_idx is None:
            continue
        m = time_re.search(lines[ts_idx])
        if m is None:
            continue
        start_ms = _ts_to_ms(m.group(1))
        end_ms = _ts_to_ms(m.group(2))
        if end_ms <= start_ms:
            continue
        raw_joined = " ".join(lines[ts_idx + 1:])
        if "♪" in raw_joined or "♫" in raw_joined:
            continue
        text = clean_caption_text(re.sub(r"<[^>]+>", "", raw_joined))
        if not text or NON_SPEECH_RE.match(text):
            continue
        if utterances and utterances[-1]["text"] == text:
            utterances[-1]["end_ms"] = max(utterances[-1]["end_ms"], end_ms)
            continue
        utterances.append({"start_ms": start_ms, "end_ms": end_ms, "text": text})
    utterances.sort(key=lambda x: x["start_ms"])
    return utterances


def parse_subtitles(sub_path: Path) -> List[Dict[str, Any]]:
    if sub_path.suffix.lower() == ".json3":
        return parse_json3_subtitles(sub_path)
    return parse_srt_or_vtt(sub_path)


def group_utterances(
    utterances: List[Dict[str, Any]],
    max_chunk_sec: float = 22.0,
    max_gap_sec: float = 2.0,
    max_chars: int = 210,
) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    cur_start: Optional[int] = None
    cur_end: Optional[int] = None
    cur_texts: List[str] = []

    def flush():
        nonlocal cur_start, cur_end, cur_texts
        if cur_start is not None and cur_end is not None and cur_texts:
            chunks.append({
                "start_ms": cur_start,
                "end_ms": cur_end,
                "text": " ".join(cur_texts).strip(),
            })
        cur_start, cur_end, cur_texts = None, None, []

    for u in utterances:
        if cur_start is None or cur_end is None:
            cur_start = u["start_ms"]
            cur_end = u["end_ms"]
            cur_texts = [u["text"]]
            continue

        gap_sec = (u["start_ms"] - cur_end) / 1000.0
        new_dur_sec = (u["end_ms"] - cur_start) / 1000.0
        new_text_len = sum(len(t) for t in cur_texts) + len(u["text"]) + len(cur_texts)

        if gap_sec > max_gap_sec or new_dur_sec > max_chunk_sec or new_text_len > max_chars:
            flush()
            cur_start = u["start_ms"]
            cur_end = u["end_ms"]
            cur_texts = [u["text"]]
        else:
            cur_end = max(cur_end, u["end_ms"])
            cur_texts.append(u["text"])

    flush()
    return chunks


def _assign_splits(records: List[Dict[str, Any]], max_eval: int = 120) -> None:
    """均勻從全部影片抽取驗證集（上限 max_eval 筆），確保評估快速且涵蓋所有影片。"""
    n = len(records)
    if n == 0:
        return
    eval_target = min(max_eval, max(1, n // 15))
    stride = max(2, n // eval_target)
    eval_indices = set(range(stride // 2, n, stride)[:eval_target])
    for i, r in enumerate(records):
        r["split"] = "eval" if i in eval_indices else "train"


def build_dataset(
    urls: List[str],
    lang: str,
    force_download: bool = False,
    manual_only: bool = False,
    cleanup_raw: bool = False,
    resume_prepare: bool = False,
    max_eval: int = 120,
) -> List[Dict[str, Any]]:
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    records: List[Dict[str, Any]] = []
    done_vids = set()

    if resume_prepare and MANIFEST_PATH.exists():
        for rec in load_manifest():
            if Path(rec["audio"]).exists():
                records.append(rec)
                done_vids.add(rec["video_id"])
        print(f"[續傳] 沿用既有切分資料集：{len(records)} 筆（涵蓋 {len(done_vids)} 支影片）")
    else:
        for old_wav in CLIPS_DIR.glob("*.wav"):
            old_wav.unlink()

    total_urls = len(urls)
    for u_idx, url in enumerate(urls, 1):
        vid = extract_video_id(url)
        if vid in done_vids:
            print(f"[{u_idx}/{total_urls}] 略過已切分影片: {vid}")
            continue

        print(f"\n[{u_idx}/{total_urls}] 處理影片 {vid}...")
        wav_path: Optional[Path] = None
        sub_path: Optional[Path] = None
        raw_audio: Optional[Path] = None
        try:
            vid, wav_path, sub_path, raw_audio = download_youtube(
                url, lang=lang, force=force_download, manual_only=manual_only
            )
            sr, audio_int16 = wavfile.read(str(wav_path))
            if sr != SAMPLE_RATE:
                raise ValueError(f"預期取樣率 {SAMPLE_RATE}Hz，實際為 {sr}Hz")
            if audio_int16.ndim > 1:
                audio_int16 = audio_int16.mean(axis=1).astype(np.int16)
            total_ms = int(len(audio_int16) * 1000 / SAMPLE_RATE)

            utterances = parse_subtitles(sub_path)
            chunks = group_utterances(utterances)
            print(f"  [切分] 原始字幕 {len(utterances)} 條 -> 合併為 {len(chunks)} 段候選音檔")

            kept = 0
            skipped_short = 0
            skipped_silent = 0
            vid_records: List[Dict[str, Any]] = []

            for idx, ch in enumerate(chunks):
                prev_end = chunks[idx - 1]["end_ms"] if idx > 0 else 0
                next_start = chunks[idx + 1]["start_ms"] if idx + 1 < len(chunks) else total_ms

                start_ms = max(prev_end, ch["start_ms"] - 120)
                end_ms = min(total_ms, next_start, ch["end_ms"] + 150)
                dur_sec = (end_ms - start_ms) / 1000.0
                text = ch["text"].strip()

                if dur_sec < 1.2 or dur_sec > 29.5 or len(text) < 2:
                    skipped_short += 1
                    continue

                s_idx = int(round(start_ms * SAMPLE_RATE / 1000.0))
                e_idx = int(round(end_ms * SAMPLE_RATE / 1000.0))
                clip = audio_int16[s_idx:e_idx]
                if len(clip) < int(1.0 * SAMPLE_RATE):
                    skipped_short += 1
                    continue

                rms = float(np.sqrt(np.mean((clip.astype(np.float32) / 32768.0) ** 2)))
                if rms < 0.002:
                    skipped_silent += 1
                    continue

                kept += 1
                clip_name = f"{vid}_{kept:04d}.wav"
                clip_path = CLIPS_DIR / clip_name
                wavfile.write(str(clip_path), SAMPLE_RATE, clip)

                vid_records.append({
                    "id": f"{vid}_{kept:04d}",
                    "video_id": vid,
                    "audio": str(clip_path),
                    "text": text,
                    "start_sec": round(start_ms / 1000.0, 2),
                    "end_sec": round(end_ms / 1000.0, 2),
                    "duration": round(dur_sec, 2),
                    "rms": round(rms, 4),
                    "lang": lang,
                    "split": "train",
                })

            records.extend(vid_records)
            done_vids.add(vid)
            dur_m = sum(r["duration"] for r in vid_records) / 60.0
            print(f"  -> 保留 {kept} 段有效片段（{dur_m:.1f} 分鐘；略過過短/過長 {skipped_short}、靜音 {skipped_silent}）")

            # 每處理完一支影片即更新 manifest，支援中斷續跑
            _assign_splits(records, max_eval=max_eval)
            with MANIFEST_PATH.open("w", encoding="utf-8") as f:
                for r in records:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        except Exception as ex:
            print(f"  [警告] 影片 {vid} 處理失敗，略過繼續: {ex}", file=sys.stderr)
        finally:
            if cleanup_raw:
                for p in (wav_path, raw_audio, sub_path):
                    if p is not None and p.exists():
                        try:
                            p.unlink()
                        except OSError:
                            pass

    if not records:
        raise RuntimeError("沒有任何有效訓練資料片段，無法開始訓練。")

    _assign_splits(records, max_eval=max_eval)
    with MANIFEST_PATH.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    train_recs = [r for r in records if r["split"] == "train"]
    eval_recs = [r for r in records if r["split"] == "eval"]
    total_hr = sum(r["duration"] for r in records) / 3600.0
    print(f"\n[資料集完成] 總計 {len(records)} 筆（訓練 {len(train_recs)} / 驗證 {len(eval_recs)}），有效語音總長 {total_hr:.2f} 小時")
    print(f"  -> Manifest: {MANIFEST_PATH}")
    return records


def load_manifest() -> List[Dict[str, Any]]:
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"找不到資料集清單: {MANIFEST_PATH}")
    records = []
    with MANIFEST_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def compute_cer(refs: List[str], hyps: List[str]) -> float:
    """純 Python 字元錯誤率 (CER)，不需額外套件。"""
    def _norm(s: str) -> str:
        s = re.sub(r"[\s.,!?;:\"'~·…\-()\[\]{}]+", "", s)
        return s.lower()

    total_edits = 0
    total_chars = 0
    for ref, hyp in zip(refs, hyps):
        r = _norm(ref)
        h = _norm(hyp)
        if not r:
            continue
        m, n = len(r), len(h)
        prev = list(range(n + 1))
        for i in range(1, m + 1):
            curr = [i] + [0] * n
            ri = r[i - 1]
            for j in range(1, n + 1):
                cost = 0 if ri == h[j - 1] else 1
                curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            prev = curr
        total_edits += prev[n]
        total_chars += m
    return (total_edits / total_chars) if total_chars > 0 else 0.0


def train_whisper_lora(
    records: List[Dict[str, Any]],
    base_model: str,
    lang: str,
    lora_dir: Path,
    epochs: float,
    batch_size: int,
    grad_accum: int,
    lr: float,
    lora_r: int,
    lora_alpha: int,
    resume_lora: bool = False,
    eval_steps: int = 0,
) -> Path:
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from torch.utils.data import Dataset as TorchDataset
    from transformers import (
        Seq2SeqTrainer,
        Seq2SeqTrainingArguments,
        WhisperForConditionalGeneration,
        WhisperProcessor,
    )

    lang_name = LANG_NAME_MAP.get(lang.lower(), lang)
    use_bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    use_fp16 = torch.cuda.is_available() and not use_bf16
    model_dtype = torch.bfloat16 if use_bf16 else (torch.float16 if use_fp16 else torch.float32)

    print(f"[模型] 載入基底 Whisper: {base_model} (lang={lang_name}, dtype={model_dtype})")
    processor = WhisperProcessor.from_pretrained(base_model, language=lang_name, task="transcribe")
    model = WhisperForConditionalGeneration.from_pretrained(base_model, dtype=model_dtype)
    model.config.use_cache = False

    # 確保 LoRA 搭配 gradient checkpointing 時 encoder conv1 輸出需要梯度
    def make_inputs_require_grad(module, inputs, output):
        output.requires_grad_(True)

    model.model.encoder.conv1.register_forward_hook(make_inputs_require_grad)
    model.gradient_checkpointing_enable()

    if resume_lora and (lora_dir / "adapter_config.json").exists():
        print(f"[接續訓練] 載入既有 Whisper LoRA 權重繼續微調: {lora_dir}")
        model = PeftModel.from_pretrained(model, str(lora_dir), is_trainable=True)
    else:
        lora_config = LoraConfig(
            r=lora_r,
            lora_alpha=lora_alpha,
            target_modules=["q_proj", "v_proj", "k_proj", "out_proj"],
            lora_dropout=0.05,
            bias="none",
        )
        model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    max_label_len = getattr(model.config, "max_target_positions", 448) - 4

    class LazyWhisperDataset(TorchDataset):
        """串流式 Dataset：僅在記憶體保存路徑與 token，讀取 batch 時即時萃取 Mel 頻譜，避免大資料集 OOM。"""

        def __init__(self, split_recs: List[Dict[str, Any]]):
            self.items: List[Tuple[str, List[int]]] = []
            for rec in split_recs:
                label_ids = processor.tokenizer(rec["text"]).input_ids
                if 2 <= len(label_ids) <= max_label_len and Path(rec["audio"]).exists():
                    self.items.append((rec["audio"], label_ids))

        def __len__(self) -> int:
            return len(self.items)

        def __getitem__(self, idx: int) -> Dict[str, Any]:
            audio_path, label_ids = self.items[idx]
            sr, wav = wavfile.read(audio_path)
            audio = wav.astype(np.float32) / 32768.0
            feats = processor.feature_extractor(audio, sampling_rate=sr).input_features[0]
            return {"input_features": feats, "labels": label_ids}

    print("[前處理] 建立串流式語音資料集（低記憶體模式）...")
    train_recs = [r for r in records if r["split"] == "train"]
    eval_recs = [r for r in records if r["split"] == "eval"]
    if not eval_recs:
        eval_recs = train_recs[-max(1, min(60, len(train_recs) // 10)):]

    train_ds = LazyWhisperDataset(train_recs)
    eval_ds = LazyWhisperDataset(eval_recs)
    print(f"  -> 訓練集: {len(train_ds)} 筆 | 驗證集: {len(eval_ds)} 筆")

    @dataclass
    class DataCollatorSpeechSeq2SeqWithPadding:
        processor: Any
        decoder_start_token_id: int

        def __call__(self, features: List[Dict[str, Any]]) -> Dict[str, torch.Tensor]:
            input_features = [{"input_features": f["input_features"]} for f in features]
            batch = self.processor.feature_extractor.pad(input_features, return_tensors="pt")
            batch["input_features"] = batch["input_features"].to(dtype=model_dtype)

            label_features = [{"input_ids": f["labels"]} for f in features]
            labels_batch = self.processor.tokenizer.pad(label_features, return_tensors="pt")
            labels = labels_batch["input_ids"].masked_fill(labels_batch.attention_mask.ne(1), -100)

            if (labels[:, 0] == self.decoder_start_token_id).all().cpu().item():
                labels = labels[:, 1:]

            batch["labels"] = labels
            return batch

    collator = DataCollatorSpeechSeq2SeqWithPadding(
        processor=processor,
        decoder_start_token_id=model.config.decoder_start_token_id,
    )

    ckpt_dir = OUTPUTS_DIR / "checkpoints"
    if ckpt_dir.exists():
        shutil.rmtree(ckpt_dir)
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    steps_per_epoch = max(1, math.ceil(len(train_ds) / (batch_size * grad_accum)))
    total_steps = max(1, int(steps_per_epoch * epochs))
    warmup_steps = max(2, int(total_steps * 0.08))
    use_step_eval = eval_steps > 0 and total_steps > eval_steps

    ta_sig = inspect.signature(Seq2SeqTrainingArguments.__init__).parameters
    ta_kwargs: Dict[str, Any] = dict(
        output_dir=str(ckpt_dir),
        per_device_train_batch_size=batch_size,
        per_device_eval_batch_size=batch_size,
        gradient_accumulation_steps=grad_accum,
        learning_rate=lr,
        warmup_steps=warmup_steps,
        num_train_epochs=epochs,
        lr_scheduler_type="cosine",
        weight_decay=0.01,
        bf16=use_bf16,
        fp16=use_fp16,
        logging_steps=max(1, min(25, total_steps // 10)),
        save_strategy="steps" if use_step_eval else "epoch",
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        remove_unused_columns=False,
        label_names=["labels"],
        report_to="none",
        seed=3407,
        dataloader_num_workers=0,
    )
    if use_step_eval:
        ta_kwargs["eval_steps"] = eval_steps
        ta_kwargs["save_steps"] = eval_steps
    eval_mode = "steps" if use_step_eval else "epoch"
    if "eval_strategy" in ta_sig:
        ta_kwargs["eval_strategy"] = eval_mode
    else:
        ta_kwargs["evaluation_strategy"] = eval_mode

    training_args = Seq2SeqTrainingArguments(**ta_kwargs)

    trainer_sig = inspect.signature(Seq2SeqTrainer.__init__).parameters
    trainer_kwargs: Dict[str, Any] = dict(
        args=training_args,
        model=model,
        train_dataset=train_ds,
        eval_dataset=eval_ds,
        data_collator=collator,
    )
    if "processing_class" in trainer_sig:
        trainer_kwargs["processing_class"] = processor.feature_extractor
    elif "tokenizer" in trainer_sig:
        trainer_kwargs["tokenizer"] = processor.feature_extractor

    trainer = Seq2SeqTrainer(**trainer_kwargs)

    print("[評估] 訓練前驗證集 Loss...")
    pre_metrics = trainer.evaluate()
    print(f"  -> 訓練前 eval_loss = {pre_metrics.get('eval_loss', float('nan')):.4f}")

    print(f"[訓練] 開始在 GPU 上執行 Whisper LoRA 微調（{epochs} epochs, 總步數 {total_steps}, lr={lr}, batch={batch_size}x{grad_accum}）...")
    train_res = trainer.train()
    print(f"[訓練完成] train_loss = {train_res.training_loss:.4f}")

    post_metrics = trainer.evaluate()
    print(f"[評估] 最佳 Checkpoint eval_loss = {post_metrics.get('eval_loss', float('nan')):.4f}")

    lora_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(lora_dir))
    processor.save_pretrained(str(lora_dir))
    print(f"[OK] Whisper LoRA 權重已儲存至: {lora_dir}")
    return lora_dir


def merge_and_convert_ct2(base_model: str, lora_dir: Path, ct2_dir: Path, quantization: str = "float16", keep_merged: bool = False) -> Path:
    import torch
    from peft import PeftModel
    from transformers import WhisperForConditionalGeneration, WhisperProcessor

    merged_dir = OUTPUTS_DIR / "merged_hf"
    if merged_dir.exists():
        shutil.rmtree(merged_dir)
    merged_dir.mkdir(parents=True, exist_ok=True)

    print(f"[合併] 正在將 LoRA ({lora_dir}) 合併回基底模型 ({base_model})...")
    processor = WhisperProcessor.from_pretrained(base_model)
    base = WhisperForConditionalGeneration.from_pretrained(base_model, dtype=torch.float16)
    peft_model = PeftModel.from_pretrained(base, str(lora_dir))
    merged = peft_model.merge_and_unload()
    merged.config.use_cache = True
    if hasattr(merged.config, "forced_decoder_ids"):
        merged.config.forced_decoder_ids = None

    merged.save_pretrained(str(merged_dir))
    processor.save_pretrained(str(merged_dir))
    processor.feature_extractor.save_pretrained(str(merged_dir))

    preproc_path = merged_dir / "preprocessor_config.json"
    if not preproc_path.exists():
        fe_cfg = processor.feature_extractor.to_dict()
        fe_cfg["processor_class"] = "WhisperProcessor"
        preproc_path.write_text(json.dumps(fe_cfg, indent=2, ensure_ascii=False), encoding="utf-8")

    converter = find_exe("ct2-transformers-converter")
    copy_files = [fn for fn in ("tokenizer.json", "preprocessor_config.json") if (merged_dir / fn).exists()]

    ct2_dir.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        converter,
        "--model",
        str(merged_dir),
        "--output_dir",
        str(ct2_dir),
        "--quantization",
        quantization,
        "--force",
    ]
    if copy_files:
        cmd.append("--copy_files")
        cmd.extend(copy_files)

    print(f"[轉換] 正在轉換為 Faster-Whisper (CTranslate2 {quantization}) -> {ct2_dir}")
    subprocess.run(cmd, check=True)

    if not keep_merged and merged_dir.exists():
        shutil.rmtree(merged_dir)
        print("[清理] 已刪除暫存的合併 HF 模型以節省磁碟空間。")

    print(f"[OK] Faster-Whisper 微調模型已就緒: {ct2_dir}")
    return ct2_dir


def evaluate_faster_whisper(records: List[Dict[str, Any]], ct2_dir: Path, base_fw_model: str, lang: str, max_samples: int = 40) -> None:
    from faster_whisper import WhisperModel

    eval_recs = [r for r in records if r["split"] == "eval"][:max_samples]
    if not eval_recs:
        print("[略過驗證] 沒有驗證集片段。")
        return

    def run_model(model_id_or_path: str) -> List[str]:
        m = WhisperModel(model_id_or_path, device="cuda", compute_type="float16")
        preds = []
        for rec in eval_recs:
            _, wav = wavfile.read(rec["audio"])
            audio = wav.astype(np.float32) / 32768.0
            segs, _ = m.transcribe(audio, language=lang, beam_size=2, vad_filter=False, condition_on_previous_text=False)
            preds.append(" ".join(s.text.strip() for s in segs).strip())
        del m
        return preds

    refs = [r["text"] for r in eval_recs]
    print(f"\n[對比驗證] 正在驗證集 ({len(eval_recs)} 筆官方手動字幕) 上比較基底與微調後的 Faster-Whisper...")
    base_preds = run_model(base_fw_model)
    ft_preds = run_model(str(ct2_dir))

    base_cer = compute_cer(refs, base_preds)
    ft_cer = compute_cer(refs, ft_preds)
    print(f"  基底模型 ({base_fw_model}) CER: {base_cer * 100:.2f}%")
    print(f"  微調模型 ({ct2_dir.name}) CER: {ft_cer * 100:.2f}%")
    print("\n[驗證集範例對比（前 5 筆）]")
    for i in range(min(5, len(eval_recs))):
        print(f"--- #{i + 1} ({eval_recs[i]['video_id']}, {eval_recs[i]['duration']}s) ---")
        print(f"  官方字幕: {refs[i]}")
        print(f"  微調前  : {base_preds[i]}")
        print(f"  微調後  : {ft_preds[i]}")


def _load_urls_from_file(path: Path) -> List[str]:
    raw = path.read_text(encoding="utf-8").strip()
    urls: List[str] = []
    if path.suffix.lower() == ".json":
        data = json.loads(raw)
        for item in data:
            if isinstance(item, str):
                urls.append(item)
            elif isinstance(item, dict) and item.get("id"):
                urls.append(f"https://www.youtube.com/watch?v={item['id']}")
    else:
        for line in raw.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)
    return urls


def main():
    parser = argparse.ArgumentParser(description="從 YouTube 音訊與字幕微調 Whisper 並匯出 Faster-Whisper 模型")
    parser.add_argument("--url", action="append", help="YouTube 影片網址（可重複指定多個 --url）")
    parser.add_argument("--url-file", default="", help="包含影片清單的 JSON 或純文字檔路徑")
    parser.add_argument("--lang", default="ko", help="語音/字幕語言代碼（預設: ko）")
    parser.add_argument("--base-model", default="openai/whisper-large-v3-turbo", help="HuggingFace Whisper 基底模型")
    parser.add_argument("--base-fw-model", default="large-v3-turbo", help="對比驗證用的 Faster-Whisper 基底模型名稱")
    parser.add_argument("--lora-dir", default=str(DEFAULT_LORA_DIR), help="LoRA 權重輸出目錄")
    parser.add_argument("--output-dir", default=str(DEFAULT_CT2_DIR), help="Faster-Whisper (CTranslate2) 輸出目錄")
    parser.add_argument("--epochs", type=float, default=2.0, help="訓練輪數（預設 2）")
    parser.add_argument("--batch-size", type=int, default=4, help="單步 batch size（預設 4）")
    parser.add_argument("--grad-accum", type=int, default=4, help="梯度累積步數（預設 4）")
    parser.add_argument("--lr", type=float, default=8e-5, help="學習率（預設 8e-5）")
    parser.add_argument("--lora-r", type=int, default=16, help="LoRA rank（預設 16）")
    parser.add_argument("--lora-alpha", type=int, default=32, help="LoRA alpha（預設 32）")
    parser.add_argument("--eval-steps", type=int, default=100, help="每 N 步評估並存檔一次（0=每 epoch）")
    parser.add_argument("--max-eval", type=int, default=120, help="驗證集最大筆數（預設 120）")
    parser.add_argument("--quantization", default="float16", help="CTranslate2 量化格式（預設 float16）")
    parser.add_argument("--manual-only", action="store_true", help="僅下載官方手動字幕（拒絕自動字幕）")
    parser.add_argument("--resume-lora", action="store_true", help="從既有 --lora-dir 權重接續微調")
    parser.add_argument("--cleanup-raw", action="store_true", help="每切分完一支影片立即刪除原始音訊與完整 WAV 省空間")
    parser.add_argument("--resume-prepare", action="store_true", help="沿用已切分影片，僅補抓清單中尚未處理的影片")
    parser.add_argument("--force-download", action="store_true", help="強制重新下載 YouTube 檔案")
    parser.add_argument("--prepare-only", action="store_true", help="僅下載與切分資料集，不執行訓練")
    parser.add_argument("--skip-prepare", action="store_true", help="略過下載切分，直接讀取既有 asr_dataset/manifest.jsonl")
    parser.add_argument("--convert-only", action="store_true", help="僅將既有 LoRA 合併並轉為 Faster-Whisper")
    parser.add_argument("--eval-only", action="store_true", help="僅在驗證集上比較基底與微調後的 Faster-Whisper")
    parser.add_argument("--skip-eval", action="store_true", help="略過 Faster-Whisper 前後對比驗證")
    args = parser.parse_args()

    lora_dir = validate_workspace_path(Path(args.lora_dir), PROJECT_ROOT, allowed_subdir="models")
    ct2_dir = validate_workspace_path(Path(args.output_dir), PROJECT_ROOT, allowed_subdir="models")
    args.base_model = validate_hf_model_id(args.base_model, PROJECT_ROOT)

    all_urls: List[str] = []
    if args.url_file:
        all_urls.extend(_load_urls_from_file(Path(args.url_file)))
    if args.url:
        all_urls.extend(args.url)
    if all_urls:
        all_urls = [validate_youtube_url(u)[1] for u in all_urls]

    if args.eval_only:
        evaluate_faster_whisper(load_manifest(), ct2_dir, args.base_fw_model, args.lang)
        return

    if args.convert_only:
        merge_and_convert_ct2(args.base_model, lora_dir, ct2_dir, quantization=args.quantization)
        if not args.skip_eval and MANIFEST_PATH.exists():
            evaluate_faster_whisper(load_manifest(), ct2_dir, args.base_fw_model, args.lang)
        return

    if args.skip_prepare:
        records = load_manifest()
    else:
        if not all_urls:
            parser.error("請提供 --url 或 --url-file，或使用 --skip-prepare / --convert-only。")
        records = build_dataset(
            all_urls,
            lang=args.lang,
            force_download=args.force_download,
            manual_only=args.manual_only,
            cleanup_raw=args.cleanup_raw,
            resume_prepare=args.resume_prepare,
            max_eval=args.max_eval,
        )

    if args.prepare_only:
        print("\n[資料集前 5 筆預覽]")
        for r in records[:5]:
            print(f"  [{r['split']}] {r['id']} ({r['start_sec']}-{r['end_sec']}s, {r['duration']}s): {r['text']}")
        return

    train_whisper_lora(
        records=records,
        base_model=args.base_model,
        lang=args.lang,
        lora_dir=lora_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        grad_accum=args.grad_accum,
        lr=args.lr,
        lora_r=args.lora_r,
        lora_alpha=args.lora_alpha,
        resume_lora=args.resume_lora,
        eval_steps=args.eval_steps,
    )

    merge_and_convert_ct2(args.base_model, lora_dir, ct2_dir, quantization=args.quantization)

    if not args.skip_eval:
        evaluate_faster_whisper(records, ct2_dir, args.base_fw_model, args.lang)


if __name__ == "__main__":
    main()
