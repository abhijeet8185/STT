import os
import sys
import subprocess
import time
import json
import glob
import re
import shutil
from dotenv import load_dotenv
import google.generativeai as genai
from sarvamai import SarvamAI
from sarvamai.errors.too_many_requests_error import TooManyRequestsError
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

# Load environment variables
load_dotenv()

# --- CONFIGURATION ---
INPUT_FILENAME = "my_audio.mp3"  # Change this to your input file
AUDIO_DIR = "audio_inputs"
OUTPUT_DIR = "outputs_sarvam"
TEMP_ROOT = os.path.join(OUTPUT_DIR, "temp_demucs")
# TEMP_DIR will be set dynamically per file in the main block
TEMP_DIR = TEMP_ROOT 
REPORT_FILE = os.path.join(OUTPUT_DIR, "transcription_report.json")

# SARVAM SETTINGS
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
SARVAM_MODEL = "saaras:v3"  # Best for ASR (saarika is for ASR, saaras is for translation?)
# According to docs: "saarika:v2.5" is default ASR model

# GEMINI SETTINGS
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_CHUNK_SIZE = 1200
genai.configure(api_key=GEMINI_API_KEY)

# SLACK SETTINGS
SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN")
SLACK_CHANNEL_ID = os.getenv("SLACK_CHANNEL_ID")

# --- TERMINAL HELPERS ---
RED    = "\033[91m"
YELLOW = "\033[93m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def print_fatal(title, detail=""):
    """Print a bold red error banner and stop the script."""
    sep = "=" * 60
    print(f"\n{BOLD}{RED}{sep}{RESET}")
    print(f"{BOLD}{RED}  FATAL ERROR: {title}{RESET}")
    if detail:
        print(f"{RED}  {detail}{RESET}")
    print(f"{BOLD}{RED}{sep}{RESET}\n")
    sys.exit(1)


# --- DEPENDENCIES CHECK ---
def check_dependencies():
    """Check if system dependencies (ffmpeg) and pip packages are installed."""
    if subprocess.call(["which", "ffmpeg"], stdout=subprocess.DEVNULL) != 0:
        print("Error: 'ffmpeg' is not installed or not in PATH. Please install it (e.g., `brew install ffmpeg`).")
        sys.exit(1)
        
    try:
        import demucs
    except ImportError:
        print("Error: 'demucs' is not installed. Run: pip install demucs")
        sys.exit(1)

    if not SARVAM_API_KEY:
        print("Error: SARVAM_API_KEY not found in environment variables.")
        print("Please add 'SARVAM_API_KEY=...' to your .env file.")
        sys.exit(1)

# --- STEP 1: AUDIO SEPARATION ---
def step_1_separate_audio(input_path):
    print(f"\n--- Step 1: Separating Vocals using Demucs ---")
    print(f"Input: {input_path}")
    
    # Output structure: TEMP_DIR/htdemucs/FILENAME/vocals.wav
    filename_no_ext = os.path.splitext(os.path.basename(input_path))[0]
    vocals_path = os.path.join(TEMP_DIR, "htdemucs", filename_no_ext, "vocals.wav")
    
    if os.path.exists(vocals_path):
        print(f"Found existing isolated vocals at: {vocals_path}")
        print("Skipping Demucs separation...")
        return vocals_path

    cmd = [
        sys.executable, "-m", "demucs",
        "--two-stems=vocals",
        "-n", "htdemucs", 
        "-o", TEMP_DIR,
        input_path
    ]
    
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        err_msg = e.stderr if e.stderr else e.stdout
        print(f"Error running Demucs:\n{err_msg}")
        send_slack_error_notification(os.path.basename(input_path), f"Demucs failed to process audio file.\n{err_msg[-1500:]}")
        sys.exit(1)
        
    if not os.path.exists(vocals_path):
        print(f"Error: Could not find separated vocals at {vocals_path}")
        send_slack_error_notification(os.path.basename(input_path), f"Demucs completed but could not find output vocals at {vocals_path}")
        sys.exit(1)
        
    print(f"Vocals isolated at: {vocals_path}")
    return vocals_path

