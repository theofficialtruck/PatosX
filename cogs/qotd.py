# PatosX, a multipurpose Discord bot (moderation, economy, AI, fun)
# Copyright (C) 2025 theofficialtruck
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Question of the day: /qotd walks staff through setup the first time and shows an editable settings
panel after that, and a scheduler posts the questions.

Per guild, ``state.qotd_col`` holds one document (``_id`` = guild id) with the settings (``channel_id``,
``time`` as "HH:MM", ``timezone``, ``frequency``, ``role_id``, ``thread``, ``enabled``, ``custom``
questions) and the progress (``next_at``, ``last_sent_date``, ``used`` questions, ``posted`` count,
``last_error``).

Restarts: ``next_at`` is stored, so the schedule simply carries on. A question that came due while the bot
was offline is posted on the first tick if it is at most ``LATE_LIMIT`` late, otherwise that one is skipped.
Every due question is claimed in the database before it is posted, so it can never be posted twice.
"""

import asyncio
import random
import re
import traceback
from datetime import UTC, date, datetime, time, timedelta

import discord
import pytz
from discord.ext import commands, tasks

from core import permsHelperFuncs as perms
from core import state
from data.qotd_questions import QOTD_QUESTIONS

# key -> (label, days between two questions)
FREQUENCIES = {
    "daily": ("Every day", 1),
    "weekdays": ("Weekdays only (Monday to Friday)", 1),
    "every2": ("Every 2 days", 2),
    "every3": ("Every 3 days", 3),
    "weekly": ("Once a week", 7),
}
LATE_LIMIT = timedelta(hours=12)
PANEL_TIMEOUT_SECONDS = 600
MAX_QUESTION_LENGTH = 300
# Settings that decide when the next question goes out
SCHEDULE_KEYS = {"time", "timezone", "frequency", "enabled"}

# What people type for a timezone -> the timezone they mean (the real names, like America/New_York, and
# city names, like London, are recognised too)
TIMEZONE_ALIASES = {
    "et": "America/New_York",
    "est": "America/New_York",
    "edt": "America/New_York",
    "eastern": "America/New_York",
    "ct": "America/Chicago",
    "cst": "America/Chicago",
    "cdt": "America/Chicago",
    "central": "America/Chicago",
    "mt": "America/Denver",
    "mst": "America/Denver",
    "mdt": "America/Denver",
    "mountain": "America/Denver",
    "pt": "America/Los_Angeles",
    "pst": "America/Los_Angeles",
    "pdt": "America/Los_Angeles",
    "pacific": "America/Los_Angeles",
    "gmt": "UTC",
    "utc": "UTC",
    "bst": "Europe/London",
    "uk": "Europe/London",
    "cet": "Europe/Paris",
    "cest": "Europe/Paris",
    "ist": "Asia/Kolkata",
    "jst": "Asia/Tokyo",
    "aest": "Australia/Sydney",
    "aedt": "Australia/Sydney",
}
_ZONES_BY_NAME = {name.lower(): name for name in pytz.all_timezones}
_ZONES_BY_CITY = {name.rsplit("/", 1)[-1].lower(): name for name in reversed(pytz.common_timezones)}


# ============================================================
# Pure helpers
# ============================================================


def parse_clock(text: str) -> str | None:
    """Read a time of day ("9am", "9:30 PM", "21:30") as "HH:MM", or None when it isn't one."""
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap])?\.?(?:m\.?)?", str(text or "").strip().lower())
    if not match:
        return None
    hour, minute, half = int(match.group(1)), int(match.group(2) or 0), match.group(3)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "p" else 0)
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def parse_timezone(text: str) -> str | None:
    """Read a timezone ("EST", "America/New_York", "new york", "UTC+2") as its pytz name, or None."""
    name = " ".join(str(text or "").strip().lower().split())
    if name in TIMEZONE_ALIASES:
        return TIMEZONE_ALIASES[name]
    offset = re.fullmatch(r"(?:utc|gmt)\s*([+-])\s*(\d{1,2})", name)
    if offset:
        # The Etc zones are named the other way around: Etc/GMT-2 is two hours AHEAD of UTC
        sign = "-" if offset.group(1) == "+" else "+"
        return _ZONES_BY_NAME.get(f"etc/gmt{sign}{int(offset.group(2))}")
    name = name.replace(" ", "_")
    return _ZONES_BY_NAME.get(name) or _ZONES_BY_CITY.get(name)


