# Slack File Downloader Guide

This tool allows you to download files from Slack that match a specific text query (searching through file names and contents).

## Setup

1. **Install Dependencies**:
   ```bash
   pip install slack-sdk requests
   ```

2. **Slack API Token**:
   - Go to [Slack API: Your Apps](https://api.slack.com/apps).
   - Create a New App (from scratch).
   - Go to **OAuth & Permissions**.
   - Add the following **User Token Scopes** (recommended for search):
     - `search:read` (to search for files)
     - `files:read` (to access and download files)
   - Install the app to your workspace.
   - Copy the **User OAuth Token** (`xoxp-...`).

3. **Environment Setup**:
   Create or update the `.env` file in the same directory:
   ```env
   SLACK_TOKEN=xoxp-your-token-here
   ```

4. **Running the Script**:
   The script automatically reads the token from your `.env` file. Just run:

   ```bash
   python slack_downloader.py "your search query"
   ```

## Options

- `query`: The text you want to search for in filenames or file contents.
- `--token`: Your Slack API token.
- `--out`: Destination directory for downloaded files (default: `downloads`).
- `--channel`: Search only in a specific channel (e.g., `#general` or `general`).
- `--user`: Search only for files uploaded by a specific user (e.g., `@abhijeet` or `abhijeet`).

## Search Scope & Behavior

- **Global Search**: By default, it searches the **entirety of Slack** that your token has access to.
- **Content Matching**: If you enter `"Shriram"` as your query, it will find:
  - Files with `"Shriram"` in the **filename** (e.g., `Shriram_Report.pdf`).
  - Files containing the word `"Shriram"` **inside the document** (for Slack-indexed files like PDFs, Word docs, text files, etc.).
- **Filtering**: You can narrow down the search:
  ```bash
  # Search for "Shriram" only in the #project-x channel
  python slack_downloader.py "Shriram" --channel "project-x"
  
  # Search for files from a specific person containing "Shriram"
  python slack_downloader.py "Shriram" --user "john_doe"
  ```

## Example

```bash
python slack_downloader.py "meeting notes" --out "my_meeting_notes"
```

This will find all files containing "meeting notes" and download them to the `my_meeting_notes` folder.
