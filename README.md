# Burn Note Bot — tao.app subnet names on Telegram

Sends you the list of all Bittensor subnet names from [tao.app](https://tao.app) when you message your bot.

## Setup

### 1. Create a Telegram bot

1. Open Telegram and chat with [@BotFather](https://t.me/BotFather).
2. Send `/newbot` and follow the prompts.
3. Copy the **bot token** (looks like `123456789:ABC...`).

### 2. Get your Telegram user ID

1. Chat with [@userinfobot](https://t.me/userinfobot) and copy your numeric **Id**.
2. You will put this in `.env` so only you can use the bot.

### 3. Install and configure

```powershell
cd d:\Work\Burn_Note_Bot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env`:

```env
TELEGRAM_BOT_TOKEN=your_token_from_botfather
TELEGRAM_ALLOWED_USER_IDS=your_numeric_user_id
```

### 4. Run the bot

```powershell
python bot.py
```

Keep this terminal open while you use the bot.

### 5. Use it in Telegram

1. Open your bot in Telegram (link from BotFather).
2. Press **Start** or send `/start`.
3. Send `/subnets` for names, or `/incentives` for max incentive on each subnet.

### Automatic incentive alerts (background)

While `python bot.py` is running, the bot checks max incentive for **all subnets** on a loop (default: wait **2 minutes** after each full scan, then scan again).

When a subnet’s max incentive was **1.0** and drops **below 1.0**, you receive a Telegram message with the subnet name and new value.

Configure in `.env`:

```env
INCENTIVE_MONITOR_ENABLED=true
INCENTIVE_MONITOR_INTERVAL_SEC=120
TELEGRAM_ALLOWED_USER_IDS=your_user_id
```

Note: each full scan takes ~2 minutes because of Taostats rate limits, so the time between scans is roughly **scan time + 2 minutes**.

## Commands

| Command    | Description                          |
|-----------|--------------------------------------|
| `/start`  | Help and your user id                |
| `/whoami` | Show your Telegram user id           |
| `/subnets` | List all subnet names |
| `/incentives` | Max incentive per subnet (manual, on demand) |
| *(background)* | Alert when max incentive drops from 1.0 → below 1.0 |

## API key for subnet data (required)

tao.app’s API now returns **401 Unauthorized** without a key. Add a **Taostats** key (free, recommended):

1. Open [taostats.io/pro](https://taostats.io/pro/)
2. Sign in → **Create API key**
3. Add to `.env`:

```env
TAOSTATS_API_KEY=your_key_here
```

4. Restart the bot: `python bot.py`

**Alternative:** if you have a tao.app API key, use `TAO_APP_API_KEY` instead ([api.tao.app/docs](https://api.tao.app/docs)).

## Run in the background (optional)

On Windows you can use Task Scheduler, or run in a separate terminal with `pythonw bot.py`. For a server, use `systemd`, Docker, or a process manager.

## Build a Windows `.exe` (for other users)

On your dev PC, in PowerShell:

```powershell
cd d:\Work\Burn_Note_Bot
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\build_exe.ps1
```

Output: `dist\BurnNoteBot-release\` containing `BurnNoteBot.exe` and `env.example.txt`.

Zip that folder and give it to users. Each user copies `env.example.txt` → `.env`, fills in their keys, and runs `BurnNoteBot.exe` (keep the console window open).

See `USER_GUIDE.txt` for end-user steps.

**Many users on one bot:** set `TELEGRAM_ALLOWED_USER_IDS=111,222,333` (comma-separated).

**Do not** include your real `.env` in the zip.

## Security

- Never commit `.env` or share your bot token.
- Never ship `.env` inside the release zip.
- Always set `TELEGRAM_ALLOWED_USER_IDS` so strangers cannot trigger your bot.
