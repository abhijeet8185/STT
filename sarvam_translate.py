#!/usr/bin/env python3
"""
sarvam_translate.py
────────────────────────────────────────────────────────────
Two-stage Marathi → English translation pipeline:

  Stage 1: Sarvam AI Translate  (best Indic language comprehension)
            → raw_english_draft.txt
  Stage 2: Claude Sonnet        (apply 6 editorial requirements,
            inject optional glossary, prepend scores)
            → final_english_translation.txt

Usage:
    python sarvam_translate.py <path_to_marathi_transcript.txt>
    python sarvam_translate.py <path> --glossary glossary.txt
    python sarvam_translate.py <path> --model claude-opus-4-5-20251101
"""

import os
import sys
import re
import time
import json
import argparse
import requests
from pathlib import Path
from dotenv import load_dotenv
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
import anthropic

load_dotenv()

# ─── Configuration ────────────────────────────────────────────────────────────

SARVAM_API_KEY   = os.getenv("SARVAM_API_KEY")
SLACK_BOT_TOKEN  = os.getenv("SLACK_BOT_TOKEN")
SLACK_CHANNEL_ID = os.getenv("SLACK_CHANNEL_ID")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

OUTPUT_DIR     = "outputs_sarvam"          # Same dir as transcripts
TRANSLATE_DIR  = os.path.join(OUTPUT_DIR, "translations")

DEFAULT_CLAUDE_MODEL = "claude-sonnet-4-5"

# Sarvam Translate API endpoint & settings
SARVAM_TRANSLATE_URL = "https://api.sarvam.ai/translate"
SARVAM_CHUNK_CHARS   = 900   # Sarvam translate limit is ~1000 chars per call; keep buffer

# ─── Terminal colours ─────────────────────────────────────────────────────────

RED    = "\033[91m"
YELLOW = "\033[93m"
GREEN  = "\033[92m"
BOLD   = "\033[1m"
RESET  = "\033[0m"


def fatal(msg, detail=""):
    sep = "=" * 60
    print(f"\n{BOLD}{RED}{sep}{RESET}")
    print(f"{BOLD}{RED}  FATAL: {msg}{RESET}")
    if detail:
        print(f"{RED}  {detail}{RESET}")
    print(f"{BOLD}{RED}{sep}{RESET}\n")
    sys.exit(1)


# ─── Stage 1: Sarvam Translate ───────────────────────────────────────────────

