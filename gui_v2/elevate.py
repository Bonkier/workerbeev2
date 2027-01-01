# SPDX-License-Identifier: GPL-3.0-or-later
"""WorkerBee opens as administrator: Auto open LC and some repairs of the
debug tool need it. Windows asks at every start, and after a no WorkerBee
opens without it and says what doesn't work then."""
import ctypes
import logging
import os
import subprocess
import sys

ASKED = "--asked-admin"         # this start comes out of the question: it isn't asked again
PLAIN = "--no-admin"            # no question, and no word about it
# The user's own LOCALAPPDATA. With the password of another account Windows
# starts WorkerBee as that one, which has other settings.
DATA = "--local-data="

TITLE = "Not open with admin"
TEXT = ('The "Auto open LC" toggle will not work, and the debug tools will only work partially.'
        "\n\nOpen WorkerBee with admin for these features.")

SHELL = ctypes.windll.shell32.ShellExecuteW
_warned = False


def is_admin() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def ask_windows(*flags, shell=None) -> bool:
    """Start this WorkerBee once more, as administrator. False when Windows or
    the user said no."""
    command = [os.path.abspath(sys.executable)]
    if not getattr(sys, "frozen", False):
        command.append(os.path.abspath(sys.argv[0]))
    answer = (shell or SHELL)(None, "runas", command[0], subprocess.list2cmdline(
        command[1:] + [*flags, ASKED, DATA + os.environ.get("LOCALAPPDATA", "")]),
        os.path.dirname(command[-1]), 1)
    return int(answer or 0) > 32


def takes_over(shell=None) -> bool:
    """Before anything else is loaded: True when a WorkerBee that is open as
    administrator comes in place of this one."""
    own = next((arg[len(DATA):] for arg in sys.argv if arg.startswith(DATA)), "")
    if own and os.path.isdir(own):
        os.environ["LOCALAPPDATA"] = own
    if is_admin() or {ASKED, PLAIN, "--preview"} & set(sys.argv):
        return False
    return ask_windows(*sys.argv[1:], shell=shell)


def restart(window, *flags, shell=None) -> bool:
    """The same with this WorkerBee's window up, which closes then."""
    from PySide6.QtCore import QTimer
    if not ask_windows(*flags, shell=shell):
        logging.info("No restart as administrator.")
        return False
    logging.info("WorkerBee restarts as administrator")
    QTimer.singleShot(0, window, window.close)
    return True


def warn(window) -> None:
    """Once a start, when WorkerBee isn't open as administrator."""
    global _warned
    if _warned or is_admin() or PLAIN in sys.argv:
        return
    _warned = True
    logging.info("WorkerBee isn't open as administrator.")
    from .dialogs import ask_choice
    if ask_choice(window, TEXT, TITLE, "Open as admin", "Continue anyway") == "primary":
        restart(window)
