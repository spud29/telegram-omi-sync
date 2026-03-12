#!/usr/bin/env python3
"""
Telegram -> Omi Conversation Sync

Pulls messages from specific Telegram contacts and pushes them
to Omi as conversation entries via the Developer API.
"""

import argparse
import asyncio
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import time

import requests
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.tl.types import User

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

CONTACTS = [c.strip() for c in os.environ.get("TELEGRAM_CONTACTS", "").split(",") if c.strip()]

OMI_ENDPOINT = "https://api.omi.me/v1/dev/user/conversations/from-segments"
MAX_SEGMENTS = 500
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# Telegram helpers
# ---------------------------------------------------------------------------


async def get_client() -> TelegramClient:
    """Create and start the Telethon client. On first run this will prompt
    interactively for the phone code / 2FA password, then save a session file
    so all future runs are fully automated."""

    session_path = os.path.join(SCRIPT_DIR, "telegram_session")
    client = TelegramClient(
        session_path,
        int(os.environ["TELEGRAM_API_ID"]),
        os.environ["TELEGRAM_API_HASH"],
    )
    await client.start(phone=os.environ["TELEGRAM_PHONE"])
    print("[telegram] Logged in successfully.")
    return client


async def resolve_contacts(client: TelegramClient) -> dict[str, User]:
    """Walk the user's contact/dialog list and match by display name.
    Returns {display_name: entity} for every matched contact."""

    matched: dict[str, User] = {}
    targets = {n.lower(): n for n in CONTACTS}

    async for dialog in client.iter_dialogs():
        if not isinstance(dialog.entity, User):
            continue
        name = dialog.name.strip()
        key = name.lower()
        if key in targets:
            matched[targets[key]] = dialog.entity
            print(f"[telegram] Resolved '{targets[key]}' -> user id {dialog.entity.id}")
            if len(matched) == len(CONTACTS):
                break

    missing = set(CONTACTS) - set(matched.keys())
    if missing:
        print(f"[warning] Could not find dialogs for: {missing}")

    return matched


async def fetch_messages(
    client: TelegramClient, entity: User, after: datetime, before: datetime
) -> list[dict]:
    """Fetch messages from a 1-on-1 chat within the given UTC window.
    Returns a list of dicts sorted oldest-first with keys:
      text, from_me, date (datetime UTC)
    """

    me = await client.get_me()
    messages = []

    async for msg in client.iter_messages(
        entity, offset_date=before, reverse=False
    ):
        if msg.date.replace(tzinfo=timezone.utc) < after:
            break
        if not msg.text:
            continue
        messages.append(
            {
                "text": msg.text,
                "from_me": msg.sender_id == me.id,
                "date": msg.date.replace(tzinfo=timezone.utc),
            }
        )

    # oldest first
    messages.sort(key=lambda m: m["date"])
    return messages


# ---------------------------------------------------------------------------
# Omi helpers
# ---------------------------------------------------------------------------


def messages_to_segments(messages: list[dict], contact_name: str) -> list[dict]:
    """Convert raw message dicts into Omi transcript segments.
    start/end are float seconds offset from the first message."""

    if not messages:
        return []

    origin = messages[0]["date"]
    segments = [
        {
            "text": f"[Telegram message thread with {contact_name}]",
            "speaker": "SPEAKER_00",
            "speaker_id": 0,
            "is_user": True,
            "start": 0.0,
            "end": 1.0,
        }
    ]
    for msg in messages:
        offset = (msg["date"] - origin).total_seconds() + 1.0
        segments.append(
            {
                "text": msg["text"],
                "speaker": "SPEAKER_00" if msg["from_me"] else "SPEAKER_01",
                "speaker_id": 0 if msg["from_me"] else 1,
                "is_user": msg["from_me"],
                "start": offset,
                "end": offset + 1.0,  # nominal 1-second duration per message
            }
        )
    return segments


