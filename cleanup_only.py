import os
import sys
import time
import re
from dotenv import load_dotenv
import google.generativeai as genai

# Load environment variables
load_dotenv()

# --- CONFIGURATION ---
INPUT_FILE = "outputs_sarvam/sarvam_raw_draft.txt"
OUTPUT_DIR = "outputs_sarvam"
GEMINI_CHUNK_SIZE = 1200

# GEMINI SETTINGS
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    print("Error: GEMINI_API_KEY not found in environment variables.")
    sys.exit(1)

genai.configure(api_key=GEMINI_API_KEY)

def cleanup_with_gemini(raw_text):
    print(f"\n--- Cleaning transcript with Gemini (Model: gemini-3-flash-preview) ---")
    
    model = genai.GenerativeModel('gemini-3-flash-preview') 
    # Split text into chunkgemini-3-pro-previews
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
                # Add safety settings if needed, but default is usually fine for this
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
    # Check if a file argument is provided
    if len(sys.argv) > 1:
        input_path = sys.argv[1]
    else:
        input_path = INPUT_FILE
        
    if not os.path.exists(input_path):
        print(f"Error: Input file not found at {input_path}")
        print("Usage: python cleanup_only.py [path_to_raw_transcript.txt]")
        sys.exit(1)
        
    print(f"Reading from: {input_path}")
    with open(input_path, "r", encoding="utf-8") as f:
        raw_text = f.read()
        
    if not raw_text.strip():
        print("Error: Input file is empty.")
        sys.exit(1)
        
    clean_text, corrections = cleanup_with_gemini(raw_text)
    
    # Generate output filenames
    base_name = os.path.splitext(os.path.basename(input_path))[0]
    # Strip the raw draft suffix if we are cleaning up from the transcribe script
    clean_base = base_name.replace("_sarvam_raw_draft", "")
    
    output_clean_path = os.path.join(OUTPUT_DIR, f"{clean_base}_sarvam_final_transcript.txt")
    output_log_path = os.path.join(OUTPUT_DIR, f"{clean_base}_sarvam_corrections.txt")
    
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
        
    with open(output_clean_path, "w", encoding="utf-8") as f:
        f.write(clean_text)
        
    with open(output_log_path, "w", encoding="utf-8") as f:
        f.write(corrections)
        
    print("\n" + "="*50)
    print("CLEANUP COMPLETE")
    print(f"Clean Transcript: {output_clean_path}")
    print(f"Corrections Log:  {output_log_path}")
    print("="*50)