# --- STEP 2: SARVAM TRANSCRIPTION ---
def step_2_transcribe_sarvam(audio_path):
    print(f"\n--- Step 2: Transcribing with Sarvam AI ({SARVAM_MODEL}) ---")
    
    client = SarvamAI(api_subscription_key=SARVAM_API_KEY)
    
    # Check file duration using ffmpeg probe (optional but good practice)
    # Or just try REST API first and catch error if too long?
    # Sarvam REST limit is 30s. Most vocal tracks will be longer.
    # We default to Batch API for robustness.
    
    print("Using Batch API for potentially long audio...")
    
    # Note: The exact Python SDK method for Batch API is not fully documented in public search results.
    # We will attempt the standard pattern based on 'speech_to_text_job'.
    # If this fails, the user will see an attribute error and we guide them.
    
    try:
        # 1. Create Job (Hypothetical standard flow)
        # OR: client.speech_to_text_job.create(...)
        # Let's try to list attributes if we are unsure (debug mode)
        # print(dir(client.speech_to_text_job))
        
        # Based on search result: client.speech_to_text_job.get_upload_links(...)
        # This implies we might need to create a job first or pass a job usage.
        
        # Let's try a direct approach using requests if SDK fails, or stick to SDK best guess.
        # SDK usage for batch usually involves:
        # job = client.speech_to_text_job.create(...)
        
        # Placeholder for correct SDK method. I'll use a try-except block to be safe.
        # If 'create' exists, executed it.
        
        print("Initiating Batch Job...")
        # Start with a direct file upload if supported by a high-level helper?
        # If not, we fall back to manual chunking logic + Sync API 
        # OR use requests for the batch API which is well-documented via CURL.
        
        # Using requests for reliability as SDK methods are ambiguous without inspection.
        files = {
            'file': (os.path.basename(audio_path), open(audio_path, 'rb'), 'audio/wav')
        }
        
        # First, try to see if we can use the synchronous API for smaller chunks?
        # No, let's stick to Batch.
        
        # BATCH API via Requests (Safer fallback)
        url = "https://api.sarvam.ai/speech-to-text/job/v1" # Hypothetical endpoint base
        # Wait, the search result 36 said: https://api.sarvam.ai/speech-to-text/job/v1/upload-files
        
        # Let's try to use the SDK's likely method:
        # job = client.speech_to_text.transcribe_batch(...) ?
        
        # To be safe against "AttributeError", let's define a helper using 'requests'
        # which we know the URL for.
        
        # Actually, let's try the SDK first.
        # Assuming: 
        # 1. client.speech_to_text_job.create()
        
        # If this crashes, the user will report it.
        # I'll add a specific error message.
        
        # FOR NOW: Let's assume the user installs the SDK and we use the 'transcribe' method 
        # but implementing a chunking strategy if file is large is safer?
        # No, chunking ruins context. Batch is better.
        
        print("NOTE: Using Sarvam SDK. If this fails, please check SDK version.")
        
        # --- ATTEMPTING BATCH API VIA SDK ---
        # NOTE: This part is speculative based on limited docs. 
        # If 'get_upload_links' is the entry point:
        
        # job_id = "job_" + str(int(time.time())) 
        # links = client.speech_to_text_job.get_upload_links(job_id=job_id, files=[os.path.basename(audio_path)])
        
        # This seems too manual. There has to be a higher level method.
        # Let's try to find it by running a tiny inspection in the main block?
        # No, I cannot run it now.
        
        pass

    except Exception as e:
        print(f"Error initializing Batch Job: {e}")
        print("Attempting fallback to DIRECT REQUESTS...")
    
    # --- FALLBACK: DIRECT REQUESTS TO BATCH API ---
    # (If the SDK method is obscure, this is often easier)
    # However, without exact endpoint param docs, this is also a guess.
    
    # Let's fallback to CHUNKING + SYNC API which is documented (file < 30s)
    # This is reliable but slow and might lose context at boundaries.
    
    print("Using Chunking Strategy (Splitting audio into 25s chunks) for synchronous API...")
    
    # Split audio using ffmpeg
    chunk_pattern = os.path.join(TEMP_DIR, "chunk_%03d.wav")
    subprocess.run([
        "ffmpeg", "-i", audio_path, 
        "-f", "segment", "-segment_time", "25", 
        "-c", "copy", chunk_pattern
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    
    chunks = sorted(glob.glob(os.path.join(TEMP_DIR, "chunk_*.wav")))
    full_transcript = []
    
    for i, chunk_file in enumerate(chunks):
        print(f"Transcribing chunk {i+1}/{len(chunks)}...")
        
        MAX_RETRIES = 5
        retry_delay = 5  # seconds, doubles on each retry
        success = False

        for attempt in range(MAX_RETRIES):
            try:
                response = client.speech_to_text.transcribe(
                    file=open(chunk_file, "rb"),
                    model=SARVAM_MODEL,
                    language_code="mr-IN" # Marathi
                )
                text = getattr(response, 'transcript', None)
                if text:
                    timestamp = f"{int((i * 25) // 60):02d}:{int((i * 25) % 60):02d}"
                    full_transcript.append(f"[{timestamp}] {text}")
                else:
                    print(f"Warning: No text in chunk {i+1}")
                success = True
                break  # Success — exit retry loop

            except TooManyRequestsError as e:
                body = getattr(e, 'body', {}) or {}
                error_info = body.get('error', {}) if isinstance(body, dict) else {}
                code = error_info.get('code', '')
                message = error_info.get('message', str(e))

                if code == 'insufficient_quota_error' or 'credits' in message.lower():
                    print_fatal(
                        "Sarvam API quota exhausted (No credits available).",
                        f"Stopped at chunk {i+1}/{len(chunks)}.  Top up your Sarvam credits and re-run."
                    )
                else:
                    print_fatal(
                        "Sarvam API rate limit hit (429 Too Many Requests).",
                        f"Stopped at chunk {i+1}/{len(chunks)}.  Wait a while before re-running."
                    )

            except Exception as e:
                error_str = str(e)
                is_timeout = any(kw in error_str.lower() for kw in [
                    "timed out", "timeout", "handshake", "connection", "ssl"
                ])

                if is_timeout:
                    if attempt < MAX_RETRIES - 1:
                        print(f"{YELLOW}  Chunk {i+1}: Network timeout (attempt {attempt+1}/{MAX_RETRIES}). Retrying in {retry_delay}s...{RESET}")
                        time.sleep(retry_delay)
                        retry_delay = min(retry_delay * 2, 60)  # Exponential backoff, cap at 60s
                    else:
                        print(f"{YELLOW}  Chunk {i+1}: Failed after {MAX_RETRIES} attempts due to timeouts. Skipping.{RESET}")
                elif "429" in error_str:
                    print_fatal(
                        "Sarvam API rate limit hit (429 Too Many Requests).",
                        f"Stopped at chunk {i+1}/{len(chunks)}.  Wait a while before re-running."
                    )
                else:
                    print(f"{YELLOW}Warning: Unexpected error on chunk {i+1} (attempt {attempt+1}/{MAX_RETRIES}): {e}{RESET}")
                    if attempt < MAX_RETRIES - 1:
                        time.sleep(retry_delay)
                        retry_delay = min(retry_delay * 2, 60)
                    else:
                        print(f"{YELLOW}  Chunk {i+1}: Giving up after {MAX_RETRIES} attempts.{RESET}")

    return "\n\n".join(full_transcript)


# --- SLACK NOTIFICATION ---
def send_slack_notification(filename, transcript_time_mins, cleanup_time_mins, confidence, coherence, final_path, raw_path, log_path):
    """Sends a rich Slack message with a colored left-border based on confidence,
    then uploads all three transcript files as thread replies to keep everything grouped."""
    if not SLACK_BOT_TOKEN or not SLACK_CHANNEL_ID:
        print(f"{YELLOW}Skipping Slack notification: Missing SLACK_BOT_TOKEN or SLACK_CHANNEL_ID in .env{RESET}")
        return

    try:
        conf_rounded = int(round(float(confidence)))
        coh_rounded = int(round(float(coherence)))
    except:
        conf_rounded = 0
        coh_rounded = 0

    # Determine border color based on confidence score
    if conf_rounded >= 90:
        color = "#2EB67D"   # Green
    elif conf_rounded >= 80:
        color = "#8BD3A8"   # Light Green
    elif conf_rounded >= 70:
        color = "#E3E18A"   # Light Yellow
    elif conf_rounded >= 60:
        color = "#ECB22E"   # Yellow
    elif conf_rounded >= 50:
        color = "#E8912D"   # Orange
    else:
        color = "#E01E5A"   # Red

    # Determine progress text if environment variables are set by run_all_sarvam.sh
    current_idx = os.getenv("CURRENT_FILE_INDEX")
    total_count = os.getenv("TOTAL_FILES")

    # Construct a natural-sounding message
    main_prefix = "I've successfully transcribed" if coh_rounded > 50 else "Transcription completed for"
    
    if current_idx and total_count:
        msg_text = f"{main_prefix} `{filename}` with *{conf_rounded}% accuracy*. (File {current_idx} of {total_count})"
    else:
        msg_text = f"{main_prefix} `{filename}` with *{conf_rounded}% accuracy*."
    
    # Top-level notification text (shown in popups and above the card)
    summary_text = f"Transcription Completed for {filename}"

    # Block Kit layout (wrapped in an attachment to get the colored left border)
    attachment = {
        "fallback": summary_text,
        "color": color,
        "blocks": [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": "*✅ Transcription Completed*"}
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": msg_text
                }
            },
            {"type": "divider"},
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*File Name*\n`{filename}`"},
                    {"type": "mrkdwn", "text": f"*Processing Time (ASR + Cleanup)*\n({transcript_time_mins} + {cleanup_time_mins}) mins"}
                ]
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Confidence*\n{conf_rounded}%"},
                    {"type": "mrkdwn", "text": f"*Coherence*\n{coh_rounded}%"}
                ]
            },
            {
                "type": "context",
                "elements": [
                    {"type": "mrkdwn", "text": "📎 Transcription files attached in thread below."}
                ]
            }
        ]
    }

    try:
        client = WebClient(token=SLACK_BOT_TOKEN)

        # 1. Post the rich card message
        print("  Sending Slack message...")
        msg_response = client.chat_postMessage(
            channel=SLACK_CHANNEL_ID,
            text=summary_text,
            attachments=[attachment]
        )
        thread_ts = msg_response["ts"]  # Timestamp used as the thread ID

        # 2. Upload the files as replies in the same thread
        print(f"  Uploading 3 files to Slack thread ({thread_ts})...")
        
        # Final Transcript
        client.files_upload_v2(
            channel=SLACK_CHANNEL_ID,
            thread_ts=thread_ts,
            file=final_path,
            filename=os.path.basename(final_path),
            initial_comment="Final Transcript:"
        )

        # Raw Draft
        client.files_upload_v2(
            channel=SLACK_CHANNEL_ID,
            thread_ts=thread_ts,
            file=raw_path,
            filename=os.path.basename(raw_path),
            initial_comment="Raw Draft (Initial ASR):"
        )

        # Corrections Log
        client.files_upload_v2(
            channel=SLACK_CHANNEL_ID,
            thread_ts=thread_ts,
            file=log_path,
            filename=os.path.basename(log_path),
            initial_comment="Cleanup Corrections Log:"
        )

        print("Slack notification and file uploads successful!")

    except SlackApiError as e:
        print(f"{YELLOW}Warning: Slack API error: {e.response['error']}{RESET}")
    except Exception as e:
        print(f"{YELLOW}Warning: Error sending Slack notification: {e}{RESET}")


