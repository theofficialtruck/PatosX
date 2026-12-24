# PatosX

PatosX is a multipurpose Discord bot built for moderation, economy gameplay, AI-powered interactions (DuckGPT), and fun/utility commands.
[![CI](https://github.com/theofficialtruck/PatosX/actions/workflows/ci.yml/badge.svg)](https://github.com/theofficialtruck/PatosX/actions/workflows/ci.yml)

## Features

- Moderation tools for keeping servers organized and safe.
- Economy + game-style commands (shop, drops, fishing/mining-style activities, etc.).
- AI-powered chat (DuckGPT) via a self-hosted AI model, with Google Gemini as the fallback option (and OpenRouter).
- Fun and utility commands for everyday server use.

## Installation

### Prerequisites

- Python 3.12+
- A Discord application + bot token
- MongoDB (local or Atlas)

### Setup

1. Clone the repository.
2. Create a virtual environment.
3. Install dependencies from `requirements.txt`.
4. Copy `.env.example` to `.env` and fill in your secrets.
5. Run the bot.

Example of setup steps (macOS/Linux/WSL):

```bash
git clone https://github.com/theofficialtruck/PatosX
cd PatosX
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python main.py
```

Example of setup steps (Windows PowerShell):

```powershell
git clone https://github.com/theofficialtruck/PatosX
cd PatosX
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python main.py
```

## Configuration

PatosX uses environment variables stored in a local `.env` file. They are loaded and validated by
`core/config.py` the moment it is imported, so `python main.py` fails fast if a required value is
missing. View `.env.example` for a full list of available options.

Required:

```env
DISCORD_TOKEN=
MONGO_URI=
GIPHY_API_KEY=
OPENROUTER_API_KEY=
```

Common optional values:

```env
AUTHORIZED_USER_IDS=123456789012345678,234567890123456789
BOT_ADMIN_NAME=YourNameHere
BEG_DONORS=user1,user2
QUOTE_API_KEY=
```

DuckGPT's AI settings (`LOCAL_AI_*` and `GEMINI_API_KEYS`) are explained in
[DuckGPT AI backends](#duckgpt-ai-backends) below.

NEVER commit your real `.env` file.

### DuckGPT AI backends

DuckGPT (the bot's @mention chat) answers with a **self-hosted AI model running on the same server as
the bot**, and uses **Google Gemini as a fallback option** for when that model isn't available.

For every message DuckGPT:

1. Sends the prompt to the local model's HTTP endpoint (`LOCAL_AI_URL`).
2. Uses the model's `answer` if it replies in time.
3. Otherwise (the model is turned off, not running, slower than `LOCAL_AI_TIMEOUT_SECONDS`, returns an
   HTTP error or no `answer`), sends the **same prompt** to Gemini, rotating through `GEMINI_API_KEYS`.
   After a local failure DuckGPT goes straight to Gemini for 60 seconds before trying the local model
   again, so a model that is down doesn't slow every reply.

Both backends get exactly the same text: DuckGPT's system prompt (its personality, the no-pings rule
and the display name of the person it's talking to), then the recent conversation as `User:` /
`PatosX:` lines, ending with `PatosX:` so the model writes exactly one reply. If a model writes extra
turns anyway (for example `... User: can you help me? PatosX: sure`), everything from the first
invented turn on is cut off before the reply is sent.

Every message is answered by the model; there are no canned replies. The duck only talks about its
owner when someone asks directly ("am I your owner?", "who made you?", "who's your creator?"). In that
case the model is told the verified answer for that one message: whoever is in `AUTHORIZED_USER_IDS`
is confirmed as the owner, and anyone else, including someone who sets their name to look like the
owner, is told who the real owner is. Requests for the duck to do someone's work ("do my homework",
"write me an essay", "draw me a duck") are declined and logged, but ordinary phrases like "make it" or
"can you code?" are not flagged. These patterns are in `cogs/duckgpt.py`.

Once someone is clearly chatting, the duck keeps the conversation going: from their third message within
5 minutes, it ends replies with a question or something else that invites them to say more. A single
"hi" or a one-off question doesn't trigger this, and it stops after 5 quiet minutes. Change it with
`ENGAGE_AFTER_MESSAGES` and `ENGAGE_WINDOW_SECONDS` in `cogs/duckgpt.py`.

Math is never left to the model, since language models guess digits instead of calculating. When a
message asks for math, the bot calculates it itself (`core/mathHelperFuncs.py`) and gives the model the
exact result. If the reply still has a wrong number, it is replaced with the calculated answer.
Numbers can be digits or words ("45,353", "two thousand and five"), and it understands:

- arithmetic: `+ - × ÷ %`, "times", "divided by", "mod", powers ("^", "squared", "to the power of",
  "to the 10th"), brackets, and fractions of a number ("half of 50", "two thirds of 90", "double 21")
- math said in words, including reversed order: "2342 taken away from 25347", "subtract 7 from 50",
  "5 less than 20", "add 5 to 20", "multiply 6 by 7", "how many times does 7 go into 56",
  "12 apples split between 4 friends", "the difference between 50 and 80", "the remainder when 17 is
  divided by 5", "the square of 12", "the reciprocal of 4"
- square, cube and nth roots (also `√` `∛`), factorials (`5!`), absolute value, rounding
  ("round 3.14159 to 2 decimal places", "to the nearest hundred"), log / ln / log base n, and
  sin / cos / tan in degrees
- lists: average, median, sum, product, largest, smallest, GCD and LCM ("lcm of 4, 6 and 10")
- percentages: "10% of 100", "25 is what percent of 200", "increase 50 by 10%", "80 minus 20%",
  "20% off $80", "a 15% tip on 60", "percent change from 50 to 75"
- yes/no questions and comparisons: "is 97 prime", "is 12 even", "is 91 divisible by 7",
  "is 5 bigger than 3", "which is bigger, 7 or 9"
- unit conversions for length, weight, volume, time, speed and temperature ("5 km to miles",
  "100 f in c", "how many seconds in a day")

The calculator only accepts numbers, operators and its own list of functions, and never uses `eval`.
It refuses huge powers, factorials and results. Math is only picked up when a message asks for a result
("what is…", "how many…", "is 97 prime", "convert…") or is nothing but the math, so dates, phone
numbers, scores and percentages mentioned in normal chat are left alone. If a message clearly asks for
math that the calculator can't read, the model is told not to guess a number and to ask the person to
write it with symbols instead.

DuckGPT is built to keep the model from making things up. The prompt tells it to say only what it's
confident is true; never to invent facts, numbers, dates, names, quotes, links, statistics, memories,
games or plans; to refer only to what's really in the conversation; and to admit when it doesn't know.
Replies that steer to a made-up topic ("let's switch gears and talk about your favorite movie") are
asked for again and dropped if they come back. Only the most recent 12 messages from the last 10 minutes
are remembered, so old mistakes fade out instead of being built on.

**Memory.** DuckGPT has two kinds of memory, both kept per person and server:

- *Immediate memory* is the conversation itself. Every message is stamped with the time it was sent and
  only messages from the last 10 minutes (`IMMEDIATE_MEMORY_SECONDS`) reach the model, so once the
  conversation has moved on the duck doesn't bring an old topic back up. Quiet conversations are swept
  from memory and MongoDB (`duck_conversations`) every 10 minutes.
- *Long term memory* only holds what someone clearly asks the duck to remember: what to call them
  ("call me Bob", "my name is Bob", "I go by Bob") and facts about themselves in their own words
  ("remember that my birthday is in May", "don't forget I play the trumpet"). It is stored in the
  `duck_memories` collection, keyed by user ID (the display name is saved alongside for reference, but a
  member who copies someone's display name can't see their memories). Each saved item is forgotten about
  6 months after it was saved (`LONG_TERM_MEMORY_DAYS`), at most 15 facts are kept per person, and the
  duck is told to bring them up only when they matter for what's being said. Personal info (emails,
  phone numbers, addresses, passwords, links) and anything that isn't family friendly is never saved;
  the duck kindly says no instead. People can ask the duck to forget ("forget my nickname", "forget that
  I like cats", "forget everything about me"). What counts as a request is decided with fixed patterns in
  `core/duckMemoryHelperFuncs.py`, never by the model.

**Never stuck on one reply.** Small models like to copy a reply that is already in the conversation,
and every stored copy makes the next one more likely, until the duck answers everything with the same
few sentences. A reply that repeats (or nearly repeats) one of the duck's recent replies is asked for
again without the earlier conversation, a repeat is never stored, and if the model still repeats itself
that person's immediate memory starts over. Fixed fallback lines ("slipped on a banana peel") are never
stored either, and the duck's own @mention is stripped from the message, so a bare ping reaches the
model as "Quack!" rather than "@PatosX". If you run your own model, make sure its context window fits the
whole prompt: a server that silently cuts off the end of a long prompt never sees the newest message.

**Talking like a friend.** When someone asks what the duck thinks ("your thoughts on AI?", "do you like
rain?", "idk, you tell me"), it's told to give its own opinion, and a reply that dodges ("I don't know much
about that") or throws the question back ("what do you think?") is asked for again. A reply that brings up
something they never mentioned (their favourite something, "your game", their plans) is asked for again
too. The follow-up question that keeps a chat going is skipped right after the duck already asked one and
when they just asked the duck something, and a short opener the duck just used ("Oh really?") is dropped
so replies don't all start the same way.
When someone asks to change the subject ("no more stories", "stop talking about math", "tell me about
something else"), the conversation so far is cleared so the model can't drag the old topic back in, the
duck is told to switch right away, and a reply that still mentions the dropped topic is asked for again.
A message that is just a greeting ("hi", "whats good") after 3 quiet minutes starts a new conversation.
If the model mixes up who's who and calls the person by the duck's own name ("That's great, PatosX!"),
the name is removed, and a generic last question like "What do you think about that?" or "Anything
else?" is dropped. Asked for a joke, a quote, a fun fact or a short story, the duck just gives one.

**Family friendly.** The system prompt has the server's rules: no swearing, NSFW content, bullying,
self-promo, impersonation, sharing personal info, piracy, cheats or anything illegal, no dodging
punishments, no romance, politics or dangerous stuff, and the duck isn't staff and never claims staff
powers. It never encourages breaking the rules and kindly says no when asked to. A reply with swearing
or other unsuitable words is asked for again, and those sentences are dropped if they come back.

When the duck doesn't know something, it says so the way a person would ("honestly, no idea, but…")
instead of "I'm sorry, I don't have any specific knowledge…", and it doesn't jump to an unrelated topic.
If a reply still contains a stock chatbot line like that or "as an AI", DuckGPT asks the model once
more, and drops those sentences if they come back.

Names in replies are always plain text. If the model writes `@someone`, the `@` is dropped so it reads
as a name instead of a broken ping, and the owner's name is always spelled exactly as `BOT_ADMIN_NAME`.
Replies are also sent with every mention disabled, so DuckGPT can never ping anyone. DuckGPT remembers the recent
conversation per person and server, dropping the oldest messages once it gets long. The personality
lives in `SYSTEM_PROMPT` in `cogs/duckgpt.py`, so edit that to change how the duck talks.

DuckGPT never sends a one word answer. Every reply must be at least one full sentence: at least 3
words, ending with `.`, `!`, `?` or `…`. The system prompt asks for this, and if a reply is still too
short (for example just `19481`), DuckGPT asks once more with a reminder. If that reply is also too
short, it is turned into a sentence ("My answer is 19481, quack!"). The rule lives in
`is_full_sentence` / `MIN_REPLY_WORDS` in `cogs/duckgpt.py` if you want to change it.

```env
# Use the local model (default true). false = Gemini only.
LOCAL_AI_ENABLED=true
# Full URL of the endpoint (default http://localhost:8000/chat)
LOCAL_AI_URL=http://localhost:8000/chat
# Seconds to wait for the local model before falling back to Gemini (default 30)
LOCAL_AI_TIMEOUT_SECONDS=30
# Fallback option. Optional while the local model is on (without it there is no fallback),
# required when LOCAL_AI_ENABLED=false.
GEMINI_API_KEYS=key1,key2
```

**The local endpoint's API.** DuckGPT works with any server that accepts a JSON `POST` with the prompt
and replies with JSON containing the reply in `answer`. Other fields are ignored.

```http
POST http://localhost:8000/chat
Content-Type: application/json

{"prompt": "What is 847 * 23?"}
```

```json
{"answer": "...", "ms": 1234, "model": "chatbot-fast", "source": "llm"}
```

You can check that your endpoint works before starting the bot:

```bash
curl -X POST http://localhost:8000/chat -H "Content-Type: application/json" -d '{"prompt": "What is 847 * 23?"}'
```

**Using your own server or model:**

- *Different host, port or path* (another machine, a container, port 11434, `/v1/ask`, ...): change only
  `LOCAL_AI_URL` in `.env`.
- *A different request or response shape*: edit `local_ai_generate` in `cogs/duckgpt.py`. The request
  body (`json={"prompt": prompt}`) and the `data.get("answer")` lookup are the only two places that
  depend on the API, and the comments there mark them.
- *No local model at all*: set `LOCAL_AI_ENABLED=false` and provide `GEMINI_API_KEYS`.
- *No Gemini fallback*: leave `GEMINI_API_KEYS` empty. If the local model is unavailable DuckGPT then
  replies with its "slipped on a banana peel" message instead.

On startup the bot logs which backends it will use, and each fallback is logged with
`[DuckGPT Local AI]` and the reason.

## Project structure

```text
main.py                     Bootstrap only: builds the Bot, wires global hooks, loads cogs/, runs
core/                       Shared services. No Discord commands live here.
  config.py                 .env loading/validation + every game/economy constant
  state.py                  Mongo client, all *_col collections, aiohttp session, executor, runtime dicts
  permsHelperFuncs.py       staff/permission checks, blacklist & maintenance barriers, global bot checks
  economyHelperFuncs.py     wallet/bank/inventory helpers, amount & duration parsing, monthly rewards
  xpHelperFuncs.py          xp_earn decorator, on_command_completion body, badge definitions/awarding
  mathHelperFuncs.py        DuckGPT's exact math: finds the math in a message and calculates it safely
  duckMemoryHelperFuncs.py  DuckGPT's long term memory requests ("remember that...", "call me ...", "forget ...")
  christmas.py              Seasonal Christmas theme, easy to switch off or remove (see below)
  errors.py                 error unwrapping, global error-handler bodies, send_hybrid_error/is_prefix
cogs/                       One file per feature domain (see the table below)
  _base_cog.py              Copy-paste template for a new cog; skipped by the loader
data/
  duckquiz_questions.py     Quiz question bank
  duckfacts.txt             Duck facts data file
  qotd_questions.py         Built in questions for the question of the day
tests/                      Pytest test suite (conftest.py holds the bot + per-cog fixtures)
.github/workflows/          GitHub Actions workflows (CI)
.env.example                Example environment template
requirements.txt            Python dependencies
ruff.toml                   Ruff configuration
pytest.ini                  Pytest configuration
start.sh                    Pulls latest from GitHub and restarts the systemd service
healthcheck.sh              Watchdog: detects crashes/hangs and restarts the service
claude_diagnose.sh          Investigates watchdog incidents and proposes fixes
LICENSE.md                  GNU AGPL-3.0 license text
CLA.md                      Contributor License Agreement
```

## Architecture

The bot is split into a thin bootstrap (`main.py`), a set of shared service modules (`core/`)
and one discord.py Cog per feature domain (`cogs/`). The guiding rules are: flat over clever
(no sub-packages, no plugin registry), imports flow in one direction only, and a cog is a
feature domain rather than a file-size bucket.

### `main.py`

`main.py` does nothing feature-specific. Top to bottom it:

1. Stubs `audioop` into `sys.modules` before importing discord (removed in Python 3.13).
2. Imports `core` (`core/config.py` loads `.env` and validates the required variables on import).
3. Defines `get_prefix` (per-guild prefix from `state.settings_col`, `?` by default) and builds the
   `Bot` with all intents, `help_command=None` (the Info cog provides `help`) and the usual
   `AllowedMentions`.
4. Registers the global hooks that are defined as plain functions in `core/`:
   `bot.add_check(...)` for `global_lock_check`, `ensure_guild_context` and `check_disabled`, and
   `bot.add_listener(xp.on_command_completion)`. They are never decorated inside `core/`, so those
   modules import and test without a real `Bot`.
5. Owns the **only** `on_message` that calls `bot.process_commands`. Cogs add their own
   `on_message` listeners purely for side effects; discord.py delivers the message to all of them.
6. Handles bot-level `on_ready` work (presence, opening the shared aiohttp session via
   `state.http_session()`, slash command sync),
   delegates `on_command_error` / `on_app_command_error` to `core.errors`, and closes the session
   on `on_close`.
7. `load_all_cogs()` loads every `cogs/*.py` as an extension (files starting with `_` are
   skipped); one cog failing to load is logged and does not stop the others.
8. `main()` runs `async with bot:` so `bot.close()` always runs. Closing the bot unloads every
   extension, which calls each cog's `cog_unload()` and cancels the loops that cog owns - there is
   no hardcoded list of task loops to keep in sync any more. The `finally` block then closes the
   aiohttp session.

### `core/`

| Module | Owns |
|---|---|
| `config.py` | `.env` loading with the pytest bypass (missing required vars raise `ValueError` normally but are filled with `""` under pytest), `TOKEN`/`MONGO_URI`/API keys, `AUTHORIZED_USER_IDS`, `BOT_ADMIN_NAME`, `BEG_DONORS`, `DEBUG_COMMANDS`, catch tables, riddles, tool durabilities, quiz settings, the help-section command sets (`STAFF_HELP_COMMANDS` etc.), monthly goal definitions, boost message types. |
| `state.py` | The single source of truth for mutable shared state: Mongo client/`db`, all 40 `*_col` collections (with the `_Dummy*` stubs used when no `MONGO_URI` is available), the aiohttp `session` (starts `None`), the `ThreadPoolExecutor`, `bot_locks`, `recent_errors`, and the invite cache + fetch queue. |
| `permsHelperFuncs.py` | `staff_only`, `staffperm`/`check_staff_perm`, `is_staff_user`, `is_blacklisted`, `blacklist_barrier`, maintenance mode checks, the three global checks (`check_disabled` resolves command categories via `command_category`), `check_channel`, `check_target_permission`, `has_staff_role`, `log_action` (posts to the `log_channel` saved by `.configure`; accepts `ctx=None` plus `guild=` for automated actions such as mute expiry). |
| `economyHelperFuncs.py` | `get_user`, inventory/tool/consumable normalisation, `get_balance`/`add_balance`/`subtract_balance`, `parse_amount`/`parse_time`/`add_suffix`, investment math, and the monthly-rewards helpers (`get_monthly_rewards_doc`, `increment_monthly_goal`, `check_and_award_monthly_rewards`). |
| `xpHelperFuncs.py` | The `xp_earn` decorator (works on plain functions and on Cog methods), `on_command_completion`, `BADGES`, badge role management and `check_and_award_badges`. |
| `duckMemoryHelperFuncs.py` | DuckGPT's long term memory: `parse_memory_request` spots "remember that ...", "call me ...", "forget ..." requests, `is_private_info` / `is_unsuitable` keep personal info and non family friendly words out of the duck's memory and replies. Pure functions, no Discord or database access. |
| `mathHelperFuncs.py` | DuckGPT's exact math: `find_math` (arithmetic, word numbers, roots, logs, trig, lists, percentages, yes/no number questions, unit conversions), `math_note` for the prompt and `correct_math` to replace wrong answers. Pure functions, no Discord or database access. |
| `errors.py` | `unwrap_command_error`, `is_discord_service_unavailable_error`, command-syntax / did-you-mean helpers, `handle_command_error` / `handle_app_command_error` (the old global handler bodies, taking `bot` as a parameter), `send_hybrid_error`, `is_prefix`. |
| `christmas.py` | The whole Christmas theme: greetings, the +30% coins and DuckGPT's festive mood. Imports nothing from `core/`. See [Christmas theme](#christmas-theme). |

Import order inside `core/` is a strict DAG and is enforced by `tests/test_cog_loading.py`:

```text
config -> state -> permsHelperFuncs -> economyHelperFuncs -> xpHelperFuncs -> errors
```

`core/` never imports from `cogs/`. Monthly rewards live in `economyHelperFuncs` (not the XP
module) because `add_balance()` feeds the `coins_collected` goal and the graph only flows
`xp -> economy`.

### `cogs/`

Every cog is a `commands.Cog` subclass with `self.bot`, a module-level `async def setup(bot)`,
and (where it owns background loops) an `on_ready` listener that starts them once and a
`cog_unload()` that cancels them.

| Cog file (class) | Commands / responsibility |
|---|---|
| `guildcfg.py` (`GuildConfig`) | `configure`/`config`, `editconfig`, `viewconfig`, `resetconfig`, `setprefix`, `disable`/`enable`/`listdisabled` (a command name, an alias, or one of the categories in `core/config.py`'s `COMMAND_CATEGORIES`: `economy`, `moderation`, `duckgpt`, `general`; `enable`/`disable`/`listdisabled`/`override`/`help` can never be disabled), `maintenance`, `testwelcome`, `testboost`; `on_guild_join` (default prefix + badge roles), the welcome message and boost thank-you (`on_member_join`, boost system messages in `on_message`), badge roles on `on_ready`. |
| `staff_management.py` (`StaffManagement`) | `staff`, `unstaff`, `viewperms` (+ views/modal), `blacklist`, `whitelist`. |
| `vanity_invites.py` (`VanityInvites`) | `vanityroles`, `promoters`, `resetpromoters` (prefix only), `invitechannel`, `invites`, `removeinvites`, `inviteleaderboard`, `resetinvites`; the rate-limited invite fetch queue, invite cache loops, invite attribution on join/leave, and the vanity status polling loop (`on_presence_update`). |
| `moderation.py` (`Moderation`) | `kick`, `ban`, `unban`, `mute`, `unmute`, `warn`, `clearwarns`, `purge`, `slowmode`, `say`, `userinfo`, `performance`, `modview` (+ views/modals), `reactionrole` (+ raw reaction listeners); Muted role setup and mute re-application on `on_ready`/`on_member_join`, the mute-expiry and Muted-role permission loops. |
| `tickets.py` (`Tickets`) | The full ticket system: `ticketsetup`, `ticketpanel`, `ticketaddbutton`, `ticketremovebutton`, `ticketeditbutton`, `ticketdeletepanel`, `ticketlist`, `ticketclose`, `ticketforceclose`, `transcript`, `transcriptsearch`, `transcriptlist`, `ticketadduser`, `ticketremoveuser`, `ticketsync`, all panel views/modals, persistent panel views on `on_ready`, and the plain-text `confirm`/`cancel` close flow in `on_message`. |
| `giveaways_polls.py` (`GiveawaysPolls`) | `giveaway` (slash-only form: prize, winners, duration, optional required roles and `role\|bonus` bonus-entry roles), `reroll`, `draw`, `poll` (form for slash, step-by-step wizard for prefix), `roles`/`roleadd`/`roleremove`, `addmoney`/`removemoney`, `drop`; giveaway resumption after restarts, poll restore/close loop, drop expiry loop, reminder loop, persistent role-claim and drop-claim views. Running giveaways are tracked in `ACTIVE_GIVEAWAYS` so `draw` finishes one through its live view (cancelling the timer, removing the buttons, announcing once); winners are drawn ticket-weighted without replacement by `pick_winners`. |
| `economy.py` (`Economy`) | `balance`, `daily`, `beg`, `deposit`, `withdraw`, `give`, `sell`, `invest`, `investstatus`, `passive`, `leaderboard`, `badges`, `monthlyrewards`, `reseteconomy`. |
| `shop.py` (`Shop`) | `shop` (+ buy/refund dropdowns), `additem`, `edititem`, `delitem`, `buy`, `use`, `inventory`; seeds the default shop items on `on_ready`. |
| `jobs_gathering.py` (`JobsGathering`) | `choosejob`, `work`, `jobstatus`, `fish`, `swim`, `hunt`, `mine`, `dig`, `bugcatch`, `crime`, `attack`/`rob`/`steal`. |
| `games_gambling.py` (`GamesGambling`) | `coinflip`, `duckroll`, `lottery`, `doorgame`, `mines`, `ducktowers`, `riddle`, `duckquiz` (+ all game views). |
| `fun.py` (`Fun`) | `slap`, `duckfact`, `duck`, `quote`, `afk`, `quackcount`, `quacktop`; AFK detection/removal and quack counting in `on_message`. |
| `duckgpt.py` (`DuckGPT`) | Local AI model calls with Gemini fallback (client rotation and generation), the @mention trigger in `on_message`, immediate and long term memory, the memory cleanup loops (every 10 minutes and daily). |
| `qotd.py` (`Qotd`) | `qotd` (staff with the config permission): the first use walks through the setup (channel, time and timezone, how often, role to ping, threads), later uses show the settings with buttons to change them and when the next question goes out; the 30 second scheduler loop that posts the questions. |
| `stickynotes.py` (`StickyNotes`) | `stickynote`, `unstickynote`, repost-on-new-message, initial repost on `on_ready`, the repost-if-deleted loop. |
| `info.py` (`Info`) | `serverinfo`, `tutorial`, `help`. |
| `admin.py` (`Admin`) | `stop`, `override`, `onetime`, `restore`, `disableonetime`, `debug`; one-time channel enforcement in `on_message` (no public announcement in the channel: each used one time message is logged to the log channel instead); the watchdog `write_heartbeat` loop. |

### Shared-state rules

- All mutable shared state lives in `core/state.py`. No cog creates its own Mongo connection or
  `aiohttp.ClientSession`: HTTP calls go through `state.http_session()`, which returns the shared
  session (creating it lazily before `on_ready` or under tests) and must never be closed by callers.
- Shared state is always accessed **through the module**, never via a bare imported name:

  ```python
  from core import state

  ...
  await state.xp_col.find_one(...)  # never: from core.state import xp_col
  ```

  `state.session` starts as `None` and is only assigned in `on_ready`; a bare import would capture
  `None` forever. The test-suite also swaps collections with `monkeypatch.setattr(state, "xp_col",
  fake)`, which only works when callers resolve the attribute at call time. The same convention is
  used for the helper modules (`econ.get_user(...)`, `perms.check_channel(...)`,
  `xp.check_and_award_badges(...)`, `cfg.AUTHORIZED_USER_IDS`), so tests can patch them too.
- Cogs never import each other. The one cross-cog call (vanity role changes re-posting a sticky
  note) uses `self.bot.get_cog("StickyNotes")` at call time.
- Every event handler that used to be one big function is now fanned out per feature: the old
  `on_message` became six listeners (guild config, fun, admin, DuckGPT, sticky notes, tickets),
  `on_ready` became nine (plus the bot-level one in `main.py`), `on_member_join` became three.
  Each side-effect listener early-returns on bot authors, DMs, and boost system messages exactly
  where the original code did.
- Loops are started by the cog that owns them (from its once-guarded `on_ready`, matching where the
  old code started them) and cancelled in that cog's `cog_unload()`.

### Adding a new cog

Copy `cogs/_base_cog.py`, drop the leading underscore, rename the class, keep the module-level
`setup()`, and delete what you do not need. The loader picks it up automatically on the next
start. Register a test fixture for it in `tests/conftest.py` if you want to unit-test its commands.

## Running as a systemd service with a watchdog

For an always-on deployment, `start.sh <branch>` deploys the bot as a systemd
service (`patosx.service`, `Restart=always`) rather than running `python
main.py` directly. `Restart=always` only covers the case where the process
actually exits — it does nothing if the process is alive but stuck (an
asyncio event loop deadlock, for example), because systemd still sees it as
"active". Two extra scripts close that gap:

- **The `write_heartbeat` loop in `cogs/admin.py`** stamps `heartbeat.txt` in
  the project root with the current UTC time every 15 seconds, from its own
  independent task loop. If the event loop is ever stuck badly enough to stop
  servicing Discord, this stops updating too — it's the one external signal
  that can tell "alive" apart from "actually working".
- **`healthcheck.sh`**, run every 5 minutes via cron, restarts the service if
  systemd reports it as down, if the heartbeat file goes stale (>180s), or if
  it never appears at all after a startup grace period. It only ever
  restarts the already-deployed build (`systemctl restart`) — it never pulls
  new code; deploys stay a deliberate `./start.sh` action. Every restart it
  triggers is logged to `watchdog_incidents.log` with a status/journal
  snapshot.
- **`claude_diagnose.sh`**, run every 15 minutes via cron, checks for new
  entries in `watchdog_incidents.log` and, if there are any, runs the
  [Claude Code CLI](https://docs.claude.com/en/docs/claude-code) headlessly
  to investigate root cause. If it finds a clear, narrowly-scoped bug, it
  pushes a fix to a new `fix/incident-*` branch for manual review — it never
  merges, never touches `main` directly, and never restarts anything itself.
  If it isn't confident, it writes its reasoning to
  `claude_diagnose_findings.log` instead of guessing.

Setup, once the service itself is running:

```bash
crontab -e
```

```cron
*/5 * * * *  /path/to/patosx/healthcheck.sh >> /path/to/patosx/watchdog_cron.log 2>&1
*/15 * * * * /path/to/patosx/claude_diagnose.sh
```

`claude_diagnose.sh` needs the `claude` CLI on `PATH` and a
`CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`, which uses your Claude
subscription rather than separate per-token billing) in a local
`.env.diagnose` file (`chmod 600`, already gitignored) next to it:

```bash
npm install -g @anthropic-ai/claude-code
claude setup-token
echo 'export CLAUDE_CODE_OAUTH_TOKEN=...' > .env.diagnose
chmod 600 .env.diagnose
```

Both scripts require the `sudo systemctl restart patosx.service` (and
`status`/`journalctl`) commands to be passwordless for the user running cron
— see `visudo` / `/etc/sudoers.d/`. Without that, `healthcheck.sh` fails fast
and logs the problem rather than hanging cron on a password prompt.

If neither script is set up, the bot still runs fine — `write_heartbeat` is a
no-op cost (one small file write every 15s) and nothing else depends on it.

## Christmas theme

`core/christmas.py` holds the whole seasonal theme: greetings on every economy command, a festive
DuckGPT, and +30% on all coins that are earned (never on coins that are only moved, like `give`, `drop`,
refunds, or your own bet coming back).

- **Turn it off**: set `CHRISTMAS_ENABLED = False` in that file and restart the bot.
- **Normal gambling payouts, bonus on the rest**: set `BOOST_GAMBLING_WINS = False`.
- **Remove it**: every other line of the theme ends with `# 🎄 CHRISTMAS`. Delete those lines, the file
  itself and `tests/test_christmas.py`, then run `ruff format .` and `pytest`. The exact commands are at
  the top of the file.

## Development tips

Before committing changes or opening a pull request, run the full test suite and format/lint the
whole tree (`ruff.toml` scopes `E402` to `main.py` and the deliberate `except Exception` error
boundaries, `BLE001`, to `main.py`, `cogs/` and `core/`):

```bash
pytest
ruff check . --fix
ruff format .
bandit -r . --exclude ./tests,./.venv,./env -s B311,B608
```

`tests/test_ci_checks.py` runs bandit, ruff and codespell over `main.py`, `core/`, `cogs/`,
`data/` and `tests/` as subprocesses so the local result matches CI; `tests/test_cog_loading.py`
checks that every extension loads, that no command was lost, that only `main.py` dispatches
commands, and that the import graph is still a DAG.

### Writing tests

`tests/conftest.py` provides a fresh, never-connected `bot` per test and one fixture per cog
(`shop_cog`, `economy_cog`, `moderation_cog`, ...). A cog fixture adds its cog to that bot, so
both ways of invoking a command work:

```python
# a command's .callback is the unbound method - pass the cog as `self`
await shop_cog.buy.callback(shop_cog, ctx, item="fishing rod 10")

# calling the Command object lets discord.py inject the cog for you
await moderation_cog.warn(ctx, member, reason="Breaking rules")
```

Shared state and helpers are patched on the module that owns them, never on `main`:

```python
from core import state, economyHelperFuncs as econ

monkeypatch.setattr(state, "xp_col", fake_collection)
monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 100}))
```

Because no cog starts a loop until `on_ready`, constructing cogs in tests never spawns background
tasks.

## License

This project is licensed under the GNU Affero General Public License v3.0 or later.
See the `LICENSE.md` file for the full license text.

## Contributions

By submitting code, documentation, or other contributions to this repository, you agree to the terms in `CLA.md`.

## Source access

If PatosX is made available for use over a network, the corresponding source code for this project is available through this repository in accordance with the AGPL.

## Contact

Project owner: `theofficialtruck`\
PatosX's Main Discord: [PatosX](https://discord.gg/DuckParadise)

For questions, permissions, or other inquiries:

- Discord: theofficialtruck (or open a ticket in the Discord server)
- Email: `theofficialtruck@gmail.com`
- GitHub: [theofficialtruck](https://github.com/theofficialtruck)
