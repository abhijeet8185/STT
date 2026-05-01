#!/usr/bin/env python3
"""
Cross-reference DDK Pravachane source files with My_Transcriptions
and generate a CSV mapping.
"""

import os
import csv

SOURCE_DIR = "/Users/abhijeet5/code/sarvam/DDK Pravachane"
TRANSCRIPTION_DIR = "/Users/abhijeet5/code/sarvam/My_Transcriptions"
OUTPUT_CSV = "/Users/abhijeet5/code/sarvam/ddk_transcription_crossref.csv"

# Collect all source audio files (skip hidden files and non-audio)
source_files = sorted([
    f for f in os.listdir(SOURCE_DIR)
    if not f.startswith('.') and os.path.isfile(os.path.join(SOURCE_DIR, f))
])

# Collect all transcription files
transcription_files = set(os.listdir(TRANSCRIPTION_DIR))

# Build the cross-reference
rows = []
matched = 0
unmatched = 0

for src in source_files:
    basename, ext = os.path.splitext(src)
    # The transcription naming convention: <basename>_sarvam_final_transcript.txt
    expected_transcript = f"{basename}_sarvam_final_transcript.txt"
    
    if expected_transcript in transcription_files:
        rows.append((src, expected_transcript, "Yes"))
        matched += 1
    else:
        rows.append((src, "", "No"))
        unmatched += 1

# Write CSV
with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8') as f:
    writer = csv.writer(f)
    writer.writerow(["Source_File", "Transcription_File", "Transcription_Exists"])
    writer.writerows(rows)

print(f"CSV written to: {OUTPUT_CSV}")
print(f"Total source files: {len(source_files)}")
print(f"Matched with transcription: {matched}")
print(f"No transcription found: {unmatched}")
