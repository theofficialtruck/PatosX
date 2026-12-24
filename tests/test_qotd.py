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

"""Question of the day: reading times and timezones, the schedule, the setup, the settings panel, posting,
and the scheduler."""

import copy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs import qotd
from core import permsHelperFuncs as perms
from core import state
from data.qotd_questions import QOTD_QUESTIONS

GUILD_ID, CHANNEL_ID, ROLE_ID, OWNER_ID = 111, 222, 333, 444


class FakeQotdCol:
    """In memory qotd collection with the calls the cog makes."""

    def __init__(self):
        self.docs = {}

    @staticmethod
    def _matches(doc, query):
        for key, wanted in query.items():
            if isinstance(wanted, dict):
                if key not in doc or not doc[key] <= wanted["$lte"]:
                    return False
            elif doc.get(key) != wanted:
                return False
        return True

    async def find_one(self, query):
        return next((copy.deepcopy(doc) for doc in self.docs.values() if self._matches(doc, query)), None)

    def find(self, query):
        found = [copy.deepcopy(doc) for doc in self.docs.values() if self._matches(doc, query)]
        return SimpleNamespace(to_list=AsyncMock(return_value=found))

    async def update_one(self, query, update, upsert=False):
        doc = next((doc for doc in self.docs.values() if self._matches(doc, query)), None)
        if doc is None:
            if not upsert:
                return SimpleNamespace(modified_count=0)
            doc = self.docs.setdefault(query["_id"], {"_id": query["_id"]})
        doc.update(copy.deepcopy(update["$set"]))
        return SimpleNamespace(modified_count=1)


@pytest.fixture
def col(monkeypatch):
    fake = FakeQotdCol()
    monkeypatch.setattr(state, "qotd_col", fake)
    monkeypatch.setattr(perms, "log_action", AsyncMock())
    monkeypatch.setattr(qotd, "_post_locks", {})
    return fake


@pytest.fixture
def guild():
    channel = MagicMock(spec=discord.TextChannel, id=CHANNEL_ID, mention=f"<#{CHANNEL_ID}>")
    channel.permissions_for.return_value = discord.Permissions.all()
    channel.send = AsyncMock(return_value=SimpleNamespace(create_thread=AsyncMock()))
    role = MagicMock(spec=discord.Role, id=ROLE_ID, mention=f"<@&{ROLE_ID}>", mentionable=True)
    role.is_default.return_value = False
    server = MagicMock(spec=discord.Guild, id=GUILD_ID)
    server.get_channel.side_effect = lambda channel_id: channel if channel_id == CHANNEL_ID else None
    server.get_role.side_effect = lambda role_id: role if role_id == ROLE_ID else None
    server.channel, server.role = channel, role
    return server


def make_settings(**changes):
    return {
        "_id": str(GUILD_ID),
        "guild": str(GUILD_ID),
        "channel_id": CHANNEL_ID,
        "time": "09:00",
        "timezone": "UTC",
        "frequency": "daily",
        "role_id": None,
        "thread": False,
        "enabled": True,
        "next_at": "2099-01-01T09:00:00+00:00",
        **changes,
    }


def make_interaction(user_id=OWNER_ID):
    done = {"value": False}

    def finish(*_args, **_kwargs):
        done["value"] = True

    response = SimpleNamespace(is_done=lambda: done["value"])
    for name in ("send_message", "edit_message", "send_modal", "defer"):
        setattr(response, name, AsyncMock(side_effect=finish))
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(edit=AsyncMock()),
        response=response,
        followup=SimpleNamespace(send=AsyncMock()),
        edit_original_response=AsyncMock(),
    )


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def button(panel, label):
    return next(item for item in panel.children if getattr(item, "label", None) == label)


def fields(embed):
    return {field.name: field.value for field in embed.fields}


# === reading what people type =================================================


@pytest.mark.parametrize(
    ("text", "clock"),
    [
        ("9am", "09:00"),
        ("9:30 PM", "21:30"),
        ("9:05 p.m.", "21:05"),
        ("12am", "00:00"),
        ("12 pm", "12:00"),
        ("21:30", "21:30"),
        ("7", "07:00"),
        (" 0:00 ", "00:00"),
        ("24:00", None),
        ("13pm", None),
        ("0am", None),
        ("9:60", None),
        ("soon", None),
        ("", None),
    ],
)
def test_parse_clock(text, clock):
    assert qotd.parse_clock(text) == clock


