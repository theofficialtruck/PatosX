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

"""/addmoney answers publicly, also when something goes wrong."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from discord.ext import commands

from core import economyHelperFuncs as econ
from core import permsHelperFuncs as perms
from core import state

OWNER_ID, USER_ID = 1, 123456789012345678


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setattr(state, "economy_col", SimpleNamespace(update_one=AsyncMock()))
    monkeypatch.setattr(econ, "get_user", AsyncMock(return_value={"wallet": 0, "bank": 50}))
    monkeypatch.setattr(perms, "log_action", AsyncMock())
    return SimpleNamespace(
        author=SimpleNamespace(id=OWNER_ID, display_name="Duck"),
        guild=SimpleNamespace(id=7, owner_id=OWNER_ID, get_member=lambda _uid: None),
        command=SimpleNamespace(name="addmoney"),
        interaction=SimpleNamespace(),
        message=None,
        defer=AsyncMock(),
        send=AsyncMock(),
    )


async def test_result_is_public(ctx, giveaways_cog):
    await giveaways_cog.addmoney.callback(giveaways_cog, ctx, "1k", users=f"<@{USER_ID}>")
    ctx.defer.assert_awaited_once_with(ephemeral=False)
    ctx.send.assert_awaited_once()
    assert ctx.send.await_args.kwargs["ephemeral"] is False
    assert "1,050" in ctx.send.await_args.args[0]
    state.economy_col.update_one.assert_awaited_once_with({"_id": f"7-{USER_ID}"}, {"$set": {"bank": 1050}})


@pytest.mark.parametrize(("amount", "users"), [("lots", f"<@{USER_ID}>"), ("100", "nobody")])
async def test_wrong_input_is_answered_publicly(ctx, giveaways_cog, amount, users):
    await giveaways_cog.addmoney.callback(giveaways_cog, ctx, amount, users=users)
    ctx.send.assert_awaited_once()
    assert not ctx.send.await_args.kwargs.get("ephemeral")
    state.economy_col.update_one.assert_not_awaited()


@pytest.mark.parametrize("error", [commands.BadArgument("bad"), RuntimeError("boom")])
async def test_errors_are_answered_publicly(ctx, giveaways_cog, monkeypatch, error):
    monkeypatch.setattr(giveaways_cog.bot, "get_prefix", AsyncMock(return_value="?"))
    await giveaways_cog.addmoney_error(ctx, error)
    ctx.send.assert_awaited_once()
    assert not ctx.send.await_args.kwargs.get("ephemeral")
