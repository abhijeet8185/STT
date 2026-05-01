#!/usr/bin/env python3
"""
Marathi → English Translation Evaluator
----------------------------------------
Sends a translated file to Claude for automated evaluation across
6 scholarly dimensions, with optional Marathi source for comparison.

Usage:
    python evaluate_translation.py --translation output.txt
    python evaluate_translation.py --translation output.txt --source original.txt
    python evaluate_translation.py --translation output.txt --source original.txt --glossary glossary.txt
    python evaluate_translation.py --translation output.txt --model claude-opus-4-5-20251101
    python evaluate_translation.py --batch translations/*.txt --source-dir originals/
"""

import os
import sys
import json
import argparse
import re
import glob
from datetime import datetime
from pathlib import Path
import anthropic

# ─── Configuration ────────────────────────────────────────────────────────────

DEFAULT_MODEL = "claude-sonnet-4-5"
HISTORY_FILE  = "evaluation_history.json"

DIMENSIONS = [
    {
        "id":     "semantic_faithfulness",
        "name":   "Semantic Faithfulness",
        "weight": 25,
        "description": (
            "Does the English convey exactly the same meaning as the source — "
            "no more, no less? Check for dropped nuance, added interpretation, "
            "softened emphasis, or meaning drift."
        ),
    },
    {
        "id":     "terminology_precision",
        "name":   "Sanskrit / Spiritual Term Precision",
        "weight": 25,
        "description": (
            "Are Sanskrit-origin terms (dharma, moksha, chitta, antahkarana, viveka, "
            "prarabdha, sankalpa, etc.) translated with the most faithful English "
            "equivalent available? Are glossary terms used where provided? "
            "Are {} flags applied only for genuinely untranslatable terms?"
        ),
    },
    {
        "id":     "discourse_flow",
        "name":   "Discourse Flow & Continuity",
        "weight": 15,
        "description": (
            "Does the text read as a natural, cohesive English discourse? "
            "Are transitions between ideas smooth? Does the speaker's rhetorical "
            "warmth, emphasis, and oral style come through in the English?"
        ),
    },
    {
        "id":     "prose_quality",
        "name":   "English Prose Quality",
        "weight": 15,
        "description": (
            "Is the English grammatically clean, consistently scholarly "
            "(not archaic, not casual), and coherent in register throughout? "
            "Does any sentence feel awkward, stiff, or out of place?"
        ),
    },
    {
        "id":     "flagging_accuracy",
        "name":   "Flagging Accuracy",
        "weight": 10,
        "description": (
            "Are {} (untranslatable) flags applied judiciously — only where "
            "no adequate English word exists? Are [Needs Review] markers "
            "correctly targeting transcription artifacts, not valid content? "
            "Too many flags = over-cautious; too few = overconfident."
        ),
    },
    {
        "id":     "glossary_adherence",
        "name":   "Glossary Adherence",
        "weight": 10,
        "description": (
            "Where a glossary was provided, are its terms used consistently "
            "throughout? Spot-check 5–10 glossary terms. Inconsistency here "
            "undermines the entire translation project."
        ),
    },
]

# ─── Prompt builder ───────────────────────────────────────────────────────────