@pytest.mark.parametrize("clock", ["00:00", "00:05", "09:00", "12:00", "12:30", "23:59"])
def test_the_shown_time_can_be_typed_back_in(clock):
    assert qotd.parse_clock(qotd.describe_clock(clock)) == clock


@pytest.mark.parametrize(
    ("text", "zone"),
    [
        ("EST", "America/New_York"),
        ("america/new_york", "America/New_York"),
        ("New York", "America/New_York"),
        ("london", "Europe/London"),
        ("IST", "Asia/Kolkata"),
        ("UTC", "UTC"),
        ("UTC+2", "Etc/GMT-2"),
        ("gmt - 5", "Etc/GMT+5"),
        ("UTC+0", "Etc/GMT+0"),
        ("UTC+99", None),
        ("the moon", None),
        ("", None),
    ],
)
def test_parse_timezone(text, zone):
    found = qotd.parse_timezone(text)
    if text == "UTC+0":  # both names mean the same
        assert found in ("Etc/GMT+0", "Etc/GMT-0")
    else:
        assert found == zone


@pytest.mark.parametrize("zone", sorted({*qotd.TIMEZONE_ALIASES.values(), "Etc/GMT-2", "Etc/GMT+5"}))
def test_the_shown_timezone_can_be_typed_back_in(zone):
    assert qotd.parse_timezone(qotd.describe_timezone(zone)) == zone


def test_utc_offsets_point_the_right_way():
    due = qotd.next_send_at(make_settings(timezone=qotd.parse_timezone("UTC+2")), at("2026-01-05T00:00"))
    assert due == at("2026-01-05T07:00")


# === the schedule =============================================================


def test_next_question_is_today_or_tomorrow():
    assert qotd.next_send_at(make_settings(), at("2026-01-05T08:59")) == at("2026-01-05T09:00")
    assert qotd.next_send_at(make_settings(), at("2026-01-05T09:00")) == at("2026-01-06T09:00")


def test_local_time_stays_put_when_the_clocks_change():
    settings = make_settings(timezone="America/New_York")
    assert qotd.next_send_at(settings, at("2026-03-07T15:00")) == at("2026-03-08T13:00")  # summer time starts
    assert qotd.next_send_at(settings, at("2026-03-06T15:00")) == at("2026-03-07T14:00")


@pytest.mark.parametrize("night", ["2026-03-08", "2026-11-01"])
def test_times_that_are_skipped_or_happen_twice_still_send_once_a_day(night):
    settings = make_settings(timezone="America/New_York", time="02:30" if night == "2026-03-08" else "01:30")
    now, sent = at(f"{night}T00:00") - timedelta(days=1), []
    for _ in range(4):
        now = qotd.next_send_at(settings, now)
        settings["last_sent_date"] = now.astimezone(qotd.pytz.timezone("America/New_York")).date().isoformat()
        sent.append(settings["last_sent_date"])
    assert len(set(sent)) == 4


def test_weekdays_skip_the_weekend():
    friday_after = at("2026-01-09T10:00")
    assert qotd.next_send_at(make_settings(frequency="weekdays"), friday_after) == at("2026-01-12T09:00")


@pytest.mark.parametrize(("frequency", "day"), [("daily", 6), ("every2", 7), ("every3", 8), ("weekly", 12)])
def test_frequency_counts_from_the_last_question(frequency, day):
    settings = make_settings(frequency=frequency, last_sent_date="2026-01-05")
    assert qotd.next_send_at(settings, at("2026-01-05T09:00")) == at(f"2026-01-{day:02d}T09:00")


# === choosing questions =======================================================


def test_built_in_questions_are_unique_and_fit():
    assert len(QOTD_QUESTIONS) == len(set(QOTD_QUESTIONS)) >= 100
    assert all(len(question) <= qotd.MAX_QUESTION_LENGTH for question in QOTD_QUESTIONS)


