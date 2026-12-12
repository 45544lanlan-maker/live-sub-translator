# -*- coding: utf-8 -*-
r"""
從 YouTube 官方雙語字幕（ko + zh-Hant）自動對齊建立高品質「韓文 -> 台灣繁體中文」平行語料，
使用 Unsloth QLoRA 微調 Qwen2.5-3B-Instruct（完全對齊 live_translator.py 提示詞格式），
合併權重後直接透過 Ollama 原生量化匯入為專屬翻譯模型（qwen2.5-sub-tw:3b）。

使用範例：
    .\.venv\Scripts\python.exe training\train_qwen_sub.py --url-file list.json --ollama-name qwen2.5-sub-tw:3b
"""

import argparse
import concurrent.futures
import inspect
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_PIPELINE_DIR = PROJECT_ROOT / "python-pipeline"
if str(_PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_DIR))

from live_translator import CUSTOM_GLOSSARY, build_system_prompt, build_user_prompt, select_glossary, to_tw
from security import validate_youtube_url

BASE_MODEL_NAME = "unsloth/Qwen2.5-3B-Instruct-bnb-4bit"
MAX_SEQ_LENGTH = 512
LLM_DATASET_DIR = PROJECT_ROOT / "llm_dataset"
SUBS_DIR = LLM_DATASET_DIR / "subs"
PAIRS_PATH = LLM_DATASET_DIR / "aligned_pairs.jsonl"
OUTPUTS_DIR = PROJECT_ROOT / "outputs_qwen"
DEFAULT_ADAPTER_DIR = PROJECT_ROOT / "models" / "sub_lora_adapter"

_TIME_RE = re.compile(
    r"(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{2}:\d{2}[.,]\d{3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{2}:\d{2}[.,]\d{3})"
)
_BRACKET_RE = re.compile(r"\[[^\]]{1,28}\]|\([^\)]{1,20}\)|（[^）]{1,20}）|[♪♫]+")
_HTML_RE = re.compile(r"<[^>]+>")
_SPEAKER_DASH_RE = re.compile(r"^\s*[-–—]\s*")
_HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def find_exe(name: str) -> str:
    venv_cand = PROJECT_ROOT / ".venv" / "Scripts" / f"{name}.exe"
    if venv_cand.exists():
        return str(venv_cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"找不到執行檔: {name}")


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


def _clean_sub_text(raw: str) -> str:
    txt = _HTML_RE.sub(" ", raw.replace("\r", " ").replace("\n", " "))
    txt = _BRACKET_RE.sub(" ", txt)
    txt = _SPEAKER_DASH_RE.sub("", txt)
    return re.sub(r"\s+", " ", txt).strip()


def parse_srt(path: Path) -> List[Tuple[int, int, str]]:
    content = path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"\r?\n\r?\n+", content)
    cues: List[Tuple[int, int, str]] = []
    for block in blocks:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        ts_idx = next((i for i, l in enumerate(lines) if _TIME_RE.search(l)), None)
        if ts_idx is None:
            continue
        m = _TIME_RE.search(lines[ts_idx])
        if m is None:
            continue
        s_ms = _ts_to_ms(m.group(1))
        e_ms = _ts_to_ms(m.group(2))
        if e_ms <= s_ms:
            continue
        raw_txt = " ".join(lines[ts_idx + 1:])
        if "♪" in raw_txt or "♫" in raw_txt:
            continue
        txt = _clean_sub_text(raw_txt)
        if txt:
            cues.append((s_ms, e_ms, txt))
    cues.sort(key=lambda x: x[0])
    return cues