def describe_timezone(name: str) -> str:
    """A timezone as people know it: "America/New York", "UTC+2"."""
    offset = re.fullmatch(r"Etc/GMT([+-])(\d+)", name)
    if offset:
        return f"UTC{'-' if offset.group(1) == '+' else '+'}{offset.group(2)}"
    return name.replace("_", " ")


def describe_clock(clock: str) -> str:
    """ "21:30" -> "9:30 PM"."""
    hour, minute = map(int, clock.split(":"))
    return f"{hour % 12 or 12}:{minute:02d} {'PM' if hour >= 12 else 'AM'}"


def to_iso(moment: datetime) -> str:
    """How times are stored. Always UTC with whole seconds, so stored times sort like the times themselves."""
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def next_send_at(settings: dict, now: datetime) -> datetime:
    """The next time (UTC) a question is due: the first moment after now that matches the configured time of
    day, far enough after the last question for the chosen frequency."""
    zone = pytz.timezone(settings["timezone"])
    clock = time(*map(int, settings["time"].split(":")))
    frequency = settings["frequency"]
    day = now.astimezone(zone).date()
    if settings.get("last_sent_date"):
        gap = timedelta(days=FREQUENCIES[frequency][1])
        day = max(day, date.fromisoformat(settings["last_sent_date"]) + gap)
    while True:
        # localize() picks the right UTC offset for that day, so the local time stays put across DST changes
        moment = zone.localize(datetime.combine(day, clock), is_dst=False).astimezone(UTC)
        if moment > now and not (frequency == "weekdays" and day.weekday() >= 5):
            return moment
        day += timedelta(days=1)


def pick_question(custom: list[str], used: list[str], rng=random) -> tuple[str, list[str]]:
    """Choose the next question and return it with the updated list of used ones. The server's own questions
    go first, then the built in ones. Nothing repeats until every question has been asked."""
    everything = [*custom, *QOTD_QUESTIONS]
    used = [question for question in used if question in everything]
    if len(set(used)) >= len(set(everything)):
        used = used[-1:]  # start over, but not with the question that was just asked
    fresh_custom = [question for question in custom if question not in used]
    question = rng.choice(fresh_custom or [question for question in QOTD_QUESTIONS if question not in used])
    return question, [*used, question]


def parse_custom_questions(text: str) -> list[str]:
    """One question per line, without blank lines and duplicates."""
    return list(dict.fromkeys(line.strip() for line in str(text or "").splitlines() if line.strip()))


def channel_problem(channel, guild: discord.Guild, *, thread: bool = False) -> str | None:
    """Why the bot can't post questions in a channel, or None when it can."""
    if channel is None:
        return "The QOTD channel doesn't exist anymore. Pick another one."
    allowed = channel.permissions_for(guild.me)
    needed = {"view_channel": "View Channel", "send_messages": "Send Messages", "embed_links": "Embed Links"}
    if thread:
        needed["create_public_threads"] = "Create Public Threads"
    lacking = [label for name, label in needed.items() if not getattr(allowed, name)]
    return f"I need these permissions in {channel.mention}: **{', '.join(lacking)}**." if lacking else None


# ============================================================
# Saving and posting
# ============================================================

# One lock per guild, so a scheduled question and "Send One Now" can't pick the same question or number.
_post_locks: dict[str, asyncio.Lock] = {}


async def load_settings(guild_id) -> dict | None:
    return await state.qotd_col.find_one({"_id": str(guild_id)})


async def save_settings(guild_id, values: dict) -> dict:
    """Save changed settings, reschedule the next question when they affect it, and return all settings."""
    key = str(guild_id)
    settings = {**(await load_settings(key) or {}), **values}
    changes = {"guild": key, **values}
    if SCHEDULE_KEYS & values.keys():
        changes["next_at"] = to_iso(next_send_at(settings, datetime.now(UTC)))
    await state.qotd_col.update_one({"_id": key}, {"$set": changes}, upsert=True)
    return {**settings, **changes}