def translate_chunk_sarvam(text: str, retries: int = 5) -> str:
    """Translate a single chunk (≤ SARVAM_CHUNK_CHARS) from Marathi to English."""
    headers = {
        "api-subscription-key": SARVAM_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {
        "input":           text,
        "source_language_code": "mr-IN",
        "target_language_code": "en-IN",
        "speaker_gender":  "Male",
        "mode":            "formal",
        "model":           "mayura:v1",
        "enable_preprocessing": True,
    }

    delay = 5
    for attempt in range(retries):
        try:
            resp = requests.post(SARVAM_TRANSLATE_URL, headers=headers, json=payload, timeout=60)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("translated_text", text)
            elif resp.status_code == 429:
                print(f"{YELLOW}  Rate-limited (429). Waiting {delay}s…{RESET}")
                time.sleep(delay)
                delay = min(delay * 2, 60)
            elif resp.status_code in (500, 502, 503):
                print(f"{YELLOW}  Server error {resp.status_code}. Retrying…{RESET}")
                time.sleep(delay)
            else:
                print(f"{YELLOW}  Unexpected status {resp.status_code}: {resp.text[:200]}{RESET}")
                time.sleep(delay)
        except requests.exceptions.Timeout:
            print(f"{YELLOW}  Timeout on attempt {attempt+1}. Retrying…{RESET}")
            time.sleep(delay)
        except Exception as e:
            print(f"{YELLOW}  Error on attempt {attempt+1}: {e}{RESET}")
            time.sleep(delay)

    print(f"{YELLOW}  All retries exhausted for a chunk. Returning original.{RESET}")
    return text


def stage_1_sarvam_translate(marathi_text: str) -> str:
    """
    Split the Marathi transcript into manageable chunks, preserving
    timestamps, then translate each chunk via Sarvam and join.
    """
    print(f"\n{'─'*60}")
    print(f"  Stage 1: Sarvam AI Translate  (Marathi → English raw draft)")
    print(f"{'─'*60}")

    # Split on blank lines to respect paragraph / timestamp boundaries
    paragraphs = re.split(r"\n\s*\n", marathi_text.strip())

    chunks   = []
    current  = []
    cur_len  = 0

    for para in paragraphs:
        para_len = len(para)
        if cur_len + para_len + 2 > SARVAM_CHUNK_CHARS and current:
            chunks.append("\n\n".join(current))
            current = [para]
            cur_len = para_len
        else:
            current.append(para)
            cur_len += para_len + 2

    if current:
        chunks.append("\n\n".join(current))

    print(f"  Translating {len(chunks)} chunk(s)…")
    translated_parts = []

    for i, chunk in enumerate(chunks, 1):
        # Preserve a leading timestamp marker if present
        ts_match = re.match(r"^(\[\d{2}:\d{2}\])\s*", chunk)
        print(f"  Chunk {i}/{len(chunks)}…", end=" ", flush=True)
        part = translate_chunk_sarvam(chunk)
        translated_parts.append(part)
        print("✓")

    raw_english = "\n\n".join(translated_parts)
    print(f"  Stage 1 complete. ({len(raw_english)} chars)")
    return raw_english


# ─── Stage 2: Claude Editorial Polish ────────────────────────────────────────

CLAUDE_SYSTEM_PROMPT = """You are a senior scholarly translator and editor specialising in
Marathi-to-English translation of Hindu spiritual discourse (adhyatmik pravachana).

You have received a RAW machine translation produced by Sarvam AI.
Your job is to apply ALL five of the following editorial requirements
and produce a polished, publication-quality English translation.

EDITORIAL REQUIREMENTS
──────────────────────
1. SEMANTIC FAITHFULNESS (25 %)
   - Convey exactly the same meaning as the Marathi source — no more, no less.
   - Correct any dropped nuance, added interpretation or meaning drift in the raw translation.

2. SANSKRIT / SPIRITUAL TERM PRECISION (25 %)
   - Use the most accurate English equivalent for Sanskrit-origin terms
     (dharma, moksha, chitta, antahkarana, viveka, prarabdha, sankalpa, etc.).
   - If a glossary is provided below, use those mappings consistently.
   - Wrap genuinely untranslatable terms in curly braces: {term}.

3. DISCOURSE FLOW & CONTINUITY (15 %)
   - The translated text must read as natural, cohesive English discourse.
   - Preserve the speaker's rhetorical warmth, emphasis and oral style.
   - Smooth transitions between ideas; avoid choppy machine-translation cadence.

4. ENGLISH PROSE QUALITY (15 %)
   - Grammatically clean, consistently scholarly register (not archaic, not casual).
   - No awkward, stiff or out-of-place sentences.

5. FLAGGING (10 %)
   - Mark genuinely unclear / garbled segments: [Needs Review: <brief reason>]
   - Apply {} flags sparingly — only for truly untranslatable Sanskrit terms.
   - Do NOT flag valid content out of over-caution.

OUTPUT FORMAT — STRICTLY FOLLOW THIS STRUCTURE:
───────────────────────────────────────────────
---SCORES---
Translation Confidence: <0-100>
Editorial Coherence: <0-100>
Semantic Faithfulness: <1-5>
Term Precision: <1-5>
Discourse Flow: <1-5>
Prose Quality: <1-5>
Flagging Accuracy: <1-5>
Glossary Adherence: <1-5>
Weighted Score: <0-100 float>
Verdict: <Publication-ready|Good draft|Acceptable first pass|Re-translate recommended>
---TRANSLATION---
<polished English translation here>
---NOTES---
<Translator's notes: glossary usage, flagging decisions, key Sanskrit terms kept>"""


def stage_2_claude_polish(raw_english: str, marathi_source: str, glossary: str | None,
                           model: str) -> tuple[str, dict]:
    """
    Send raw English draft to Claude for editorial polish.
    Returns (polished_text_with_scorecard_header, scores_dict).
    """
    print(f"\n{'─'*60}")
    print(f"  Stage 2: Claude Editorial Polish  (model: {model})")
    print(f"{'─'*60}")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    glossary_block = (
        f"\n\n## PROVIDED GLOSSARY\n```\n{glossary}\n```\nApply these mappings consistently (Requirement 2 & 5)."
        if glossary else
        "\n\n## GLOSSARY\nNot provided — use best scholarly judgement for Sanskrit-origin terms."
    )

    user_message = f"""## ORIGINAL MARATHI SOURCE
```
{marathi_source}
```
{glossary_block}

## RAW SARVAM TRANSLATION (to be polished)
```
{raw_english}
```

Apply all five editorial requirements and return the output in the exact format specified."""

    # Stream so long texts don't time out
    print("  Sending to Claude… ", end="", flush=True)
    max_retries = 3
    delay = 10
    response_text = ""

    for attempt in range(max_retries):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=8192,
                system=CLAUDE_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_message}],
            )
            response_text = response.content[0].text.strip()
            print("✓")
            break
        except anthropic.RateLimitError:
            print(f"\n{YELLOW}  Rate-limited. Waiting {delay}s…{RESET}")
            time.sleep(delay); delay *= 2
        except Exception as e:
            print(f"\n{YELLOW}  Attempt {attempt+1} failed: {e}{RESET}")
            if attempt == max_retries - 1:
                fatal("Claude API failed after all retries.", str(e))
            time.sleep(delay)

    # ── Parse response ──────────────────────────────────────────────────────
    scores = {}
    polished_text = raw_english   # fallback
    translator_notes = ""

    if "---TRANSLATION---" in response_text:
        scores_raw = response_text.split("---TRANSLATION---")[0].replace("---SCORES---", "").strip()
        rest       = response_text.split("---TRANSLATION---")[1]

        if "---NOTES---" in rest:
            polished_text     = rest.split("---NOTES---")[0].strip()
            translator_notes  = rest.split("---NOTES---")[1].strip()
        else:
            polished_text = rest.strip()

        # Parse numeric scores
        for line in scores_raw.splitlines():
            m = re.match(r"^([\w\s/&]+):\s*([\d.]+)", line.strip())
            if m:
                scores[m.group(1).strip()] = float(m.group(2))
    else:
        print(f"{YELLOW}  Warning: Could not parse Claude output structure. Using raw response.{RESET}")
        polished_text = response_text

    return polished_text, scores, translator_notes


