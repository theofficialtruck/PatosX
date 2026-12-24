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

"""The Christmas theme (core/christmas.py). Delete this file together with the theme."""

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from cogs import duckgpt, games_gambling
from core import christmas as xmas
from core import economyHelperFuncs as econ
from core import permsHelperFuncs as perms
from core import state
from core import xpHelperFuncs as xp

PROJECT_ROOT = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def theme_on(no_christmas_theme, monkeypatch):
    monkeypatch.setattr(xmas, "CHRISTMAS_ENABLED", True)


@pytest.fixture
def wallet(monkeypatch):
    """Replaces the database behind the economy commands. Returns the coins that were paid out."""
    paid = []

    async def add_balance(_user_id, _guild_id, amount):
        paid.append(amount)

    collection = SimpleNamespace(
        find_one=AsyncMock(return_value=None), update_one=AsyncMock(), delete_many=AsyncMock(), delete_one=AsyncMock()
    )
    for name in ("economy_col", "badges_col", "settings_col", "minigameplayerdata_col", "xp_col", "investments_col"):
        monkeypatch.setattr(state, name, collection)
    monkeypatch.setattr(econ, "add_balance", add_balance)
    monkeypatch.setattr(econ, "update_user_balance", add_balance)
    monkeypatch.setattr(econ, "subtract_balance", AsyncMock())
    monkeypatch.setattr(perms, "check_channel", AsyncMock(return_value=True))
    monkeypatch.setattr(xp, "increment_badge_counter", AsyncMock())
    return paid


def make_ctx():
    return SimpleNamespace(
        author=SimpleNamespace(id=42, display_name="Duck", mention="<@42>"),
        guild=SimpleNamespace(id=7),
        interaction=None,
        message=None,
        command=None,
        send=AsyncMock(),
    )


def said(ctx):
    return "\n".join(str(call.args[0]) for call in ctx.send.await_args_list if call.args and call.args[0])


def make_interaction(custom_id="1"):
    return SimpleNamespace(
        user=SimpleNamespace(id=42, name="Duck"),
        guild=SimpleNamespace(id=7),
        data={"custom_id": custom_id},
        response=SimpleNamespace(defer=AsyncMock(), is_done=lambda: True, send_message=AsyncMock()),
        edit_original_response=AsyncMock(),
    )


# === the bonus ================================================================


def test_boost_is_thirty_percent_of_what_was_earned():
    assert xmas.BONUS_PERCENT == 30
    assert xmas.boost(1000) == (1300, 300)
    assert xmas.boost(1000, 400) == (1180, 180)
    assert xmas.boost(400, 1000) == (400, 0)  # a loss earns nothing
    assert xmas.boost(0) == (0, 0)


def test_only_investment_profit_counts():
    assert xmas.boost(1500, xmas.principal({"amount": 1000}, 1500)) == (1650, 150)
    assert xmas.boost(800, xmas.principal({"amount": 1000}, 800)) == (800, 0)


def test_switches(monkeypatch):
    monkeypatch.setattr(xmas, "BOOST_GAMBLING_WINS", False)
    assert xmas.boost(100, gambling=True) == (100, 0)
    assert xmas.boost(100) == (130, 30)
    monkeypatch.setattr(xmas, "CHRISTMAS_ENABLED", False)
    embed = discord.Embed(title="Shop")
    before = embed.to_dict()
    assert xmas.boost(100) == (100, 0)
    assert xmas.decorate(embed).to_dict() == before
    assert (xmas.note(0), xmas.goals_note(), xmas.ai_note(), xmas.ai_reply("Quack")) == ("", "", "", "Quack")


def test_note_names_the_bonus():
    assert "+30% coins" in xmas.note(1234)
    assert "+1,234" in xmas.note(1234)
    assert xmas.note(0) == ""


def test_notes_never_look_like_a_failed_command():
    """xp_earn gives no XP when a message contains one of these."""
    texts = [xmas.note(5), xmas.goals_note(), *xmas.GREETINGS]
    for marker in ("cooldown", "try again in", "you need ", "don't need", "you can", "invalid", "not found"):
        assert not any(marker in text.lower() for text in texts), marker


