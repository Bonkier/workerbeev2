# SPDX-License-Identifier: GPL-3.0-or-later
"""One start of Schema mode, from the button to the notice at its end."""
import logging

from ..utils import doctor, envcheck
from ..utils import os_windows_backend as gui
from ..utils import params as p
from ..utils import telemetry as tele
from . import hands as H
from .player import Done, Player, Stuck

STUCK = ("Schemacraft stopped: nothing led on from the screen the game was on. The open run is kept, "
         "press Start to go on with it. A picture of the screen is in WorkerBee's debug folder.")


def play_schema(options, settings, app, warning):
    """Plays the runs the options (settings section "schema") ask for. `settings` are the ones every
    run shares, `app` is the controller and `warning` shows a notice."""
    p.MOUSE_SPEED = int(settings.get("mouse_speed", 100) or 100)
    p.MACRO_PROFILE = str(settings.get("macro_profile", "SAFE") or "SAFE").upper()
    p.MACRO_RHYTHM = bool(settings.get("rhythm", True))
    p.APP = app
    p.WARNING = warning
    logging.info("Schemacraft started")
    tele.reset()
    tele.phase("Starting")
    player = None
    try:
        gui._advised_window_size = None         # a size that is still wrong is reported on every start
        H.ready()
        envcheck.run_start_check()
        player = Player(options)
        player.play()
    except Done as e:
        logging.info(str(e) or "All Schemacraft runs are done")
        if str(e):
            warning(f"Schemacraft: {e}")
    except H.Stopped:
        logging.info("Schemacraft stopped")
    except H.Refused as e:
        warning(str(e))
    except Stuck:
        doctor.note("schema", text=STUCK, raw=player.dump())
        warning(STUCK)
    except Exception:
        if player:
            player.dump()
        raise
    finally:
        if player:
            player.save()
        H.close()