def build_evaluation_prompt(translation: str, source: str | None, glossary: str | None, filename: str) -> str:
    dims_block = "\n".join(
        f"{i+1}. **{d['name']}** (weight: {d['weight']}%)\n   {d['description']}"
        for i, d in enumerate(DIMENSIONS)
    )

    source_block = (
        f"\n\n## Original Marathi Source\n```\n{source}\n```"
        if source else
        "\n\n## Original Marathi Source\nNot provided — evaluate the English text on internal consistency and quality only."
    )

    glossary_block = (
        f"\n\n## Provided Glossary\n```\n{glossary}\n```\nUse this glossary as the reference standard for Dimension 2 (Terminology Precision) and Dimension 6 (Glossary Adherence)."
        if glossary else
        "\n\n## Glossary\nNot provided."
    )

    return f"""You are a senior scholarly evaluator specializing in Marathi-to-English translation of Hindu spiritual discourse.

You are evaluating a translated file: **{filename}**

Your task is to score this translation across 6 dimensions and provide a structured JSON report.
{source_block}
{glossary_block}

## Translation to Evaluate
```
{translation}
```

---

## Evaluation Dimensions
{dims_block}

---

## Your Task

For each of the 6 dimensions:
1. Assign a score from 1–5 (1=Poor, 2=Fair, 3=Good, 4=Very Good, 5=Excellent)
2. Write 2–4 sentences of specific, actionable commentary
3. Quote 1–2 specific examples from the text to justify your score (with line reference if possible)

Also count:
- Number of `{{}}` (curly brace) flagged segments
- Number of `[Needs Review]` flagged segments

Calculate the weighted total score out of 100:
    weighted_score = sum((score / 5) * weight for each dimension)

Finally, provide 3–5 specific, prioritised proofreading actions for the human reviewer.

---

## Output Format

Respond with ONLY a valid JSON object. No preamble, no markdown fences. Follow this exact schema:

{{
  "file": "{filename}",
  "evaluated_at": "{datetime.now().isoformat()}",
  "model": "claude",
  "source_provided": {"true" if source else "false"},
  "glossary_provided": {"true" if glossary else "false"},
  "flag_counts": {{
    "untranslatable_curly": <integer>,
    "needs_review": <integer>
  }},
  "dimensions": [
    {{
      "id": "<dimension_id>",
      "name": "<dimension_name>",
      "weight": <integer>,
      "score": <integer 1-5>,
      "score_label": "<Poor|Fair|Good|Very Good|Excellent>",
      "commentary": "<2-4 sentences>",
      "examples": ["<quote or reference from text>"]
    }}
  ],
  "weighted_score": <float rounded to 1 decimal>,
  "verdict": "<one of: Publication-ready|Good draft|Acceptable first pass|Re-translate recommended>",
  "verdict_detail": "<one sentence explanation>",
  "priority_actions": [
    "<action 1>",
    "<action 2>",
    "<action 3>"
  ],
  "evaluator_confidence": <integer 0-100>,
  "evaluator_notes": "<any caveats about this evaluation, e.g. if source was not provided>"
}}
"""


# ─── Core evaluation function ─────────────────────────────────────────────────