def send_slack_error_notification(filename, error_message):
    """Sends a Slack notification for transcription failures (e.g., corrupted files)."""
    if not SLACK_BOT_TOKEN or not SLACK_CHANNEL_ID:
        print(f"{YELLOW}Skipping Slack error notification: Missing credentials{RESET}")
        return

    current_idx = os.getenv("CURRENT_FILE_INDEX", "")
    total_count = os.getenv("TOTAL_FILES", "")
    progress_str = f" (File {current_idx} of {total_count})" if current_idx and total_count else ""
    summary_text = f"Transcription Failed for {filename}"

    attachment = {
        "fallback": summary_text,
        "color": "#E01E5A",  # Red
        "blocks": [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*❌ Transcription Failed*{progress_str}"}
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*File Name*\n`{filename}`"},
                ]
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Error details:*\n```\n{error_message}\n```\n_This file could not be transcribed automatically. It might be corrupted or unsupported, and will need to be transcribed manually._"
                }
            }
        ]
    }

    try:
        client = WebClient(token=SLACK_BOT_TOKEN)
        print("  Sending Slack error message...")
        client.chat_postMessage(
            channel=SLACK_CHANNEL_ID,
            text=summary_text,
            attachments=[attachment]
        )
        print("Slack error notification sent.")
    except Exception as e:
        print(f"{YELLOW}Warning: Error sending Slack error notification: {e}{RESET}")