def test_own_questions_go_first_and_nothing_repeats_until_all_were_asked():
    custom, used, asked = ["Mine 1?", "Mine 2?"], [], []
    total = len(custom) + len(QOTD_QUESTIONS)
    for _ in range(total):
        question, used = qotd.pick_question(custom, used)
        asked.append(question)
    assert set(asked[:2]) == set(custom)
    assert len(set(asked)) == total
    again, used = qotd.pick_question(custom, used)
    assert again != asked[-1]
    assert used == [asked[-1], again]


def test_deleted_questions_are_forgotten():
    _, used = qotd.pick_question([], ["A deleted one?"])
    assert "A deleted one?" not in used


def test_parse_custom_questions():
    assert qotd.parse_custom_questions(" One? \n\nTwo?\nOne?\n") == ["One?", "Two?"]


# === setup ====================================================================


async def test_first_use_walks_through_the_setup_and_schedules(col, guild, qotd_cog):
    ctx = SimpleNamespace(author=SimpleNamespace(id=OWNER_ID), guild=guild, send=AsyncMock())
    await qotd_cog.qotd.callback(qotd_cog, ctx)
    sent = ctx.send.await_args.kwargs
    assert not sent.get("ephemeral")
    panel = sent["view"]
    assert panel.in_setup
    assert [item.label for item in panel.children] == ["Start Setup", "Cancel"]

    await button(panel, "Start Setup").callback(make_interaction())
    assert panel.screen == "channel"
    await panel.pick_channel(make_interaction(), CHANNEL_ID)
    assert panel.screen == "time"
    modal = qotd.TimeModal(panel)
    modal.clock_input._value, modal.zone_input._value = "9:30 pm", "EST"
    await modal.on_submit(make_interaction())
    assert panel.screen == "frequency"
    await panel.accept(make_interaction(), "frequency", {"frequency": "weekdays"})
    assert panel.screen == "role"
    await panel.pick_role(make_interaction(), guild.role)
    assert panel.screen == "thread"
    assert col.docs == {}  # nothing is saved before the last step
    last = make_interaction()
    await button(panel, "Yes").callback(last)

    saved = col.docs[str(GUILD_ID)]
    expected = {
        "channel_id": CHANNEL_ID,
        "time": "21:30",
        "timezone": "America/New_York",
        "frequency": "weekdays",
        "role_id": ROLE_ID,
        "thread": True,
        "enabled": True,
    }
    assert {key: saved[key] for key in expected} == expected
    assert datetime.fromisoformat(saved["next_at"]) > datetime.now(UTC)
    assert not panel.in_setup
    due = int(datetime.fromisoformat(saved["next_at"]).timestamp())
    assert f"<t:{due}:F>" in fields(last.response.edit_message.await_args.kwargs["embed"])["⏭️ Next Question"]


async def test_later_uses_show_the_settings_and_the_next_question(col, guild, qotd_cog):
    col.docs[str(GUILD_ID)] = make_settings(role_id=ROLE_ID, custom=["Mine?"], posted=4)
    ctx = SimpleNamespace(author=SimpleNamespace(id=OWNER_ID), guild=guild, send=AsyncMock())
    await qotd_cog.qotd.callback(qotd_cog, ctx)
    sent = ctx.send.await_args.kwargs
    assert not sent.get("ephemeral")
    shown = fields(sent["embed"])
    assert "<t:4070941200:F>" in shown["⏭️ Next Question"]
    assert shown["📺 Channel"] == f"<#{CHANNEL_ID}>"
    assert shown["⏰ Time"] == "9:00 AM (UTC)"
    assert shown["🔔 Ping"] == f"<@&{ROLE_ID}>"
    assert "1 of your own" in shown["📝 Questions"]
    assert "⚠️ Needs Attention" not in shown
    labels = {item.label for item in sent["view"].children}
    assert labels == {"Channel", "How Often", "Ping", "Threads", "Time", "My Questions", "Send One Now", "Pause"}


async def test_qotd_needs_the_config_permission_and_staff(qotd_cog):
    assert len(qotd_cog.qotd.checks) == 2


# === settings panel ===========================================================


@pytest.fixture
def panel_for(col, guild):
    def make(**changes):
        col.docs[str(GUILD_ID)] = make_settings(**changes)
        return qotd.QotdPanel(OWNER_ID, guild, col.docs[str(GUILD_ID)])

    return make


