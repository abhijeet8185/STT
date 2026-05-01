#!/bin/bash
# Setup script for Sarvam AI Transcription Environment (Conda)

echo "========================================"
echo "Sarvam AI Environment Setup (Conda)"
echo "========================================"
echo ""

# Check for FFmpeg first
if ! command -v ffmpeg &> /dev/null; then
    echo "⚠️  FFmpeg not found! This is required for audio processing."
    echo "Please install it using Homebrew:"
    echo "  brew install ffmpeg"
    echo ""
fi

# Check for Conda
if ! command -v conda &> /dev/null; then
    echo "❌ Conda not found! Please install Miniconda or Anaconda first."
    echo "   https://docs.conda.io/en/latest/miniconda.html"
    exit 1
fi

echo "Setting up Conda environment 'sarvam'..."

CONDA_BASE=$(conda info --base)
ENV_PATH="$CONDA_BASE/envs/sarvam"

if conda env list | grep -q "sarvam"; then
    echo "Environment 'sarvam' already exists."
else
    conda create -n sarvam python=3.10 -y
fi

# Install pip dependencies into the conda env
if [ -d "$ENV_PATH" ]; then
    echo "Installing pip dependencies in $ENV_PATH..."
    "$ENV_PATH/bin/pip" install -r requirements.txt
    echo ""
    echo "========================================"
    echo "✅ Setup complete!"
    echo "To activate, run: conda activate sarvam"
    echo "========================================"
else
    echo "❌ Could not find environment path at $ENV_PATH"
    echo "Please activate manually and install requirements:"
    echo "  conda activate sarvam"
    echo "  pip install -r requirements.txt"
fi