def download_dual_subs(urls: List[str], src_lang: str = "ko", tgt_lang: str = "zh-Hant") -> List[Tuple[str, Path, Path]]:
    SUBS_DIR.mkdir(parents=True, exist_ok=True)
    yt_dlp = find_exe("yt-dlp")
    has_node = bool(shutil.which("node"))

    def fetch_one(url: str) -> Optional[Tuple[str, Path, Path]]:
        vid, clean_url = validate_youtube_url(url)
        ko_path = SUBS_DIR / f"{vid}.{src_lang}.srt"
        zh_path = SUBS_DIR / f"{vid}.{tgt_lang}.srt"
        if not (ko_path.exists() and zh_path.exists()):
            cmd = [
                yt_dlp,
                "--no-playlist",
                "--skip-download",
                "--write-subs",
                "--sub-langs",
                f"{src_lang},{tgt_lang}",
                "--sub-format",
                "srt",
                "-o",
                str(SUBS_DIR / "%(id)s.%(ext)s"),
            ]
            if has_node:
                cmd.extend(["--js-runtimes", "node"])
            cmd.append(clean_url)
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0:
                print(f"  [略過] {vid} 字幕下載失敗", file=sys.stderr)
                return None
        if ko_path.exists() and zh_path.exists():
            return vid, ko_path, zh_path
        return None

    print(f"[下載字幕] 並行抓取 {len(urls)} 支影片的官方雙語字幕 ({src_lang} + {tgt_lang})...")
    found: List[Tuple[str, Path, Path]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for item in pool.map(fetch_one, urls):
            if item is not None:
                found.append(item)
    print(f"  -> 成功取得 {len(found)} / {len(urls)} 支雙語字幕檔")
    return found


def align_video_subs(vid: str, ko_path: Path, zh_path: Path) -> List[Dict[str, Any]]:
    ko_cues = parse_srt(ko_path)
    zh_cues = parse_srt(zh_path)
    if not ko_cues or not zh_cues:
        return []

    aligned: List[Dict[str, Any]] = []
    z_idx = 0
    n_zh = len(zh_cues)

    for ks, ke, ktxt in ko_cues:
        kdur = max(1, ke - ks)
        while z_idx < n_zh and zh_cues[z_idx][1] < ks - 800:
            z_idx += 1

        # 尋找時間高度重疊的繁中字幕條目（允許 1 對 1 或完全落於同一時間區間的合併）
        matched_zh = []
        j = z_idx
        while j < n_zh and zh_cues[j][0] <= ke + 700:
            zs, ze, ztxt = zh_cues[j]
            ov = min(ke, ze) - max(ks, zs)
            zdur = max(1, ze - zs)
            if ov > 0 and (ov / min(kdur, zdur)) >= 0.65:
                matched_zh.append((zs, ze, ztxt))
            j += 1

        if not matched_zh or len(matched_zh) > 2:
            continue

        ms = matched_zh[0][0]
        me = matched_zh[-1][1]
        if abs(ks - ms) > 750 or abs(ke - me) > 750:
            continue

        ztxt = to_tw(" ".join(x[2] for x in matched_zh).strip())
        # 嚴格品質過濾：韓文須含諺文、繁中須含漢字且不可殘留任何韓文諺文
        if len(ktxt) < 2 or len(ztxt) < 2:
            continue
        if not _HANGUL_RE.search(ktxt):
            continue
        if not _CJK_RE.search(ztxt) or _HANGUL_RE.search(ztxt):
            continue
        ratio = len(ztxt) / max(len(ktxt), 1)
        if ratio < 0.22 or ratio > 2.4:
            continue

        prev_ko = ""
        prev_zh = ""
        if aligned:
            last = aligned[-1]
            if ks - last["end_ms"] <= 4000 and len(last["src"]) >= 5:
                prev_ko = last["src"]
                prev_zh = last["tgt"]

        aligned.append({
            "video_id": vid,
            "start_ms": ks,
            "end_ms": ke,
            "lang": "ko",
            "src": ktxt,
            "tgt": ztxt,
            "prev_src": prev_ko,
            "prev_tgt": prev_zh,
        })
    return aligned


def build_parallel_dataset(urls: List[str], max_train: int = 5000, max_eval: int = 160) -> List[Dict[str, Any]]:
    sub_files = download_dual_subs(urls)
    if not sub_files:
        raise RuntimeError("未成功抓取任何官方雙語字幕，無法建置資料集。")

    raw_pairs: List[Dict[str, Any]] = []
    seen_src = set()
    for vid, ko_p, zh_p in sub_files:
        pairs = align_video_subs(vid, ko_p, zh_p)
        kept_vid = 0
        for p in pairs:
            key = re.sub(r"[\s.,?!~]+", "", p["src"]).lower()
            if key in seen_src:
                continue
            seen_src.add(key)
            raw_pairs.append(p)
            kept_vid += 1
        print(f"  [對齊] {vid}: {kept_vid} 句有效雙語對照")

    if not raw_pairs:
        raise RuntimeError("時間軸對齊後無有效雙語句。")

    # 均勻跨影片抽樣至 max_train + max_eval，涵蓋全部直播語境
    total_cap = max_train + max_eval
    if len(raw_pairs) > total_cap:
        step = len(raw_pairs) / total_cap
        selected = [raw_pairs[int(i * step)] for i in range(total_cap)]
    else:
        selected = raw_pairs

    eval_n = min(max_eval, max(20, len(selected) // 20))
    stride = max(2, len(selected) // eval_n)
    eval_idxs = set(range(stride // 2, len(selected), stride)[:eval_n])

    for i, item in enumerate(selected):
        item["split"] = "eval" if i in eval_idxs else "train"
        # 約 40% 樣本帶入前一句脈絡，與 live_translator.py 實際推論分佈一致
        item["use_ctx"] = bool(item["prev_src"] and (i % 5 in (1, 3)))

    LLM_DATASET_DIR.mkdir(parents=True, exist_ok=True)
    with PAIRS_PATH.open("w", encoding="utf-8") as f:
        for row in selected:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    n_tr = sum(1 for r in selected if r["split"] == "train")
    n_ev = sum(1 for r in selected if r["split"] == "eval")
    print(f"\n[語料完成] 原始去重 {len(raw_pairs)} 句 -> 抽樣 {len(selected)} 句（訓練 {n_tr} / 驗證 {n_ev}）")
    print(f"  -> {PAIRS_PATH}")
    return selected


def load_parallel_dataset() -> List[Dict[str, Any]]:
    if not PAIRS_PATH.exists():
        raise FileNotFoundError(f"找不到雙語語料檔: {PAIRS_PATH}")
    rows = []
    with PAIRS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


_LIVESTREAM_CURATED_PAIRS: List[Tuple[str, str]] = [
    ("다음 영상에서 만나요.", "下支影片見。"),
    ("한번 찾아볼까?", "找找看吧？"),
    ("지금 뭔가 블루 모니터 하면 이쁠 것 같은 각도", "現在用藍色螢幕感覺會很好看的角度。"),
    ("이거 봐, 이거 봐야겠다.", "看這個，我得看看這個。"),
    ("안녕하세요, 여러분.", "大家好。"),
    ("다들 제가 보고 싶으셨나요?", "大家都很想我嗎？"),
    ("오랜만에 한국에서 대면 팬싸를 해서 재밌었습니다.", "好久沒在韓國辦實體簽售會了，超好玩的。"),
    ("오해원이 하는 새해 첫 라방!", "吳海媛的新年第一場直播！"),
    ("유튜브는 노래를 들을 수가 없어.", "YouTube 沒辦法放歌聽。"),
    ("오늘 헤메코 너무 마음에 들어요.", "今天的妝髮造型我超喜歡的。"),
    ("진짜 꿀잼이다, 레전드네!", "真的超有趣，簡直超神！"),
    ("아이고, 깜짝 놀랐잖아!", "哎唷，嚇我一跳！"),
    ("헐, 진짜요? 대박이다.", "天啊，真的嗎？太狂了吧。"),
    ("댓글을 읽어보겠습니다.", "我來唸一下留言。"),
    ("방음 문이어가지고 이렇게 닫으면 조금 더 방음이 잘 되는 거예요.", "因為這是隔音門，這樣關起來隔音會更好一點。"),
    ("나 예전에 이 세계관 듣고 가사 쓴 적도 있는데 너무 오글거려서 못 말하겠어요.", "我以前聽過這個世界觀還寫過歌詞，但太尷尬了說不出口。"),
    ("오늘 텐션 왜 이렇게 높아?", "今天氣氛怎麼這麼嗨？"),
    ("오히려 좋아, 진짜 괜찮아.", "反而更好，真的沒關係。"),
    ("구독과 좋아요 부탁드려요!", "請記得訂閱加按讚喔！"),
    ("브이로그 편집하는데 시간 진짜 오래 걸렸어요.", "剪這支 Vlog 真的花了我超久時間。"),
    ("잠시만요, 카메라 좀 조정할게요.", "等一下喔，我調一下鏡頭。"),
    ("지금 소리 잘 들려요?", "現在聲音聽得清楚嗎？"),
    ("배고파 죽겠어, 뭐 먹지?", "餓死我了，要吃什麼好呢？"),
    ("오늘 라이브 와줘서 너무 고마워요.", "今天謝謝大家來看直播。"),
    ("다들 잘 자고 내일 또 만나요!", "大家晚安，明天再見喔！"),
]

_EXTRA_TW_PUNCT = str.maketrans({",": "，", "?": "？", "!": "！", ";": "；"})


def _normalize_tw_subtitle(text: str) -> str:
    txt = _clean_sub_text(text).lstrip(">").strip()
    txt = to_tw(txt)
    # 若為純中文語句，將常見半形標點轉為自然全形標點（保留英文數字間的小數點）
    txt = txt.translate(_EXTRA_TW_PUNCT)
    txt = re.sub(r"\s*([，？！；。])\s*", r"\1", txt)
    return txt.strip()


def build_hf_spoken_dataset(max_train: int = 5500, max_eval: int = 200) -> List[Dict[str, Any]]:
    """從 HuggingFace AI-Hub 官方口語／影視字幕語料庫建置純淨韓→台灣繁中訓練集。"""
    from datasets import load_dataset

    print("[資料集] 讀取 AI-Hub 韓中人工翻譯語料（篩選口語對話 aihub-546 與影視廣播字幕 aihub-71263）...")
    ds = load_dataset("traintogpb/aihub-kozh-translation-integrated-small-100k", split="train")

    broadcast_rows: List[Dict[str, Any]] = []
    dialogue_rows: List[Dict[str, Any]] = []
    seen_ko = set()

    def _try_add(ko_raw: str, zh_raw: str, bucket: List[Dict[str, Any]], tag: str) -> None:
        ko = _clean_sub_text(str(ko_raw or "")).lstrip(">").strip()
        zh = _normalize_tw_subtitle(str(zh_raw or ""))
        if not (3 <= len(ko) <= 95 and 2 <= len(zh) <= 85):
            return
        if not _HANGUL_RE.search(ko) or not _CJK_RE.search(zh) or _HANGUL_RE.search(zh):
            return
        ratio = len(zh) / max(len(ko), 1)
        if ratio < 0.22 or ratio > 2.2:
            return
        key = re.sub(r"[\s.,?!~]+", "", ko).lower()
        if key in seen_ko:
            return
        seen_ko.add(key)
        bucket.append({
            "video_id": tag,
            "lang": "ko",
            "src": ko,
            "tgt": zh,
            "prev_src": "",
            "prev_tgt": "",
            "use_ctx": False,
        })

    for row in ds:
        src_tag = row.get("source", "")
        if src_tag == "aihub-71263":
            _try_add(row.get("ko", ""), row.get("zh", ""), broadcast_rows, "aihub-71263")
        elif src_tag == "aihub-546":
            _try_add(row.get("ko", ""), row.get("zh", ""), dialogue_rows, "aihub-546")

    print(f"  -> 篩選完成：影視字幕 {len(broadcast_rows)} 句 | 日常口語 {len(dialogue_rows)} 句")

    # 影視字幕優先取約 60%，日常口語取約 40%
    total_cap = max_train + max_eval
    b_cap = min(len(broadcast_rows), int(total_cap * 0.6))
    d_cap = min(len(dialogue_rows), total_cap - b_cap)

    def _even_sample(lst: List[Dict[str, Any]], k: int) -> List[Dict[str, Any]]:
        if len(lst) <= k:
            return list(lst)
        step = len(lst) / k
        return [lst[int(i * step)] for i in range(k)]

    selected = _even_sample(broadcast_rows, b_cap) + _even_sample(dialogue_rows, d_cap)

    # 補入直播高頻口語與詞庫範例（重複 2 次加強直播口語風格與詞庫遵守度）
    curated: List[Dict[str, Any]] = []
    for ko, zh in _LIVESTREAM_CURATED_PAIRS:
        curated.append({
            "video_id": "curated-live",
            "lang": "ko",
            "src": ko,
            "tgt": to_tw(zh),
            "prev_src": "",
            "prev_tgt": "",
            "use_ctx": False,
        })
    selected.extend(curated * 2)

    eval_n = min(max_eval, max(40, len(selected) // 25))
    stride = max(2, len(selected) // eval_n)
    eval_idxs = set(range(stride // 2, len(selected), stride)[:eval_n])

    # 為部分訓練樣本注入真實前一句脈絡（讓模型習慣看過前文但絕不重複輸出前文）
    for i, item in enumerate(selected):
        item["split"] = "eval" if (i in eval_idxs and item["video_id"] != "curated-live") else "train"
        if i > 0 and (i % 4 == 1) and len(selected[i - 1]["src"]) >= 5:
            item["prev_src"] = selected[i - 1]["src"]
            item["prev_tgt"] = selected[i - 1]["tgt"]
            item["use_ctx"] = True

    LLM_DATASET_DIR.mkdir(parents=True, exist_ok=True)
    with PAIRS_PATH.open("w", encoding="utf-8") as f:
        for row in selected:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    n_tr = sum(1 for r in selected if r["split"] == "train")
    n_ev = sum(1 for r in selected if r["split"] == "eval")
    print(f"[語料完成] 共 {len(selected)} 句（訓練 {n_tr} / 驗證 {n_ev}）-> {PAIRS_PATH}")
    return selected


def train_and_merge_qwen(
    rows: List[Dict[str, Any]],
    epochs: float,
    batch_size: int,
    grad_accum: int,
    lr: float,
    lora_r: int,
    lora_alpha: int,
    adapter_dir: Path,
    export_merged: bool = False,
    max_steps: int = -1,
) -> Path:
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from torch.utils.data import Dataset as TorchDataset
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments

    use_bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    use_fp16 = torch.cuda.is_available() and not use_bf16

    print(f"[模型] 以純 PyTorch + BnB 4-bit QLoRA 載入基底模型: {BASE_MODEL_NAME} (bf16={use_bf16})")
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL_NAME)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL_NAME,
        device_map={"": 0} if torch.cuda.is_available() else "auto",
        dtype=torch.bfloat16 if use_bf16 else torch.float16,
    )
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)

    lora_config = LoraConfig(
        r=lora_r,
        lora_alpha=lora_alpha,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    sys_prompt = build_system_prompt("ko")

    class TranslationSFTDataset(TorchDataset):
        """只對 assistant 繁中譯文區段計算 Cross-Entropy Loss（prompt 區段一律設為 -100）。"""

        def __init__(self, split_rows: List[Dict[str, Any]]):
            self.samples: List[Tuple[List[int], List[int]]] = []
            for item in split_rows:
                ctx_pairs = [(item["prev_src"], item["prev_tgt"])] if item.get("use_ctx") and item.get("prev_src") else []
                gloss_pairs = select_glossary(item["src"])
                user_msg = build_user_prompt(item["src"], ctx_pairs, gloss_pairs, is_interim=False)
                prefix_msgs = [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_msg},
                ]
                prefix_text = tokenizer.apply_chat_template(prefix_msgs, tokenize=False, add_generation_prompt=True)
                target_text = item["tgt"].strip() + tokenizer.eos_token

                prefix_ids = tokenizer(prefix_text, add_special_tokens=False).input_ids
                target_ids = tokenizer(target_text, add_special_tokens=False).input_ids
                input_ids = prefix_ids + target_ids
                if len(input_ids) > MAX_SEQ_LENGTH or len(target_ids) < 2:
                    continue
                labels = ([-100] * len(prefix_ids)) + target_ids
                self.samples.append((input_ids, labels))

        def __len__(self) -> int:
            return len(self.samples)

        def __getitem__(self, idx: int) -> Dict[str, List[int]]:
            ids, lbls = self.samples[idx]
            return {"input_ids": ids, "labels": lbls}

    pad_id = tokenizer.pad_token_id

    def collate_fn(features: List[Dict[str, List[int]]]) -> Dict[str, torch.Tensor]:
        max_len = max(len(f["input_ids"]) for f in features)
        input_ids_batch = []
        attn_batch = []
        labels_batch = []
        for f in features:
            pad_n = max_len - len(f["input_ids"])
            input_ids_batch.append(f["input_ids"] + [pad_id] * pad_n)
            attn_batch.append([1] * len(f["input_ids"]) + [0] * pad_n)
            labels_batch.append(f["labels"] + [-100] * pad_n)
        return {
            "input_ids": torch.tensor(input_ids_batch, dtype=torch.long),
            "attention_mask": torch.tensor(attn_batch, dtype=torch.long),
            "labels": torch.tensor(labels_batch, dtype=torch.long),
        }

    train_rows = [r for r in rows if r.get("split") != "eval"]
    eval_rows = [r for r in rows if r.get("split") == "eval"]
    train_ds = TranslationSFTDataset(train_rows)
    eval_ds = TranslationSFTDataset(eval_rows)
    print(f"  -> 訓練集: {len(train_ds)} 筆 | 驗證集: {len(eval_ds)} 筆（已啟用 Response-Only Loss Masking）")

    ckpt_dir = OUTPUTS_DIR / "checkpoints"
    if ckpt_dir.exists():
        shutil.rmtree(ckpt_dir)
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    steps_per_epoch = max(1, math.ceil(len(train_ds) / (batch_size * grad_accum)))
    total_steps = max_steps if max_steps > 0 else max(1, int(steps_per_epoch * epochs))
    eval_steps = max(30, total_steps // 4)

    ta_sig = inspect.signature(TrainingArguments.__init__).parameters
    ta_kwargs: Dict[str, Any] = dict(
        per_device_train_batch_size=batch_size,
        per_device_eval_batch_size=min(2, batch_size),
        eval_accumulation_steps=4,
        gradient_accumulation_steps=grad_accum,
        warmup_steps=max(5, int(total_steps * 0.06)),
        num_train_epochs=epochs,
        max_steps=max_steps,
        learning_rate=lr,
        fp16=use_fp16,
        bf16=use_bf16,
        logging_steps=max(5, total_steps // 15),
        save_strategy="steps",
        save_steps=eval_steps,
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        optim="paged_adamw_8bit",
        weight_decay=0.01,
        lr_scheduler_type="cosine",
        seed=3407,
        output_dir=str(ckpt_dir),
        report_to="none",
        remove_unused_columns=False,
        dataloader_num_workers=0,
    )
    if "eval_strategy" in ta_sig:
        ta_kwargs["eval_strategy"] = "steps"
    else:
        ta_kwargs["evaluation_strategy"] = "steps"
    ta_kwargs["eval_steps"] = eval_steps

    trainer = Trainer(
        model=model,
        args=TrainingArguments(**ta_kwargs),
        train_dataset=train_ds,
        eval_dataset=eval_ds,
        data_collator=collate_fn,
    )

    print("[評估] 訓練前驗證集 Loss...")
    pre_eval = trainer.evaluate()
    print(f"  -> 訓練前 eval_loss = {pre_eval.get('eval_loss', float('nan')):.4f}")

    print(f"[訓練] 開始在 RTX 5050 上執行 Qwen2.5-3B QLoRA 翻譯微調（{epochs} epochs, {total_steps} 步, lr={lr}）...")
    res = trainer.train()
    print(f"[訓練完成] train_loss = {res.training_loss:.4f}")

    post_eval = trainer.evaluate()
    print(f"[評估] 最佳 Checkpoint eval_loss = {post_eval.get('eval_loss', float('nan')):.4f}")

    if adapter_dir.exists():
        shutil.rmtree(adapter_dir)
    adapter_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    print(f"[OK] Qwen LoRA 權重已儲存至: {adapter_dir}")

    if export_merged:
        merged_dir = OUTPUTS_DIR / "merged_hf"
        if merged_dir.exists():
            shutil.rmtree(merged_dir)
        merged_dir.mkdir(parents=True, exist_ok=True)
        print(f"[合併] 正在反量化並合併 16-bit 權重至: {merged_dir}")
        merged = model.merge_and_unload()
        merged.save_pretrained(str(merged_dir), safe_serialization=True)
        tokenizer.save_pretrained(str(merged_dir))
        return merged_dir
    return adapter_dir


def merge_adapter_to_hf(adapter_dir: Path, merged_dir: Optional[Path] = None) -> Path:
    """將 4-bit BnB 基底模型反量化為 16-bit 並與 LoRA 權重合併為標準 HuggingFace safetensors（供 Ollama 量化匯入）。"""
    import gc
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    out_dir = merged_dir or (OUTPUTS_DIR / "merged_hf")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[合併] 載入基底模型並反量化為 16-bit: {BASE_MODEL_NAME}")
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL_NAME)
    base = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL_NAME,
        device_map={"": 0} if torch.cuda.is_available() else "auto",
        dtype=torch.float16,
    )
    base.dequantize()
    base = base.to("cpu")
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    gc.collect()

    print(f"[合併] 套用並融合 LoRA 權重: {adapter_dir}")
    peft_model = PeftModel.from_pretrained(base, str(adapter_dir))
    merged = peft_model.merge_and_unload()
    merged = merged.to(dtype=torch.float16)

    merged.is_quantized = False
    merged.quantization_method = None
    merged.hf_quantizer = None
    merged._weight_conversions = []
    if hasattr(merged.config, "quantization_config"):
        delattr(merged.config, "quantization_config")
    merged.config.dtype = "float16"

    print(f"[合併] 寫入 16-bit safetensors 至: {out_dir}")
    merged.save_pretrained(str(out_dir), safe_serialization=True, max_shard_size="2GB")
    tokenizer.save_pretrained(str(out_dir))

    cfg_path = out_dir / "config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg.pop("quantization_config", None)
        cfg["torch_dtype"] = "float16"
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[OK] 已完成 16-bit 模型合併: {out_dir}")
    return out_dir


def build_gemini_distill_dataset(
    distill_path: Path,
    min_pairs: int = 100,
    force: bool = False,
    mix_hf_max: int = 0,
) -> List[Dict[str, Any]]:
    """從線上 Gemini 自動累積的 logs/gemini_distill_pairs.jsonl 建立知識蒸餾訓練語料。"""
    if not distill_path.exists():
        raise FileNotFoundError(
            f"尚未找到 Gemini 蒸餾語料檔：{distill_path}\n"
            "請先開啟主控台以 Gemini 原生聽譯觀看直播（取消勾選隱私無痕模式），系統會自動將 Gemini 的高品質翻譯累積進該檔案。"
        )

    raw_rows: List[Dict[str, Any]] = []
    seen: set = set()
    with distill_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            src = _clean_sub_text(str(obj.get("src", "")))
            tgt = _normalize_tw_subtitle(str(obj.get("tgt", "")))
            lang = str(obj.get("lang", "ko") or "ko").strip().lower()
            if not (3 <= len(src) <= 120 and 2 <= len(tgt) <= 100):
                continue
            if not _CJK_RE.search(tgt) or _HANGUL_RE.search(tgt):
                continue
            key = re.sub(r"[\s.,?!~]+", "", src).lower()
            if not key or key in seen:
                continue
            seen.add(key)
            p_src = _clean_sub_text(str(obj.get("prev_src", "")))
            p_tgt = _normalize_tw_subtitle(str(obj.get("prev_tgt", "")))
            use_ctx = bool(len(p_src) >= 4 and len(p_tgt) >= 2 and not _HANGUL_RE.search(p_tgt))
            raw_rows.append({
                "video_id": f"gemini-{obj.get('model', 'cloud')}",
                "lang": lang if lang in ("ko", "ja", "en") else "ko",
                "src": src,
                "tgt": tgt,
                "prev_src": p_src if use_ctx else "",
                "prev_tgt": p_tgt if use_ctx else "",
                "use_ctx": use_ctx,
            })

    print(f"[Gemini 蒸餾語料] 讀取並清洗完成：共 {len(raw_rows)} 句有效高品質雙語句對")
    if len(raw_rows) < min_pairs and not force:
        raise RuntimeError(
            f"目前僅累積 {len(raw_rows)} 句 Gemini 翻譯語料（低於建議門檻 {min_pairs} 句）。\n"
            f"建議先用 Gemini 原生聽譯多看約 30~60 分鐘直播（達 {min_pairs}~300 句）再訓練，效果會好非常多；\n"
            "若要立即強制測試微調，請加上 --force 參數。"
        )

    # 切出約 8%（至少 5 句、至多 120 句）作為 Gemini 黃金驗證集
    eval_n = max(5, min(120, len(raw_rows) // 12)) if len(raw_rows) >= 12 else max(1, len(raw_rows) // 5)
    stride = max(2, len(raw_rows) // max(eval_n, 1))
    eval_idxs = set(range(stride // 2, len(raw_rows), stride)[:eval_n])

    selected: List[Dict[str, Any]] = []
    for i, r in enumerate(raw_rows):
        r["split"] = "eval" if i in eval_idxs else "train"
        selected.append(r)

    # 若有要求混入 HuggingFace 口語保底語料，避免小量蒸餾造成災難性遺忘，同時將 Gemini 訓練句加權 2 倍
    if mix_hf_max > 0:
        print(f"[蒸餾混合] 混入最多 {mix_hf_max} 句 AI-Hub 口語保底語料並將 Gemini 黃金語料加權 2x...")
        hf_rows = build_hf_spoken_dataset(max_train=mix_hf_max, max_eval=60)
        gemini_train = [r for r in selected if r["split"] == "train"]
        selected.extend(dict(r) for r in gemini_train)
        for hr in hf_rows:
            if hr.get("split") == "train":
                selected.append(hr)
    else:
        # 補入直播高頻口語範例作為保底錨點
        for ko, zh in _LIVESTREAM_CURATED_PAIRS:
            selected.append({
                "video_id": "curated-live",
                "lang": "ko",
                "src": ko,
                "tgt": to_tw(zh),
                "prev_src": "",
                "prev_tgt": "",
                "use_ctx": False,
                "split": "train",
            })

    LLM_DATASET_DIR.mkdir(parents=True, exist_ok=True)
    with PAIRS_PATH.open("w", encoding="utf-8") as f:
        for row in selected:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    n_tr = sum(1 for r in selected if r["split"] == "train")
    n_ev = sum(1 for r in selected if r["split"] == "eval")
    print(f"[蒸餾語料就緒] 訓練 {n_tr} 句 / 驗證 {n_ev} 句 -> {PAIRS_PATH}")
    return selected


def export_gguf_and_quantize(merged_dir: Path, quantize: str = "Q4_K_M") -> Path:
    """將 16-bit safetensors 轉為 F16 GGUF，並以 Ollama 內建 llama-quantize 量化為 Q4_K_M GGUF。"""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    llama_conv = OUTPUTS_DIR / "llama_conv"
    conv_script = llama_conv / "convert_hf_to_gguf.py"
    gguf_py = llama_conv / "gguf-py"

    if not conv_script.exists() or not gguf_py.exists():
        print("[GGUF] 正在精簡下載 llama.cpp 轉換工具（僅 convert_hf_to_gguf.py / conversion / gguf-py）...")
        if llama_conv.exists():
            shutil.rmtree(llama_conv)
        subprocess.run(
            ["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
             "https://github.com/ggml-org/llama.cpp.git", str(llama_conv)],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(llama_conv), "sparse-checkout", "set", "--no-cone",
             "/convert_hf_to_gguf.py", "/conversion/", "/gguf-py/"],
            check=True,
        )

    f16_gguf = OUTPUTS_DIR / "qwen2.5-sub-tw-f16.gguf"
    q_tag = quantize.upper()
    q_gguf = OUTPUTS_DIR / f"qwen2.5-sub-tw-{quantize.lower()}.gguf"

    env = dict(os.environ)
    env["PYTHONPATH"] = str(gguf_py) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    print(f"[GGUF] 正在將 16-bit 模型轉為 F16 GGUF -> {f16_gguf.name}")
    subprocess.run(
        [sys.executable, "-u", str(conv_script), str(merged_dir), "--outfile", str(f16_gguf), "--outtype", "f16"],
        env=env,
        check=True,
    )

    ollama_exe = Path(find_exe("ollama"))
    quant_exe = ollama_exe.parent / "lib" / "ollama" / "llama-quantize.exe"
    if not quant_exe.exists():
        raise FileNotFoundError(f"找不到 Ollama 內建量化工具：{quant_exe}")

    print(f"[GGUF] 正在以 llama-quantize 量化為 {q_tag} -> {q_gguf.name}")
    subprocess.run([str(quant_exe), str(f16_gguf), str(q_gguf), q_tag], check=True)
    return q_gguf


def cleanup_training_artifacts(clean_hf_cache: bool = True) -> None:
    """訓練並成功匯入 Ollama 後自動清理所有暫存產物與下載快取，釋放硬碟空間。"""
    targets = [
        OUTPUTS_DIR,
        LLM_DATASET_DIR,
        DEFAULT_ADAPTER_DIR,
        PROJECT_ROOT / "unsloth_compiled_cache",
    ]
    if clean_hf_cache:
        targets.append(Path.home() / ".cache" / "huggingface")
    freed = 0
    for t in targets:
        if not t.exists():
            continue
        try:
            size = sum(p.stat().st_size for p in t.rglob("*") if p.is_file())
            shutil.rmtree(t, ignore_errors=True)
            freed += size
            print(f"[空間清理] 已移除 {t} ({size / (1024 * 1024):.1f} MB)")
        except Exception as ex:
            print(f"[空間清理] 略過 {t}: {ex}")
    print(f"[空間清理完成] 共自動釋放 {freed / (1024 * 1024):.1f} MB")


def import_into_ollama(gguf_path: Path, ollama_model_name: str, quantize: str = "q4_k_m", use_adapter: bool = False) -> None:
    ollama_exe = find_exe("ollama")
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    modelfile_path = OUTPUTS_DIR / "Modelfile.qwen_sub"
    modelfile_content = (
        f"FROM {gguf_path.resolve()}\n"
        'TEMPLATE """{{- if .Messages }}\n'
        "{{- if .System }}<|im_start|>system\n"
        "{{ .System }}<|im_end|>\n"
        "{{ end }}\n"
        "{{- range $i, $_ := .Messages }}\n"
        "{{- $last := eq (len (slice $.Messages $i)) 1 -}}\n"
        '{{- if eq .Role "user" }}<|im_start|>user\n'
        "{{ .Content }}<|im_end|>\n"
        '{{ else if eq .Role "assistant" }}<|im_start|>assistant\n'
        "{{ .Content }}{{ if not $last }}<|im_end|>\n"
        "{{ end }}\n"
        "{{- end }}\n"
        '{{- if and (ne .Role "assistant") $last }}<|im_start|>assistant\n'
        "{{ end }}\n"
        "{{- end }}\n"
        "{{- else }}\n"
        "{{- if .System }}<|im_start|>system\n"
        "{{ .System }}<|im_end|>\n"
        "{{ end }}{{ if .Prompt }}<|im_start|>user\n"
        "{{ .Prompt }}<|im_end|>\n"
        "{{ end }}<|im_start|>assistant\n"
        '{{ end }}{{ .Response }}{{ if .Response }}<|im_end|>{{ end }}"""\n'
        'PARAMETER stop "<|im_start|>"\n'
        'PARAMETER stop "<|im_end|>"\n'
        "PARAMETER temperature 0.05\n"
        "PARAMETER top_p 0.85\n"
        "PARAMETER repeat_penalty 1.08\n"
    )
    modelfile_path.write_text(modelfile_content, encoding="utf-8")

    cmd = [ollama_exe, "create", ollama_model_name, "-f", str(modelfile_path)]
    print(f"[Ollama 匯入] 正在註冊專屬翻譯模型: {ollama_model_name} ({gguf_path.name})...")
    subprocess.run(cmd, check=True)
    print(f"[OK] 專屬翻譯模型 {ollama_model_name} 已成功註冊至 Ollama！")


def _load_urls_from_file(path: Path) -> List[str]:
    raw = path.read_text(encoding="utf-8").strip()
    urls: List[str] = []
    if path.suffix.lower() == ".json":
        for item in json.loads(raw):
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
    parser = argparse.ArgumentParser(description="從 YouTube 官方雙語字幕微調 Qwen2.5 並匯入 Ollama")
    parser.add_argument("--url", action="append", help="YouTube 影片網址")
    parser.add_argument("--url-file", default="", help="包含影片清單的 JSON 或文字檔")
    parser.add_argument("--hf-corpus", action="store_true", help="使用 HuggingFace AI-Hub 官方口語／影視韓中平行語料")
    parser.add_argument("--from-gemini-logs", action="store_true", help="使用線上 Gemini 累積的高品質翻譯紀錄（logs/gemini_distill_pairs.jsonl）進行知識蒸餾微調")
    parser.add_argument("--distill-file", default=str(PROJECT_ROOT / "logs" / "gemini_distill_pairs.jsonl"), help="Gemini 蒸餾語料 JSONL 路徑")
    parser.add_argument("--min-pairs", type=int, default=100, help="Gemini 蒸餾建議最低句數門檻（預設 100）")
    parser.add_argument("--mix-hf", type=int, default=0, help="蒸餾時混入的 AI-Hub 保底口語句數（預設 0；建議 300~1000 防止過擬合）")
    parser.add_argument("--force", action="store_true", help="忽略最低句數門檻強制開始訓練")
    parser.add_argument("--auto-clean", action="store_true", help="匯入 Ollama 成功後自動清理所有訓練暫存檔與 HuggingFace 快取")
    parser.add_argument("--max-train", type=int, default=4500, help="訓練集最大句數（預設 4500）")
    parser.add_argument("--max-eval", type=int, default=150, help="驗證集句數（預設 150）")
    parser.add_argument("--epochs", type=float, default=1.0, help="訓練輪數（預設 1.0）")
    parser.add_argument("--max-steps", type=int, default=-1, help="最大訓練步數（-1 表示依 epochs 決定）")
    parser.add_argument("--batch-size", type=int, default=2, help="單步 batch size（預設 2，避免 8GB VRAM 溢位）")
    parser.add_argument("--grad-accum", type=int, default=8, help="梯度累積步數（預設 8）")
    parser.add_argument("--lr", type=float, default=2e-4, help="學習率（預設 2e-4）")
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lora-alpha", type=int, default=32)
    parser.add_argument("--ollama-name", default="qwen2.5-sub-tw:3b", help="註冊進 Ollama 的模型名稱")
    parser.add_argument("--quantize", default="q4_k_m", help="Ollama 量化等級（預設 q4_k_m）")
    parser.add_argument("--prepare-only", action="store_true", help="僅下載並對齊雙語字幕，不執行訓練")
    parser.add_argument("--skip-prepare", action="store_true", help="直接讀取既有 llm_dataset/aligned_pairs.jsonl")
    parser.add_argument("--skip-ollama", action="store_true", help="僅訓練與合併，略過 ollama create")
    parser.add_argument("--merge-only", action="store_true", help="僅將 models/sub_lora_adapter 合併成 16-bit safetensors")
    parser.add_argument("--import-only", action="store_true", help="直接將既有 outputs_qwen/merged_hf 匯入 Ollama（若不存在則先合併）")
    args = parser.parse_args()

    if args.merge_only:
        merge_adapter_to_hf(DEFAULT_ADAPTER_DIR)
        return

    if args.import_only:
        merged_dir = OUTPUTS_DIR / "merged_hf"
        if not (merged_dir / "config.json").exists():
            merged_dir = merge_adapter_to_hf(DEFAULT_ADAPTER_DIR, merged_dir)
        gguf_path = export_gguf_and_quantize(merged_dir, quantize=args.quantize)
        import_into_ollama(gguf_path, args.ollama_name, quantize=args.quantize, use_adapter=False)
        if args.auto_clean:
            cleanup_training_artifacts(clean_hf_cache=True)
        return

    if args.from_gemini_logs:
        rows = build_gemini_distill_dataset(
            Path(args.distill_file),
            min_pairs=args.min_pairs,
            force=args.force,
            mix_hf_max=args.mix_hf,
        )
    elif args.skip_prepare:
        rows = load_parallel_dataset()
    elif args.hf_corpus:
        rows = build_hf_spoken_dataset(max_train=args.max_train, max_eval=args.max_eval)
    else:
        urls: List[str] = []
        if args.url_file:
            urls.extend(_load_urls_from_file(Path(args.url_file)))
        if args.url:
            urls.extend(args.url)
        if not urls:
            parser.error("請提供 --from-gemini-logs、--hf-corpus、--url 或 --skip-prepare。")
        rows = build_parallel_dataset(urls, max_train=args.max_train, max_eval=args.max_eval)

    if args.prepare_only:
        print("\n[雙語語料前 8 筆預覽]")
        for r in rows[:8]:
            ctx_tag = "+ctx" if r.get("use_ctx") else "solo"
            print(f"  [{r['split']}|{ctx_tag}] {r['src']}  ==>  {r['tgt']}")
        return

    saved_dir = train_and_merge_qwen(
        rows=rows,
        epochs=args.epochs,
        batch_size=args.batch_size,
        grad_accum=args.grad_accum,
        lr=args.lr,
        lora_r=args.lora_r,
        lora_alpha=args.lora_alpha,
        adapter_dir=DEFAULT_ADAPTER_DIR,
        export_merged=False,
        max_steps=args.max_steps,
    )

    if not args.skip_ollama:
        merged_dir = merge_adapter_to_hf(saved_dir)
        gguf_path = export_gguf_and_quantize(merged_dir, quantize=args.quantize)
        import_into_ollama(gguf_path, args.ollama_name, quantize=args.quantize, use_adapter=False)
        if args.auto_clean:
            cleanup_training_artifacts(clean_hf_cache=True)


if __name__ == "__main__":
    main()
