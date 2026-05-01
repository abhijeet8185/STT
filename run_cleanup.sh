#!/bin/bash
# Helper to run cleanup_only.py with the correct environment

PYTHON_EXEC="/Users/abhijeet5/miniconda3/envs/sarvam/bin/python"

if [ ! -f "$PYTHON_EXEC" ]; then
    echo "Error: Python executable not found at $PYTHON_EXEC"
    exit 1
fi

"$PYTHON_EXEC" cleanup_only.py "$@"