# ─── Compose final output file ────────────────────────────────────────────────

def compose_final_file(polished_text: str, scores: dict, translator_notes: str,
                       source_filename: str) -> str:
    """Build the final .txt content: scorecard header + translation body."""

    def s(key, default="—"):
        v = scores.get(key, default)
        return f"{v:.1f}" if isinstance(v, float) else str(v)

    header = (
        "═" * 60 + "\n"
        "  TRANSLATION QUALITY SCORECARD\n"
        "═" * 60 + "\n"
        f"  Source File       : {source_filename}\n"
        f"  Pipeline          : Sarvam Translate → Claude Editorial Polish\n"
        "\n"
        f"  Translation Confidence   : {s('Translation Confidence')}/100\n"
        f"  Editorial Coherence      : {s('Editorial Coherence')}/100\n"
        f"  Weighted Score           : {s('Weighted Score')}/100\n"
        f"  Verdict                  : {scores.get('Verdict', '—')}\n"
        "\n"
        "  DIMENSION SCORES (1–5)\n"
        f"  Semantic Faithfulness    : {s('Semantic Faithfulness')}/5   (25%)\n"
        f"  Sanskrit Term Precision  : {s('Term Precision')}/5   (25%)\n"
        f"  Discourse Flow           : {s('Discourse Flow')}/5   (15%)\n"
        f"  English Prose Quality    : {s('Prose Quality')}/5   (15%)\n"
        f"  Flagging Accuracy        : {s('Flagging Accuracy')}/5   (10%)\n"
        f"  Glossary Adherence       : {s('Glossary Adherence')}/5   (10%)\n"
    )

    if translator_notes:
        header += (
            "\n  TRANSLATOR'S NOTES\n"
            + "\n".join(f"  {ln}" for ln in translator_notes.splitlines()) + "\n"
        )

    header += "═" * 60 + "\n\n"
    return header + polished_text