# === commands pay the bonus and say so ========================================


async def test_beg(wallet, monkeypatch, economy_cog):
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 0, "inventory": []}))
    monkeypatch.setattr("cogs.economy.random.randint", lambda _low, _high: 100)
    ctx = make_ctx()
    await economy_cog.beg.callback(economy_cog, ctx)
    assert wallet == [130]
    assert "**130 coins**" in said(ctx)
    assert "+30% coins" in said(ctx)


async def test_daily(wallet, monkeypatch, economy_cog):
    monkeypatch.setattr(xp, "check_and_award_badges", AsyncMock())
    yesterday = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    user = {"wallet": 0, "bank": 0, "inventory": [], "last_daily": yesterday, "daily_streak": 9}
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value=user))
    ctx = make_ctx()
    await economy_cog.daily.callback(economy_cog, ctx)
    assert wallet == [650]
    embed = ctx.send.await_args_list[0].kwargs["embed"]
    shown = {field.name: field.value for field in embed.fields}
    assert "650 coins" in embed.description
    assert "715" in shown["📈 Next Reward"]
    assert "+30% coins" in shown["🎄 Merry Quacks!"]


async def test_duckroll(wallet, monkeypatch, games_cog):
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 1000}))
    monkeypatch.setattr("cogs.games_gambling.random.randint", lambda _low, _high: 90)
    ctx = make_ctx()
    await games_cog.duckroll.callback(games_cog, ctx, "high")
    assert wallet == [195]
    assert "You won **195 coins**" in said(ctx)
    assert "+30% coins" in said(ctx)


async def test_lottery(wallet, monkeypatch, games_cog):
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 1000, "inventory": []}))
    monkeypatch.setattr(xp, "check_and_award_badges", AsyncMock())
    monkeypatch.setattr("cogs.games_gambling.random.randint", lambda _low, _high: 20000)
    monkeypatch.setattr("cogs.games_gambling.random.random", lambda: 0.0)
    ctx = make_ctx()
    await games_cog.lottery.callback(games_cog, ctx)
    assert wallet == [26000]
    assert "**26000 coins**" in said(ctx)
    assert "+30% coins" in said(ctx)


async def test_coinflip_win_and_loss(wallet, monkeypatch, games_cog):
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 1000}))
    monkeypatch.setattr("cogs.games_gambling.random.random", lambda: 0.0)
    ctx = make_ctx()
    await games_cog.coinflip.callback(games_cog, ctx, "100")
    assert wallet == [130]
    assert "You won 130 coins" in said(ctx)
    assert "+30% coins" in said(ctx)

    monkeypatch.setattr("cogs.games_gambling.random.random", lambda: 0.99)
    ctx = make_ctx()
    await games_cog.coinflip.callback(games_cog, ctx, "100")
    econ.subtract_balance.assert_awaited_once_with(42, 7, 100)
    assert "+30%" not in said(ctx)


async def test_door_game_boosts_only_the_profit(wallet, monkeypatch):
    monkeypatch.setattr("cogs.games_gambling.random.choice", lambda _options: "x3")
    monkeypatch.setattr(games_gambling, "button_cooldowns", {})
    view = games_gambling.DoorGameButton(make_ctx(), "42", "7", 100, 1, 1, 0)
    interaction = make_interaction()
    await view.door_clicked(interaction)
    assert wallet == [360]  # the bet (100) comes back as it was, the profit (200) gets 30%
    embed = interaction.edit_original_response.await_args.kwargs["embed"]
    assert any("+30% coins" in field.value for field in embed.fields)


