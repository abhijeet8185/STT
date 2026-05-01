#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# run_all_translate.sh
#
# Translate every *_sarvam_final_transcript.txt in outputs_sarvam/
# using sarvam_translate.py (Sarvam AI → Claude editorial polish).
#
# Features:
#   • Resumable  — skips files already translated (.translate_done.txt)
#   • Parallel   — -j <N> runs N files concurrently
#   • Slack      — per-file rich notification (via sarvam_translate.py)
#   • Glossary   — optional --glossary flag forwarded to sarvam_translate.py
#
# Usage:
#   ./run_all_translate.sh              # single-threaded
#   ./run_all_translate.sh -j 4         # 4 parallel workers
#   ./run_all_translate.sh -j 4 --glossary glossary.txt
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

# ── Paths ────────────────────────────────────────────────────────────────────
INPUT_DIR="outputs_sarvam"
DONE_FILE=".translate_done.txt"
CLAIM_DIR=".translate_claimed"

# ── Default options ───────────────────────────────────────────────────────────
JOBS=1
GLOSSARY_ARG=""
CLAUDE_MODEL_ARG=""

# ── Terminal colours ──────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'  # No Color

# ── Parse arguments ───────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
    case "$1" in
        -j|--jobs)
            JOBS="$2"; shift 2 ;;
        --glossary)
            GLOSSARY_ARG="--glossary $2"; shift 2 ;;
        --model)
            CLAUDE_MODEL_ARG="--model $2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [-j jobs] [--glossary glossary.txt] [--model claude-model]"
            exit 0 ;;
        *)
            echo -e "${RED}Unknown argument: $1${NC}"; exit 1 ;;
    esac
done

# ── Python discovery (mirrors run_sarvam.sh) ──────────────────────────────────
if command -v conda &>/dev/null && [ -f "$(conda info --base)/envs/sarvam/bin/python" ]; then
    PYTHON_EXEC="$(conda info --base)/envs/sarvam/bin/python"
else
    PYTHON_EXEC=$(which python3 2>/dev/null || which python 2>/dev/null)
fi

if [ -z "$PYTHON_EXEC" ]; then
    echo -e "${RED}Error: Python not found. Run ./setup_env.sh first.${NC}"
    exit 1
fi

# ── Validate input directory ──────────────────────────────────────────────────
if [ ! -d "$INPUT_DIR" ]; then
    echo -e "${RED}Error: '$INPUT_DIR' directory not found.${NC}"
    exit 1
fi

# ── Bootstrap state files ────────────────────────────────────────────────────
touch "$DONE_FILE"
rm -rf "$CLAIM_DIR"
mkdir -p "$CLAIM_DIR"

# ── Discover transcript files ─────────────────────────────────────────────────
echo "Scanning $INPUT_DIR for *_sarvam_final_transcript.txt …"

shopt -s nullglob
all_files=("$INPUT_DIR"/*_sarvam_final_transcript.txt)

total_files=${#all_files[@]}
if [ "$total_files" -eq 0 ]; then
    echo -e "${YELLOW}No *_sarvam_final_transcript.txt files found in '$INPUT_DIR'.${NC}"
    exit 0
fi

# ── Pre-filter: skip already-translated files ─────────────────────────────────
pending_files=()
skipped_count=0

for f in "${all_files[@]}"; do
    fname=$(basename "$f")
    if grep -qxF "$fname" "$DONE_FILE"; then
        ((skipped_count++))
    else
        pending_files+=("$f")
    fi
done

# ── Summary ───────────────────────────────────────────────────────────────────
echo "=========================================================="
echo "Parallelism : $JOBS worker(s)"
echo "Total files : $total_files"
echo "Skipped     : $skipped_count (already translated)"
echo "Pending     : ${#pending_files[@]}"
echo "Glossary    : ${GLOSSARY_ARG:-none}"
echo "=========================================================="

if [ "${#pending_files[@]}" -eq 0 ]; then
    echo -e "${GREEN}Everything is already translated!${NC}"
    exit 0
fi

export TOTAL_FILES=$total_files

# ─────────────────────────────────────────────────────────────────────────────
# translate_one <file_path> [<current_index>]
#   Atomically claims + translates a single transcript file.
# ─────────────────────────────────────────────────────────────────────────────
translate_one() {
    local FILE_PATH="$1"
    local CURRENT_IDX="${2:-}"
    local FILENAME
    FILENAME=$(basename "$FILE_PATH")

    LOCK_FILE="$CLAIM_DIR/$FILENAME.lock"

    # Atomic claim (skip if already picked up by another worker)
    if [ -f "$LOCK_FILE" ] || grep -qxF "$FILENAME" "$DONE_FILE" 2>/dev/null; then
        exit 0
    fi
    touch "$LOCK_FILE"
    trap 'rm -f "$LOCK_FILE"' EXIT

    echo "----------------------------------------------------------"
    echo "[CLAIMED] Translating: $FILENAME"
    [ -n "$CURRENT_IDX" ] && echo "           Progress  : $CURRENT_IDX / $TOTAL_FILES"
    echo "----------------------------------------------------------"

    export CURRENT_FILE_INDEX="${CURRENT_IDX:-}"

    # Run the translation pipeline
    "$PYTHON_EXEC" sarvam_translate.py "$FILE_PATH" $GLOSSARY_ARG $CLAUDE_MODEL_ARG
    exit_code=$?

    if [ $exit_code -eq 0 ]; then
        echo "$FILENAME" >> "$DONE_FILE"
        echo -e "${GREEN}  ✓ Done: $FILENAME${NC}"
    else
        echo -e "${RED}  ✗ Failed: $FILENAME (exit code $exit_code)${NC}"
        exit $exit_code
    fi
}

export -f translate_one
export DONE_FILE CLAIM_DIR PYTHON_EXEC GLOSSARY_ARG CLAUDE_MODEL_ARG

# ─────────────────────────────────────────────────────────────────────────────
# Dispatch
# ─────────────────────────────────────────────────────────────────────────────
if [ "$JOBS" -eq 1 ]; then
    # ── Serial mode ───────────────────────────────────────────────────────────
    current=$skipped_count
    for file in "${pending_files[@]}"; do
        ((current++))
        echo ""
        translate_one "$file" "$current"
    done
else
    # ── Parallel mode (xargs) ─────────────────────────────────────────────────
    echo "Dispatching ${#pending_files[@]} file(s) to $JOBS worker(s)…"
    printf "%s\n" "${pending_files[@]}" \
        | xargs -I {} -P "$JOBS" bash -c 'translate_one "$@"' _ {}
fi

echo ""
echo "=========================================================="
echo -e "${GREEN}TRANSLATION COMPLETE.${NC}"
echo "Results in: outputs_sarvam/translations/"
echo "Done log  : $DONE_FILE"
echo "=========================================================="