async def test_changing_the_time_reschedules(col, panel_for):
    panel = panel_for()
    modal = qotd.TimeModal(panel)
    assert modal.clock_input.default == "9:00 AM"
    modal.clock_input._value, modal.zone_input._value = "10:15", "London"
    await modal.on_submit(make_interaction())
    saved = col.docs[str(GUILD_ID)]
    assert (saved["time"], saved["timezone"]) == ("10:15", "Europe/London")
    assert saved["next_at"] < "2099"
    assert panel.screen == "panel"


@pytest.mark.parametrize(("clock", "zone"), [("late", "UTC"), ("9am", "Narnia")])
async def test_wrong_times_change_nothing(col, panel_for, clock, zone):
    modal = qotd.TimeModal(panel_for())
    modal.clock_input._value, modal.zone_input._value = clock, zone
    interaction = make_interaction()
    await modal.on_submit(interaction)
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]
    assert col.docs[str(GUILD_ID)] == make_settings()


async def test_changing_the_channel_keeps_the_schedule(col, guild, panel_for):
    panel = panel_for(last_error="old problem")
    await panel.pick_channel(make_interaction(), CHANNEL_ID)
    assert col.docs[str(GUILD_ID)]["next_at"] == make_settings()["next_at"]
    assert col.docs[str(GUILD_ID)]["last_error"] is None


async def test_channel_without_permissions_is_refused(guild, panel_for):
    panel = panel_for()
    guild.channel.permissions_for.return_value = discord.Permissions(view_channel=True, embed_links=True)
    interaction = make_interaction()
    await panel.pick_channel(interaction, CHANNEL_ID)
    assert "Send Messages" in interaction.response.send_message.await_args.args[0]
    assert "Send Messages" in fields(panel.embed())["⚠️ Needs Attention"]


async def test_everyone_is_never_pinged(guild, panel_for):
    guild.role.is_default.return_value = True
    interaction = make_interaction()
    await panel_for().pick_role(interaction, guild.role)
    assert "@everyone" in interaction.response.send_message.await_args.args[0]


async def test_pause_and_resume(col, panel_for):
    panel = panel_for()
    await button(panel, "Pause").callback(make_interaction())
    assert col.docs[str(GUILD_ID)]["enabled"] is False
    assert "Paused" in fields(panel.embed())["⏭️ Next Question"]
    await button(panel, "Resume").callback(make_interaction())
    assert col.docs[str(GUILD_ID)]["enabled"] is True


async def test_own_questions_can_be_edited(col, panel_for):
    panel = panel_for(custom=["Old?"])
    modal = qotd.QuestionsModal(panel)
    assert modal.questions_input.default == "Old?"
    modal.questions_input._value = "New?\nOther?"
    await modal.on_submit(make_interaction())
    assert col.docs[str(GUILD_ID)]["custom"] == ["New?", "Other?"]
    modal.questions_input._value = "x" * (qotd.MAX_QUESTION_LENGTH + 1)
    interaction = make_interaction()
    await modal.on_submit(interaction)
    assert "too long" in interaction.response.send_message.await_args.args[0]


async def test_send_now_posts_without_touching_the_schedule(col, guild, panel_for):
    panel = panel_for()
    interaction = make_interaction()
    await button(panel, "Send One Now").callback(interaction)
    guild.channel.send.assert_awaited_once()
    saved = col.docs[str(GUILD_ID)]
    assert (saved["posted"], saved["next_at"]) == (1, make_settings()["next_at"])
    assert "posted" in interaction.edit_original_response.await_args.kwargs["embed"].description


async def test_only_the_person_who_opened_the_panel_can_use_it(panel_for):
    panel = panel_for()
    assert await panel.interaction_check(make_interaction()) is True
    stranger = make_interaction(user_id=999)
    assert await panel.interaction_check(stranger) is False
    stranger.response.send_message.assert_awaited_once()


