"""The gifts of the shop's shelves in the game's Dark UI mode: the same art,
hung on another cell. Its pictures come out of the usual ones."""
import cv2
import numpy as np

from .utils.paths import DARK, PTH

_SAME = 14                  # how far a pixel may be off the plain cell to be it
_CELL, _ART = 4, 12         # up to here it is the cell, from here on it is art
_SPECK = 40                 # pixels: smaller spots of art are the cell's grain
_GAP = 5                    # and gaps up to this width belong to the art
_SALE, _SIDE = 0.745, 48    # the buy shelf's cells: their size, and the part compared
_CELLS: dict = {}


def _plain_cells():
    """The empty cell in the usual look, in the dark one, and there once its
    gift is uptied. Each has a rim around what a gift's picture shows of it."""
    if not _CELLS:
        usual = PTH["gift_cell"]
        _CELLS["all"] = [cv2.imread(path) for path in
                         (usual, DARK[usual], PTH["gift_cell_uptied"])]
    return _CELLS["all"]


def _place(cell, tpl):
    """Where on the plain cell the gift's picture was cut: the place most
    pixels agree on."""
    h, w = tpl.shape[:2]
    own, cell = tpl.astype(np.int16).reshape(-1, 3)[::5], cell.astype(np.int16)
    return max((int((np.abs(cell[y:y + h, x:x + w].reshape(-1, 3)[::5] - own)
                     .max(axis=1) <= _SAME).sum()), y, x)
               for y in range(cell.shape[0] - h + 1)
               for x in range(cell.shape[1] - w + 1))[1:]


def _art(tpl, cell):
    """How much of each pixel is art, 0 to 1: what is off the plain cell, with
    a pixel of play for its fine lines, and all that this closes in."""
    h, w = tpl.shape[:2]
    rim = cv2.copyMakeBorder(cell, 1, 1, 1, 1, cv2.BORDER_REPLICATE)
    off = np.min([cv2.absdiff(tpl, rim[y:y + h, x:x + w]).max(axis=2)
                  for y in range(3) for x in range(3)], axis=0)
    count, spots, stats, _mid = cv2.connectedComponentsWithStats(
        (off > (_CELL + _ART) / 2).astype(np.uint8))
    art = np.isin(spots, [i for i in range(1, count)
                          if stats[i, cv2.CC_STAT_AREA] >= _SPECK])
    ground = 1 - cv2.morphologyEx(
        cv2.copyMakeBorder(art.astype(np.uint8), *[_GAP] * 4, cv2.BORDER_CONSTANT),
        cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_GAP, _GAP)))
    cv2.floodFill(ground, None, (0, 0), 2)
    inside = ground[_GAP:-_GAP, _GAP:-_GAP] != 2
    return np.where(art, np.clip((off - float(_CELL)) / (_ART - _CELL), 0, 1), inside)


def _hung(tpl):
    """The dark cells, plain and uptied, with the gift on them, and where its
    picture lies there. None for a picture that is larger than a cell."""
    usual, *dark = _plain_cells()
    h, w = tpl.shape[:2]
    if h > usual.shape[0] or w > usual.shape[1]:
        return None
    y, x = _place(usual, tpl)
    part = (slice(y, y + h), slice(x, x + w))
    art = _art(tpl, usual[part])[..., None]
    cells = [cell.copy() for cell in dark]
    for cell in cells:
        cell[part] = (art * tpl + (1 - art) * cell[part]).round()
    return cells, part


def in_dark(tpl) -> tuple:
    """A gift's picture as the owned shelf shows it in the Dark UI mode, and as
    it does once the gift is uptied."""
    hung = _hung(tpl)
    return tuple(cell[hung[1]] for cell in hung[0]) if hung else (tpl, tpl)


def on_sale_in_dark(tpl):
    """The same for the buy shelf, None for a picture that does not fit."""
    hung = _hung(tpl)
    if not hung:
        return None
    cell = cv2.resize(hung[0][0], None, fx=_SALE, fy=_SALE, interpolation=cv2.INTER_LINEAR)
    y, x = ((side - _SIDE) // 2 for side in cell.shape[:2])
    return cell[y:y + _SIDE, x:x + _SIDE]