async def post_question(guild: discord.Guild) -> tuple[bool, str | None]:
    """Post the next question. Returns (whether it was posted, what went wrong). The problem is stored too,
    so the settings panel can show it. A question only counts as used once it was really posted."""
    key = str(guild.id)
    async with _post_locks.setdefault(key, asyncio.Lock()):
        settings = await load_settings(key)
        if not settings:
            return False, "QOTD isn't set up in this server yet."
        changes = {}
        channel = guild.get_channel(settings.get("channel_id") or 0)
        problem = channel_problem(channel, guild)
        if problem is None:
            question, used = pick_question(settings.get("custom") or [], settings.get("used") or [])
            number = int(settings.get("posted") or 0) + 1
            role = guild.get_role(settings.get("role_id") or 0)
            embed = discord.Embed(
                title=f"❓ Question of the Day #{number}", description=f"**{question}**", color=discord.Color.teal()
            )
            embed.set_footer(text="Answer in the thread below!" if settings.get("thread") else "Answer in the chat!")
            try:
                message = await channel.send(
                    content=role.mention if role else None,
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions(
                        everyone=False, users=False, roles=[role] if role else False
                    ),
                )
            except Exception as e:
                print(f"[QOTD] Couldn't post in guild {key}: {type(e).__name__}: {e}")
                problem = f"Discord didn't accept the message in {channel.mention}."
            else:
                changes = {"used": used, "posted": number}
                if settings.get("thread"):
                    try:
                        await message.create_thread(name=f"QOTD #{number}: {question}"[:100])
                    except Exception as e:
                        print(f"[QOTD] Couldn't open a thread in guild {key}: {type(e).__name__}: {e}")
                        problem = f"The question was posted, but I couldn't open a thread in {channel.mention}."
        await state.qotd_col.update_one({"_id": key}, {"$set": {**changes, "last_error": problem}})
        return bool(changes), problem


# ============================================================
# Setup and settings panel
# ============================================================

SETUP_STEPS = ("channel", "time", "frequency", "role", "thread")
STEP_TEXT = {
    "channel": ("📺 Where should I post?", "Pick the channel for the question of the day."),
    "time": (
        "⏰ What time should it go out?",
        "Press the button and enter the time and your timezone, for example `9:00 AM` and `EST`.",
    ),
    "frequency": ("📆 How often?", "Pick how often I should post a question."),
    "role": ("🔔 Should I ping a role?", "Pick a role to ping with every question, or choose no ping."),
    "thread": ("🧵 Open a thread for the answers?", "I can open a thread under every question to keep the chat tidy."),
}


class TimeModal(discord.ui.Modal, title="Question of the day: time"):
    def __init__(self, panel: "QotdPanel"):
        super().__init__(timeout=PANEL_TIMEOUT_SECONDS)
        self.panel = panel
        clock, zone = panel.settings.get("time"), panel.settings.get("timezone")
        self.clock_input = discord.ui.TextInput(
            placeholder="e.g. 9:00 AM or 21:30", default=describe_clock(clock) if clock else None, max_length=10
        )
        self.zone_input = discord.ui.TextInput(
            placeholder="e.g. EST, London, America/New_York, UTC+2",
            default=describe_timezone(zone) if zone else None,
            max_length=50,
        )
        self.add_item(discord.ui.Label(text="Time of day", component=self.clock_input))
        self.add_item(discord.ui.Label(text="Timezone", component=self.zone_input))

    async def on_submit(self, interaction: discord.Interaction):
        clock, zone = parse_clock(self.clock_input.value), parse_timezone(self.zone_input.value)
        if clock is None:
            await interaction.response.send_message(
                "❌ I couldn't read that time. Try something like `9:00 AM` or `21:30`.", ephemeral=True
            )
        elif zone is None:
            await interaction.response.send_message(
                "❌ I don't know that timezone. Try `EST`, a big city like `London`, or `UTC+2`.", ephemeral=True
            )
        else:
            await self.panel.accept(interaction, "time", {"time": clock, "timezone": zone})