async def test_a_form_sent_after_the_panel_expired_is_refused(col, panel_for):
    panel = panel_for()
    panel.stop()
    interaction = make_interaction()
    await panel.accept(interaction, "channel", {"channel_id": 1})
    assert "expired" in interaction.response.send_message.await_args.args[0]
    assert col.docs[str(GUILD_ID)]["channel_id"] == CHANNEL_ID


async def test_expired_panel_disables_its_buttons(panel_for):
    panel = panel_for()
    panel.message = SimpleNamespace(edit=AsyncMock())
    await panel.on_timeout()
    assert all(item.disabled for item in panel.children)
    panel.message.edit.assert_awaited_once()


async def test_role_problems_are_shown(guild, panel_for):
    assert "Deleted" in panel_for(role_id=1).role_text()
    guild.role.mentionable = False
    guild.me.guild_permissions.mention_everyone = False
    assert "not allowed" in panel_for(role_id=ROLE_ID).role_text()


@pytest.mark.parametrize(("label", "modal"), [("Time", qotd.TimeModal), ("My Questions", qotd.QuestionsModal)])
async def test_buttons_open_their_form(panel_for, label, modal):
    interaction = make_interaction()
    await button(panel_for(), label).callback(interaction)
    assert isinstance(interaction.response.send_modal.await_args.args[0], modal)


@pytest.mark.parametrize("answered", [False, True])
async def test_unexpected_errors_are_answered(panel_for, answered):
    interaction = make_interaction()
    if answered:
        await interaction.response.defer()
    await panel_for().on_error(interaction, RuntimeError("boom"), None)
    send = interaction.followup.send if answered else interaction.response.send_message
    send.assert_awaited_once()


async def test_cancel_saves_nothing(col, guild):
    panel = qotd.QotdPanel(OWNER_ID, guild, None)
    await button(panel, "Cancel").callback(make_interaction())
    assert panel.is_finished()
    assert col.docs == {}


async def test_every_screen_fits_discords_limits(guild, panel_for):
    setup = qotd.QotdPanel(OWNER_ID, guild, None)
    for panel, screens in ((setup, ("intro", *qotd.SETUP_STEPS)), (panel_for(), ("panel", *qotd.SETUP_STEPS))):
        for screen in screens:
            panel.screen = screen
            panel.build()
            rows = panel.to_components()
            assert 1 <= len(rows) <= 5, screen
            assert all(len(row["components"]) <= 5 for row in rows), screen
            embed = panel.embed()
            assert embed.title
            assert len(embed) <= 6000
            assert all(0 < len(field.value) <= 1024 for field in embed.fields)
    for modal in (qotd.TimeModal(panel_for()), qotd.QuestionsModal(panel_for())):
        data = modal.to_dict()
        assert len(data["title"]) <= 45
        for label in data["components"]:
            assert len(label["label"]) <= 45
            assert len(label.get("description") or "") <= 100
            assert len(label["component"].get("placeholder") or "") <= 100


# === posting ==================================================================


async def test_post_pings_only_the_chosen_role_and_opens_a_thread(col, guild):
    col.docs[str(GUILD_ID)] = make_settings(role_id=ROLE_ID, thread=True, custom=["Best duck?"], posted=6)
    assert await qotd.post_question(guild) == (True, None)
    sent = guild.channel.send.await_args.kwargs
    assert sent["content"] == f"<@&{ROLE_ID}>"
    assert sent["embed"].title.endswith("#7")
    assert "Best duck?" in sent["embed"].description
    mentions = sent["allowed_mentions"]
    assert (mentions.everyone, mentions.users, mentions.roles) == (False, False, [guild.role])
    guild.channel.send.return_value.create_thread.assert_awaited_once_with(name="QOTD #7: Best duck?")
    assert col.docs[str(GUILD_ID)]["used"] == ["Best duck?"]


async def test_failed_post_is_reported_and_doesnt_use_up_the_question(col, guild):
    col.docs[str(GUILD_ID)] = make_settings(custom=["Best duck?"])
    guild.channel.send.side_effect = RuntimeError("nope")
    posted, problem = await qotd.post_question(guild)
    saved = col.docs[str(GUILD_ID)]
    assert not posted
    assert saved["last_error"] == problem
    assert "used" not in saved


