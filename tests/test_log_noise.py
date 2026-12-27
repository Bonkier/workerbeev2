# SPDX-License-Identifier: GPL-3.0-or-later
"""The Logs page's DEBUG view sets the root logger to DEBUG. Two libraries
then wrote a line per call (the capture library on every COM release, the
Discord client on every websocket frame), thousands a minute, and a user's
game.log held ninety seconds of a run."""
import logging


def test_the_log_goes_on_while_another_program_has_it_open(tmp_path, monkeypatch):
    """A full one gets another name, which Windows doesn't allow then."""
    import v2_launcher
    monkeypatch.setattr(v2_launcher, "_quiet_libraries", lambda: None)
    monkeypatch.setattr(v2_launcher, "_mirror_log", lambda *_a: "")
    root, log = logging.getLogger(), tmp_path / "game.log"
    level, others = root.level, list(root.handlers)
    log.write_bytes(b"x" * (2 * 1024 * 1024 - 20) + b"\n")
    try:
        with open(log, encoding="utf-8"):
            v2_launcher._setup_logging(str(tmp_path))
            logging.warning("the first line")
            logging.warning("the second line")
        said = log.read_text(encoding="utf-8")
        assert "the first line" in said and "the second line" in said
        assert not (tmp_path / "game.log.1").exists()
        logging.warning("the third line")
        assert "the second line" in (tmp_path / "game.log.1").read_text(encoding="utf-8")
        assert log.read_text(encoding="utf-8").endswith("the third line\n")
    finally:
        for handler in [one for one in root.handlers if one not in others]:
            root.removeHandler(handler)
            handler.close()
        root.setLevel(level)


def test_library_chatter_stays_out_of_the_log_on_debug():
    import v2_launcher
    root = logging.getLogger()
    before = root.level
    saved = {name: logging.getLogger(name).level for name in ("comtypes", "discord", "asyncio")}
    try:
        root.setLevel(logging.DEBUG)             # the Logs page's DEBUG view
        v2_launcher._quiet_libraries()
        assert not logging.getLogger("comtypes._post_coinit.unknwn").isEnabledFor(logging.DEBUG)
        assert not logging.getLogger("comtypes").isEnabledFor(logging.INFO)
        assert not logging.getLogger("discord.gateway").isEnabledFor(logging.DEBUG)
        assert logging.getLogger("discord.client").isEnabledFor(logging.INFO)
        assert logging.getLogger("wbcore.utils.paths").isEnabledFor(logging.DEBUG)
    finally:
        root.setLevel(before)
        for name, level in saved.items():
            logging.getLogger(name).setLevel(level)