def push_to_omi(
    contact_name: str,
    segments: list[dict],
    started_at: datetime,
    finished_at: datetime,
    part: int | None = None,
    total_parts: int | None = None,
) -> bool:
    """POST a single conversation to the Omi API. Returns True on success."""

    title = f"Telegram - {contact_name}"
    if part is not None and total_parts is not None and total_parts > 1:
        title = f"Telegram - {contact_name} - Part {part} of {total_parts}"

    payload = {
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "transcript_segments": segments,
        "source": "phone",
        "language": "en",
        "title": title,
    }

    headers = {
        "Authorization": f"Bearer {os.environ['OMI_API_KEY']}",
        "Content-Type": "application/json",
    }

    for attempt in range(1, 4):
        try:
            resp = requests.post(
                OMI_ENDPOINT,
                params={"uid": os.environ["OMI_USER_ID"]},
                json=payload,
                headers=headers,
                timeout=90,
            )
            if resp.ok:
                print(f"  [omi] Created conversation: {title} -> {resp.json()}")
                return True
            else:
                print(f"  [omi] FAILED ({resp.status_code}): {resp.text}")
                return False
        except requests.exceptions.Timeout:
            if attempt < 3:
                wait = 2 ** attempt
                print(f"  [omi] Timeout on attempt {attempt}, retrying in {wait}s...")
                time.sleep(wait)
            else:
                print(f"  [omi] Timeout after 3 attempts, skipping: {title}")
                return False


def sync_contact_day(
    contact_name: str, messages: list[dict]
) -> None:
    """Build segments, chunk if >500, and push to Omi."""

    if not messages:
        print(f"  [omi] No messages for {contact_name}, skipping.")
        return

    segments = messages_to_segments(messages, contact_name)
    started_at = messages[0]["date"]
    finished_at = messages[-1]["date"]

    total_parts = math.ceil(len(segments) / MAX_SEGMENTS)

    for i in range(total_parts):
        chunk = segments[i * MAX_SEGMENTS : (i + 1) * MAX_SEGMENTS]
        # Derive timestamps from the chunk's own offsets
        chunk_start = started_at + timedelta(seconds=chunk[0]["start"])
        chunk_end = started_at + timedelta(seconds=chunk[-1]["end"])
        push_to_omi(
            contact_name,
            chunk,
            chunk_start,
            chunk_end,
            part=i + 1,
            total_parts=total_parts,
        )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def run(backfill_days: int | None) -> None:
    client = await get_client()

    contacts = await resolve_contacts(client)
    if not contacts:
        print("[error] No contacts matched. Check TELEGRAM_CONTACTS in your .env file.")
        await client.disconnect()
        return

    now = datetime.now(timezone.utc)

    if backfill_days:
        # One conversation per contact per day
        for day_offset in range(backfill_days, 0, -1):
            day_start = (now - timedelta(days=day_offset)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            day_end = day_start + timedelta(days=1)
            date_str = day_start.strftime("%Y-%m-%d")
            print(f"\n=== Backfill: {date_str} ===")

            for name, entity in contacts.items():
                print(f"  Fetching {name}...")
                msgs = await fetch_messages(client, entity, day_start, day_end)
                print(f"  {len(msgs)} messages")
                sync_contact_day(f"{name} ({date_str})", msgs)
    else:
        # Normal mode: last 24 hours
        after = now - timedelta(hours=24)
        print(f"\nSync window: {after.isoformat()} -> {now.isoformat()}")

        for name, entity in contacts.items():
            print(f"\nFetching {name}...")
            msgs = await fetch_messages(client, entity, after, now)
            print(f"  {len(msgs)} messages")
            sync_contact_day(name, msgs)

    await client.disconnect()
    print("\nDone.")


def main() -> None:
    load_dotenv(os.path.join(SCRIPT_DIR, ".env"))

    # Validate required env vars
    required = ["TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_PHONE", "TELEGRAM_CONTACTS", "OMI_API_KEY", "OMI_USER_ID"]
    missing = [v for v in required if not os.environ.get(v)]
    if missing:
        print(f"[error] Missing environment variables: {missing}")
        print("Copy .env.example to .env and fill in your credentials.")
        sys.exit(1)

    parser = argparse.ArgumentParser(description="Sync Telegram chats to Omi")
    parser.add_argument(
        "--backfill",
        type=int,
        metavar="DAYS",
        help="Pull the last N days instead of 24 hours (one conversation per contact per day)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch messages but don't push to Omi (useful for testing Telegram auth)",
    )
    args = parser.parse_args()

    if args.dry_run:
        # Monkey-patch push_to_omi to just print
        global push_to_omi
        _orig = push_to_omi

        def dry_push(contact_name, segments, started_at, finished_at, part=None, total_parts=None):
            title = contact_name
            if part and total_parts and total_parts > 1:
                title = f"{contact_name} - Part {part} of {total_parts}"
            print(f"  [dry-run] Would create: {title} ({len(segments)} segments)")
            return True

        push_to_omi = dry_push

    asyncio.run(run(args.backfill))


if __name__ == "__main__":
    main()
