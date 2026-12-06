# Homework Database Telegram Bot

Readme: **English** | [Русский](/README.rus.md)

Telegram bot for the SEST-1-25 and SEST-2-25 groups. Students choose their group and only see that group's homework. Data lives in SQLite; finished homework stays in the database and remains available through history.

## Features

**Student commands**

- `/today` – homework due today
- `/tmrw` – homework due tomorrow
- `/active` – choose a month with active homework
- `/active all` – all currently active homework
- `/history` – choose a month with past homework
- `/history 2026-04-11` – all past homework with that deadline
- `/history 2026-04-11 Math, Physics` – past homework only for the listed subjects

**Admin commands**

- `/share` – publish new homework (step-by-step: subject → description → optional photo → start date → deadline)
- `/edit` – edit existing homework (subject, description, photo, dates)
- `/delete` – delete homework
- `/cancel` – cancel the current multi-step operation
- `/notify` – notify users in the editor's assigned group
- `/add_sest1` – head admin: add a SEST-1-25 editor by Telegram ID
- `/del_sest1` – head admin: remove a SEST-1-25 editor by Telegram ID
- `/copy_db` – head admin: send the current `homework.db` file
- `/send_activity` – head admin: send `User activity.json`
- `/track_user ID-or-username` – head admin: forward that user's future activity to the main admin
- `/untrack_user ID-or-username-or-all` – head admin: stop forwarding activity

Head admins configured through `ADMIN_IDS` publish and notify SEST-2-25 by default. SEST-1-25 editor IDs are stored in `editors.json`; they can only publish, edit, delete, and notify within SEST-1-25. For `/edit` and `/delete`, a head admin can choose either group.

Example student query:

```
/history 2026-04-11 Math, Physics

Math
From: 01.04.2026
Until: 11.04.2026

Solve problems 1–15.
```

After `/share` the bot asks for subject, description (text or photo with caption), optional photo, start date, and deadline. Dates can be entered as `2026-11-03` or with time as `2026-11-07 23:59`. If time is omitted for the deadline, it defaults to 23:59.

## Tech Stack

- **Python**
- **pyTelegramBotAPI** (TeleBot)
- **SQLite** (single table `homework`)
- **python-dotenv**
- **tzdata** / `zoneinfo` (timezone support, default `Asia/Bishkek`)
- **pytest**

## Getting Started

1. Clone the repository:

   ```
   git clone https://github.com/aidartheklutz/homework-database-tgbot.git
   cd homework-database-tgbot
   ```

2. Create and activate a virtual environment:

   ```
   python -m venv .venv
   source .venv/bin/activate # Linux/macOS

   # or .venv\Scripts\activate on Windows

   ```

3. Install dependencies:

   ```
   pip install -r requirements.txt
   ```

4. Copy the example environment file and fill in the values:

   ```
   cp .env.example .env
   ```

   ```
   BOT_TOKEN=your_telegram_bot_token
   ADMIN_IDS=123456789,987654321
   MAIN_ADMIN_ID=123456789
   DATABASE_PATH=homework.db
   EDITORS_PATH=editors.json
   ACTIVITY_PATH=User activity.json
   TRACKED_USERS_PATH=tracked_users.json
   TIMEZONE=Asia/Bishkek
   ```

5. Run the bot:
   ```
   python main.py
   ```

`homework.db` is created automatically next to the entry point. Existing homework is migrated to SEST-2-25, while existing users are asked to choose a group. Status (active / past) is computed from `start_at` and `deadline` in the configured timezone. Neither `.env` nor the runtime `editors.json` should be committed; both are listed in `.gitignore`.

`User activity.json` stores each user's Telegram ID, latest username, and received-message count. `tracked_users.json` stores the private tracking selection. `MAIN_ADMIN_ID` must also be present in `ADMIN_IDS`; when omitted, the first ID in `ADMIN_IDS` is used. These files are separate from SQLite, so activity collection does not change the homework database schema.

## Deployment

On a server set the same environment variables, ensure persistent storage for the SQLite file, and keep the process running with systemd, Docker, or another process manager. The MVP uses long polling, so only one bot instance should run against a single database.

## Tests

```
pytest
```

## Clearing test data

For development there is a helper that wipes all homework records from the database configured in `.env` (it is **not** a Telegram command):

```
python -c "from bot.utils.development import clear_current_database; print(clear_current_database())"
```
