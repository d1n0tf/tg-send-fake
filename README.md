# tg-send-fake

Telegram bot for creating and sending crypto checks with generated fallback images.

## Requirements

- Python `3.13+`
- PostgreSQL
- A Telegram bot token from `@BotFather`

## Installation

```bash
git clone https://github.com/d1n0tf/tg-send-fake.git
cd tg-send-fake
python -m venv .venv
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -e .
```

## Configuration

Copy `.env_example` to `.env` and fill in the values:

```bash
TOKEN=1234567890:XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
DATABASE_URL=postgres://user:password@127.0.0.1:5432/tgsendfake
OWNER_TELEGRAM_IDS=[123123123, 456456456]
ADMIN_TELEGRAM_IDS=[123123123, 456456456]
```

Notes:

- `OWNER_TELEGRAM_IDS` are the bot owners.
- `ADMIN_TELEGRAM_IDS` can use admin-only commands such as `/addcoins`.
- The bot expects a working PostgreSQL database before startup.

## BotFather Setup

The bot uses inline mode and replaces selected inline checks with photo messages.

In `@BotFather`:

1. Enable inline mode with `/setinline`.
2. Enable inline feedback with `/setinlinefeedback`.
3. Set inline feedback to `100%` so `chosen_inline_result` is delivered for every inline send.

Without inline feedback, inline photo replacement will not work reliably.

## Run

```bash
python main.py
```

## Notes

- If a check has no custom image, the bot generates one automatically from assets in `src/core/currency_images`.
- Inline results are shown as text in the picker, then converted into photo checks after selection.
- The generated image uses the currency-specific background/icon when available and falls back to the default assets otherwise.

## License

This project is proprietary and not open source. See [LICENSE](./LICENSE).