class QuestionsModal(discord.ui.Modal, title="Your own questions"):
    def __init__(self, panel: "QotdPanel"):
        super().__init__(timeout=PANEL_TIMEOUT_SECONDS)
        self.panel = panel
        self.questions_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder="What's your favorite duck?",
            default="\n".join(panel.settings.get("custom") or []) or None,
            required=False,
            max_length=4000,
        )
        self.add_item(
            discord.ui.Label(
                text="One question per line",
                description="These are asked before the built in ones. Delete a line to remove it.",
                component=self.questions_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction):
        questions = parse_custom_questions(self.questions_input.value)
        too_long = next((question for question in questions if len(question) > MAX_QUESTION_LENGTH), None)
        if too_long:
            await interaction.response.send_message(
                f"❌ Questions can be up to {MAX_QUESTION_LENGTH} characters. This one is too long: "
                f"*{discord.utils.escape_markdown(too_long[:80])}...*",
                ephemeral=True,
            )
            return
        await self.panel.accept(interaction, "questions", {"custom": questions})


class QotdPanel(discord.ui.View):
    """The one message /qotd sends. Without saved settings it walks through SETUP_STEPS and saves at the end;
    with saved settings it shows them, with a button to change each one. ``screen`` is what it shows now."""

    def __init__(self, owner_id: int, guild: discord.Guild, settings: dict | None):
        super().__init__(timeout=PANEL_TIMEOUT_SECONDS)
        self.owner_id = owner_id
        self.guild = guild
        self.in_setup = not settings
        self.settings = dict(settings or {})
        self.screen = "intro" if self.in_setup else "panel"
        self.notice: str | None = None
        self.message = None
        self.build()

    # ---- what the message shows ----

    def embed(self) -> discord.Embed:
        if self.screen == "intro":
            return discord.Embed(
                title="❓ Question of the Day",
                description=(
                    "I can post a question for everyone to answer, on a schedule you choose. "
                    f"It takes {len(SETUP_STEPS)} quick steps:\n\n"
                    "📺 the channel\n⏰ the time\n📆 how often\n🔔 a role to ping (optional)\n🧵 threads for the answers"
                ),
                color=discord.Color.teal(),
            )
        if self.screen in STEP_TEXT:
            title, description = STEP_TEXT[self.screen]
            embed = discord.Embed(title=title, description=description, color=discord.Color.teal())
            if self.in_setup:
                embed.set_footer(text=f"Step {SETUP_STEPS.index(self.screen) + 1} of {len(SETUP_STEPS)}")
            return embed
        return self.settings_embed()

    def settings_embed(self) -> discord.Embed:
        settings = self.settings
        embed = discord.Embed(
            title="❓ Question of the Day Settings", description=self.notice, color=discord.Color.teal()
        )
        if settings.get("enabled"):
            due = int(datetime.fromisoformat(settings["next_at"]).timestamp())
            upcoming = f"<t:{due}:F> (<t:{due}:R>)"
        else:
            upcoming = "⏸️ Paused. Press **Resume** to start again."
        embed.add_field(name="⏭️ Next Question", value=upcoming, inline=False)
        channel = self.guild.get_channel(settings.get("channel_id") or 0)
        embed.add_field(name="📺 Channel", value=channel.mention if channel else "⚠️ Deleted, pick another one")
        embed.add_field(
            name="⏰ Time", value=f"{describe_clock(settings['time'])} ({describe_timezone(settings['timezone'])})"
        )
        embed.add_field(name="📆 How Often", value=FREQUENCIES[settings["frequency"]][0])
        embed.add_field(name="🔔 Ping", value=self.role_text())
        embed.add_field(name="🧵 Threads", value="On" if settings.get("thread") else "Off")
        custom, used = settings.get("custom") or [], settings.get("used") or []
        waiting = sum(question not in used for question in custom)
        embed.add_field(
            name="📝 Questions",
            value=f"{len(custom)} of your own ({waiting} not asked yet) + {len(QOTD_QUESTIONS)} built in",
        )
        problem = channel_problem(channel, self.guild, thread=bool(settings.get("thread"))) or settings.get(
            "last_error"
        )
        if problem:
            embed.add_field(name="⚠️ Needs Attention", value=problem, inline=False)
        embed.set_footer(text=f"Questions posted so far: {int(settings.get('posted') or 0)}")
        return embed

    def role_text(self) -> str:
        role_id = self.settings.get("role_id")
        if not role_id:
            return "Nobody"
        role = self.guild.get_role(role_id)
        if role is None:
            return "⚠️ Deleted role, nobody gets pinged"
        if not role.mentionable and not self.guild.me.guild_permissions.mention_everyone:
            return f"{role.mention}\n⚠️ I'm not allowed to ping it yet: make the role mentionable."
        return role.mention

    # ---- buttons and menus ----

    def _button(self, label, handler, *, emoji=None, style=discord.ButtonStyle.secondary, row=None):
        button = discord.ui.Button(label=label, emoji=emoji, style=style, row=row)
        button.callback = handler
        self.add_item(button)

    def build(self) -> None:
        """Add the buttons and menus of the current screen."""
        self.clear_items()
        green = discord.ButtonStyle.success
        if self.screen == "panel":
            for label, emoji, screen in (
                ("Channel", "📺", "channel"),
                ("How Often", "📆", "frequency"),
                ("Ping", "🔔", "role"),
                ("Threads", "🧵", "thread"),
            ):
                self._button(label, self._opener(screen), emoji=emoji, row=0)
            self._button("Time", self.open_time, emoji="⏰", row=0)
            self._button("My Questions", self.open_questions, emoji="📝", row=1)
            self._button("Send One Now", self.send_now, emoji="📤", style=discord.ButtonStyle.primary, row=1)
            if self.settings.get("enabled"):
                self._button("Pause", self.toggle, emoji="⏸️", style=discord.ButtonStyle.danger, row=1)
            else:
                self._button("Resume", self.toggle, emoji="▶️", style=green, row=1)
            return
        if self.screen == "intro":
            self._button("Start Setup", self._opener(SETUP_STEPS[0]), emoji="🛠️", style=green)
        elif self.screen == "channel":
            menu = discord.ui.ChannelSelect(
                placeholder="Choose a channel...", channel_types=[discord.ChannelType.text, discord.ChannelType.news]
            )
            menu.callback = lambda interaction: self.pick_channel(interaction, menu.values[0].id)
            self.add_item(menu)
        elif self.screen == "time":
            self._button("Set the Time", self.open_time, emoji="⏰", style=green)
        elif self.screen == "frequency":
            choices = [
                discord.SelectOption(label=label, value=key, default=key == self.settings.get("frequency"))
                for key, (label, _days) in FREQUENCIES.items()
            ]
            frequency_menu = discord.ui.Select(placeholder="Choose how often...", options=choices)
            frequency_menu.callback = lambda interaction: self.accept(
                interaction, "frequency", {"frequency": frequency_menu.values[0]}
            )
            self.add_item(frequency_menu)
        elif self.screen == "role":
            role_menu = discord.ui.RoleSelect(placeholder="Choose a role...")
            role_menu.callback = lambda interaction: self.pick_role(interaction, role_menu.values[0])
            self.add_item(role_menu)
            self._button("No Ping", lambda interaction: self.accept(interaction, "role", {"role_id": None}))
        elif self.screen == "thread":
            self._button("Yes", lambda interaction: self.accept(interaction, "thread", {"thread": True}), style=green)
            self._button("No", lambda interaction: self.accept(interaction, "thread", {"thread": False}))
        if self.in_setup:
            self._button("Cancel", self.cancel, style=discord.ButtonStyle.danger)
        else:
            self._button("Back", self._opener("panel"), emoji="⬅️")

    async def show(self, interaction: discord.Interaction, screen: str, notice: str | None = None) -> None:
        """Switch the message to another screen."""
        self.screen, self.notice = screen, notice
        self.build()
        self.message = interaction.message or self.message
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=self.embed(), view=self)
        else:
            await interaction.response.edit_message(embed=self.embed(), view=self)

    # ---- what happens on a click ----

    def _opener(self, screen: str):
        async def handler(interaction: discord.Interaction):
            await self.show(interaction, screen)

        return handler

    async def open_time(self, interaction: discord.Interaction):
        await interaction.response.send_modal(TimeModal(self))

    async def open_questions(self, interaction: discord.Interaction):
        await interaction.response.send_modal(QuestionsModal(self))

    async def pick_channel(self, interaction: discord.Interaction, channel_id: int):
        problem = channel_problem(self.guild.get_channel(channel_id), self.guild)
        if problem:
            await interaction.response.send_message(f"❌ {problem}", ephemeral=True)
            return
        await self.accept(interaction, "channel", {"channel_id": channel_id})

    async def pick_role(self, interaction: discord.Interaction, role: discord.Role):
        if role.is_default():
            await interaction.response.send_message(
                "❌ I don't ping @everyone. Pick a role people can opt into instead.", ephemeral=True
            )
            return
        await self.accept(interaction, "role", {"role_id": role.id})

    async def accept(self, interaction: discord.Interaction, step: str, values: dict) -> None:
        """A setting was chosen: go to the next setup step, or save it and return to the settings."""
        if self.is_finished():
            await interaction.response.send_message("⌛ This menu expired. Run `/qotd` again.", ephemeral=True)
            return
        if self.in_setup:
            self.settings.update(values)
            position = SETUP_STEPS.index(step) + 1
            if position < len(SETUP_STEPS):
                await self.show(interaction, SETUP_STEPS[position])
                return
            self.settings = await save_settings(self.guild.id, {**self.settings, "enabled": True})
            self.in_setup = False
            await self.show(interaction, "panel", "🎉 **All set!** Run `/qotd` any time to change something.")
        else:
            self.settings = await save_settings(self.guild.id, {**values, "last_error": None})
            await self.show(interaction, "panel", "✅ Saved!")
        await perms.log_action(interaction, "❓ Question of the day settings updated.")

    async def toggle(self, interaction: discord.Interaction):
        enabled = not self.settings.get("enabled")
        await self.accept(interaction, "enabled", {"enabled": enabled})

    async def send_now(self, interaction: discord.Interaction):
        """Post an extra question right away. The schedule stays as it is."""
        await interaction.response.defer()
        posted, problem = await post_question(self.guild)
        self.settings = await load_settings(self.guild.id) or self.settings
        await self.show(interaction, "panel", "✅ Question posted!" if posted else f"❌ {problem}")

    async def cancel(self, interaction: discord.Interaction):
        self.stop()
        await interaction.response.edit_message(content="❌ QOTD setup cancelled.", embed=None, view=None)

    # ---- housekeeping ----

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("❌ Only the person who ran `/qotd` can use this.", ephemeral=True)
        return False

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException as e:
                print(f"[QOTD] Couldn't disable an expired panel: {e}")

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item):
        print(f"[ERROR] qotd panel: {type(error).__name__}: {error}")
        traceback.print_exception(type(error), error, error.__traceback__)
        send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
        await send("⚠️ Something went wrong. Run `/qotd` and try again.", ephemeral=True)


