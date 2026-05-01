import os
import requests
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
import argparse
from pathlib import Path
from dotenv import load_dotenv

# Load variables from .env if present
load_dotenv()

def download_slack_files(query, token, output_dir, channel_id, suffix):
    """
    Lists files from a Slack channel using files.list (compatible with Bot tokens),
    filters by the query string in the filename, and downloads them.
    """
    client = WebClient(token=token)

    # Create output directory, supporting ~ paths
    out_path = Path(output_dir).expanduser()
    out_path.mkdir(parents=True, exist_ok=True)

    try:
        page = 1
        downloaded_count = 0
        skipped_count = 0
        duplicate_count = 0
        total_pages = None
        seen_ids = set()  # Track file IDs to avoid downloading duplicates

        print(f"Fetching file list from channel '{channel_id}'...")
        print(f"Filtering filenames containing: '{query}'" + (f" and ending with: '{suffix}'" if suffix else ""))

        while True:
            # files.list works with Bot tokens (xoxb-) + files:read scope
            # Use page-number pagination (more reliable than cursor for files.list)
            response = client.files_list(channel=channel_id, count=200, page=page)

            if not response["ok"]:
                print(f"Error fetching files: {response['error']}")
                break

            files = response.get("files", [])
            paging = response.get("paging", {})
            total_pages = paging.get("pages", 1)
            total_files = paging.get("total", "?")

            if page == 1:
                print(f"Total files in channel: {total_files} across {total_pages} page(s)")

            if not files:
                if page == 1:
                    print("No files found in this channel. Make sure the bot is invited to the channel.")
                break

            print(f"Processing page {page}/{total_pages} ({len(files)} files)...")

            for file_info in files:
                file_name = file_info.get("name", "")
                file_id = file_info.get("id")
                download_url = file_info.get("url_private_download")

                # Filter 1: filename must contain the query string
                if query.lower() not in file_name.lower():
                    skipped_count += 1
                    continue

                # Filter 2: if --suffix given, filename must end with it
                if suffix and not file_name.endswith(suffix):
                    skipped_count += 1
                    continue

                # Duplicate check 1: skip if we already processed this file ID in this run
                if file_id in seen_ids:
                    print(f"  Skipping duplicate: '{file_name}' (ID: {file_id} already downloaded)")
                    duplicate_count += 1
                    continue
                seen_ids.add(file_id)

                # Duplicate check 2: skip if the file already exists on disk (allows resuming)
                dest_path = out_path / file_name
                if dest_path.exists():
                    print(f"  Skipping (already on disk): '{file_name}'")
                    duplicate_count += 1
                    continue

                if not download_url:
                    print(f"  Skipping '{file_name}': No direct download URL (may be a Google Doc or snippet).")
                    continue

                print(f"  Downloading: {file_name} (ID: {file_id})")

                headers = {"Authorization": f"Bearer {token}"}
                file_resp = requests.get(download_url, headers=headers)

                if file_resp.status_code == 200:
                    with open(dest_path, "wb") as f:
                        f.write(file_resp.content)
                    print(f"    Saved to: {dest_path}")
                    downloaded_count += 1
                else:
                    print(f"    Failed to download '{file_name}'. HTTP Status: {file_resp.status_code}")

            page += 1
            if page > total_pages:
                break

        print(f"\nDone. Downloaded {downloaded_count} file(s). Skipped {duplicate_count} duplicate(s). {skipped_count} non-matching file(s) ignored.")
        print(f"Files saved to: {out_path.resolve()}")

    except SlackApiError as e:
        error = e.response.get("error", "unknown")
        print(f"Slack API Error: {error}")
        if error == "not_in_channel":
            print("  → Your bot is not in this channel. Invite it by typing: /invite @YourBotName")
        elif error == "channel_not_found":
            print("  → Channel not found. Check your SLACK_CHANNEL_ID in .env")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Download files from a Slack channel matching a text query. Uses Bot Token (xoxb-) + files:read scope."
    )
    parser.add_argument("query", help="Text to filter filenames by (case-insensitive substring match)")
    parser.add_argument(
        "--token",
        help="Slack Bot Token (xoxb-...). Falls back to SLACK_BOT_TOKEN or SLACK_TOKEN env var.",
        default=os.environ.get("SLACK_BOT_TOKEN") or os.environ.get("SLACK_TOKEN")
    )
    parser.add_argument(
        "--channel",
        help="Slack Channel ID to list files from. Falls back to SLACK_CHANNEL_ID env var.",
        default=os.environ.get("SLACK_CHANNEL_ID")
    )
    parser.add_argument("--out", help="Directory to save downloaded files (default: downloads)", default="downloads")
    parser.add_argument("--suffix", help="Only download files whose names end with this suffix (e.g., _Shriram.txt)")

    args = parser.parse_args()

    if not args.token:
        print("Error: Slack Token is required. Set SLACK_BOT_TOKEN in .env or use --token.")
    elif not args.channel:
        print("Error: Slack Channel ID is required. Set SLACK_CHANNEL_ID in .env or use --channel.")
    else:
        download_slack_files(args.query, args.token, args.out, args.channel, args.suffix)
