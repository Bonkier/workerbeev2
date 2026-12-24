# SPDX-License-Identifier: GPL-3.0-or-later
"""What Schema mode knows of the run that is open in the game, kept on disk so
that a stopped run goes on where it was."""
import json
import logging
import os

from ..utils.datadir import wb_data_dir

NAME = "schema_memory.json"


def file():
    return os.path.join(wb_data_dir(), NAME)


def load():
    try:
        with open(file(), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logging.warning("Schema: %s cannot be read (%s), starting without it", NAME, type(e).__name__)
        return {}


def save(m):
    to = file()
    try:
        with open(to + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            json.dump(m, f, indent=1)
        os.replace(to + ".tmp", to)
    except OSError as e:
        logging.warning("Schema: %s cannot be written (%s)", NAME, e)
