#!/bin/bash

# Script to serially process all audio files in audio_inputs using run_sarvam.sh
# Supports resumability: skips files already successfully processed.

AUDIO_DIR="DDK Pravachane"
EXTENSIONS=("mp3" "wav" "m4a" "flac")
DONE_FILE=".sarvam_done.txt"  # Tracks successfully processed files

# Parse arguments
JOBS=1
while getopts "j:" opt; do
  case $opt in
    j) JOBS="$OPTARG" ;;
    *) echo "Usage: $0 [-j jobs]"; exit 1 ;;
  esac
done

# Terminal colors
RED='\033[0;31m'
NC='\033[0m' # No Color

if [ ! -d "$AUDIO_DIR" ]; then
    echo -e "${RED}==========================================================${NC}"
    echo -e "${RED}ERROR: Directory '$AUDIO_DIR' not found.${NC}"
    echo ""
    echo "If running in Docker, ensure you have mounted your audio"
    echo "folder correctly in docker-compose.yml:"
    echo "  volumes:"
    echo "    - ./your_local_folder:/app/DDK Pravachane"
    echo -e "${RED}==========================================================${NC}"
    exit 1
fi

# Create done file if it doesn't exist
touch "$DONE_FILE"

# SAFETY: Clear any stale locks from a previous crash/Ctrl+C
rm -rf .sarvam_claim.lock
rm -rf .sarvam_claimed
mkdir -p .sarvam_claimed

echo "Scanning $AUDIO_DIR..."

# Find all files with matching extensions
shopt -s nullglob
files=()
for ext in "${EXTENSIONS[@]}"; do
    files+=("$AUDIO_DIR"/*."$ext")
    UPPER_EXT=$(echo "$ext" | tr '[:lower:]' '[:upper:]')
    files+=("$AUDIO_DIR"/*."$UPPER_EXT")
done

total_files=${#files[@]}
if [ $total_files -eq 0 ]; then
    echo -e "${RED}ERROR: No audio files found in '$AUDIO_DIR'.${NC}"
    exit 1
fi

# PRE-FILTER: Identify files that actually need processing
pending_files=()
skipped_count=0
for file in "${files[@]}"; do
    filename=$(basename "$file")
    if grep -qxF "$filename" "$DONE_FILE"; then
        ((skipped_count++))
    else
        pending_files+=("$file")
    fi
done

echo "=========================================================="
echo "Parallelism : $JOBS worker(s)"
echo "Total Files : $total_files"
echo "Skipped     : $skipped_count (already done)"
echo "Pending     : ${#pending_files[@]}"
echo "=========================================================="

if [ ${#pending_files[@]} -eq 0 ]; then
    echo "Everything is already up to date!"
    exit 0
fi

# Export total files for run_sarvam.sh / Slack
export TOTAL_FILES=$total_files

if [ "$JOBS" -eq 1 ]; then
    # Serial mode
    current=$skipped_count
    for file in "${pending_files[@]}"; do
        ((current++))
        filename=$(basename "$file")
        echo ""
        echo "Processing [$current/$total_files]: $filename"
        export CURRENT_FILE_INDEX=$current
        ./run_sarvam.sh "$file"
    done
else
    # Parallel mode
    echo "Dispatching ${#pending_files[@]} files to $JOBS workers..."
    printf "%s\0" "${pending_files[@]}" | xargs -0 -I {} -P "$JOBS" ./run_sarvam.sh "{}"
fi

echo ""
echo "=========================================================="
echo "PROCESSING COMPLETE."
echo "Check $DONE_FILE for status of all files."
echo "=========================================================="