async def test_door_game_shows_the_bonus_before_the_next_door(wallet, monkeypatch):
    monkeypatch.setattr("cogs.games_gambling.random.choice", lambda _options: "x3")
    monkeypatch.setattr(games_gambling, "button_cooldowns", {})
    interaction = make_interaction()
    await games_gambling.DoorGameButton(make_ctx(), "42", "7", 100, 3, 1, 0).door_clicked(interaction)
    embed = interaction.edit_original_response.await_args.kwargs["embed"]
    assert embed.title == "🚪 Door 2/3"
    assert any("+30% coins" in field.value for field in embed.fields)


async def test_duck_towers_boosts_only_the_profit(wallet):
    view = games_gambling.DuckTowersView(make_ctx(), 100, "Easy")
    view.multi, view.message = 2.0, SimpleNamespace(edit=AsyncMock())
    await view.cash_out(make_interaction())
    assert wallet == [230]  # 100 bet + 100 profit + 30
    embed = view.message.edit.await_args.kwargs["embed"]
    assert any("+30% coins" in field.value for field in embed.fields)


async def test_mines_cashed_out_right_away_returns_just_the_bet(wallet):
    board = [["s"] * 5 for _ in range(5)]
    userboard = [[""] * 5 for _ in range(5)]
    view = games_gambling.MinesButtons(board, 3, 100, userboard, 0, make_interaction(), False, 0.0)
    view.message = SimpleNamespace(edit=AsyncMock())
    await view.do_cashout(make_interaction())
    assert sum(wallet) <= 100


async def test_selling_loot_and_investments(wallet, monkeypatch, economy_cog):
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 50, "inventory": ["bear"]}))
    monkeypatch.setattr(econ, "refresh_user_investments_for_today", AsyncMock(side_effect=lambda found: found))
    monkeypatch.setattr(econ, "calculate_investment_value", AsyncMock(return_value=1200))
    investments = [{"_id": "i1", "company": "Techify", "amount": 1000}]
    state.investments_col.find = lambda _query: SimpleNamespace(to_list=AsyncMock(return_value=investments))

    ctx = make_ctx()
    await economy_cog.sell.callback(economy_cog, ctx, item="inventory")
    assert state.economy_col.update_one.await_args_list[0].args[1]["$set"]["wallet"] == 50 + 780
    embed = ctx.send.await_args_list[0].kwargs["embed"]
    assert any("+30% coins" in field.value for field in embed.fields)

    state.economy_col.update_one.reset_mock()
    await economy_cog.sell.callback(economy_cog, make_ctx(), item="investments")
    # 1000 invested coins come back as they were, only the 200 profit gets 30%
    assert state.economy_col.update_one.await_args_list[0].args[1]["$set"]["wallet"] == 50 + 1260

    state.economy_col.update_one.reset_mock()
    await economy_cog.sell.callback(economy_cog, make_ctx(), item="techify")
    assert state.economy_col.update_one.await_args_list[0].args[1]["$set"]["wallet"] == 50 + 1260

    state.economy_col.update_one.reset_mock()
    monkeypatch.setattr("cogs.economy.ConfirmSellAll", lambda *_args: SimpleNamespace(value=True, wait=AsyncMock()))
    ctx = make_ctx()
    ctx.send.return_value = message = SimpleNamespace(edit=AsyncMock())
    await economy_cog.sell.callback(economy_cog, ctx, item="all")
    # the bear (600) and the profit (200) get 30%
    assert state.economy_col.update_one.await_args_list[0].args[1]["$set"]["wallet"] == 50 + 600 + 1200 + 240
    embed = message.edit.await_args.kwargs["embed"]
    assert any("+30% coins" in field.value for field in embed.fields)
    assert any(greeting in embed.footer.text for greeting in xmas.GREETINGS)


