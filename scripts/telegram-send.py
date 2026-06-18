#!/usr/bin/env python3
"""
Send a text message to a Telegram chat via the Bot API.

Usage:
  python3 telegram-send.py <file_path> [chat_id]

Options (can be set after args):
  --parse-mode markdown|html   (default: markdown)
  --silent                     (disable_notification)
  --stdin                      (read from stdin instead of file)

Reads bot token from OpenClaw config's channels.telegram.botToken.
Default chat_id: 8255442970 (Philip's Telegram DM)
"""

import json
import sys
import os
import urllib.request
import urllib.error

CONFIG_PATH = "/home/clawbox/.openclaw/openclaw.json"
DEFAULT_CHAT_ID = "8255442970"
API_BASE = "https://api.telegram.org/bot{token}/sendMessage"

MAX_MSG = 4096  # Telegram hard limit


def get_bot_token():
    with open(CONFIG_PATH) as f:
        config = json.load(f)
    token = config.get("channels", {}).get("telegram", {}).get("botToken")
    if not token:
        print("ERROR: bot token not found in config", file=sys.stderr)
        sys.exit(1)
    return token.strip()


def split_message(text, max_len=MAX_MSG):
    """Split text into chunks that fit within Telegram's limit, breaking at newlines."""
    if len(text) <= max_len:
        return [text]

    chunks = []
    while text:
        if len(text) <= max_len:
            chunks.append(text)
            break
        # Try to break at last newline within limit
        cut = text.rfind("\n", 0, max_len)
        if cut < max_len // 2:
            cut = text.rfind(". ", 0, max_len)
            if cut < max_len // 2:
                cut = text.rfind(" ", 0, max_len)
                if cut < max_len // 2:
                    cut = max_len
            else:
                cut += 1
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()
    return chunks


def _do_send(url, payload):
    """Send a single request, return (ok, body) tuple."""
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())
            return result.get("ok", False), result
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return False, json.loads(body)
        except json.JSONDecodeError:
            return False, {"description": body}


def send_telegram(token, chat_id, text, parse_mode="Markdown", silent=False):
    text = text.strip()
    if not text:
        return

    chunks = split_message(text)

    for i, chunk in enumerate(chunks):
        url = API_BASE.format(token=token)
        payload = {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": parse_mode,
            "disable_web_page_preview": True,
        }
        if silent:
            payload["disable_notification"] = True

        ok, result = _do_send(url, payload)
        if ok:
            continue

        desc = result.get("description", "unknown error")
        print(f"Telegram API error on chunk {i+1}: {desc}", file=sys.stderr)

        if "can't parse entities" in desc.lower():
            # Retry without parse_mode
            retry_payload = {k: v for k, v in payload.items() if k != "parse_mode"}
            ok2, r2 = _do_send(url, retry_payload)
            if ok2:
                print(f"  ⚠ Retried chunk {i+1} without parse_mode", file=sys.stderr)
            else:
                print(f"  ✗ Still failed: {r2}", file=sys.stderr)
        elif "message is too long" in desc.lower():
            print(f"  ✗ Chunk {i+1} still too long ({len(chunk)} chars), splitting further", file=sys.stderr)


def main():
    args = sys.argv[1:]

    parse_mode = "Markdown"
    silent = False
    use_stdin = False
    chat_id = DEFAULT_CHAT_ID
    file_path = None

    # Parse flags
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--parse-mode" and i + 1 < len(args):
            i += 1
            pm = args[i].lower()
            if pm in ("markdown", "html"):
                parse_mode = pm[0].upper() + pm[1:]  # "Markdown" or "HTML"
        elif a == "--silent":
            silent = True
        elif a == "--stdin":
            use_stdin = True
        elif a.startswith("--"):
            pass  # skip unknown
        elif not file_path:
            file_path = a
        elif chat_id == DEFAULT_CHAT_ID:
            chat_id = a
        i += 1

    # Read text
    if use_stdin:
        text = sys.stdin.read().strip()
    elif file_path:
        try:
            with open(file_path) as f:
                text = f.read().strip()
        except FileNotFoundError:
            print(f"File not found: {file_path}", file=sys.stderr)
            sys.exit(1)
    else:
        print("Usage: telegram-send.py [--stdin] <file_path> [chat_id] [--parse-mode markdown|html] [--silent]", file=sys.stderr)
        sys.exit(1)

    if not text:
        print("Empty message, nothing to send", file=sys.stderr)
        sys.exit(0)

    token = get_bot_token()
    send_telegram(token, chat_id, text, parse_mode, silent)


if __name__ == "__main__":
    main()