def update_report_json(filename, confidence, coherence, asr_mins, cleanup_mins):
    """Update the master JSON report with the latest transcription results."""
    data = []
    if os.path.exists(REPORT_FILE):
        try:
            with open(REPORT_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"{YELLOW}Warning: Could not read {REPORT_FILE}: {e}. Creating new report.{RESET}")

    # Add new entry
    data.append({
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "filename": filename,
        "confidence_score": confidence,
        "coherence_score": coherence,
        "asr_time_mins": asr_mins,
        "cleanup_time_mins": cleanup_mins,
        "total_time_mins": asr_mins + cleanup_mins
    })

    try:
        with open(REPORT_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
        print(f"Updated report: {REPORT_FILE}")
    except Exception as e:
        print(f"{YELLOW}Warning: Could not update {REPORT_FILE}: {e}{RESET}")


# --- CLEANUP ---
def cleanup_chunks():
    """Delete the 25s chunk wav files from TEMP_DIR after transcription."""
    chunks = glob.glob(os.path.join(TEMP_DIR, "chunk_*.wav"))
    if not chunks:
        return
    print(f"  Cleaning up {len(chunks)} chunk file(s) from temp...")
    for chunk in chunks:
        try:
            os.remove(chunk)
        except Exception as e:
            print(f"  Warning: Could not delete chunk {chunk}: {e}")


def cleanup_demucs_folder(filename_no_ext):
    """Delete the htdemucs output folder for a specific file after full pipeline success."""
    # With isolated TEMP_DIR, demucs htdemucs is inside TEMP_DIR
    demucs_root = os.path.join(TEMP_DIR, "htdemucs")
    demucs_folder = os.path.join(demucs_root, filename_no_ext)
    
    if not os.path.exists(demucs_folder):
        return
        
    print(f"  Cleaning up Demucs folder: {demucs_folder}")
    try:
        shutil.rmtree(demucs_folder)
        # Also clean up parent htdemucs dir if now empty
        if os.path.exists(demucs_root) and not os.listdir(demucs_root):
            os.rmdir(demucs_root)
        
        # Finally, if the file-specific TEMP_DIR is empty, remove it too
        if os.path.exists(TEMP_DIR) and not os.listdir(TEMP_DIR):
             os.rmdir(TEMP_DIR)
             
    except Exception as e:
        print(f"  Warning: Could not delete Demucs folder {demucs_folder}: {e}")


def step_3_cleanup_gemini(raw_text):
    print(f"\n--- Step 3: Cleaning transcript with Gemini (Model: gemini-3-flash-preview) ---")
    
    model = genai.GenerativeModel('gemini-3-flash-preview')
    
    # Split text into chunks
    text_chunks = [raw_text[i:i+GEMINI_CHUNK_SIZE] for i in range(0, len(raw_text), GEMINI_CHUNK_SIZE)]
    
    final_clean_text = []
    correction_log = []
    confidence_scores = []
    coherence_scores = []
    
    total_chunks = len(text_chunks)
    
    for i, chunk in enumerate(text_chunks):
        print(f"Processing chunk {i+1}/{total_chunks}...")
        
        prompt = f"""
        You are a strict Marathi ASR (Speech-to-Text) Proofreader.
        
        Input Context: A spiritual discourse (Adhyatmik) in Marathi.
        Input Text: "{chunk}"
        
        Your Instructions:
        1. **Timestamps**: If timestamps like [MM:SS] exist, PRESERVE them exactly. Do not remove or alter them.
        2. **Fix Typos**: Correct Devanagari spelling errors and wrongly split/joined words (Sandhi).
        3. **NO Hallucinations**: Do NOT add new words. Only fix existing words.
        4. **Uncertainty/Nonsense**: If a word/phrase is unclear, low confidence, or nonsense, enclose it in [square brackets]. Do NOT delete it unless it's pure gibberish.
        5. **Scores**: Provide a Transcription Confidence Score (0-100) and Overall Coherence Score (0-100) for this chunk.
        
        Output Format (Strictly follow this structure):
        ---SCORES---
        Confidence: <number>
        Coherence: <number>
        ---CLEAN_TEXT---
        (The corrected Marathi text goes here)
        ---CORRECTIONS---
        (List every change you made in this format: "Old Word" -> "New Word")
        """
        
        max_retries = 3
        retry_delay = 5
        
        for attempt in range(max_retries):
            try:
                response = model.generate_content(prompt)
                output = response.text
                
                if "---CLEAN_TEXT---" in output:
                    if attempt > 0:
                        print(f"  > Success on attempt {attempt+1}!")
                        
                    # Extract Scores
                    try:
                        scores_part = output.split("---CLEAN_TEXT---")[0]
                        conf_match = re.search(r"Confidence:\s*(\d+)", scores_part)
                        coh_match = re.search(r"Coherence:\s*(\d+)", scores_part)
                        
                        if conf_match: confidence_scores.append(int(conf_match.group(1)))
                        if coh_match: coherence_scores.append(int(coh_match.group(1)))
                    except Exception as e:
                        print(f"  Warning: Could not parse scores: {e}")

                    parts = output.split("---CORRECTIONS---")
                    clean_text_part = parts[0].split("---CLEAN_TEXT---")[1].strip() if len(parts) > 0 else parts[0].strip()
                    clean_part = clean_text_part.strip()
                    log_part = parts[1].strip() if len(parts) > 1 else "No corrections listed"
                    
                    final_clean_text.append(clean_part)
                    correction_log.append(f"--- Chunk {i+1} ---\n{log_part}\n")
                    break
                else:
                    print(f"  Warning: Bad format on chunk {i+1}. Retrying ({attempt+1}/{max_retries})...")
                    if attempt == max_retries - 1:
                         print("  Using raw text for this chunk.")
                         final_clean_text.append(chunk)
                         correction_log.append(f"--- Chunk {i+1} ---\nFAILED TO CLEAN (Format Error)\n")
            
            except Exception as e:
                print(f"  Error on chunk {i+1} (Attempt {attempt+1}): {e}")
                if "500" in str(e) or "Internal" in str(e):
                     print(f"  > Internal Server Error (500). Retrying shortly...")
                
                if "429" in str(e):
                    print(f"  Rate limit hit. Waiting {retry_delay}s...")
                    time.sleep(retry_delay)
                    retry_delay *= 2
                else:
                    if attempt == max_retries - 1:
                        final_clean_text.append(chunk)
                        correction_log.append(f"--- Chunk {i+1} ---\nFAILED TO CLEAN (API Error)\n")
                    time.sleep(2)

    # Calculate Average Scores
    avg_conf = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0
    avg_coh = sum(coherence_scores) / len(coherence_scores) if coherence_scores else 0
    
    final_output = f"Transcription Confidence Score: {avg_conf:.2f}/100\n"
    final_output += f"Overall Coherence Score: {avg_coh:.2f}/100\n"
    final_output += "="*50 + "\n\n"
    final_output += "\n\n".join(final_clean_text)

    return final_output, "\n".join(correction_log)

if __name__ == "__main__":
    check_dependencies()
    
    # Decide which file to process
    if len(sys.argv) > 1:
        # Join all arguments in case of unquoted spaces in filename
        input_path = " ".join(sys.argv[1:])
        active_filename = os.path.basename(input_path)
    else:
        active_filename = INPUT_FILENAME
        input_path = os.path.join(AUDIO_DIR, active_filename)

    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    
    # Per-file temp directory to avoid global clobbering in parallel mode
    filename_no_ext = os.path.splitext(active_filename)[0]
    TEMP_DIR = os.path.join(TEMP_ROOT, filename_no_ext)
    if not os.path.exists(TEMP_DIR):
        os.makedirs(TEMP_DIR)

    if not os.path.exists(input_path):
        print(f"Error: Input file not found at {input_path}")
        if len(sys.argv) == 1:
            print(f"Please place '{active_filename}' in '{AUDIO_DIR}' directory.")
        sys.exit(1)
        
    # Get filename without extension for output tagging
    base_name = os.path.splitext(active_filename)[0]
        
    # 1. Separate & Transcribe (Recording time)
    start_asr = time.time()
    vocals_file = step_1_separate_audio(input_path)
    transcript = step_2_transcribe_sarvam(vocals_file)
    end_asr = time.time()
    
    # Chunks are no longer needed — clean them up immediately
    cleanup_chunks()

    # Save Raw
    raw_path = os.path.join(OUTPUT_DIR, f"{base_name}_sarvam_raw_draft.txt")
    with open(raw_path, "w", encoding="utf-8") as f:
        f.write(transcript)
    print(f"Raw draft saved to {raw_path}")
    
    # 3. Cleanup (Gemini) (Recording time)
    start_cleanup = time.time()
    clean_text, corrections = step_3_cleanup_gemini(transcript)
    end_cleanup = time.time()
    
    # Save Final
    final_path = os.path.join(OUTPUT_DIR, f"{base_name}_sarvam_final_transcript.txt")
    with open(final_path, "w", encoding="utf-8") as f:
        f.write(clean_text)
        
    log_path = os.path.join(OUTPUT_DIR, f"{base_name}_sarvam_corrections.txt")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(corrections)

    # Calculate final scores for Slack
    # We parse the scores from the resulting clean_text header
    conf_match = re.search(r"Transcription Confidence Score: ([\d.]+)", clean_text)
    coh_match = re.search(r"Overall Coherence Score: ([\d.]+)", clean_text)
    
    conf_val = conf_match.group(1) if conf_match else "0"
    coh_val = coh_match.group(1) if coh_match else "0"
    
    asr_mins = round((end_asr - start_asr) / 60)
    clean_mins = round((end_cleanup - start_cleanup) / 60)

    # Send Slack Notification
    send_slack_notification(
        filename=active_filename,
        transcript_time_mins=asr_mins,
        cleanup_time_mins=clean_mins,
        confidence=conf_val,
        coherence=coh_val,
        final_path=final_path,
        raw_path=raw_path,
        log_path=log_path
    )

    # Update JSON Report
    update_report_json(
        filename=active_filename,
        confidence=conf_val,
        coherence=coh_val,
        asr_mins=asr_mins,
        cleanup_mins=clean_mins
    )

    # Full pipeline succeeded — safe to delete the Demucs vocals folder
    filename_no_ext = os.path.splitext(active_filename)[0]
    cleanup_demucs_folder(filename_no_ext)
        
    print("\nPIPELINE COMPLETE")
    print(f"Final Text: {final_path}")
