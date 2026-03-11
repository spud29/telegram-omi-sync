# telegram-omi-sync

Pulls the last 24 hours of Telegram messages from specific contacts and creates Omi conversation entries via the Developer API. Runs nightly via Windows Task Scheduler.

## Setup

### 1. Install dependencies

```
cd telegram-omi-sync
pip install -r requirements.txt
```

### 2. Get Telegram API credentials

1. Go to https://my.telegram.org/apps
2. Log in with your phone number
3. Create an application (any name/platform is fine)
4. Note the **API ID** and **API Hash**

### 3. Get Omi API key

1. Open the Omi app -> Settings -> Developer -> API Keys
2. Create a new key

### 4. Configure .env

```
copy .env.example .env
```

Fill in all four values in `.env`.

### 5. First run (interactive login)

The first run requires you to enter an SMS code from Telegram:

```
python sync.py --dry-run
```

This will:
- Prompt for the Telegram verification code sent to your phone
- Save a `telegram_session.session` file so future runs are automatic
- Fetch messages but NOT push to Omi (dry run)

### 6. Test a real sync

```
python sync.py
```

### 7. Schedule nightly runs

Open an **Administrator PowerShell** and run:

```powershell
.\setup_task.ps1
```

This registers a Task Scheduler job that runs at 11:55 PM daily.

## Usage

```
# Normal mode: sync last 24 hours
python sync.py

# Backfill mode: sync the last 30 days (one conversation per contact per day)
python sync.py --backfill 30

# Dry run: fetch messages but don't push to Omi
python sync.py --dry-run

# Combine: dry-run backfill
python sync.py --backfill 7 --dry-run
```

## Contacts

Edit the `CONTACTS` list at the top of `sync.py` to change which Telegram contacts are synced. Names must match the display name shown in your Telegram dialog list.

## Chunking

The Omi API allows a max of 500 transcript segments per request. If a conversation exceeds this, the script automatically splits it into multiple parts with titles like "Contact Name - Part 1 of 2".

## Files

| File | Purpose |
|---|---|
| `sync.py` | Main sync script |
| `.env` | Credentials (gitignored) |
| `.env.example` | Credential template |
| `setup_task.ps1` | Task Scheduler registration |
| `telegram_session.session` | Telethon session (gitignored, created on first run) |
