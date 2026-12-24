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

"""🎄 CHRISTMAS: the whole seasonal theme (festive greetings and +30% coins) lives in this one file.

TURN IT OFF:  set CHRISTMAS_ENABLED = False below. Every function here then does nothing.

REMOVE IT:    every other line of code that belongs to the theme ends with the comment
              "# 🎄 CHRISTMAS". Each one is a complete line, so deleting those lines puts the
              normal code back exactly as it was:
                1. delete this file and tests/test_christmas.py
                2. delete every line containing "🎄 CHRISTMAS" in cogs/, core/ and tests/, e.g.
                     grep -rl "🎄 CHRISTMAS" --include=*.py cogs core tests | xargs sed -i "/🎄 CHRISTMAS/d"
                3. run "ruff format ." and pytest, and delete the Christmas section of the README

What gets the bonus: everything that EARNS coins (daily, beg, work, fish, swim, bugcatch, crime, attack,
riddle, selling loot, investment profit, monthly goals and gambling profit). Moving coins that already
exist never does (give, drop, withdraw, shop refunds, staff addmoney, your own bet or investment coming
back): otherwise two people could pass the same coins back and forth and create 30% more every time.
"""

import functools
import random

# The one switch for the whole theme.
CHRISTMAS_ENABLED = True
# Extra coins on everything that earns coins, in percent.
BONUS_PERCENT = 30
# False = gambling wins (coinflip, duckroll, lottery, doorgame, mines, ducktowers) pay the normal amount.
# With the bonus on, coinflip and duckroll pay out more than they take on average.
BOOST_GAMBLING_WINS = True

GREETINGS = (
    "🎄 Merry Quacks!",
    "🎅 Merry Quackmas!",
    "❄️ Happy Quackidays!",
    "🎁 Have a very merry Quackmas!",
    "☃️ Season's quackings!",
)
# Messages that start with one of these are errors, which don't get a cheerful greeting.
_ERROR_PREFIXES = ("❌", "⚠️", "🚫")
_MESSAGE_LIMIT = 2000
_FOOTER_LIMIT = 2048

# Its own generator, so the theme never affects the random rolls of the games.
_rng = random.Random()


def greeting() -> str:
    return _rng.choice(GREETINGS)


# ============================================================
# +30% coins
# ============================================================


def boost(amount: int, exclude: int = 0, *, gambling: bool = False) -> tuple[int, int]:
    """Add the Christmas bonus to earned coins. Returns (new amount, bonus coins included in it).
    ``exclude`` is the part that isn't earnings (the player's own bet or invested coins coming back)."""
    if not CHRISTMAS_ENABLED or (gambling and not BOOST_GAMBLING_WINS):
        return amount, 0
    bonus = max(0, amount - exclude) * BONUS_PERCENT // 100
    return amount + bonus, bonus


def principal(investment: dict, current_value: int) -> int:
    """The part of a sold investment that is just the invested coins coming back (never boosted)."""
    return min(current_value, int(investment.get("amount", 0) or 0))


def _bonus_text(bonus: int) -> str:
    return f"You got **+{BONUS_PERCENT}% coins** for Christmas (🪙 **+{bonus:,}** included)!"


def note(bonus: int) -> str:
    """The line added to a message that paid out coins (empty without a bonus)."""
    return f"\n🎄 Merry Quacks! {_bonus_text(bonus)}" if bonus > 0 else ""


def add_note(embed, bonus: int) -> None:
    """The same as note(), as a field on an embed."""
    if bonus > 0:
        embed.add_field(name="🎄 Merry Quacks!", value=_bonus_text(bonus), inline=False)


def goals_note() -> str:
    """Shown on /monthlyrewards, whose goal list shows the normal rewards."""
    if not CHRISTMAS_ENABLED:
        return ""
    return f"\n🎄 **Merry Quacks!** Goals you complete during Christmas pay **+{BONUS_PERCENT}% coins**."


# ============================================================
# Greetings on the economy commands
# ============================================================


def decorate(embed):
    """Add a greeting to an embed's footer (once) and return the embed."""
    if not CHRISTMAS_ENABLED or embed is None:
        return embed
    footer = embed.footer.text or ""
    if any(text in footer for text in GREETINGS):
        return embed
    text = f"{footer} • {greeting()}" if footer else greeting()
    if len(text) <= _FOOTER_LIMIT:
        embed.set_footer(text=text, icon_url=embed.footer.icon_url)
    return embed


def festive(func):
    """Decorator for an async function that returns an embed: adds the greeting to it."""

    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        return decorate(await func(*args, **kwargs))

    return wrapper


async def cog_before_invoke(self, ctx) -> None:
    """Assigned to a cog as ``cog_before_invoke``, which discord.py runs before each of its commands.
    Every embed the command sends gets a greeting in its footer; a command that only sends text gets one
    greeting, on its first message that isn't an error."""
    if not CHRISTMAS_ENABLED:
        return
    original_send = ctx.send
    greeted = False

    async def festive_send(content=None, **kwargs):
        nonlocal greeted
        if kwargs.get("embed") is not None:
            decorate(kwargs["embed"])
            greeted = True
        elif not greeted and isinstance(content, str) and not content.startswith(_ERROR_PREFIXES):
            text = f"{content}\n-# {greeting()}"
            if len(text) <= _MESSAGE_LIMIT:
                content = text
                greeted = True
        return await original_send(content, **kwargs)

    ctx.send = festive_send


# ============================================================
# DuckGPT
# ============================================================


def ai_note() -> str:
    """Added to DuckGPT's system prompt."""
    if not CHRISTMAS_ENABLED:
        return ""
    return (
        "\nIt's the Christmas season and you love it: when it fits, add a small festive touch, like 'Merry "
        "Quacks!', snow, cookies or presents. Keep it light and not in every message, skip it when someone is "
        "upset or serious, and don't assume they celebrate Christmas or ask about their plans."
    )


def ai_reply(reply: str) -> str:
    """Add a small greeting under a DuckGPT reply. Only done when the reply is sent, never in the stored
    conversation, so the model can't start copying it."""
    if not CHRISTMAS_ENABLED or not reply:
        return reply
    text = f"{reply}\n-# {greeting()}"
    return text if len(text) <= _MESSAGE_LIMIT else reply