async def test_thread_problem_is_reported_but_the_question_counts(col, guild):
    col.docs[str(GUILD_ID)] = make_settings(thread=True)
    guild.channel.send.return_value.create_thread.side_effect = RuntimeError("nope")
    posted, problem = await qotd.post_question(guild)
    assert posted
    assert "thread" in problem
    assert col.docs[str(GUILD_ID)]["posted"] == 1


async def test_nothing_is_posted_before_setup(col, guild):
    assert (await qotd.post_question(guild))[0] is False
    guild.channel.send.assert_not_awaited()


async def test_deleted_channel_is_reported(col, guild):
    col.docs[str(GUILD_ID)] = make_settings(channel_id=1)
    posted, problem = await qotd.post_question(guild)
    assert not posted
    assert "doesn't exist" in problem


# === the scheduler ============================================================


@pytest.fixture
def scheduler(col, guild, qotd_cog, monkeypatch):
    monkeypatch.setattr(qotd_cog.bot, "get_guild", lambda guild_id: guild if guild_id == GUILD_ID else None)
    return qotd_cog


def due(**ago):
    return qotd.to_iso(datetime.now(UTC) - timedelta(**ago))


async def test_due_question_is_posted_once(col, guild, scheduler):
    col.docs[str(GUILD_ID)] = make_settings(next_at=due(seconds=10))
    await scheduler.qotd_loop()
    await scheduler.qotd_loop()
    guild.channel.send.assert_awaited_once()
    assert datetime.fromisoformat(col.docs[str(GUILD_ID)]["next_at"]) > datetime.now(UTC)


async def test_two_schedulers_cant_post_the_same_question(col, guild, scheduler):
    settings = make_settings(next_at=due(seconds=10))
    col.docs[str(GUILD_ID)] = copy.deepcopy(settings)
    await scheduler.send_due(settings, datetime.now(UTC))
    await scheduler.send_due(settings, datetime.now(UTC))
    guild.channel.send.assert_awaited_once()


@pytest.mark.parametrize(("hours", "posts"), [(11, 1), (13, 0)])
async def test_question_missed_while_offline(col, guild, scheduler, hours, posts):
    col.docs[str(GUILD_ID)] = make_settings(next_at=due(hours=hours))
    await scheduler.qotd_loop()
    assert guild.channel.send.await_count == posts
    assert datetime.fromisoformat(col.docs[str(GUILD_ID)]["next_at"]) > datetime.now(UTC)


async def test_paused_and_future_questions_wait(col, guild, scheduler):
    col.docs[str(GUILD_ID)] = make_settings(enabled=False, next_at=due(minutes=1))
    await scheduler.qotd_loop()
    col.docs[str(GUILD_ID)] = make_settings()
    await scheduler.qotd_loop()
    guild.channel.send.assert_not_awaited()


async def test_server_the_bot_cant_see_right_now_is_left_alone(col, guild, scheduler):
    scheduler.bot.get_guild = lambda _guild_id: None
    settings = make_settings(next_at=due(minutes=1))
    col.docs[str(GUILD_ID)] = copy.deepcopy(settings)
    await scheduler.qotd_loop()
    assert col.docs[str(GUILD_ID)] == settings


async def test_database_outage_doesnt_stop_the_scheduler(scheduler, monkeypatch):
    monkeypatch.setattr(state, "qotd_col", SimpleNamespace(find=lambda _query: 1 / 0))
    await scheduler.qotd_loop()


async def test_one_broken_server_doesnt_stop_the_others(col, guild, scheduler):
    col.docs["999"] = make_settings(_id="999", timezone="Broken/Zone", next_at=due(minutes=2))
    scheduler.bot.get_guild = lambda _guild_id: guild
    col.docs[str(GUILD_ID)] = make_settings(next_at=due(minutes=1))
    await scheduler.qotd_loop()
    guild.channel.send.assert_awaited_once()


async def test_scheduler_starts_when_ready_and_stops_on_unload(scheduler, monkeypatch):
    monkeypatch.setattr(scheduler.bot, "wait_until_ready", AsyncMock())
    assert not scheduler.qotd_loop.is_running()
    await scheduler.on_ready()
    await scheduler.on_ready()  # reconnects fire it again
    assert scheduler.qotd_loop.is_running()
    scheduler.cog_unload()
