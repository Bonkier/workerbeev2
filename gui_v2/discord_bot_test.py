# SPDX-License-Identifier: GPL-3.0-or-later
"""One-shot Discord connectivity test via REST (no gateway needed)."""

import logging

logger = logging.getLogger(__name__)

_API = "https://discord.com/api/v10"
_DEFAULT_MSG = "Hello from WorkerBee! This channel works, so runs can be started from here."


def test_post(token: str, channel_id: str, content: str = _DEFAULT_MSG):
    """Post `content` to `channel_id`; return (ok, message)."""
    token = (token or "").strip()
    channel_id = str(channel_id or "").strip()
    if not token:
        return False, "The bot's token is missing."
    if not channel_id.isdigit():
        return False, "The channel's ID is missing. It's a long number."

    try:
        import requests
    except Exception:
        return False, "The test can't run: the 'requests' library is missing."

    try:
        resp = requests.post(
            f"{_API}/channels/{channel_id}/messages",
            headers={
                "Authorization": f"Bot {token}",
                "Content-Type": "application/json",
            },
            json={"content": content},
            timeout=15,
        )
    except requests.RequestException as exc:
        return False, f"Discord can't be reached: {exc}"

    if 200 <= resp.status_code < 300:
        return True, "A test message is out. Have a look at the channel!"
    if resp.status_code == 401:
        return False, "Discord doesn't know that token (401)."
    if resp.status_code == 403:
        return False, ("The bot isn't allowed in there (403). Invite it to the server "
                       "and let it post in that channel.")
    if resp.status_code == 404:
        return False, "That channel wasn't found (404). Check its ID."
    if resp.status_code == 429:
        return False, "That was a bit much for Discord (429). Try again in a minute."

    detail = ""
    try:
        detail = str(resp.json().get("message", "")).strip()
    except Exception:
        detail = ""
    return False, f"That didn't work ({resp.status_code})" + (f": {detail}" if detail else ".")