# ============================================================
# Cog
# ============================================================


class Qotd(commands.Cog):
    """Question of the day: the /qotd setup and settings panel, and the scheduler that posts the questions."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.hybrid_command(name="qotd", description="Set up or change the question of the day. Staff only.")
    @perms.staffperm("config")
    @perms.staff_only()
    async def qotd(self, ctx):
        """Start the setup, or show the settings and when the next question goes out."""
        panel = QotdPanel(ctx.author.id, ctx.guild, await load_settings(ctx.guild.id))
        panel.message = await ctx.send(embed=panel.embed(), view=panel)

    async def send_due(self, settings: dict, now: datetime) -> None:
        """Handle one guild whose question is due: schedule the next one, then post this one."""
        guild = self.bot.get_guild(int(settings["_id"]))
        if guild is None:
            return  # not available right now, the next tick tries again
        due = datetime.fromisoformat(settings["next_at"])
        too_late = now - due > LATE_LIMIT
        changes = {}
        if not too_late:
            changes["last_sent_date"] = due.astimezone(pytz.timezone(settings["timezone"])).date().isoformat()
        changes["next_at"] = to_iso(next_send_at({**settings, **changes}, now))
        # Only matches while nobody else claimed this question or changed the schedule in the meantime
        claimed = await state.qotd_col.update_one(
            {"_id": settings["_id"], "enabled": True, "next_at": settings["next_at"]}, {"$set": changes}
        )
        if claimed.modified_count and not too_late:
            await post_question(guild)

    @tasks.loop(seconds=30)
    async def qotd_loop(self):
        now = datetime.now(UTC)
        try:
            due = await state.qotd_col.find({"enabled": True, "next_at": {"$lte": to_iso(now)}}).to_list(length=None)
        except Exception as e:
            print(f"[QOTD] Couldn't look up due questions: {type(e).__name__}: {e}")
            return
        for settings in due:
            try:
                await self.send_due(settings, now)
            except Exception as e:
                print(f"[QOTD] Failed for guild {settings.get('_id')}: {type(e).__name__}: {e}")
                traceback.print_exc()

    @qotd_loop.before_loop
    async def before_qotd_loop(self):
        await self.bot.wait_until_ready()

    def _start_scheduler(self) -> None:
        if not self.qotd_loop.is_running():
            self.qotd_loop.start()

    async def cog_load(self):
        """If the cog is (re)loaded while the bot is running, on_ready won't fire again."""
        if self.bot.is_ready():
            self._start_scheduler()

    @commands.Cog.listener()
    async def on_ready(self):
        self._start_scheduler()

    def cog_unload(self):
        if self.qotd_loop.is_running():
            self.qotd_loop.cancel()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Qotd(bot))
