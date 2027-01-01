# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds the window's page: gui_v2/web/src into gui_v2/web/index.html and
gui_v2/web/art.js, the two files the app loads and the release carries.

    python tools/build_web.py

Run it after any change in gui_v2/web/src, in Help.txt, to the presets or to the pictures
in ImageAssets the page shows (gifts, graces, reward cards, portraits, keywords)."""

import base64
import glob
import importlib.util
import json
import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "src"), ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)
WEB = os.path.join(ROOT, "gui_v2", "web")
SRC = os.path.join(WEB, "src")
ART = os.path.join(ROOT, "ImageAssets")
# One scope, in this order; events.js starts the page.
PARTS = ("state", "lang", "ui", "fonts", "motion", "pages1", "schema", "pages2",
         "pages3", "overlay", "windows", "sheets", "host", "events")
FONTS = {"FONTR": "WorkerBeePixel-Regular", "FONTB": "WorkerBeePixel-Bold",
         "ROMR": "WorkerBeeRoman-Regular", "ROMB": "WorkerBeeRoman-Bold",
         "FIG": "WorkerBeeFigures-Regular", "STRR": "WorkerBeeStreet-Regular",
         "STRB": "WorkerBeeStreet-Bold", "JQ12": "Jacquard12-Regular",
         "JQ24": "Jacquard24-Regular", "JS15": "Jersey15-Regular",
         "JS25": "Jersey25-Regular"}


def text(name: str) -> str:
    with open(os.path.join(SRC, name), encoding="utf-8") as f:
        return f.read()


def raw(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def uri(kind: str, data: bytes) -> str:
    return f"data:image/{kind};base64," + base64.b64encode(data).decode()


def read(*path):
    im = cv2.imdecode(np.fromfile(os.path.join(*path), np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise SystemExit("cannot read " + os.path.join(*path))
    return cv2.cvtColor(im, cv2.COLOR_GRAY2BGR) if im.ndim == 2 else im


def sized(im, w: int):
    """The picture `w` pixels wide. Its colours are weighted by their
    opacity, so no edge picks up what lies behind it."""
    h = max(1, round(im.shape[0] * w / im.shape[1]))
    if im.shape[2] != 4:
        return cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA)
    f = im.astype(np.float32)
    f[:, :, :3] *= f[:, :, 3:] / 255
    f = cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA)
    f[:, :, :3] = np.clip(f[:, :, :3] / np.maximum(f[:, :, 3:] / 255, 1e-4), 0, 255)
    return f.round().astype(np.uint8)


def webp(im, quality: int) -> str:
    return uri("webp", cv2.imencode(".webp", im, [cv2.IMWRITE_WEBP_QUALITY, quality])[1].tobytes())


def png(im) -> str:
    return uri("png", cv2.imencode(".png", im, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tobytes())


def sprites():
    spec = importlib.util.spec_from_file_location("web_sprites", os.path.join(SRC, "sprites.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pictures(D: dict, s) -> dict:
    """The game's pictures in their own colours and the sprites of the page."""
    out = {"pack": {os.path.basename(f)[:-5]: uri("webp", raw(f))
                    for f in sorted(glob.glob(os.path.join(SRC, "packs", "*.webp")))}}
    who = {n for p in D["presets"] for n in p["ident"]}
    who |= {u[0] for sheet in D["sheets"].values() for need in sheet["needs"] for u in need[2]}
    out["por"] = {n: webp(read(ART, "presets", n + ".png"), 90) for n in sorted(who)}
    slot = {os.path.basename(f)[:-4]: f for f in glob.glob(os.path.join(ART, "egogifts", "*", "*", "*.png"))}

    def gift(name):
        own = os.path.join(ART, "giftart", name + ".png")
        return own if os.path.exists(own) else slot[name]
    out["gift"] = {g: webp(sized(read(gift(g)), 96), 84) for g in D["nart"]}
    out["grace"] = {g["a"]: webp(sized(read(ART, "graceart", g["a"] + ".png"), 96), 86) for g in D["graces"]}
    out["card"] = {c[1]: webp(sized(read(ART, "rewardart", c[1] + ".png"), 114), 86) for c in D["cards"]}
    out["sin"] = {n: png(sized(read(ART, "sinners", n + ".png"), 48)) for _, n in D["sinners"]}
    out["face"] = {os.path.basename(f)[:-5]: uri("webp", raw(f))
                   for f in sorted(glob.glob(os.path.join(SRC, "faces", "*.webp")))}
    out["kw"] = {os.path.splitext(f)[0]: png(sized(read(ART, "keywordart", f), 40))
                 for f in sorted(os.listdir(os.path.join(ART, "keywordart")))}
    bee, flap, bee24 = s.arr(s.BEE16), s.arr(s.FLAP16), s.arr(s.BEE24)
    hat = s.arr(s.HAT16)
    out.update(bee=png(bee), flap=png(flap), bee24=png(bee24), hat=png(s.over(bee, hat)),
               hatflap=png(s.over(flap, hat)),
               hat24=png(s.put(s.over(bee24, s.arr(s.HAT24)), s.arr(s.CANE), 19, 13)),
               gent=png(s.gent24(False, False)), gentflap=png(s.gent24(False, True)),
               xgent=png(s.gent24(True, False)), xgentflap=png(s.gent24(True, True)),
               fly=png(s.flight()), flyx=png(s.flight(True)), aim=png(s.aim()))
    for w in (64, 48, 32):
        out[f"cell{w}"] = [png(s.hexcell(i / 5, False, w)) for i in range(6)]
        out[f"cellx{w}"] = [png(s.hexcell(i / 5, True, w)) for i in range(6)]
    out["ring"] = {str(w): png(s.up(s.hexring(w), 2)) for w in (64, 48, 32)}
    out["set"] = [uri("png", raw(f)) for f in sorted(glob.glob(os.path.join(SRC, "signs", "*.png")))]
    return out


