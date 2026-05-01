#!/bin/bash

# Script to sync transcription progress across multiple machines using a dedicated branch.
# This prevents background commits from interfering with your 'master' branch.

DONE_FILE=".sarvam_done.txt"
CLAIM_DIR=".sarvam_claimed"
REPORT_FILE="outputs_sarvam/transcription_report.json"
SYNC_BRANCH="transcription-progress"
SYNC_INTERVAL_MINS=5

# Ensure local state files exist
touch "$DONE_FILE"
mkdir -p "$CLAIM_DIR"
touch "$CLAIM_DIR/.gitkeep"
mkdir -p "outputs_sarvam"
if [ ! -f "$REPORT_FILE" ]; then echo "[]" > "$REPORT_FILE"; fi

sync_once() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Syncing progress to '$SYNC_BRANCH'..."

    # 1. Fetch latest state from the dedicated branch
    git fetch origin "$SYNC_BRANCH" 2>/dev/null
    
    # 2. Merge .sarvam_done.txt manually (de-duplicate content)
    if git show "origin/$SYNC_BRANCH:$DONE_FILE" > "$DONE_FILE.remote" 2>/dev/null; then
        echo "  Merging progress data..."
        cat "$DONE_FILE" "$DONE_FILE.remote" 2>/dev/null | sort -u > "$DONE_FILE.merged"
        mv "$DONE_FILE.merged" "$DONE_FILE"
        rm "$DONE_FILE.remote"
    fi

    # 3. Merge transcription_report.json manually (JSON de-duplicate)
    if git show "origin/$SYNC_BRANCH:$REPORT_FILE" > "$REPORT_FILE.remote" 2>/dev/null; then
        echo "  Merging transcription reports..."
        python3 -c "
import json
try:
    with open('$REPORT_FILE', 'r') as f: local = json.load(f)
except: local = []
try:
    with open('$REPORT_FILE.remote', 'r') as f: remote = json.load(f)
except: remote = []
# Deduplicate based on filename (keeping latest entry)
combined = {item['filename']: item for item in (local + remote)}
with open('$REPORT_FILE', 'w') as f: json.dump(list(combined.values()), f, indent=4)
"
        rm "$REPORT_FILE.remote"
    fi

    # 4. Sync Lock Files (Claims) - Commented out by default to prevent ghost locks.
    # Uncomment the block below if you need multiple machines to restore claims from the server.
    #
    # git ls-tree -z -r "origin/$SYNC_BRANCH" --name-only "$CLAIM_DIR" 2>/dev/null | while IFS= read -r -d '' lock; do
    #     # Only touch files that look like valid lock files to avoid stray fragments
    #     if [[ "$lock" == *.lock ]]; then
    #         touch -- "$lock"
    #     fi
    # done

    # 5. PUSH updates to the dedicated branch (Zero-Impact History)
    # Use a fresh temporary index to ensure ONLY progress files are on this branch
    GIT_INDEX_FILE=.git/index.sync
    rm -f "$GIT_INDEX_FILE"
    
    export GIT_INDEX_FILE
    # Force add progress files to the temporary index
    git add -f "$DONE_FILE" "$CLAIM_DIR" "$REPORT_FILE" 2>/dev/null
    
    if ! git diff --cached --quiet; then
        # Check if remote branch exists to set parent
        if git show-ref --verify --quiet "refs/remotes/origin/$SYNC_BRANCH"; then
            PARENT=$(git rev-parse "origin/$SYNC_BRANCH")
            COMMIT_HASH=$(git commit-tree $(git write-tree) -p "$PARENT" -m "Sync progress: $(wc -l < "$DONE_FILE" | xargs) done")
        else
            COMMIT_HASH=$(git commit-tree $(git write-tree) -m "Initialize transcription progress")
        fi

        echo "  Pushing to '$SYNC_BRANCH'..."
        if git push origin "$COMMIT_HASH:refs/heads/$SYNC_BRANCH" 2>/dev/null; then
            echo "  [SUCCESS] Progress synced to '$SYNC_BRANCH'."
        else
            echo "  [FAILED] Push failed. Check SSH agent/Keychain."
        fi
    else
        echo "  No new local progress to sync."
    fi
    
    unset GIT_INDEX_FILE
    rm -f "$GIT_INDEX_FILE"
}

# Check for loop flag
if [ "$1" == "--loop" ]; then
    echo "Starting sync loop (every $SYNC_INTERVAL_MINS minutes)..."
    while true; do
        sync_once
        sleep $((SYNC_INTERVAL_MINS * 60))
    done
else
    sync_once
fi
