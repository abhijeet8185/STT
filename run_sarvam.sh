#!/bin/bash

# Robust Python discovery — prefer conda 'sarvam' env
if command -v conda &> /dev/null && [ -f "$(conda info --base)/envs/sarvam/bin/python" ]; then
    PYTHON_EXEC="$(conda info --base)/envs/sarvam/bin/python"
else
    PYTHON_EXEC=$(which python3 || which python)
fi

if [ -z "$PYTHON_EXEC" ]; then
    echo "Error: Python executable not found. Please run ./setup_env.sh first."
    exit 1
fi

# Check for ffmpeg at runtime
if ! command -v ffmpeg &> /dev/null; then
    echo "Error: 'ffmpeg' is not installed or not in PATH."
    echo "On Mac, install it with: brew install ffmpeg"
    exit 1
fi

if [ $# -eq 0 ]; then
    echo "Usage: ./run_sarvam.sh <path_to_audio_file>"
    exit 1
fi

FILE_PATH="$1"
FILENAME=$(basename "$FILE_PATH")
DONE_FILE=".sarvam_done.txt"
CLAIM_DIR=".sarvam_claimed"

if [ ! -f "$FILE_PATH" ]; then
    echo "Error: File '$FILE_PATH' not found."
    exit 1
fi

# Ensure claim directory exists
mkdir -p "$CLAIM_DIR"

# Atomic Claiming Logic
claimed=false
LOCK_FILE="$CLAIM_DIR/$FILENAME.lock"

# Try to claim the file using an atomic symlink or link (mkdir is already used by run_all, let's keep it simple)
# We use a file existence check within an atomic operation if possible, but for xargs/parallelism, 
# a simple check-and-create with a dedicated lock file is usually sufficient.
if [ ! -f "$LOCK_FILE" ] && ! grep -qxF "$FILENAME" "$DONE_FILE" 2>/dev/null; then
    # Create the lock file
    touch "$LOCK_FILE"
    claimed=true
fi

if [ "$claimed" = "false" ]; then
    exit 0
fi

# Clean up lock file on exit
trap 'rm -f "$LOCK_FILE"' EXIT

# Immediate feedback
echo "----------------------------------------------------------"
echo "[CLAIMED] Starting: $FILENAME"
echo "----------------------------------------------------------"

# Export progress for Python/Slack if not already provided by parent script
if [ -z "$CURRENT_FILE_INDEX" ]; then
    export CURRENT_FILE_INDEX=$(wc -l < "$DONE_FILE" | xargs)
fi

echo "Running sarvam_transcribe.py using:"
echo "  $PYTHON_EXEC"
echo "  Target: $FILE_PATH"
echo ""

# Run transcription
"$PYTHON_EXEC" sarvam_transcribe.py "$FILE_PATH"
exit_code=$?

ERROR_FILE=".sarvam_error.txt"
touch "$ERROR_FILE"

if [ $exit_code -eq 0 ]; then
    echo "$FILENAME" >> "$DONE_FILE"
    # Remove from error file if it was there
    if [ -f "$ERROR_FILE" ]; then
        grep -vxF "$FILENAME" "$ERROR_FILE" > "${ERROR_FILE}.tmp" 2>/dev/null && mv "${ERROR_FILE}.tmp" "$ERROR_FILE" || rm -f "${ERROR_FILE}.tmp"
    fi
    # Trigger an immediate sync to Git
    ./sync_progress.sh 2>/dev/null
else
    echo "Error: Transcription failed for $FILENAME."
    # Record error if not already there
    if ! grep -qxF "$FILENAME" "$ERROR_FILE" 2>/dev/null; then
        echo "$FILENAME" >> "$ERROR_FILE"
    fi
    exit $exit_code
fi