def write(name: str, content: str) -> None:
    path = os.path.join(WEB, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    print(f"{name}: {len(content) / 1e6:.2f} MB")


def page(D: dict, s) -> str:
    page = text("body.html").replace("/*CSS*/", text("style.css"))
    page = page.replace("/*DATA*/", "const D=" + json.dumps(D, ensure_ascii=False, separators=(",", ":")) + ";")
    page = page.replace("/*APP*/", "\n".join(text(f"{name}.js") for name in PARTS))
    for key, name in FONTS.items():
        data = raw(os.path.join(SRC, "fonts", name + ".ttf"))
        page = page.replace("{{%s}}" % key, base64.b64encode(data).decode())
    page = page.replace("{{CAP}}", png(s.cap())).replace("{{TAIL}}", png(s.arr(s.TAIL)))
    return page


def plain(value):
    """A value of a preset as the page takes it, a market list made first."""
    if callable(value):
        return plain(value())
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def said(value):
    """A text of the older window in the page's signs."""
    if not isinstance(value, str):
        return plain(value)
    return value.replace(" \u00b7 ", ", ").replace(" x2", " \u00d72")


def run_sheet(preset: dict, modes: list) -> dict:
    """What a preset sets on the pages, and what its run sheet tells."""
    from gui_v2.preset_details import _facts
    from gui_v2.run_config import RUN_SLOTS
    from gui_v2.web_state import STEPS
    from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
    md = plain(preset["mirror"])
    run, team = next(iter(plain(preset["teams"]).items()))
    slot = RUN_SLOTS[md["custom_strategy"]]
    own = {f: floor for f, floor in (md["market_floors"].get(slot) or {}).items() if floor}
    swaps = md.get("skill_replace") or {}
    return {
        "tagline": preset["tagline"], "facts": [[n, said(v)] for n, v in _facts(preset)],
        "needs": [[head, body, [[u["stem"], u["name"], said(u["req"]),
                                 [line.lstrip("- ").strip() for line in u["notes"].split("\n") if line.strip()]]
                                for u in units]] for head, body, units in plain(preset["needs"])],
        "run": run, "order": team.get("order") or [], "exclude": team.get("exclude") or [],
        "kw": team["keyword"], "heal": team.get("heal"), "s3": team.get("s3_only", False),
        "hard": md["hard_from_floor"], "grace": {k: v for k, v in md["grace"].items() if v},
        "cards": md["card"], "starter": md["starter_gift"], "hunt": md["gift_search"],
        "beh": md["behaviour"], "buy": md["market_controls"], "packs": md["packs"],
        "tags": {k: md["market_gifts_" + slot].get(k, []) for k in modes},
        "ftags": {f: {k: e["tags"].get(k, []) for k in modes} for f, e in own.items() if e.get("tags")},
        "fsteps": {f: {STEPS[k]: "Off" if off else "On" for k, off in e["steps"].items()}
                   for f, e in own.items() if e.get("steps")},
        "search": {f: [e["enabled"], PACK_SEARCH_KEYS.get(e["pack"], "") if e["enabled"] else ""]
                   for f, e in md["pack_search_cfg"]["floors"].items()},
        "swaps": {"on": swaps.get("active") or [], "order": swaps.get("order") or {},
                  "n": swaps.get("repeats") or {},
                  "floors": [f for f in range(1, 6) if f not in (swaps.get("skip_floors") or [])]}}


def custom_runs(D: dict) -> dict:
    """The custom runs, out of the presets and the tables the app goes by."""
    from gui_v2 import presets, run_config as RC
    from wbcore.market_catalog import RUN_ACTIONS
    emblem = dict(D["sinners"])
    sheets = {p["key"]: run_sheet(p, [k for k, _name in D["modes"]]) for p in presets.PRESETS}
    return {
        "sheets": sheets,
        "presets": [{"key": p["key"], "name": p["title"], "code": presets.floor_code(p["mirror"]),
                     "kw": sheets[p["key"]]["kw"], "star": p["starlight"],
                     "ident": [u["stem"] for u in p["needs"][0][2]]} for p in presets.PRESETS],
        "runs_scripted": [[label, emblem[RC.RUN_EMBLEMS[label]], D["runtips"][name], RC.RUN_KEYWORDS[label]]
                          for label, name in RC.RUN_TEAMS.items()],
        "orders": {label: [a.capitalize() for a in RUN_ACTIONS[slot]]
                   for label, slot in RC.RUN_SLOTS.items() if slot in RUN_ACTIONS},
        "fights": {RC.RUN_TEAMS[label]: words for label, words in RC.RUN_FIGHTS.items()}}


def tables() -> dict:
    """What the page shows. Its Help is the app's Help.txt, the names a team
    can have are the bot's own table, and the custom runs are its presets."""
    from gui_v2.help_page import _help_path, _parse_sections
    from wbcore.team_names import GROUPS
    D = json.loads(text("data.json"))
    D["names"] = GROUPS
    D.update(custom_runs(D))
    with open(_help_path(), encoding="utf-8") as f:
        D["help"] = _parse_sections(f.read())
    return D


def names(D: dict) -> list:
    """What stays in English in every language, as src/lang.js has it. The
    program's own windows read it from a file (gui_v2/lang.py)."""
    return sorted({*D["packs"].values(), *D["nart"], *D["keywords"], *D["aff"], *(s[0] for s in D["sinners"]),
                   *(g["n"] for g in D["graces"]), *(p["name"] for p in D["presets"]),
                   *(p[0] for floor in D["psearch"].values() for p in floor),
                   *(n for group in D["names"] for n in group[1])} - {"Gift"})


def main() -> None:
    D = tables()
    s = sprites()
    write("../lang/names.json", json.dumps(names(D), ensure_ascii=False, indent=0) + "\n")
    write("index.html", page(D, s))
    write("art.js", "const ART=" + json.dumps(pictures(D, s), separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    main()
