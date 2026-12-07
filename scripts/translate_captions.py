#!/usr/bin/env python3
"""Machine-translate KuaiRec's Chinese video captions to English, offline.

KuaiRec comes from Kuaishou, so captions are Chinese. This runs the open MarianMT model
Helsinki-NLP/opus-mt-zh-en, converted to CTranslate2 with int8 weights (much faster than PyTorch
on CPU), over every distinct caption and writes
data/lake/captions_en.parquet (video_id, caption_en). Translations are machine output and the
UI labels them as such.

Run in a throwaway container (about 50 minutes on a laptop that is also running the stack):
  docker run --rm -v "$PWD/data:/data" -v "$PWD/scripts:/scripts" python:3.11-slim bash -c \
    "pip install -q torch --index-url https://download.pytorch.org/whl/cpu && \
     pip install -q ctranslate2 transformers sentencepiece sacremoses pyarrow pandas && \
     python /scripts/translate_captions.py"
"""
from __future__ import annotations

import os
import re
import sys
import time

import ctranslate2
import pandas as pd
from transformers import MarianTokenizer

MODEL = "Helsinki-NLP/opus-mt-zh-en"
LAKE = "/data/lake"
CT2_DIR = "/data/models/opus-mt-zh-en-ct2"
MAX_CHARS = 140  # same cap as the original captions (services/spark/reelpulse/prep.py)
HAS_CJK = re.compile(r"[㐀-鿿]")

# Kuaishou ("快手", literally "fast hand") and its "help me trend" hashtags come out of the model
# in odd ways; map the common ones to readable English.
FIXES = [
    (re.compile(r"\b(the )?(fast[- ]?hand(ed|s)?|fast[- ]?track(er|ing)?|quickies?|quick[- ]?hands?|fast[- ]working officer)\b", re.I), "Kuaishou"),
    (re.compile(r"\bI'?m going to (be|the) hot(test)?\b", re.I), "I want to trend"),
    (re.compile(r"[♪♫]+"), ""),
    (re.compile(r"(#\s*){2,}"), "# "),
    (re.compile(r"\s{2,}"), " "),
]


def tidy(text: str) -> str:
    for pattern, repl in FIXES:
        text = pattern.sub(repl, text)
    return text.strip(" #").strip()


def main() -> None:
    if "--tidy" in sys.argv:  # re-clean an existing output without translating again
        df = pd.read_parquet(f"{LAKE}/captions_en.parquet")
        df["caption_en"] = df["caption_en"].map(tidy).str.slice(0, MAX_CHARS)
        df.to_parquet(f"{LAKE}/captions_en.parquet", index=False)
        print(df.sample(8, random_state=2).to_string())
        return

    videos = pd.read_parquet(f"{LAKE}/videos", columns=["video_id", "caption"])
    videos["caption"] = videos["caption"].fillna("").str.strip()
    todo = sorted({c for c in videos["caption"] if HAS_CJK.search(c)})
    print(f"{len(videos):,} videos, {len(todo):,} distinct Chinese captions", flush=True)

    if not os.path.exists(os.path.join(CT2_DIR, "model.bin")):
        from ctranslate2.converters import TransformersConverter
        TransformersConverter(MODEL).convert(CT2_DIR, quantization="int8", force=True)
    tok = MarianTokenizer.from_pretrained(MODEL)
    mt = ctranslate2.Translator(CT2_DIR, device="cpu", compute_type="int8", intra_threads=os.cpu_count() or 4)

    todo.sort(key=len)  # similar lengths per batch, less padding
    out: dict[str, str] = {}
    started = time.time()
    batch = 64
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        src = [tok.convert_ids_to_tokens(tok.encode(c, truncation=True, max_length=96)) for c in chunk]
        for c, r in zip(chunk, mt.translate_batch(src, beam_size=2, max_decoding_length=80), strict=True):
            out[c] = tok.decode(tok.convert_tokens_to_ids(r.hypotheses[0]), skip_special_tokens=True).strip()
        if (i // batch) % 20 == 0:
            done = i + len(chunk)
            print(f"{done:,}/{len(todo):,} ({done / max(time.time() - started, 1e-6):.0f}/s)", flush=True)

    videos["caption_en"] = videos["caption"].map(lambda c: tidy(out.get(c, c))).str.slice(0, MAX_CHARS)
    videos[["video_id", "caption_en"]].to_parquet(f"{LAKE}/captions_en.parquet", index=False)
    print(videos.sample(5, random_state=1)[["caption", "caption_en"]].to_string(), flush=True)
    print(f"wrote {LAKE}/captions_en.parquet in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
