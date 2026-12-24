# SPDX-License-Identifier: GPL-3.0-or-later
"""The Discord bot says how it stands: a token Discord refuses, no internet
or a closed channel is told where the bot is set up and in the debug tool."""
import asyncio
import threading
import types

import pytest
from PySide6.QtWidgets import QApplication

import discord_integration as B
from gui_v2 import settings_page
from tests.conftest import destroy
from tests.test_doctor import fine
from wbcore.utils import doctor

_app = QApplication.instance() or QApplication([])
discord = B.discord


def refusal(kind, status):
    return kind(types.SimpleNamespace(status=status, reason=""), "")


class Channel:
    """Fails with what `fails` holds, one error a message."""

    def __init__(self, *fails):
        self.fails, self.got = list(fails), 0

    async def send(self, *_a, **_k):
        if self.fails:
            raise self.fails.pop(0)
        self.got += 1


@pytest.fixture
def bot(monkeypatch):
    """A bot whose Discord is `plan`: an error of the login, or its channel."""
    class Client:
        user = "bee"

        def __init__(self, *_a, **_k):
            pass

        def event(self, call):
            setattr(self, call.__name__, call)

        def add_view(self, _view):
            pass

        def get_channel(self, _id):
            return bot.plan if isinstance(bot.plan, Channel) else None

        async def fetch_channel(self, _id):
            raise bot.lost

        async def start(self, _token):
            if isinstance(bot.plan, Exception):
                raise bot.plan
            if bot.plan is None and bot.lost is None:
                return
            await self.on_ready()
            await asyncio.sleep(0.05)
            bot._update_task.cancel()

    monkeypatch.setattr(B.commands, "Bot", Client)
    heard = []
    bot = B.DiscordBot("token", "12", 5, {}, lambda: {}, lambda: None, "", on_state=lambda: heard.append(bot.state))
    bot.plan, bot.lost, bot.heard = None, None, heard
    return bot


def life(bot) -> list:
    assert bot.start()
    bot._thread.join(5)
    assert not bot.is_running()
    return bot.heard


@pytest.mark.parametrize("error, state", [
    (discord.LoginFailure("Improper token has been passed."), "refused"),
    (OSError("no route"), "offline"), (asyncio.TimeoutError(), "offline"),
    (RuntimeError("something else"), "failed"), (None, "off")])
def test_a_login_that_fails_says_why(bot, error, state):
    bot.plan = error
    assert life(bot) == ["connecting", state]


@pytest.mark.parametrize("error, state", [
    (refusal(discord.NotFound, 404), "no_channel"), (refusal(discord.Forbidden, 403), "not_allowed")])
def test_a_channel_that_cannot_be_opened_is_told(bot, error, state):
    bot.lost = error
    assert life(bot) == ["connecting", "ready", state, "off"]


def test_a_channel_that_takes_messages_again_is_fine(bot):
    bot.plan = Channel(refusal(discord.Forbidden, 403))
    assert life(bot) == ["connecting", "ready", "not_allowed", "ready", "off"]
    assert bot.plan.got == 1


def test_nobody_listening_does_not_stop_the_bot(bot):
    def gone():
        raise RuntimeError("the page is deleted")
    bot.plan, bot.on_state = Channel(), gone
    life(bot)
    assert bot.plan.got == 2 and bot.state == "off"


# --- the settings page --------------------------------------------------------------

@pytest.fixture
def page(monkeypatch):
    page = settings_page.SettingsPage()
    page._discord_enable.setChecked(True)
    page._discord_token.setText("token")
    page._discord_channel.setText("12")
    bot = types.SimpleNamespace(state="off", is_running=lambda: True, stop=lambda: None)
    monkeypatch.setattr(settings_page, "_discord_bot", bot)
    page.bot = bot
    yield page
    destroy(page)


def test_the_page_never_says_connected_when_discord_refused(page):
    seen = {}
    for state in ("connecting", "ready", "refused", "offline", "no_channel", "not_allowed", "failed", "off"):
        page.bot.state = state
        page._refresh_discord_status()
        seen[state] = page._discord_status.text()
    assert [s for s, text in seen.items() if text == "Connected"] == ["ready"]
    assert "token" in seen["refused"] and seen["off"] == "Enabled (not connected)"
    assert set(settings_page._BOT_STATES) == set(seen) - {"off"}


def test_the_page_says_what_the_bot_lacks_and_when_it_is_off(page):
    page._discord_channel.setText("")
    page._refresh_discord_status()
    assert "channel" in page._discord_status.text()
    page._discord_enable.setChecked(False)
    page.bot.state = "refused"
    page._refresh_discord_status()
    assert page._discord_status.text() == "Disabled"


def test_the_bots_thread_reaches_the_page(page):
    page.bot.state = "refused"
    t = threading.Thread(target=page._bot_state.emit)
    t.start()
    t.join()
    QApplication.processEvents()
    assert page._discord_status.text() == settings_page._BOT_STATES["refused"]


# --- the debug tool -------------------------------------------------------------------

def test_the_debug_tool_knows_every_state(page):
    for state in {"off", *settings_page._BOT_STATES}:
        (_name, said, good), = [r for r in doctor.rows(fine(discord=state)) if r[0] == "Discord bot"]
        found = doctor.review(fine(discord=state))
        assert bool(found) == (good is False) and said
        assert all(f["key"] == "discord" and f["level"] == "warn" and f["steps"] for f in found)
    assert not [r for r in doctor.rows(fine()) if r[0] == "Discord bot"]


def test_the_debug_tool_asks_the_bot(page, monkeypatch):
    from gui_v2 import debug_tool
    given = {}
    monkeypatch.setattr(doctor, "gather", lambda running, **more: given.update(more) or {})
    page.bot.state = "refused"
    debug_tool._facts(False)
    assert given["discord"] == "refused"
    monkeypatch.setattr(settings_page, "_discord_bot", None)
    debug_tool._facts(False)
    assert given["discord"] is None