async def test_robbing_never_takes_more_from_the_victim(wallet, monkeypatch, jobs_cog):
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 1000, "inventory": []}))
    state.economy_col.find_one.return_value = {"wallet": 1000}
    ctx = make_ctx()
    victim = SimpleNamespace(id=43, display_name="Goose", mention="<@43>", bot=False)
    await jobs_cog.attack.callback(jobs_cog, ctx, victim)
    taken = econ.subtract_balance.await_args.args[2]
    assert wallet == [taken + taken * 30 // 100]
    assert "+30% coins" in said(ctx)


def test_moving_coins_around_is_never_boosted():
    """Otherwise two people could pass the same coins back and forth and create more every time."""
    source = (PROJECT_ROOT / "cogs" / "giveaways_polls.py").read_text(encoding="utf-8")
    assert "xmas.boost" not in source  # drops, addmoney
    source = (PROJECT_ROOT / "cogs" / "economy.py").read_text(encoding="utf-8")
    for command in ("withdraw", "deposit", "give"):
        body = re.search(rf"async def {command}\(self.*?(?=\n    @)", source, re.DOTALL).group(0)
        assert "xmas." not in body, command


# === greetings ================================================================


async def test_every_economy_command_gets_a_greeting(economy_cog, jobs_cog, games_cog, shop_cog):
    """Runs the hook the way discord.py does before a command."""
    all_commands = [command for cog in (economy_cog, jobs_cog, games_cog, shop_cog) for command in cog.get_commands()]
    assert len(all_commands) > 30
    for command in all_commands:
        ctx = make_ctx()
        original, ctx.cog, ctx.command, ctx.bot = ctx.send, command.cog, command, command.cog.bot
        await command.call_before_hooks(ctx)
        await ctx.send(embed=discord.Embed(title="Hi").set_footer(text="Page 1"))
        footer = original.await_args.kwargs["embed"].footer.text
        assert footer.startswith("Page 1 • "), command.name
        assert any(greeting in footer for greeting in xmas.GREETINGS), command.name


async def test_text_gets_one_greeting_and_errors_get_none():
    ctx = make_ctx()
    original = ctx.send
    await xmas.cog_before_invoke(None, ctx)
    for text in ("❌ Nope", "You worked", "One more thing"):
        await ctx.send(text)
    sent = [call.args[0] for call in original.await_args_list]
    assert (sent[0], sent[2]) == ("❌ Nope", "One more thing")
    assert sent[1].startswith("You worked\n-# ")


async def test_long_messages_stay_within_discords_limit():
    ctx = make_ctx()
    original = ctx.send
    await xmas.cog_before_invoke(None, ctx)
    await ctx.send("x" * 1995)
    assert original.await_args.args[0] == "x" * 1995
    assert xmas.ai_reply("x" * 1995) == "x" * 1995


async def test_leaderboard_pages_keep_the_greeting():
    """Its buttons redraw the embed without going through ctx.send."""

    @xmas.festive
    async def render():
        return discord.Embed(title="Leaderboard")

    footer = (await render()).footer.text
    assert any(greeting in footer for greeting in xmas.GREETINGS)


async def test_hook_does_nothing_when_the_theme_is_off(monkeypatch):
    monkeypatch.setattr(xmas, "CHRISTMAS_ENABLED", False)
    ctx = make_ctx()
    original = ctx.send
    await xmas.cog_before_invoke(None, ctx)
    assert ctx.send is original


def test_greeting_is_only_added_once():
    embed = xmas.decorate(discord.Embed(title="Hi"))
    footer = embed.footer.text
    assert xmas.decorate(embed).footer.text == footer


# === DuckGPT ==================================================================


def test_duckgpt_is_festive():
    assert "Christmas" in xmas.ai_note()
    reply = xmas.ai_reply("Quack!")
    assert reply.startswith("Quack!\n-# ")
    assert "system_prompt += xmas.ai_note()" in Path(duckgpt.__file__).read_text(encoding="utf-8")


# === easy to remove ===========================================================


def test_every_line_of_the_theme_is_tagged():
    """Removing the theme means deleting the tagged lines, so nothing may use it on an untagged line."""
    files = [*PROJECT_ROOT.glob("cogs/*.py"), *PROJECT_ROOT.glob("core/*.py")]
    used = 0
    for path in files:
        if path.name == "christmas.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\bxmas\b|\bchristmas\b", line):
                used += 1
                assert line.endswith("  # 🎄 CHRISTMAS"), f"{path.name}:{number}"
    assert used > 40
