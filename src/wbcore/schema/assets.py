# SPDX-License-Identifier: GPL-3.0-or-later
"""The pictures, places and sample digits Schema mode reads the game with
(ImageAssets/schema)."""
import json
import os
from functools import lru_cache

import cv2

from ..utils.paths import BASE_PATH

FOLDER = os.path.join(BASE_PATH, "ImageAssets", "schema")


def path(name):
    return os.path.join(FOLDER, name)


@lru_cache(maxsize=None)
def picture(name, flags=cv2.IMREAD_COLOR):
    """One of the folder's pictures, shared by its readers: not to be written to."""
    img = cv2.imread(path(name), flags)
    if img is None:
        raise FileNotFoundError(path(name))
    return img


def table(name):
    with open(path(name), encoding="utf-8") as f:
        return json.load(f)
