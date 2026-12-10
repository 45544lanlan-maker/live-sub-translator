# -*- coding: utf-8 -*-
import json
from pathlib import Path
from datasets import Dataset
from unsloth import FastLanguageModel, is_bfloat16_supported
from unsloth.chat_templates import get_chat_template
from trl import SFTTrainer
from transformers import TrainingArguments

MODEL_NAME = "unsloth/Qwen2.5-3B-Instruct-bnb-4bit"
MAX_SEQ_LENGTH = 512
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_PATH = Path(__file__).resolve().parent / "raw_pairs.jsonl"
ADAPTER_DIR = PROJECT_ROOT / "models" / "sub_lora_adapter"


def load_or_create_dataset(raw_path: Path, tokenizer) -> Dataset:
    if not raw_path.exists():
        samples = [
            {"lang": "ko", "src": "다음 영상에서 만나요.", "tgt": "下支影片見。"},
            {"lang": "ko", "src": "한번 찾아볼까?", "tgt": "找找看吧？"},
            {"lang": "ko", "src": "지금 뭔가 블루 모니터 하면 이쁠 것 같은 각도", "tgt": "現在用藍色螢幕感覺會很好看的角度。"},
            {"lang": "ko", "src": "이거 봐, 이거 봐야겠다.", "tgt": "看這個，我得看看這個。"},
            {"lang": "ja", "src": "ちょっと待って、今の見た？", "tgt": "等一下，剛才那個看到了嗎？"},
            {"lang": "en", "src": "Let's wrap it up for today, see you next stream.", "tgt": "今天就先到這邊，下次直播見。"},
        ]
        with raw_path.open("w", encoding="utf-8") as f:
            for row in samples:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"[提示] 已建立 {len(samples)} 筆示範資料：{raw_path}")

    lang_map = {"ko": "韓文口語", "ja": "日文口語", "en": "英文口語"}
    records = []
    with raw_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            src, tgt = str(item.get("src", "")).strip(), str(item.get("tgt", "")).strip()
            if not src or not tgt:
                continue
            lang_desc = lang_map.get(str(item.get("lang", "")).lower(), "外語口語")
            sys_prompt = (
                f"你是專業的直播即時字幕翻譯員，負責將{lang_desc}精準翻譯為自然流暢的「台灣繁體中文」。\n"
                "規則：1. 只輸出譯文本身，不加註解或括號旁白；2. 保持口語精簡自然；3. 一律使用台灣習慣用詞與繁體字。"
            )
            messages = [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": f"【請翻譯此句】\n{src}"},
                {"role": "assistant", "content": tgt},
            ]
            text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)
            records.append({"text": text})

    return Dataset.from_list(records)


def main():
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=MODEL_NAME,
        max_seq_length=MAX_SEQ_LENGTH,
        dtype=None,
        load_in_4bit=True,
    )
    tokenizer = get_chat_template(tokenizer, chat_template="qwen-2.5")

    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        lora_alpha=16,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        random_state=3407,
    )

    dataset = load_or_create_dataset(RAW_DATA_PATH, tokenizer)

    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=dataset,
        dataset_text_field="text",
        max_seq_length=MAX_SEQ_LENGTH,
        dataset_num_proc=1,
        packing=False,
        args=TrainingArguments(
            per_device_train_batch_size=2,
            gradient_accumulation_steps=4,
            warmup_steps=5,
            num_train_epochs=3,
            learning_rate=2e-4,
            fp16=not is_bfloat16_supported(),
            bf16=is_bfloat16_supported(),
            logging_steps=5,
            optim="adamw_8bit",
            weight_decay=0.01,
            lr_scheduler_type="cosine",
            seed=3407,
            output_dir=r"C:\live-sub-translator\outputs_lora",
            report_to="none",
        ),
    )

    print("開始在 RTX 5050 上執行 QLoRA 微調...")
    trainer.train()

    ADAPTER_DIR.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(ADAPTER_DIR))
    tokenizer.save_pretrained(str(ADAPTER_DIR))
    print(f"[OK] 微調完成！LoRA 權重已儲存至：{ADAPTER_DIR}")


if __name__ == "__main__":
    main()