def evaluate_file(
    translation_path: str,
    source_path: str | None = None,
    glossary_path: str | None = None,
    model: str = DEFAULT_MODEL,
    api_key: str | None = None,
) -> dict:

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))

    # Read files
    translation = Path(translation_path).read_text(encoding="utf-8")
    source   = Path(source_path).read_text(encoding="utf-8") if source_path else None
    glossary = Path(glossary_path).read_text(encoding="utf-8") if glossary_path else None
    filename = Path(translation_path).name

    print(f"\n  Sending to Claude ({model})...")
    prompt = build_evaluation_prompt(translation, source, glossary, filename)

    response = client.messages.create(
        model=model,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = response.content[0].text.strip()

    # Strip accidental markdown fences if model adds them
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    result = json.loads(raw)
    result["_raw_file"]  = str(Path(translation_path).resolve())
    result["_model_used"] = model
    return result


# ─── Report printing ──────────────────────────────────────────────────────────

SCORE_COLORS = {
    5: "\033[92m",  # green
    4: "\033[96m",  # cyan
    3: "\033[93m",  # yellow
    2: "\033[91m",  # red
    1: "\033[91m",  # red
}
RESET = "\033[0m"
BOLD  = "\033[1m"


def verdict_color(score: float) -> str:
    if score >= 85: return "\033[92m"   # green
    if score >= 70: return "\033[96m"   # cyan
    if score >= 55: return "\033[93m"   # yellow
    return "\033[91m"                   # red


def print_report(result: dict, verbose: bool = True) -> None:
    score  = result.get("weighted_score", 0)
    vcolor = verdict_color(score)

    print("\n" + "═" * 60)
    print(f"{BOLD}  TRANSLATION EVALUATION REPORT{RESET}")
    print("═" * 60)
    print(f"  File      : {result.get('file', '—')}")
    print(f"  Model     : {result.get('_model_used', '—')}")
    print(f"  Evaluated : {result.get('evaluated_at', '—')[:19]}")
    print(f"  Source    : {'Provided' if result.get('source_provided') else 'Not provided'}")
    print(f"  Glossary  : {'Provided' if result.get('glossary_provided') else 'Not provided'}")

    flags = result.get("flag_counts", {})
    print(f"  {{}} Flags  : {flags.get('untranslatable_curly', 0)}  |  [Needs Review]: {flags.get('needs_review', 0)}")

    print("\n" + "─" * 60)
    print(f"{BOLD}  WEIGHTED SCORE: {vcolor}{score}/100{RESET}")
    print(f"  Verdict   : {vcolor}{result.get('verdict', '—')}{RESET}")
    print(f"  Detail    : {result.get('verdict_detail', '—')}")

    print("\n" + "─" * 60)
    print(f"{BOLD}  DIMENSION BREAKDOWN{RESET}")
    for d in result.get("dimensions", []):
        s = d.get("score", 0)
        bar = "█" * s + "░" * (5 - s)
        color = SCORE_COLORS.get(s, "")
        print(f"  {d['name']:<38} {color}{bar}{RESET}  {s}/5  (w:{d['weight']}%)")
        if verbose:
            print(f"    → {d.get('commentary','')}")
            for ex in d.get("examples", []):
                print(f"    ✦ {ex}")
            print()

    print("─" * 60)
    print(f"{BOLD}  PRIORITY REVIEW ACTIONS{RESET}")
    for i, action in enumerate(result.get("priority_actions", []), 1):
        print(f"  {i}. {action}")

    if result.get("evaluator_notes"):
        print(f"\n  Note: {result['evaluator_notes']}")

    print("═" * 60 + "\n")


# ─── History ──────────────────────────────────────────────────────────────────

def save_to_history(result: dict, history_file: str = HISTORY_FILE) -> None:
    history = []
    if Path(history_file).exists():
        try:
            history = json.loads(Path(history_file).read_text())
        except json.JSONDecodeError:
            pass
    history.append(result)
    Path(history_file).write_text(json.dumps(history, indent=2, ensure_ascii=False))
    print(f"  Saved to history: {history_file}")


def print_history_table(history_file: str = HISTORY_FILE) -> None:
    if not Path(history_file).exists():
        print("No history file found.")
        return
    history = json.loads(Path(history_file).read_text())
    if not history:
        print("History is empty.")
        return

    print(f"\n{'File':<35} {'Model':<25} {'Score':>6}  {'Verdict':<30}")
    print("─" * 100)
    for e in history:
        score = e.get("weighted_score", 0)
        vc = verdict_color(score)
        print(f"{e.get('file',''):<35} {e.get('_model_used',''):<25} {vc}{score:>6.1f}{RESET}  {e.get('verdict','')}")


def compare_files(history_file: str = HISTORY_FILE) -> None:
    """Print a dimension-by-dimension comparison of all saved evaluations."""
    if not Path(history_file).exists():
        print("No history found.")
        return
    history = json.loads(Path(history_file).read_text())
    if len(history) < 2:
        print("Need at least 2 saved evaluations to compare.")
        return

    dim_ids = [d["id"] for d in DIMENSIONS]
    dim_names_short = ["Semantic", "Terminology", "Flow", "Prose", "Flagging", "Glossary"]

    header = f"{'File':<30} {'Score':>6}  " + "  ".join(f"{n:>11}" for n in dim_names_short)
    print("\n" + header)
    print("─" * len(header))

    for e in history:
        dim_scores = {d["id"]: d["score"] for d in e.get("dimensions", [])}
        cells = "  ".join(f"{dim_scores.get(did, '—'):>11}" for did in dim_ids)
        score = e.get("weighted_score", 0)
        vc = verdict_color(score)
        print(f"{e.get('file',''):<30} {vc}{score:>6.1f}{RESET}  {cells}")


# ─── Export ───────────────────────────────────────────────────────────────────

def export_report(result: dict, output_path: str) -> None:
    """Export a plain-text report to a file."""
    lines = [
        "═" * 60,
        "  TRANSLATION EVALUATION REPORT",
        "═" * 60,
        f"  File      : {result.get('file', '—')}",
        f"  Model     : {result.get('_model_used', '—')}",
        f"  Evaluated : {result.get('evaluated_at', '—')[:19]}",
        f"  Source    : {'Provided' if result.get('source_provided') else 'Not provided'}",
        f"  Glossary  : {'Provided' if result.get('glossary_provided') else 'Not provided'}",
        "",
        f"  WEIGHTED SCORE : {result.get('weighted_score', 0)}/100",
        f"  Verdict        : {result.get('verdict', '—')}",
        f"  Detail         : {result.get('verdict_detail', '—')}",
        "",
        "─" * 60,
        "  DIMENSION SCORES",
        "─" * 60,
    ]
    for d in result.get("dimensions", []):
        lines.append(f"  {d['name']:<38}  {d['score']}/5  (weight: {d['weight']}%)")
        lines.append(f"    {d.get('commentary', '')}")
        for ex in d.get("examples", []):
            lines.append(f"    ✦ {ex}")
        lines.append("")

    flags = result.get("flag_counts", {})
    lines += [
        "─" * 60,
        "  FLAG COUNTS",
        f"  {{}} Untranslatable : {flags.get('untranslatable_curly', 0)}",
        f"  [Needs Review]    : {flags.get('needs_review', 0)}",
        "",
        "─" * 60,
        "  PRIORITY REVIEW ACTIONS",
    ]
    for i, a in enumerate(result.get("priority_actions", []), 1):
        lines.append(f"  {i}. {a}")

    if result.get("evaluator_notes"):
        lines += ["", f"  Note: {result['evaluator_notes']}"]

    lines.append("═" * 60)
    Path(output_path).write_text("\n".join(lines), encoding="utf-8")
    print(f"  Report exported: {output_path}")


# ─── Batch mode ───────────────────────────────────────────────────────────────

def run_batch(
    pattern: str,
    source_dir: str | None,
    glossary_path: str | None,
    model: str,
    api_key: str | None,
    save: bool,
    export_dir: str | None,
) -> None:
    files = sorted(glob.glob(pattern))
    if not files:
        print(f"No files matched pattern: {pattern}")
        return
    print(f"\nBatch mode: {len(files)} file(s) found.")
    for fpath in files:
        print(f"\n{'─'*60}\nProcessing: {fpath}")
        source = None
        if source_dir:
            candidate = Path(source_dir) / Path(fpath).name
            source = str(candidate) if candidate.exists() else None
            if not source:
                print(f"  (No matching source found in {source_dir})")
        try:
            result = evaluate_file(fpath, source, glossary_path, model, api_key)
            print_report(result, verbose=False)
            if save:
                save_to_history(result)
            if export_dir:
                stem = Path(fpath).stem
                export_report(result, str(Path(export_dir) / f"{stem}_eval.txt"))
                Path(export_dir, f"{stem}_eval.json").write_text(
                    json.dumps(result, indent=2, ensure_ascii=False)
                )
        except Exception as e:
            print(f"  ERROR: {e}")


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Marathi→English Translation Evaluator using Claude",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Single file
    parser.add_argument("--translation", "-t",  help="Path to English translation file")
    parser.add_argument("--source",      "-s",  help="Path to original Marathi source file (optional but recommended)")
    parser.add_argument("--glossary",    "-g",  help="Path to glossary file (optional)")

    # Batch
    parser.add_argument("--batch",       "-b",  help="Glob pattern for batch processing, e.g. 'translations/*.txt'")
    parser.add_argument("--source-dir",         help="Directory of source files for batch mode (matched by filename)")

    # Output
    parser.add_argument("--model",       "-m",  default=DEFAULT_MODEL, help=f"Claude model (default: {DEFAULT_MODEL})")
    parser.add_argument("--save",               action="store_true", help="Save result to evaluation_history.json")
    parser.add_argument("--export",             help="Path to export plain-text report (.txt)")
    parser.add_argument("--export-json",        help="Path to export full JSON result")
    parser.add_argument("--export-dir",         help="Directory to export reports in batch mode")
    parser.add_argument("--quiet",       "-q",  action="store_true", help="Print summary only, no dimension details")
    parser.add_argument("--api-key",            help="Anthropic API key (or set ANTHROPIC_API_KEY env var)")

    # History / compare
    parser.add_argument("--history",            action="store_true", help="Print all saved evaluations")
    parser.add_argument("--compare",            action="store_true", help="Compare all saved evaluations side by side")
    parser.add_argument("--history-file",       default=HISTORY_FILE, help=f"History file path (default: {HISTORY_FILE})")

    args = parser.parse_args()

    # History/compare modes (no API call needed)
    if args.history:
        print_history_table(args.history_file)
        return
    if args.compare:
        compare_files(args.history_file)
        return

    # Batch mode
    if args.batch:
        run_batch(
            pattern=args.batch,
            source_dir=args.source_dir,
            glossary_path=args.glossary,
            model=args.model,
            api_key=args.api_key,
            save=args.save,
            export_dir=args.export_dir,
        )
        return

    # Single file mode
    if not args.translation:
        parser.print_help()
        sys.exit(1)

    if not Path(args.translation).exists():
        print(f"Error: Translation file not found: {args.translation}")
        sys.exit(1)

    print(f"\n{'═'*60}")
    print(f"  Marathi → English Translation Evaluator")
    print(f"  File      : {args.translation}")
    print(f"  Source    : {args.source or 'Not provided'}")
    print(f"  Glossary  : {args.glossary or 'Not provided'}")
    print(f"  Model     : {args.model}")
    print(f"{'═'*60}")

    try:
        result = evaluate_file(
            translation_path=args.translation,
            source_path=args.source,
            glossary_path=args.glossary,
            model=args.model,
            api_key=args.api_key,
        )
    except json.JSONDecodeError as e:
        print(f"\nError: Claude returned non-JSON output. Details: {e}")
        sys.exit(1)
    except anthropic.AuthenticationError:
        print("\nError: Invalid API key. Set ANTHROPIC_API_KEY or use --api-key.")
        sys.exit(1)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)

    print_report(result, verbose=not args.quiet)

    if args.save:
        save_to_history(result, args.history_file)

    if args.export:
        export_report(result, args.export)

    if args.export_json:
        Path(args.export_json).write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"  JSON exported: {args.export_json}")


if __name__ == "__main__":
    main()
