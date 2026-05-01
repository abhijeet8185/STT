# Sarvam AI Transcription Project

This project uses Sarvam AI for Marathi speech-to-text transcription and Gemini for cleanup. It includes features for audio separation (Demucs), automatic chunking, and disk space optimization.

## 🚀 Usage Guide: `run_sarvam.sh`

The `run_sarvam.sh` script is the primary wrapper for transcribing single files. It automatically handles the Python environment for you.

### 1. Basic Single File Transcription
To transcribe a specific audio file, pass the path as an argument:
```bash
./run_sarvam.sh audio_inputs/my_speech.mp3
```

### 2. Handling Files with Spaces
If your filename contains spaces, ensure you wrap it in quotes:
```bash
./run_sarvam.sh "DDK Pravachane/001 Intro Speech.wav"
```

### 3. Absolute Paths
You can provide an absolute path to a file anywhere on your system:
```bash
./run_sarvam.sh /path/to/your/audio/lecture.m4a
```

---

## 📂 Batch Processing: `run_all_sarvam.sh`

### 4. Parallel Processing (New)
You can drastically speed up batch processing by running multiple workers in parallel using the `-j` flag:
```bash
# Run with 2 parallel workers
./run_all_sarvam.sh -j 2

# Run with 3 parallel workers
./run_all_sarvam.sh -j 3
```

**Key Features:**
- **Parallel Workers**: Process multiple files simultaneously.
- **Atomic File Claiming**: A safe "lock" mechanism ensures no two workers ever pick up the same file.
- **Resumability**: It tracks finished files in `.sarvam_done.txt`. If it stops, just re-run it and it will skip everything already done.
- **Smart Cleanup**: Automatically deletes large temporary audio files only *after* a successful transcription to save disk space.
- **Master Reporting**: Generates `outputs_sarvam/transcription_report.json` with a complete history of confidence scores and timing for every file.
- **Rich Slack Notifications**: Sends a summary card with color-coded borders (based on accuracy) and attaches the transcript as a thread reply.

---

## 🐳 Docker Deployment (Recommended for VM)

For running on a server or VM, use Docker Compose to ensure all dependencies (ffmpeg, etc.) are perfectly configured.

```bash
# Build the container
docker compose build

# Start processing in the background
docker compose up -d

# Check the logs to see progress
docker compose logs -f
```

---

## 🛠 Setup & Configuration

### 1. New Machine Setup (Conda + environment.yml)
Use `environment.yml` as the canonical setup for a fresh machine.

```bash
# from project root
conda env create -f environment.yml
conda activate sarvam
```

If the environment already exists:

```bash
conda env update -f environment.yml --prune
conda activate sarvam
```

### 2. Prerequisites
- **Conda**: Install Miniconda/Anaconda if not available.
- **FFmpeg**: Required for audio processing (included in `environment.yml`, but you can also install manually on Mac):
  ```bash
  brew install ffmpeg
  ```

### 3. API Keys
Create your local `.env` from the example template:

```bash
cp .env.example .env
```

Then fill in your actual keys in `.env`:
```env
# Required
GEMINI_API_KEY=your_key_here
SARVAM_API_KEY=your_key_here

# Optional
ANTHROPIC_API_KEY=your_key_here
SLACK_BOT_TOKEN=your_slack_bot_token_here
SLACK_CHANNEL_ID=your_slack_channel_id_here
```

### 4. Quick Start
After setup is complete:

```bash
conda activate sarvam
./run_sarvam.sh audio_inputs/my_speech.mp3
```

For batch processing:

```bash
conda activate sarvam
./run_all_sarvam.sh -j 2
```

### 5. Folder Structure
- `audio_inputs/`: Default folder for one-off files.
- `DDK Pravachane/`: Default folder for batch processing.
- `outputs_sarvam/`: All final transcripts and correction logs will appear here.
- `outputs_sarvam/temp_demucs/`: Temporary files (automatically managed).