# ─── Slack notification ───────────────────────────────────────────────────────

def send_slack_notification(source_filename: str, translation_mins: float,
                             scores: dict, translation_path: str, raw_path: str):
    """Send a rich Slack card + file uploads, mirroring the transcription bot style."""
    if not SLACK_BOT_TOKEN or not SLACK_CHANNEL_ID:
        print(f"{YELLOW}  Skipping Slack: Missing SLACK_BOT_TOKEN or SLACK_CHANNEL_ID{RESET}")
        return

    weighted = scores.get("Weighted Score", 0)
    try:
        weighted = float(weighted)
    except (TypeError, ValueError):
        weighted = 0

    # Choose card colour by weighted score
    if weighted >= 85:   color = "#2EB67D"   # Green
    elif weighted >= 70: color = "#8BD3A8"   # Light Green
    elif weighted >= 55: color = "#E3E18A"   # Yellow
    elif weighted >= 40: color = "#ECB22E"   # Amber
    else:                color = "#E01E5A"   # Red

    verdict = scores.get("Verdict", "—")

    current_idx = os.getenv("CURRENT_FILE_INDEX", "")
    total_count = os.getenv("TOTAL_FILES", "")
    progress    = f" (File {current_idx} of {total_count})" if current_idx and total_count else ""

    msg_text     = f"Translation complete for `{source_filename}` — *{weighted:.1f}/100*{progress}"
    summary_text = f"Translation Completed: {source_filename}"

    attachment = {
        "fallback": summary_text,
        "color":    color,
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": "*🌐 Translation Completed*"}},
            {"type": "section", "text": {"type": "mrkdwn", "text": msg_text}},
            {"type": "divider"},
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Source File*\n`{source_filename}`"},
                    {"type": "mrkdwn", "text": f"*Translation Time*\n{translation_mins:.1f} min"},
                ],
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Weighted Score*\n{weighted:.1f}/100"},
                    {"type": "mrkdwn", "text": f"*Verdict*\n{verdict}"},
                ],
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Semantic Faithfulness*\n{scores.get('Semantic Faithfulness', '—')}/5"},
                    {"type": "mrkdwn", "text": f"*Term Precision*\n{scores.get('Term Precision', '—')}/5"},
                ],
            },
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": "📎 Translation files attached in thread below."}],
            },
        ],
    }

    try:
        client = WebClient(token=SLACK_BOT_TOKEN)

        print("  Sending Slack message…")
        msg_resp = client.chat_postMessage(
            channel=SLACK_CHANNEL_ID,
            text=summary_text,
            attachments=[attachment],
        )
        thread_ts = msg_resp["ts"]

        print(f"  Uploading translation files to thread…")
        client.files_upload_v2(
            channel=SLACK_CHANNEL_ID,
            thread_ts=thread_ts,
            file=translation_path,
            filename=os.path.basename(translation_path),
            initial_comment="✅ Final English Translation (with scorecard):",
        )
        client.files_upload_v2(
            channel=SLACK_CHANNEL_ID,
            thread_ts=thread_ts,
            file=raw_path,
            filename=os.path.basename(raw_path),
            initial_comment="📝 Raw Sarvam draft (pre-editorial polish):",
        )
        print("  Slack notification sent ✓")

    except SlackApiError as e:
        print(f"{YELLOW}  Slack API error: {e.response['error']}{RESET}")
    except Exception as e:
        print(f"{YELLOW}  Slack error: {e}{RESET}")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Marathi → English two-stage translation pipeline (Sarvam + Claude)"
    )
    parser.add_argument("input", help="Path to Marathi transcript (.txt)")
    parser.add_argument("--glossary", "-g", help="Optional glossary file (.txt)")
    parser.add_argument("--model",    "-m", default=DEFAULT_CLAUDE_MODEL,
                        help=f"Claude model (default: {DEFAULT_CLAUDE_MODEL})")
    parser.add_argument("--out-dir",        default=TRANSLATE_DIR,
                        help=f"Output directory (default: {TRANSLATE_DIR})")
    args = parser.parse_args()

    # Validate
    if not SARVAM_API_KEY:
        fatal("SARVAM_API_KEY not found in .env")
    if not ANTHROPIC_API_KEY:
        fatal("ANTHROPIC_API_KEY not found in .env — needed for Claude editorial stage.")

    input_path = Path(args.input)
    if not input_path.exists():
        fatal(f"Input file not found: {input_path}")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    glossary_text = None
    if args.glossary:
        gp = Path(args.glossary)
        if gp.exists():
            glossary_text = gp.read_text(encoding="utf-8")
            print(f"  Glossary loaded: {gp.name}")
        else:
            print(f"{YELLOW}  Warning: Glossary file not found: {args.glossary}{RESET}")

    # ── Read source ──────────────────────────────────────────────────────────
    marathi_text = input_path.read_text(encoding="utf-8")

    # Strip the Sarvam transcription scorecard header (first few lines up to ====)
    if "=" * 10 in marathi_text:
        parts = marathi_text.split("=" * 10, 2)
        if len(parts) >= 3:
            marathi_text = parts[2].strip()

    base_name = input_path.stem  # e.g. 279bdev4_sarvam_final_transcript
    # Derive a clean output name
    out_stem   = re.sub(r"_sarvam_final_transcript$", "", base_name)

    raw_path   = out_dir / f"{out_stem}_english_raw_draft.txt"
    final_path = out_dir / f"{out_stem}_english_translation.txt"

    print(f"\n{'═'*60}")
    print(f"  TRANSLATION PIPELINE")
    print(f"  Source : {input_path.name}")
    print(f"  Model  : {args.model}")
    print(f"{'═'*60}")

    start = time.time()

    # ── Stage 1 ──────────────────────────────────────────────────────────────
    raw_english = stage_1_sarvam_translate(marathi_text)
    raw_path.write_text(raw_english, encoding="utf-8")
    print(f"  Raw draft saved → {raw_path}")

    # ── Stage 2 ──────────────────────────────────────────────────────────────
    polished, scores, notes = stage_2_claude_polish(
        raw_english, marathi_text, glossary_text, args.model
    )

    # ── Compose & save final file ─────────────────────────────────────────────
    final_content = compose_final_file(polished, scores, notes, input_path.name)
    final_path.write_text(final_content, encoding="utf-8")
    print(f"  Final translation saved → {final_path}")

    elapsed_mins = (time.time() - start) / 60

    # ── Slack ─────────────────────────────────────────────────────────────────
    send_slack_notification(
        source_filename=input_path.name,
        translation_mins=elapsed_mins,
        scores=scores,
        translation_path=str(final_path),
        raw_path=str(raw_path),
    )

    print(f"\n{GREEN}{'═'*60}")
    print(f"  PIPELINE COMPLETE  ({elapsed_mins:.1f} min)")
    print(f"  Final: {final_path}")
    print(f"{'═'*60}{RESET}\n")


if __name__ == "__main__":
    main()
