# SPDX-License-Identifier: GPL-3.0-or-later
"""Plays Schemacraft: from any tab of the main menu to the lobby, through whole
runs and back to the lobby.

It decides from what the screen shows and from memory.py alone, so it can be
stopped and started again on any screen. There is one handler for each screen,
on_<name>, with the names vision.screen() gives them. rules.py holds every
choice, hands.py is the way to the game."""
import logging
import os
import time
from datetime import datetime

import cv2

from ..utils import params, reopen
from ..utils import telemetry as tele
from ..utils.utils import StopExecution, _prune_diag_dumps, _write_png, debug_dir
from . import board as B
from . import fields as F
from . import hands as H
from . import memory
from . import menus as M
from . import rules as R
from . import strip as S
from . import vision as V
from .options import ROUTES, clean, late

FREE = (1000, 916)                                        # between the map and the team bar: the pointer lights nothing up there
LIMIT = {1: (5, 5), 2: (6, 7), 3: (7, 9), 4: (8, 12), 5: (8, 12)}          # field and roster by Schema
RETRIES = 2                                               # lost fights a run lets one repeat
ELITES = {1: 110, 2: 240, 3: 420, 4: 880, 5: 1420}        # the Craftpower the Elites of a Schema ask for, before extra rolls raise it
MESSAGES = ("popup_ended", "popup_closed", "popup_again", "notice")
OUTSIDE = ("lobby", "start_team", "result", "popup_pass", "popup_ask", "tutorial", "menu", "drive", *MESSAGES)      # screens that show without an open run as well
NAMES = {"sword": "a regular fight", "elite": "an Elite", "boss": "the boss", "final": "the final boss", "respite": "a Respite", "temptation": "a Temptation",
         "event": "an event", "choice": "an event"}
ROUTE = {"sword": "f", "elite": "e", "boss": "b", "final": "b", "respite": "r", "temptation": "t", "event": "q", "choice": "q"}      # one letter a stop in the record


class Stuck(Exception):
    """Nothing the bot knows leads on from here."""


class Done(Exception):
    """No further run is started. The text says why, it is empty when all runs were played."""


class Player:
    def __init__(self, options):
        self.o = clean(options)
        self.factor = ROUTES[self.o["route"]]
        self.m = memory.load()
        why = self.m.get("forfeit")                       # the options may have changed since
        if why == "set" or why == "retries" and self.m.get("losses", 0) <= self.o["retries"]:
            self.m.pop("forfeit")
        self.finished = 0                                 # runs that came to their end since the start
        self.active = False                               # the open run was played in this session
        self.settled = False                              # the board in the memory has been compared with the one on the screen
        self.week = None
        self.last, self.repeat, self.known, self.mark = None, 0, H.clock(), H.clock()
        self.lines, self.odd, self.olds, self.retried, self.failed = {}, [], [], [], []
        self.doing, self.told, self.menu = "", None, None
        self.covers = 0                                   # windows closed over the main menu

    # ------------------------------------------------------------ bookkeeping
    @property
    def k(self):
        """The Schema of the run, a middle one while nothing has told it yet."""
        return self.m.get("schema") or 3

    def save(self):
        now = H.clock()
        if self.m.get("playing"):
            self.m["sec"] = round(self.m.get("sec", 0) + now - self.mark, 1)
        self.mark = now
        memory.save(self.m)

    def say(self, text):
        """A line for the log alone: the overlay's list leaves these out."""
        logging.info("Schema: %s", text, extra={"detail": True})

    def tell(self, text):
        """A line for the log and the overlay."""
        logging.info(text)

    def report(self, doing=None):
        """How the run stands, for the overlay, the page and Discord, whenever something of it has changed."""
        if doing and doing != self.doing:
            self.doing = doing
            tele.phase(doing)
        m, now = self.m, {"doing": self.doing}
        if m.get("playing"):
            now.update(s=m.get("schema"), of=5, power=m.get("power"), need=m.get("rec"), level=m.get("level"), rolls=m.get("dice"), fights=m.get("fights", 0),
                       lost=m.get("losses", 0), retries=max(0, self.o["retries"] - m.get("losses", 0)), team=m.get("line"), path=list(m.get("path") or []))
        now = {k: v for k, v in now.items() if v is not None}
        if now != self.told:
            old, self.told = self.told or {}, now
            if now["doing"] == old.get("doing"):
                now = {k: v for k, v in now.items() if k != "doing"}
            tele.schema(sec=round(m.get("sec", 0)), **now)

    def begin(self, **known):
        """The memory of a run that has just been started or is taken over."""
        self.m = {"playing": True, "began": time.time(), "schema": 1, "roster": 4, "fights": 0, "pos": [0, 0], "nodes": {}, "joins": [], "doors": [], "going": None, **known}
        self.mark = H.clock()
        self.save()

    @property
    def way(self):
        """The stops of this Schema so far, one letter each."""
        path, k = self.m.get("path") or [], self.m.get("schema") or 0
        return path[k - 1] if 0 < k <= len(path) else ""

    def note(self, letter):
        """Adds a stop to the route of the run, or "-" behind a lost fight. The route has a string for each Schema."""
        k = self.m.get("schema")
        if k:
            path = list(self.m.get("path") or [])
            path += [""] * (k - len(path))
            path[k - 1] += letter
            self.m["path"] = path

    def count_run(self):
        """The run counter of the overlay and Discord."""
        self.active = True
        tele.run(self.finished + 1, 9999 if self.o["loop"] else self.o["runs"])

    def dump(self):
        """One picture of the screen nothing leads on from, beside the other runs' ones. Its path, or None."""
        try:
            folder = debug_dir()
            path = os.path.join(folder, f"diag_schema_{datetime.now():%Y%m%d_%H%M%S}.png")
            if _write_png(path, H.shown(H.grab())):
                logging.info("Schema: picture of the screen saved as %s", path, extra={"detail": True})
                _prune_diag_dumps(folder)
                return path
        except Exception:
            logging.exception("Schema: no picture of the screen")
        return None

    # ------------------------------------------------------------ looking and clicking
    def tap(self, x, y, wait=.0):
        H.click(x, y)
        if wait:
            H.rest(wait)

    def wait(self, names, timeout=8.0, gone=None):
        """The picture once one of these screens stands there (seen twice), or None. With gone: once that screen is left."""
        t, last = H.clock(), None
        while H.clock() - t < timeout:
            H.check()
            im = H.grab()
            n = V.screen(im)
            if gone:
                if n != gone:
                    if last == "gone":
                        return im
                    last = "gone"
                else:
                    last = None
            elif n in names:
                if last == n:
                    return im
                last = n
            else:
                last = None
            H.rest(.1)
        return None

    def next(self, old, timeout=8.0):
        """Name of the next known screen that is none of the old ones."""
        t, last = H.clock(), None
        while H.clock() - t < timeout:
            H.check()
            n = V.screen(H.grab())
            if n and n not in old and n == last:
                return n
            last = n
            H.rest(.1)
        return None

    def at(self, name):
        return V.screen(H.grab()) == name

    def press(self, x, y, name, each=2.0, tries=4):
        """Clicks until the screen is left. True once it is."""
        for _ in range(tries):
            self.tap(x, y)
            if self.wait((), each, gone=name) is not None:
                return True
        return False

    def still(self, box=None, timeout=1.6, lim=1.2):
        a, t = H.grab(), H.clock()
        while H.clock() - t < timeout:
            H.rest(.12)
            b = H.grab()
            if H.same(a, b, box) < lim:
                return b
            a = b
        return a

    def sure(self, name, timeout=1.6):
        """The settled picture when this screen really stands there, None when it was only fading out."""
        im = self.still(timeout=timeout)
        return im if V.screen(im) == name else None

    def value(self, read, timeout=1.6, ok=lambda v: v is not None):
        """A reading that is the same twice in a row."""
        t, last = H.clock(), None
        while H.clock() - t < timeout:
            v = read(H.grab())
            if ok(v) and v == last:
                return v
            last = v
            H.rest(.08)
        return last if ok(last) else None

    # ------------------------------------------------------------ the loop
    def play(self):
        """Plays until Done, H.Stopped, H.Refused or, with nothing leading on, Stuck."""
        while True:
            try:
                self.step()
            except H.Taken as e:
                self.save()
                if self.back_in_game():
                    continue
                tele.phase("Paused")
                H.pause(str(e), e.calm)
                self.known = self.mark = H.clock()
                self.repeat = 0
                tele.phase(self.doing or "Schemacraft")
            except Stuck as e:
                if not self.back_in_game():
                    self.once_more(e)

    def back_in_game(self):
        """Limbus opened again after a server error (Auto open LC). The run goes on from the main menu."""
        if not (reopen.lost() or reopen.on() and self.last == "popup_again"):
            return False
        self.save()
        self.tell("The game lost its connection, opening it again")
        H.close()
        try:
            if not reopen.bring_back():
                return False
        except StopExecution:
            raise H.Stopped from None
        H.ready()
        self.known = self.mark = H.clock()
        self.last, self.repeat, self.covers, self.menu = "menu", 0, 0, None
        self.failed, self.retried, self.settled = [], [], False
        return True

    def step(self):
        H.check()
        img = H.grab()
        n, at = V.screen(img), None
        if n is None:
            n, at = M.screen(img)
        if n is None:
            quiet = H.clock() - self.known
            if self.last in (None, *OUTSIDE) and quiet > 4 and self.covers < 3 and M.covered(img):
                self.covers += 1
                self.say("a window lies over the menu, closing it")
                H.escape()
                H.rest(2)
                return
            if self.last is None and quiet > 25:
                raise H.Refused("Schemacraft cannot be started from this screen. Open the main menu or the Schemacraft lobby in the game, then start again.")
            if quiet > (70 if self.last == "fight" else 30):
                raise Stuck("unknown screen")
            H.rest(.2)
            return
        self.known = H.clock()
        self.repeat = self.repeat + 1 if n == self.last else 0
        if self.repeat > {"map": 10, "menu": 4, "drive": 4}.get(n, 14):
            raise Stuck(f"no way on from '{n}'")
        self.last = n
        if n not in OUTSIDE:
            self.covers = 0
            if not self.active:
                if not self.m.get("playing"):
                    self.adopt()
                self.count_run()
        if at:
            self.on_menu(n, at)
        else:
            SCREENS[n](self, img)

    def once_more(self, e):
        """Twice in a quarter of an hour it simply looks again: a slow moment or a lost connection passes."""
        now = H.clock()
        self.failed = [t for t in self.failed if now - t < 900] + [now]
        self.say(f"stuck: {e}")
        if len(self.failed) > 2:
            raise e
        self.tell("No way on here, trying once more")
        self.known, self.repeat = now, 0
        H.rest(3)

    # ------------------------------------------------------------ from the menu to the lobby
    def on_menu(self, n, at):
        """Any tab of the main menu: the Drive button. The Drive screen: the Schemacraft tile."""
        self.report("Going to Schemacraft")
        if self.menu != n:
            self.menu = n
            self.say("menu: " + ("the Drive button" if n == "menu" else "the Schemacraft tile"))
        t = H.clock()
        while H.clock() - t < 2:                          # the tiles slide in, past the places of the others
            H.rest(.1)
            there, now = M.screen(H.grab())
            if there != n:
                return
            off, at = abs(now[0] - at[0]) + abs(now[1] - at[1]), now
            if off < 4:
                break
        self.tap(*at)
        H.move(*FREE)
        t = H.clock()
        while H.clock() - t < (4 if n == "menu" else 15):
            H.rest(.25)
            im = H.grab()
            if V.screen(im) or M.screen(im)[0] not in (n, None):
                return

    def standing(self):
        """The pass and the week as the lobby shows them. Its text flickers, so each value is what most pictures say."""
        got = []
        for _ in range(7):
            got.append(M.standing(H.grab()))
            H.rest(.1)
        now = {}
        for k in got[0]:
            seen = [g[k] for g in got if g[k] is not None]
            now[k] = max(seen, key=seen.count) if seen else None
        self.week = now["week"]
        tele.schema_pass(**now)
        self.say(f"lobby: pass level {now['lv']}, {now['have']}/{now['need']}, week {now['week']}/{now['of']}")

    def mine(self, level):
        """Is the open run the one the memory is about? It gains at most two levels before the bot looks again."""
        own = self.m.get("level") or 0
        return bool(self.m.get("playing")) and (not level or own <= level <= own + 2)

    def adopt(self, level=None):
        """Takes over a run that was played without the bot: the map tells its Schema, the team screen its team."""
        self.tell("Taking over an open run")
        self.begin(schema=None, roster=5, level=level)
        self.settled = True

    def may_start(self):
        """Ends the session when no new run is to start."""
        if not self.o["loop"] and self.finished >= self.o["runs"]:
            raise Done("")
        if late(self.o["until"]):
            raise Done(f"No new run is started, it is past {self.o['until']}.")
        if self.o["week"] and self.week is not None and self.week >= M.WEEK:
            raise Done("No new run is started, the weekly pass EXP is full.")

    def on_lobby(self, img):
        """An open run goes on first. "Fresh Start", which throws it away, is never clicked."""
        H.rest(.5)
        found = []
        for _ in range(4):
            v = F.paused(H.grab())
            if v is not None:
                found.append(v)
            H.rest(.1)
        self.standing()
        if found:
            self.say(f"lobby: Continue at level {max(found)}")
            if self.m.get("playing"):
                self.settled = False                      # the map tells whether it is the remembered one
            else:
                self.adopt()
            self.tell("Going on with the open run")
            self.report("Going on")
            self.tap(1631, 913)
            if self.wait((), 45, gone="lobby") is None:
                raise Stuck("nothing after Continue")
            return
        if self.m.get("playing"):
            self.m["playing"] = False
            self.save()
            self.finished += self.active
            self.active = False
        self.report("In the lobby")
        self.may_start()
        self.tell(f"Starting Schemacraft run {self.finished + 1}" + ("" if self.o["loop"] else f" of {self.o['runs']}"))
        self.tap(1631, 913)
        if self.wait(("start_team", "map", *MESSAGES), 45) is None:
            raise Stuck("nothing after Enter")

    # ------------------------------------------------------------ start and end
    def filled(self, img):
        return sum(img[806:858, x - 26:x + 26].std() > 24 for x in (445, 729, 1013, 1298))

    def on_start_team(self, img):
        self.m = {"playing": False}
        self.report("Choosing the first team")
        img = self.still()
        s = F.start(img)
        self.say(f"start: {s}")
        tabs, marks = [(337, 987), (476, 987), (616, 987)], [(207, 865), (280, 865), (352, 865)]
        teams, old, left = {}, None, s["teams"] or 0
        good = lambda c: sum(v or 2 for v in c) + (1.5 if max(v or 0 for v in c) >= 4 else 0)
        there = [i for i, (x, y) in enumerate(tabs) if img[y - 24:y + 24, x - 40:x + 40].std() > 22]
        costs = lambda: self.value(lambda im: tuple(F.start(im)["costs"]), ok=lambda v: v is not None and None not in v)
        for i in there:
            if len(there) > 1:
                self.tap(*tabs[i], wait=.9)
            teams[i] = costs() or tuple(s["costs"])
        if not there and any(s["costs"]):                 # the team of a lost run is offered again, without a tab: the first reshuffle takes it away
            old = costs() or tuple(s["costs"])
        while left > 0 and len(teams) < 3 and good(max([*teams.values(), *([old] if old else [])], key=good, default=(1, 1, 1, 1))) < 11.5:      # every new team costs one less in all (12, 11, 10)
            self.tap(1473, 984, wait=2.2)
            im = self.still()
            teams[len(teams)] = costs() or tuple(F.start(im)["costs"])
            old, left = None, left - 1
        best = max(teams, key=lambda i: good(teams[i])) if teams else None
        self.say(f"teams {teams}, taking #{best + 1}" if teams else f"the team of the last run again: {old}")
        if len(teams) > 1:
            self.tap(*tabs[best], wait=.9)
        worth = lambda im: round(float(self.filled(im) - 1.2 * F.start(im)["spare"]), 1)
        im = H.grab()
        sets, first, left = {}, None, F.start(im)["egos"] or 0
        there = [i for i, (x, y) in enumerate(marks) if im[y - 17:y + 17, x - 28:x + 28].std() > 22]
        for i in there:
            self.tap(*marks[i], wait=.8)
            sets[i] = worth(self.still())
        if not there and self.filled(im):                 # as with the team
            first = worth(im)
        while left > 0 and len(sets) < 3 and (first < .4 * left if first is not None else max(sets.values(), default=-9) < 3):
            self.tap(1753, 833, wait=1.6)
            sets[len(sets)] = worth(self.still())
            first, left = None, left - 1
        if sets:
            best = max(sets, key=sets.get)
            self.say(f"E.G.O sets {sets}, taking #{best + 1}")
            if best != len(sets) - 1:
                self.tap(*marks[best], wait=.8)
        elif first is not None:
            self.say(f"E.G.O of the last run again: {first}")
        self.begin()
        self.settled = True
        self.count_run()
        self.tap(1713, 984)
        if self.wait(("map", *MESSAGES), 40) is None:
            raise Stuck("no map after Commence Craft")

    def on_result(self, img):
        self.report("Final Battle Results")
        self.value(lambda im: F.result(im)["progress"], 6.0)
        im = self.still(timeout=3)
        m = self.m
        if m.get("result") != m.get("began"):
            self.save()
            r = F.result(im)
            reached = (r["progress"] or (self.k,))[0]
            as_set = m.get("forfeit") == "set"
            tele.schema_result(ok=bool(r["won"] or as_set), s=reached, path=list(m.get("path") or []), fights=r["fights"] if r["fights"] is not None else m.get("fights", 0), sec=round(m.get("sec", 0)), exp=r["exp"],
                               power=m.get("power"), level=m.get("level"), lost=m.get("losses", 0), upto=self.o["upto"] if as_set else 0, given_up=bool(m.get("forfeit")) and not as_set,
                               reset=bool(m.get("reset")))
            if r["week"] is not None:
                self.week = r["week"]
                tele.schema_pass(week=r["week"], of=M.WEEK)
            self.say(f"result: {r}, power {m.get('power')}, level {m.get('level')}, starts {m.get('starts')}, losses {m.get('losses', 0)}, extra rolls {m.get('extras')}, given up {m.get('forfeit')}")
            self.tell("Schemacraft run won" if r["won"] else f"Schemacraft run ended in Schema {reached}" + (", as set" if as_set else ""))
            m["result"] = m.get("began")
            self.save()
        self.press(1676, 989, "result", 3.0)

    # ------------------------------------------------------------ the board
    def new_schema(self, k):
        """The label is faint and a cloud behind it can look like another number: the next Schema only comes after a boss."""
        was = self.m.get("schema")
        if was is None or "nodes" not in self.m:
            return True
        if k == was:
            self.odd = []
            return False
        if k == was + 1 and self.m.get("stop") == "boss":
            return True
        self.odd = [o for o in self.odd if o == k] + [k]
        self.say(f"the label looks like Schema {k}, it stays {was}")
        return len(self.odd) > 5

    def reset_board(self, k):
        self.m.update(schema=k, pos=[0, 0], nodes={}, joins=[], shut=[], doors=[], seen=[], rolled={}, going=None, avoid=[], shuffled=0)
        self.save()

    def merge(self, img):
        """Adds what the picture shows to the remembered board. Returns (origin, cells that can be reached now)."""
        o, cells, joins = B.read(img)
        if not o:
            return None, []
        px, py = self.m["pos"]
        opened = []
        self.m["seen"] = sorted(set(self.m.get("seen", [])) | {f"{px + i},{py + j}" for i, j in B.viewed(o, B.toast(img))})
        for (i, j), (kind, state, v) in cells.items():
            c = f"{px + i},{py + j}"
            old = self.m["nodes"].get(c)
            if state == "done":
                self.m["nodes"][c] = ["clear", 1]
            elif kind == "train":
                self.m["nodes"][c] = ["train", 1]
            elif old is None or old[0] in ("train", "blank") or (kind != "blank" and v > old[1] and old[0] != "clear"):
                self.m["nodes"][c] = [kind, round(v, 2)]
            if state in ("open", "pointer"):
                opened.append((px + i, py + j))
        known = {tuple(map(tuple, j)) for j in self.m["joins"]}
        for (a, b), how in joins.items():
            pair = ((px + a[0], py + a[1]), (px + b[0], py + b[1]))
            known.add(pair)
            self.lines[pair] = "blue" if "blue" in (how, self.lines.get(pair)) else how
        self.m["joins"] = sorted([list(map(list, j)) for j in known])
        return o, opened

    def layout(self):
        nodes = {tuple(int(v) for v in c.split(",")): k[0] for c, k in self.m["nodes"].items() if k[0] != "final" or self.m["schema"] > 4}      # the last boss can be seen from Schema 1 on
        for c in self.m.get("avoid", []):
            if tuple(c) in nodes:
                nodes[tuple(c)] = "closed"
        shut = {(tuple(a), tuple(b)) for a, b in self.m.get("shut", [])}
        own = {*self.rolled(), tuple(self.m["pos"]), tuple(self.m.get("going") or self.m["pos"])}      # cleared places the train never stood on are the last Schema's
        joins = [j for j in ((tuple(a), tuple(b)) for a, b in self.m["joins"]) if j not in shut and all(c in own or nodes.get(c) != "clear" for c in j)]
        return R.graph(nodes, joins, [(tuple(c), tuple(s)) for c, s in self.m.get("doors", [])])

    def on_map(self, img):
        v = self.value(lambda im: tuple(F.board(im)[k] for k in ("die", "rolls", "bonus", "level", "power")), 3.0, ok=lambda v: v is not None and v[1] is not None)
        if v is None:
            H.rest(.4)
            return
        die, rolls, bonus, level, power = v
        if not self.settled and not self.mine(level):
            self.adopt(level)
        k, sure = F.schema(H.grab())
        if sure <= .3 and self.m.get("schema") is None and self.repeat < 6:
            H.rest(.4)
            return
        if (sure > .3 or self.m.get("schema") is None) and self.new_schema(k):
            if self.m.get("schema") is None:
                self.m["roster"] = LIMIT[max(1, k - 1)][1]      # as many as the last Schema let in
            self.tell(f"Schema {k}")
            self.reset_board(k)
        if die is None and self.m.get("going"):
            self.m["pos"], self.m["going"] = self.m["going"], None
            self.m["nodes"][f"{self.m['pos'][0]},{self.m['pos'][1]}"] = ["train", 1]
            self.save()
        k = self.m["schema"]
        if power:
            self.m["power"] = power
            self.m.setdefault("starts", {}).setdefault(str(k), power)
        if level:
            self.m["level"] = level
        self.m["dice"] = f"{rolls}+{bonus}"
        if not self.settled:
            self.compare()
        if k > self.o["upto"] and not self.m.get("forfeit"):
            self.m["forfeit"] = "set"
            self.tell(f"Schema {self.o['upto']} is done, giving the run up as set")
        self.report("On the map" if not self.m.get("forfeit") else "Giving the run up")
        if die is None:
            H.rest(.2)
            im = H.grab()
            o, opened = self.merge(im)
            if opened and not F.asks(im):                 # rolled already and the die is unreadable, or only the pointer lights a node up
                H.move(*FREE)
                H.rest(.4)
                im = H.grab()
                o, opened = self.merge(im)
                die = F.board(im)["die"] or (self.far(opened) if opened else None)
        if self.m.get("forfeit"):
            self.tap(1832, 74)
            self.wait(("popup_menu",), 3)
            return
        if die is None and self.m.get("lost") and o:      # the die stays locked until the lost fight is repeated: a click on the train opens it
            self.tap(o[0], o[1])
            if self.wait(("panel_retry",), 3) is not None:
                return
            self.m["lost"] = 0
        if die is None:
            self.save()
            self.say(f"S{k} level {level} Craftpower {power}, rolls {rolls}+{bonus}: rolling")
            self.tap(1700, 815)
            H.move(*FREE)
            t = H.clock()
            last, same = None, 0
            while H.clock() - t < 5:
                H.rest(.12)
                b = F.board(H.grab())
                key = (b["die"], b["rolls"], b["bonus"])
                same = same + 1 if key == last and b["die"] else 0
                last = key
                if same >= 4:
                    self.count(k, rolls + bonus)
                    return
            return
        self.choose(die, rolls, bonus, k)

    def compare(self):
        """The first look at the board after a start: somebody may have played on by hand, and then the
        remembered board does not fit any more."""
        self.settled = True
        o, cells, _ = B.read(H.grab())
        px, py = self.m["pos"]
        good = bad = 0
        for (i, j), (kind, state, v) in (cells.items() if o else ()):
            old = self.m["nodes"].get(f"{px + i},{py + j}")
            if old and (i or j) and not {"blank", "train"} & {kind, old[0]}:
                good, bad = good + (kind == old[0]), bad + (kind != old[0])
        if bad > good:
            self.say(f"the remembered board does not fit ({good} places alike, {bad} not)")
            self.reset_board(self.m["schema"])

    def rolled(self):
        """The highest roll thrown at each place: the map is known that far around it."""
        return {tuple(map(int, c.split(","))): n for c, n in self.m.get("rolled", {}).items()}

    def far(self, opened):
        """The die, read from how far the blue nodes reach."""
        kinds, edges = self.layout()
        d = R.steps(edges, tuple(self.m["pos"]), 3)
        return max([d[c] for c in opened if c in d] or [1])

    def used(self, k):
        """The extra rolls of this Schema so far."""
        return self.m.get("extras", {}).get(str(k), 0)

    def count(self, k, left):
        """Called when a roll is spent: with none left it is an extra one."""
        if left == 0:
            self.m.setdefault("extras", {})[str(k)] = self.used(k) + 1
            self.say(f"   extra roll {self.used(k)} of Schema {k}")
        self.save()

    def unseen(self, die):
        """A place beside a node on the way that no picture has shown yet although this roll could reach it, or None."""
        known, seen = {tuple(map(int, c.split(","))) for c in self.m["nodes"]}, {tuple(map(int, c.split(","))) for c in self.m.get("seen", [])}
        near = R.steps(self.layout()[1], tuple(self.m["pos"]), 3)
        out = [(n, (c[0] + a, c[1] + b)) for c, n in near.items() for a, b in R.SIDES if n < die]
        return min((r for r in out if r[1] not in known | seen), default=(0, None))[1]

    def look(self, u, here, o):
        """Drags the board so that this place and the train are both in sight."""
        z = B.ZOOM[o[2]]
        dx, dy = u[0] - here[0], u[1] - here[1]
        x, y = o[0] + dx * z, o[1] + dy * z
        if B.covered(x, y, B.toast(H.grab())):
            t = H.clock()
            while B.toast(H.grab()) and H.clock() - t < 4:
                H.rest(.1)
            H.rest(.3)
            return H.grab()
        mx = 170 - x if x < 110 else 1400 - x if x > 1450 else 0
        my = 190 - y if y < 130 else 800 - y if y > 860 else 0
        if mx or my:
            self.shift(mx, my)
            self.sight(mx, my)
        return H.grab()

    def shift(self, mx, my):
        """Drags the board by this much."""
        mx, my = max(-800, min(800, mx)), max(-600, min(600, my))
        H.drag(960 - mx / 2, 480 - my / 2, 960 + mx / 2, 480 + my / 2)
        H.move(*FREE)
        H.rest(.45)

    def sight(self, mx=0, my=0):
        """Where the train stands. Out of sight it is fetched back: the last drag the other way round first, then all around."""
        around = [(0, -350), (0, -350), (0, 1050), (0, 350), (0, -700), (500, 0), (500, 0), (-1500, 0), (-500, 0)]
        for sx, sy in [(0, 0)] + ([(-mx, -my)] if mx or my else []) + around:
            if sx or sy:
                self.say(f"   the train is out of sight, moving the board by ({round(sx)}, {round(sy)})")
                n = 1 + int(max(abs(sx) // 801, abs(sy) // 601))
                for _ in range(n):
                    self.shift(sx / n, sy / n)
            im = H.grab()
            if V.screen(im) != "map":
                return None
            o = B.origin(im)
            if o[3] > B.SURE:
                return o
        return None

    def border(self, here):
        """After a roll every line at the train is blue but the one back into the last Schema, which is closed for good."""
        if "blue" not in self.lines.values():
            return
        shut = {(tuple(a), tuple(b)) for a, b in self.m.get("shut", [])}
        for pair, how in self.lines.items():
            if here in pair:
                (shut.add if how == "gray" else shut.discard)(pair)
        self.m["shut"] = sorted([list(map(list, j)) for j in shut])

    def word(self):
        """How hard the last fight was: the game's word, or by the route's own measure when that is not Normal."""
        risk, rec, own = self.m.get("risk"), self.m.get("rec"), self.m.get("power")
        if self.factor == 1 or not rec or not own:
            return risk
        x = self.factor * own / rec                       # the game says easy from about 1.2 on and hard below .85
        return "easy" if x >= 1.2 else "fair" if x >= .85 else "hard"

    def elites(self, k):
        """The Careful route walks past the Elites until the team has the Craftpower they ask for."""
        own = self.m.get("power")
        return self.factor >= 1 or not own or own >= ELITES[k] * min(1.3, 1 + .1 * self.used(k))

    def choose(self, die, rolls, bonus, k):
        self.lines = {}
        im = H.grab()
        o, opened = self.merge(im)
        if not o:                                         # still fading in, or out of sight
            H.rest(1)
            self.sight()
            im = H.grab()
            o, opened = self.merge(im)
        if not o:
            raise Stuck("the train is not on the map")
        for x, y in ((590, 170), (1000, 770)):            # around the first point the train ends up at (812, 392): two rows above it and three below are in sight
            if o[2] < .85 or H.phone():                   # a finger would drag the board, not zoom it
                break
            H.wheel(-3, x, y)
            H.rest(.5)
            im = H.grab()
            o2, more = self.merge(im)
            if o2:
                o, opened = o2, sorted(set(opened) | set(more))
        here = tuple(self.m["pos"])
        self.border(here)
        for _ in range(3):                                # the rest of what this roll could reach lies above, below or behind the notice
            u = self.unseen(die)
            if u is None:
                break
            im = self.look(u, here, o)
            o2, more = self.merge(im)
            self.m["seen"] = sorted(set(self.m["seen"]) | {f"{u[0]},{u[1]}"})      # once is enough, even where the map ends before it
            self.say(f"   looked for {u}: train {o[:2]} -> {o2 and o2[:2]}, now {self.m['nodes'].get(f'{u[0]},{u[1]}', ['nothing'])[0]}")
            if not o2:
                return
            o, opened = o2, sorted(set(opened) | set(more))
        self.border(here)
        kinds, edges = self.layout()
        self.m["left"], self.m["bonus"] = rolls + bonus, bonus
        done = self.m.setdefault("rolled", {})
        done[f"{here[0]},{here[1]}"] = max(die, done.get(f"{here[0]},{here[1]}", 0))
        near, z = R.steps(edges, here, 3), B.ZOOM[o[2]]
        tried = self.m.get("tried") or [None, 0]          # rolls given up in a row at this place
        for c, n in kinds.items():
            if c in opened or n in ("clear", "train", "closed") or near.get(c, 9) > die:
                continue
            seen = B.clear_view(o[0] + (c[0] - here[0]) * z, o[1] + (c[1] - here[1]) * z)
            if n in ("boss", "final") or not seen or (tried[0] == [k, *here] and tried[1] > 1):
                self.say(f"   {n}{c} is {near[c]} steps away and " + ("not lit" if seen else "out of sight") + ": taken as open")
                opened.append(c)                          # what the picture cannot show is decided by the known lines
        self.save()
        bad = [tuple(c) for c in self.m.get("avoid", [])]
        val, best, rows = R.plan(kinds, edges, here, rolls + bonus, k, die, [c for c in opened if c not in bad], ease=R.ease(self.m.get("health"), self.word(), k), bonus=bonus, spend=R.spend(k, self.m.get("uni")), used=self.used(k), rolled=self.rolled(), elite_ok=self.elites(k))
        self.say(f"S{k} die {die}, {rolls}+{bonus} left, at {here}: " + ", ".join(f"{kinds[c]}{c} {v:.2f}" for v, c in rows[:6]))
        if best is None and rows and rolls + bonus == 0 and tried[0] == [k, *here] and tried[1] > 1:
            best = rows[0][1]
            self.say(f"two rolls given up here already, taking {kinds[best]}{best} all the same ({val:.2f})")
        if best is None and rows:
            self.say(f"better to roll again ({val:.2f})")
            self.m["again"] = self.m.get("again", 0) + 1
            self.m["tried"] = [[k, *here], tried[1] + 1 if tried[0] == [k, *here] else 1]
            self.count(k, rolls + bonus)
            self.tap(1700, 815)
            H.move(*FREE)
            H.rest(2.5)
            return
        if best is None:
            self.m["nowhere"] = self.m.get("nowhere", 0) + 1
            self.save()
            if self.m["nowhere"] > 9:                     # two rolls of three can miss, so this may take a while
                raise Stuck("no node to go to")
            self.say("nothing in reach, rolling again")
            self.count(k, rolls + bonus)
            self.tap(1700, 815)
            H.move(*FREE)
            H.rest(2.5)
            return
        self.m["nowhere"] = 0
        self.go(best, kinds[best], o)

    def go(self, cell, kind, o):
        px, py = self.m["pos"]
        for attempt in range(3):
            x, y = o[0] + (cell[0] - px) * B.ZOOM[o[2]], o[1] + (cell[1] - py) * B.ZOOM[o[2]]
            if not (70 < x < 1850 and 70 < y < 870) or (x > 1480 and y > 700) or (x > 1500 and y < 130):
                dx, dy = max(-500, min(500, 960 - x)), max(-300, min(300, 480 - y))
                self.shift(dx, dy)
                o = self.sight(dx, dy)
                if not o:
                    return
                continue
            self.tap(x, y)
            im = self.wait(("node_panel",), 2.6)
            if im is not None:
                return self.enter(cell, kind)
            H.rest(.4)
            o = self.sight()
            if not o:
                return
        self.say(f"no panel for {kind}{cell}, leaving it out")
        self.m.setdefault("avoid", []).append(list(cell))
        self.save()

    def enter(self, cell, kind):
        H.rest(.35)
        im = self.still((1500, 40, 380, 960), 1.0)
        if F.visited(im):
            self.say(f"panel: {tuple(cell)} is done already, the train only moves there")
            self.m["going"], self.m["stop"] = list(cell), "clear"
            self.save()
            self.tap(1686, 965)
            t = H.clock()
            while H.clock() - t < 8:                    # the place counts once the die waits for the next roll
                H.rest(.15)
                im = H.grab()
                if V.screen(im) == "map" and F.asks(im):
                    return
            return
        n, (risk, rec) = V.node_kind(im) or ("choice" if kind == "choice" else None), F.advice(im)
        self.m["rec"], foe = rec, F.enemy(im)
        self.say(f"panel: {n} {risk}" + (f", {rec} recommended, own {self.m['power']} = {self.m['power'] / rec:.0%}" if rec and self.m.get("power") else "") + (f", level {foe} against {self.m.get('level')}" if foe else ""))
        if n is None:
            raise Stuck(f"unknown panel for {kind}{cell}")
        self.tell(f"Next: {NAMES.get(n, n)}" + (f", {rec} Craftpower recommended" if rec else ""))
        self.m["going"], self.m["stop"], self.m["risk"] = list(cell), n, risk
        self.m["shuffled"] = 0
        if self.m.get("noted") != [self.m.get("schema"), *cell]:      # a panel that was open at a restart is noted already
            self.m["noted"] = [self.m.get("schema"), *cell]
            self.note(ROUTE.get(n, ""))
        self.save()
        self.report()
        self.tap(1686, 965)
        self.wait(("team", "respite", "temptation", "event", "tutorial", "fight"), 12)

    def on_node_panel(self, img):
        """A panel that was open already (after a restart)."""
        self.enter(self.m.get("going") or self.m["pos"], "node")

    def on_panel_retry(self, img):
        """The panel of a lost fight: "Change Team and Retry"."""
        self.still(timeout=1.0)
        if self.m.get("forfeit"):
            self.tap(1000, 780, wait=.8)                  # any panel closes with a click beside it
            return
        self.press(1690, 965, "panel_retry", 3.0)

    def on_panel_deploy(self, img):
        """The panel after Exit on the team screen: "Deploy Team"."""
        self.press(1690, 965, "panel_deploy", 3.0)

    # ------------------------------------------------------------ the fight
    def on_team(self, img):
        im = self.still(timeout=1.2)
        r = F.roster(im)
        costs = [None if a is None else a[0] for a in r]
        self.m["line"] = [None if a is None else [a[0] or 0, "f" if a[1] == "field" else "b"] for a in r]
        self.m["costs"], self.m["roster"] = costs, sum(a is not None for a in r)
        field = [i for i, a in enumerate(r) if a and a[1] == "field"]
        back = [i for i, a in enumerate(r) if a and a[1] == "backup"]
        self.say("team: " + " ".join("." if a is None else f"{a[0]}{a[1][0]}" for a in r))
        self.m["field"] = len(field)
        if self.way.endswith("-"):                        # the lost fight again
            self.note(ROUTE.get(self.m.get("stop"), "f"))
        self.save()
        self.report("Choosing the line-up")
        pairs = self.lineup(r) if self.m.get("lined") != self.m["fights"] else []
        if pairs:
            self.m["lined"], self.m["swap"] = self.m["fights"], {"pairs": pairs, "power": self.m.get("power")}
            self.save()
            ins, outs, by = [p[0] for p in pairs], [p[2] for p in pairs], lambda i: -(costs[i] or 0)
            self.sort(sorted([i for i in field if i not in outs] + ins, key=by) + sorted([i for i in back if i not in ins] + outs, key=by))
        self.m["fights"] += 1
        self.save()
        self.press(1715, 967, "team", 3.5)

    def lineup(self, r):
        """Who comes in from the backup for whom: [[seat, tier, seat out, tier out], ...]. One tier more was no gain in Schema 1 to 3 (the new one has no E.G.O yet)."""
        tier = {i: a[0] or 0 for i, a in enumerate(r) if a}
        field, back = [i for i in tier if r[i][1] == "field"], sorted((i for i in tier if r[i][1] == "backup"), key=lambda i: -tier[i])
        undo = self.m.pop("undo", None)
        if undo:
            return [[o, to, b, tb] for b, tb, o, to in undo if o in back and b in field and (tier[b], tier[o]) == (tb, to)]
        out, step, tried = [], 1 if self.k > 3 else 2, [p[:2] for p in self.m.get("bad", [])]
        for b in back:
            if tried.count([b, tier[b]]) > 1:             # weaker in two places already: it stays in the backup
                continue
            f = [f for f in field if tier[b] - tier[f] >= step and [b, tier[b], f, tier[f]] not in self.m.get("bad", []) and f not in [p[2] for p in out]]
            if f:
                f = min(f, key=tier.get)
                out.append([b, tier[b], f, tier[f]])
        return out

    def judge(self, now):
        """What the last change of the line-up did to the Craftpower. A won fight adds 1 to 3 by itself; a boss opens another place, which says nothing."""
        s = self.m.pop("swap", None)
        if not s or not now or not s["power"] or self.m.get("stop") == "boss":
            return
        self.say(f"   line-up {s['pairs']}: Craftpower {s['power']} -> {now}")
        if now < s["power"] - 3:
            self.m["bad"], self.m["undo"] = self.m.get("bad", []) + s["pairs"], s["pairs"]
        self.save()

    def sort(self, order):
        self.tap(1777, 840, wait=.5)
        if self.wait(("popup_order",), 2.5) is None:
            return
        self.tap(1136, 695, wait=.6)
        self.wait(("team",), 3)
        for i in order:
            self.tap(*F.SEATS[i], wait=.12)
        im = self.still(timeout=1.0)
        r = F.roster(im)
        missing = [i for i, a in enumerate(r) if a and a[1] == "out"]
        for i in missing:
            self.tap(*F.SEATS[i], wait=.2)
        self.say("sorted: " + " ".join("." if a is None else f"{a[0]}{a[1][0]}" for a in r) + (f", added {len(missing)}" if missing else ""))

    def on_popup_order(self, img):
        self.tap(788, 695, wait=.6)

    def on_fight(self, img):
        t0, seen, clicked, taps, pressed, fast = H.clock(), H.clock(), {}, 0, 0, 0.0
        hint, hp, course, marked, worry, holds = self.m.get("field"), None, [], 0, 0, []
        lazy = not self.m.get("lost") and R.lazy(self.k, self.m.get("stop"), self.word(), self.m.get("health"))
        if self.m.get("told") != self.m["fights"]:
            self.m["told"] = self.m["fights"]
            self.tell(f"Fight {self.m['fights']}: {NAMES.get(self.m.get('stop'), 'a fight')}")
            H.move(1715, 1066)                            # off the strip, where a held button cannot touch anything
        self.report({"boss": "Boss fight", "final": "Final boss fight", "elite": "Elite fight"}.get(self.m.get("stop"), "Fighting"))
        dark, calm, foe = False, False, None
        while True:
            H.check()
            im = H.grab()
            n = V.screen(im)
            now = H.clock()
            if dark and n is not None:
                dark = False
                holds.append(f"{now - t0:.0f}:{now - seen:.1f}")
            if n is None and .3 < now - seen < 40 and now - pressed < 9:      # an E.G.O animation: a held button plays it at three times the speed
                dark = True
                if not H.held():
                    H.hold(True)
                H.rest(.12)
                continue
            if H.held():
                fast += now - pressed
                H.hold(False)
            pressed = now
            if n == "fight":
                seen = now
                size, st = S.read(im, hint)
                mine, his = F.health(im)
                hp, foe = mine or hp, round(his[0] / his[1], 2) if his else foe
                if mine and his and (now - marked > 9 or not his[0]):
                    marked = now
                    c = f"{100 * mine[0] // mine[1]}/{100 * his[0] // his[1]}"
                    if c != (course or [""])[-1]:
                        course.append(c)
                if mine and his and not lazy:
                    was, calm = calm, R.calm(mine, his, self.m.get("stop"))
                    if calm != was and course:
                        course[-1] += "-" if calm else "+"
                if mine and his and lazy:
                    worry = worry + 1 if his[0] and R.trouble(mine, his) else 0
                    if worry > 2:                         # one number read wrong is no reason
                        lazy = False
                        course.append("E.G.O on")
                go = None
                if size and not lazy and not calm:
                    boxes = {i: b for i, _, b in S.slots(size)}
                    for i, mood, slots in st:
                        if mood is None or "queued" in slots:
                            continue
                        for j in (3, 2, 1, 0):
                            if slots[j] == "ready" and mood >= 48 + 14 * j and now - clicked.get((i, j), 0) > 7:
                                if go is None or j > go[1]:
                                    go = (i, j)
                                break
                if go:
                    x, y, w, h = boxes[go[0]][go[1]]
                    self.tap(x + w / 2, y + h * .45)
                    H.move(x + w / 2, 1066)                    # off the strip: the tooltip would cover the next slots
                    clicked[go] = H.clock()
                    taps += 1
                    continue
                H.rest(.3)
                continue
            if n in ("popup_ended", "popup_closed", "popup_again", "notice", "success", "report", "pack_choice", "result", "map", "elite_reward", "boss_reward", "team", "panel_retry", "node_panel"):
                if hp:
                    self.m["foe"], self.m["spared"] = foe, lazy
                    self.m["health"] = min(1.0, round(hp[0] / hp[1] + (.1 if lazy else 0), 2))      # with E.G.O it would have been about that much more
                    self.save()
                if now - t0 > 4:
                    self.say(f"fight over after {now - t0:.0f} s, {taps} E.G.O clicks, {fast:.0f} s sped up, health {hp and round(100 * hp[0] / hp[1])}% -> {n}")
                    self.say("   course " + " ".join(course) + (", without E.G.O" if lazy else "") + (", held " + " ".join(holds) if holds else ""))
                return
            if n is not None or now - seen > 75:
                raise Stuck(f"fight: {n}")
            H.rest(.2)

    def on_success(self, img):
        if self.wait((), 7, gone="success") is None:
            self.tap(960, 850, wait=1)

    def on_report(self, img):
        im = self.still(timeout=1.5)
        left = F.failed(im)
        self.m["lost"] = 0 if left is None else self.m.get("lost", 0) + 1      # times in a row
        if left is not None:
            self.m["losses"] = max(self.m.get("losses", 0) + 1, RETRIES + 1 - left if left else 0)
            if self.way[-1:] not in ("", "-"):
                self.note("-")
            foe = self.m.get("foe")
            self.say(f"lost fight {self.m['fights']} ({self.m.get('stop')}), {left} retries left, enemies at {foe}")
            if left and self.m["losses"] > self.o["retries"]:
                self.m["forfeit"] = "retries"
                self.tell("The fight is lost, giving the run up as set")
            elif left and R.hopeless(self.m.get("stop"), foe, self.m.get("spared"), self.m["lost"]):
                self.m["forfeit"] = "hopeless"
                self.tell("The fight is lost with no chance to win it, giving the run up")
            else:
                self.tell("The fight is lost" + (", trying it again" if left else ""))
        self.save()
        self.report("Battle Report")
        self.press(1713, 987, "report", 1.6)

    # ------------------------------------------------------------ packs and cards
    def limit(self):
        """How many may be in the team. A beaten boss already gives the places of the next Schema."""
        return LIMIT[min(5, self.k + (self.m.get("stop") == "boss"))][1]

    def shuffles(self, im):
        return F.ratio(im, (190, 690, 80, 54), "bright", 16, 44)

    def on_pack_choice(self, img):
        self.report("Choosing a pack")
        ks = self.value(lambda im: [(k["tier"], k["ids"], k["egos"], k["mine"]) for k in F.packs(im)], 3.0, ok=lambda v: v is not None and all(a[1] + a[2] for a in v))
        im = H.grab()
        if ks is None:
            ks = [(k["tier"], k["ids"], k["egos"], k["mine"]) for k in F.packs(im)]
        ks = [dict(zip(("tier", "ids", "egos", "mine"), k)) for k in ks]
        k = self.k
        free = self.limit() - self.m["roster"]
        r, more = self.shuffles(im), F.room(im)
        do, i, v, ahead = R.pack_choice(ks, free, k, r[0] if r else 0, more)
        self.say("packs " + " | ".join(f"tier {a['tier']} {a['ids']}+{a['egos']} mine {a['mine']} = {b:.0f}" for a, b in zip(ks, v)) + "; room " + " ".join(f"{a['tier']}:{a['ids']}+{a['egos']}" for a in more) + f", free {free}, reshuffles {r}: {do} {i + 1} ({ahead:+.0f})")
        if do == "shuffle":
            self.m["shuffled"] = self.m.get("shuffled", 0) + 1
            self.save()
            self.repeat = 0
            self.tap((477, 953, 1431)[i], 711, wait=1.6)
            return
        self.tap(F.PACKS[i], 453, wait=.7)
        self.tap(1749, 991)
        self.wait(("cards",), 25)

    def craft(self, state, timeout=1.2):
        """The Craftpower once the screen shows this state twice in a row, or None."""
        t, last = H.clock(), None
        while H.clock() - t < timeout:
            s = F.craft_state(H.grab())
            if s and s[0] == state and s == last:
                return s
            last = s
            H.rest(.05)
        return None

    def turn(self, x, side):
        """Puts the switch above a card to this side."""
        t = H.clock()
        self.tap(x + (58 if side == "right" else -55), 288)
        while H.clock() - t < .8:
            H.rest(.04)
            s = F.switch(H.grab(), round(x))
            if s and s["on"] == side:
                return True
        return False

    def gain(self, x):
        """What choosing this card adds: chosen for a moment, then dropped again."""
        self.tap(x, 490)
        v = self.craft("chosen")
        self.tap(x, 490)
        if self.craft("idle", .7) is None and self.craft("chosen", .3):
            self.tap(x, 490)
            self.craft("idle", .7)
        if v is None:
            return None
        self.olds.append(v[1])                            # the old number is the same for every card: one wrong reading is outvoted
        return v[2] - max(self.olds, key=self.olds.count)

    def weigh(self, k, crowded):
        """Chooses the card for a moment to read what it adds to the team."""
        if not self.at("cards"):
            return False
        k["full"] = bool(crowded and k["sw"] and not k["ego"] and k["sw"]["left"] == "team")
        k["gain"] = self.gain(k["x"])
        k["uptie"] = None
        if not k["ego"] and k["sw"] and k["sw"]["own"] and k["sw"]["left"] != "team":      # what an Uptie from these Slivers would give
            if self.turn(k["x"], "right"):
                t = H.clock()
                while H.clock() - t < .5:
                    im = H.grab()
                    if F.uptie_now(im, k["x"]):
                        k["uptie"] = self.gain(k["x"])
                        break
                    H.rest(.05)
            self.turn(k["x"], "left")
        return True

    def weigh_egos(self, c, egos):
        """The E.G.O cards from best to worst with the identity chosen already."""
        craft = lambda: self.value(lambda im: F.craft(im)[1], 1.0) or 0
        base, got = craft(), []
        for i in egos:
            self.tap(c[i]["x"], 490, wait=.4)
            got.append((craft() - base, -i))
            self.tap(c[i]["x"], 490, wait=.3)
        got.sort(reverse=True)
        self.say(f"   E.G.O with the new identity: {[(-i + 1, v) for v, i in got]}")
        return [-i for _, i in got]

    def on_cards(self, img):
        im = self.sure("cards", 2.0)
        if im is None:
            return
        self.report("Choosing cards")
        c, need = F.cards(im), F.picks(im)
        if c and self.repeat > 3 and not (need["id"][1] + need["ego"][1]):
            need = R.asked(c)
            self.say(f"cards: the counters cannot be read, by the number of cards {need}")
        if not c or not (need["id"][1] + need["ego"][1]):
            if self.repeat == 4:
                self.say("cards: none found")
            H.rest(.6)
            return
        for k in c:
            k["full"] = F.full(im, k["x"])
            if k["sw"] and k["sw"]["on"] == "right":
                self.tap(k["x"] - 55, 288, wait=.25)
        if need["id"][0] + need["ego"][0] and self.repeat < 3:      # chosen before (after a cancelled popup or a restart): drop them
            for k in F.chosen(im, c, need):
                self.tap(k["x"], 490, wait=.3)
            im = self.still(timeout=1.0)
            need = F.picks(im)
            if need["id"][0] + need["ego"][0]:
                self.say(f"cards: some stay chosen, the counters say {need}")
                return
        crowded = any(k["full"] for k in c)
        self.olds = [n for n in F.craft(im)[:1] if n]
        self.judge(self.olds[0] if self.olds else None)
        t = H.clock()
        for k in c:
            if not self.weigh(k, crowded):
                return
        took = H.clock() - t
        n = {"id": need["id"][1], "ego": need["ego"][1]}
        free = 0 if crowded else max(0, self.limit() - self.m["roster"])
        loss, schema = self.m.get("loss", 12), self.k
        left = F.ratio(im, (440, 842, 100, 42), "blue", 18, 40)
        uni = F.slivers(im)
        spare = (left[0] if left else 0) - R.KEEP.get(schema, 3)
        for turn in range(5):
            stock = self.m.get("uni") if uni is None else uni
            pick, self.m["margin"], worth = R.card_choice(c, n, free, loss, schema, stock)
            low = R.card_to_swap(c, pick, worth, schema, loss, stock) if turn < min(4, spare) else None
            if low is None:
                break
            x, was = c[low]["x"], c[low]["gain"]
            self.tap(x, 790, wait=.5)
            im = self.still((round(x) - 120, 320, 240, 440), 2.5)
            new = min(F.cards(im) or [{"x": -999}], key=lambda k: abs(k["x"] - x))
            if abs(new["x"] - x) > 20:
                return
            new["full"], new["swapped"] = False, True
            if new["sw"] and new["sw"]["on"] == "right":
                self.tap(x - 55, 288, wait=.25)
            if not self.weigh(new, crowded):
                return
            c[low] = new
            self.say(f"   card {low + 1} reshuffled, {spare - turn} to spare: gain {was} -> {new['gain']}")
        self.say("cards " + " | ".join(("E.G.O" if k["ego"] else "ID") + (" full" if k["full"] else "") + f" gain {k['gain']}" + (f" or {k['sw']['n']}{'own' if k['sw']['own'] else 'uni'}" + (f" ({k['uptie']})" if k.get("uptie") else "") if k["sw"] else "") for k in c) + f" -> {[(i + 1, s) for i, s in pick]}, weighed in {took:.0f} s")
        egos = [i for i, k in enumerate(c) if k["ego"]]
        blind = n["ego"] and any(side == "left" and not c[i]["ego"] for i, side in pick) and all(not c[i]["sw"] and not c[i]["gain"] for i in egos)
        for i, side in pick:
            if not self.at("cards"):
                return
            if blind and i in egos:                       # E.G.O of a Sinner who joins with this very pack: they count once the identity is chosen
                pick = [p for p in pick if p[0] not in egos] + [(j, "left") for j in self.weigh_egos(c, egos)[:n["ego"]]]
                for j, _ in pick:
                    if j in egos:
                        self.tap(c[j]["x"], 490, wait=.35)
                break
            if side == "right":
                self.tap(c[i]["x"] + 58, 288, wait=.3)
            self.tap(c[i]["x"], 490, wait=.35)
        pick = self.undouble(c, pick)
        im = self.still(timeout=1.0)
        now = F.picks(im)
        if not F.lit(im, (1620, 962, 110, 46)):
            self.say(f"cards: Confirm is not lit, {now}")
            self.fix_cards(c, pick, now)
        new = sum(1 for i, s in pick if s == "left" and not c[i]["ego"] and (not c[i]["sw"] or c[i]["sw"]["left"] == "team"))
        if uni is not None:
            self.m["uni"] = uni + sum(c[i]["sw"]["n"] or 0 for i, s in pick if s == "right" and not c[i]["ego"] and not c[i]["sw"]["own"])
        self.m["newcomers"] = new
        self.save()
        self.tap(1745, 985)
        n = self.next(("cards",), 7)
        if n and n != "popup_full":
            self.m["replanned"] = 0
            self.m["roster"] += new
        self.save()

    def undouble(self, c, pick):
        """Two E.G.O of one rank for the same Sinner: the second one would only turn into Slivers, so something else is looked for beside the first."""
        out = set()
        for _ in range(3):
            im = self.still(timeout=1.0)
            mine = [i for i, s in pick if s == "left" and c[i]["ego"]]
            if len(mine) < 2 or not F.double(im):
                break
            low = min(mine, key=lambda i: c[i]["gain"] or 0)
            out.add(low)
            v, i = max(((k["gain"] or 0, i) for i, k in enumerate(c) if k["ego"] and i not in out and i not in mine), default=(0, None))
            self.say(f"   card {low + 1} has the rank of another one, " + (f"card {i + 1} instead" if v >= 6 else "nothing better there"))
            if v < 6:                                     # about what the Slivers are worth
                break
            self.tap(c[low]["x"], 490, wait=.35)
            self.tap(c[i]["x"], 490, wait=.35)
            pick = [p for p in pick if p[0] != low] + [(i, "left")]
        self.m["egos"] = [c[i]["gain"] or 0 for i in sorted(i for i, s in pick if s == "left" and c[i]["ego"])]
        return pick

    def on_popup_pick(self, img):
        """Which of the two E.G.O of one rank is equipped: the better one, the other turns into Slivers."""
        g = self.m.get("egos") or [0]
        best = g.index(max(g)) if len(g) == 2 else 0
        self.say(f"two E.G.O of one rank, gains {g}: taking the {('left', 'right')[best]} one")
        self.tap((835, 1083)[best], 525, wait=.6)
        self.press(1561, 918, "popup_pick")
        self.next(("cards",))

    def fix_cards(self, c, pick, now):
        """Fewer cards than needed are chosen: tries the others."""
        for i, k in enumerate(c):
            kind = "ego" if k["ego"] else "id"
            if now[kind][0] >= now[kind][1] or i in [p[0] for p in pick]:
                continue
            self.tap(k["x"], 490, wait=.4)
            now = F.picks(H.grab())

    def on_popup_replace(self, img):
        if self.m.pop("hoped", None) == self.m["fights"]:      # the Elite's recruit was taken for the free place, but that Sinner is in the team
            self.m["known"] = self.m["fights"]
            self.m["roster"] -= 1
            self.save()
            self.say("the recruit is a Sinner of the team: choosing again")
            self.press(831, 819, "popup_replace")
            return
        self.press(1086, 819, "popup_replace")
        self.next(("cards", "elite_reward", "elite_replace", "temptation"))

    def on_popup_replace_ego(self, img):
        self.press(1096, 787, "popup_replace_ego")
        self.next(("cards",))

    def on_popup_exchange(self, img):
        self.tap(1221, 551, wait=.3)                      # as many as possible
        self.press(1101, 705, "popup_exchange")
        self.next(())

    def on_popup_pass(self, img):
        self.press(956, 750, "popup_pass")

    def on_panel_unreachable(self, img):
        """Closes a node panel: a click on a free place of the map."""
        o, cells, _ = B.read(img)
        z = B.ZOOM[o[2]] if o else 246.5
        taken = [(o[0] + i * z, o[1] + j * z) for i, j in cells] if o else [(960, 540)]
        free = [(x, y) for y in (640, 420, 220, 820) for x in (330, 640, 180, 1250)]
        x, y = max(free, key=lambda q: min(min(abs(q[0] - a) + abs(q[1] - b) for a, b in taken), 260))
        self.tap(x, y, wait=.6)

    def on_popup_full(self, img):
        """Somebody has to leave. The cards are sorted by what losing them costs, the first one costs least."""
        im = self.sure("popup_full")
        if im is None:
            return
        art = lambda x: min(im[400:480, x - 70:x - 10].std(), im[400:480, x + 10:x + 70].std()) > 20
        cols = next((n for n in range(6, 0, -1) if art(round(958 - 106.5 * (n - 1)))), 1)
        x = round(958 - 106.5 * (cols - 1))
        two = min(im[650:730, x - 70:x - 10].std(), im[650:730, x + 10:x + 70].std()) > 20
        seats = [(x + 213 * c, y) for c in range(cols) for y in ((440, 692) if two else (440,))]      # sorted down the columns
        need = self.value(F.popup_count, 1.0) or 1
        before = g = self.value(F.popup_gain, 1.0)
        if need > 1:
            self.say(f"   {need} have to go")
            for seat in seats[:need]:
                self.tap(*seat, wait=.5)
            g = self.value(F.popup_gain, 1.2)
        else:
            for _ in range(3):
                self.tap(x, 440, wait=.35)
                g = self.value(F.popup_gain, 1.2)
                if g is not None and g != before:
                    break
        loss = before - g if before is not None and g is not None else None
        known, margin = self.m.get("loss", 12), self.m.get("margin")
        if loss is not None and 0 < loss < 400:
            self.m["loss"] = loss
        self.say(f"team full: +{before} and -{loss} (thought -{known}, margin {margin}), {cols} columns, net {g}")
        if loss is not None and margin is not None and loss - known > margin and not self.m.get("replanned"):
            self.m["replanned"] = 1
            self.m["roster"] = self.limit() + need - self.m.pop("newcomers", 1)
            self.save()
            self.press(840, 968, "popup_full")
        else:
            self.save()
            self.press(1067, 968, "popup_full")
            self.next(("cards", "elite_reward", "temptation"))
            self.m["replanned"] = 0
            self.m["roster"] = self.limit()
            self.m.pop("newcomers", None)
            self.save()

    # ------------------------------------------------------------ rewards
    def on_elite_reward(self, img):
        im = self.sure("elite_reward", 2.0)
        if im is None:
            return
        self.report("Elite reward")
        now = self.value(F.craft_elite, 2.5)              # a toast can cover it
        got, old = {}, []
        dead = self.m.get("dead") or [None]
        dead = dead[1:] if dead[0] == self.m["fights"] else []
        for name, x in (("replace", 268), ("recruit", 737), ("upgrade", 1207)):
            if name in dead:
                continue
            if not self.at("elite_reward"):
                return
            self.tap(x, 450, wait=.45)
            v = self.value(F.craft_elite, 1.2)
            im = H.grab()
            old.append(F.craft_old(im))
            got[name] = v if v and F.lit(im, (1600, 1000, 170, 40)) else None
        seen = [v for v in (now, *old[1:2], *old[:1], *old[2:]) if v]
        now = max(seen, key=lambda v: (seen.count(v), -seen.index(v))) if seen else min([v for v in got.values() if v] or [0])
        got = {k: -1 if v is None else v - now for k, v in got.items()}
        if len(dead) == 3:
            self.say("Elite reward: none of the three can be taken")
            self.tap(1676, 450, wait=.4)                  # Decline
            self.press(1687, 1021, "elite_reward")
            return
        free = self.limit() - self.m["roster"]
        hope = free > 0 and got.get("recruit", 0) > 0 and self.m.get("known") != self.m["fights"]
        if hope:
            got["recruit"] += 12
        elif free <= 0 and got.get("recruit", 0) > 0:     # somebody has to leave for it
            got["recruit"] -= max(self.m.get("loss", 12), 8)
        best = max(got, key=lambda k: (got[k], k == "upgrade"))      # Slivers are never lost, an identity may be
        self.say(f"Elite reward at {now}: {got}, free {free} -> {best}")
        self.tap({"replace": 268, "recruit": 737, "upgrade": 1207}[best], 450, wait=.4)
        if best == "recruit" and hope:
            self.m["roster"] += 1
            self.m["hoped"] = self.m["fights"]
            self.save()
        self.press(1687, 1021, "elite_reward")

    def best_of(self, places, tag, reward):
        """Clicks every place once, reads the Craftpower it leads to, and leaves the best one chosen.
        False when there is none to choose: then it goes back to the rewards, where this one is left out."""
        got = []
        for x, y in places:
            self.tap(x, y, wait=.3)
            v = self.value(F.craft_elite, 1.0)
            if F.lit(H.grab(), (1600, 1000, 170, 40)):
                got.append((v or 0, x, y))
        self.say(f"{tag}: {[(v, x) for v, x, _ in got]}")
        if not got:
            dead = self.m.get("dead") or [None]
            self.m["dead"] = [self.m["fights"], *(dead[1:] if dead[0] == self.m["fights"] else []), reward]
            self.save()
            self.tap(147, 70)
            if self.next((tag,), 5) != "elite_reward":
                raise Stuck(f"{tag}: nothing can be chosen")
            self.say(f"{tag}: nothing can be chosen, another reward instead")
            return False
        v, x, y = max(got)
        if (x, y) != got[-1][1:]:
            self.tap(x, y, wait=.4)
        if not F.lit(H.grab(), (1600, 1000, 170, 40)):    # the second click dropped it
            self.tap(x, y, wait=.4)
        return True

    def on_upgrade(self, img):
        im = self.sure("upgrade")
        if im is None:
            return
        if self.m["roster"] <= 6:
            places = [(x, 556) for x in (256, 540, 821, 1101, 1383, 1664)]
        else:
            places = [(x, y) for y in (407, 707) for x in (256, 540, 821, 1101, 1383, 1664)]
        if self.best_of([(x, y) for x, y in places if im[y - 60:y + 60, x - 60:x + 60].std() > 22], "upgrade", "upgrade"):
            self.press(1687, 1021, "upgrade", 3.0)

    def on_elite_replace(self, img):
        im = self.sure("elite_replace")
        if im is None:
            return
        if self.best_of([(x, 560) for x in F.incoming(im)], "elite_replace", "replace"):
            self.press(1687, 1021, "elite_replace", 3.0)

    def take(self, name, places):
        """The first of these reward cards that lights Confirm up, and Confirm."""
        for x in places:
            self.tap(x, 567, wait=.3)
            if self.value(lambda im: F.lit(im, (1600, 965, 240, 48)) or None, 1.2):
                break
        self.press(1720, 989, name)

    def on_boss_reward(self, img):
        im = self.sure("boss_reward")
        if im is None:
            return
        self.take("boss_reward", F.rewards(im) or [282])

    def on_boss_reward4(self, img):
        """After Schema 4: Uptie +2 with a random pack, or six universal Slivers with a better pack for a chosen Sinner.
        The Slivers come last, or alone when nobody is left to Uptie."""
        im = self.sure("boss_reward4")
        if im is None:
            return
        self.take("boss_reward4", F.rewards(im)[::-1] or [741, 282])

    def on_sinner_packs(self, img):
        im = self.sure("sinner_packs")
        if im is None:
            return
        mine = F.in_team(im)
        costs = self.m.get("costs") or [None] * 12
        free = [i for i in range(12) if not mine[i]]
        nxt = LIMIT[min(5, self.k + 1)][1]
        if free and sum(mine) < nxt:
            i = free[0]
        else:
            i = min((i for i in range(12) if mine[i]), key=lambda i: costs[i] if costs[i] is not None else 3)
        x, y = F.PACK_SEATS[i]
        self.say(f"Sinner pack: {F.SINNERS[i]}")
        self.tap(x, y - 64, wait=.5)
        self.press(1720, 988, "sinner_packs", 3.0)

    # ------------------------------------------------------------ Respite and Temptation
    def on_respite(self, img):
        im = self.sure("respite")
        if im is None:
            return
        self.report("Respite")
        r = F.respite(im)
        k = self.k
        tries = self.m.setdefault("respite_tries", {})
        here = f"{k}:{self.m.get('going') or self.m.get('pos')}"
        if tries.get("at") != here:
            tries.clear()
            tries["at"] = here
        self.say(f"Respite: {r}")
        if r["uni"] is not None:
            self.m["uni"] = r["uni"]
        if r["exchange"] and tries.get("exchange", 0) < 4:
            tries["exchange"] = tries.get("exchange", 0) + 1
            self.save()
            self.tap(203, 587)
            self.next(("respite",), 3)
            return
        if r["spend"] and tries.get("spend", 0) < 6:
            tries["spend"] = tries.get("spend", 0) + 1
            self.save()
            self.tap(475, 780)
            self.wait(("universal",), 3)
            return
        gift = "roll" if tries.get("no_uptie") or self.want_roll() else "uptie"
        self.say(f"Respite gift: {gift}")
        for x in (1099, 1597) if gift == "uptie" else (1597, 1099):
            self.tap(x, 447, wait=.3)
            if self.value(lambda im: F.lit(im, (1580, 880, 190, 46)) or None, 1.2):
                break
        self.tap(1673, 905)
        self.wait((), 6, gone="respite")

    def want_roll(self):
        """Is one more roll worth more than the free Uptie?"""
        k, left = self.k, self.m.get("left")
        if left is None:
            return False
        kinds, edges = self.layout()
        at = tuple(self.m.get("going") or self.m["pos"])
        kinds = dict(kinds)
        kinds[at] = "clear"
        ease = R.ease(self.m.get("health"), self.word(), k)
        a, b = (R.plan(kinds, edges, at, left + n, k, ease=ease, bonus=self.m.get("bonus", 0) + n, spend=R.spend(k, 0), used=self.used(k), rolled=self.rolled(), elite_ok=self.elites(k))[0] for n in (0, 1))
        self.say(f"   {left} rolls left, one more would be worth {b - a:.2f}")
        return b - a > R.GIFT[k]

    def levels(self):
        """The Uptie screen and its levels once all cards stand there: they come in one after the other."""
        t, last = H.clock(), None
        while True:
            im = self.still(timeout=1.2)
            lv = F.upties(im)
            if lv == last and any(v is not None for v in lv) or H.clock() - t > 3:
                return im, lv
            last = lv
            H.rest(.15)

    def raise_one(self, tag, firsts=True):
        """The Uptie screens: III first on the most expensive card, then II, then IV. From I to II only when firsts is on."""
        im, lv = self.levels()
        costs = self.m.get("costs") or [None] * 12
        order = {2: 3, 1: 2, 3: 1.6}
        rank = sorted((i for i in range(12) if lv[i]), key=lambda i: -(order[lv[i]] * ((costs[i] if costs[i] is not None else 2) + 1)))
        if not firsts:
            rank = [i for i in rank if lv[i] > 1]
        self.say(f"{tag}: levels {lv}, order {[F.SINNERS[i] for i in rank[:4]]}")
        for i in rank:
            x, y = F.UPTIE_SEATS[i]
            self.tap(x, y + 345, wait=.5)
            im = H.grab()
            if F.lit(im, (1580, 880, 190, 46)):
                self.tap(1673, 905)
                H.rest(1.2)
                return lv[i]
        return 0

    def on_universal(self, img):
        tries = self.m.setdefault("respite_tries", {})    # I to II brings next to nothing by itself: once, and the free Uptie makes it a III
        got = self.raise_one("universal", self.k == 5 or not tries.get("first"))
        if got == 1:
            tries["first"] = 1
        if not got:
            tries["spend"] = 9
        self.save()
        im = self.wait(("respite", "map"), 2.5)
        if im is None and V.screen(H.grab()) == "universal":
            self.tap(121, 150, wait=.8)

    def on_respite_upgrade(self, img):
        """The free Uptie pays when it makes a III on a strong card. From I to II it gives next to nothing: the roll is better then."""
        im, lv = self.levels()
        costs = self.m.get("costs") or [None] * 12
        if not any(lv) or self.k < 5 and not any(lv[i] == 2 and (costs[i] or 0) >= 3 for i in range(12)):
            self.say(f"Respite: no Uptie III in reach {lv}, taking the roll")
            self.m.setdefault("respite_tries", {})["no_uptie"] = 1
            self.save()
            self.tap(121, 150)
            self.next(("respite_upgrade",), 4)
            return
        self.raise_one("respite_upgrade")
        self.next(("respite_upgrade",), 6)

    def on_popup_menu(self, img):
        """The gear menu of the map: "Pause and Exit", "Forfeit Schemacraft Run", "Close"."""
        self.press(*((960, 588) if self.m.get("forfeit") else (960, 700)), "popup_menu")

    def on_popup_forfeit(self, img):
        self.press(*((1106, 689) if self.m.get("forfeit") else (812, 689)), "popup_forfeit", 3.0)

    def on_popup_ask(self, img):
        """A question the bot was never taught: Cancel, and Confirm when the same fight brings it up again."""
        key = [self.m.get("fights"), self.m.get("stop")]
        again = self.m.get("asked") == key
        self.m["asked"] = key
        self.save()
        self.say("unknown question, " + ("confirmed" if again else "cancelled"))
        self.press(1106 if again else 812, 689, "popup_ask")

    def on_popup_ended(self, img):
        """The new week closes an open run, whatever its state. The lobby then counts it as finished."""
        self.tell("The weekly reset has ended the run")
        self.m["reset"] = True
        self.save()
        self.press(960, 700, "popup_ended")

    def on_popup_closed(self, img):
        """The mode is shut for maintenance. The lobby and the starting page still open then, only the start is refused."""
        if not self.m.get("fights"):
            self.m["playing"] = False
            self.save()
        self.press(807, 700, "popup_closed")
        raise Done("The game has closed Schemacraft for maintenance.")

    def on_popup_again(self, img):
        """Any other message with Close and Retry, as for a lost connection."""
        t = H.clock()
        params.SERVER_ERROR = time.time()
        self.retried = [x for x in self.retried if t - x < 180] + [t]
        if len(self.retried) > 6:
            raise Stuck("a message comes back after every Retry")
        self.say("unknown message with Retry, trying again")
        H.rest(2)
        self.press(1105, 699, "popup_again", 4)

    def on_notice(self, img):
        """A message with nothing to choose."""
        im = self.sure("notice")
        if im is None:
            return
        self.say("unknown notice, confirmed")
        self.press(960, V.notice(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)), "notice")

    def on_popup_unclaimed(self, img):
        self.press(1106, 689, "popup_unclaimed")

    def on_threadspin(self, img):
        self.tap(1538, 967, wait=1)

    def on_details(self, img):
        """The page about one identity, opened by a click that went astray."""
        self.press(134, 71, "details")

    def on_tutorial(self, img):
        """An explanation the game shows once."""
        self.press(143, 70, "tutorial")

    def on_event(self, img):
        im = self.still(timeout=1.5)
        end = False
        for _ in range(8):
            g = cv2.cvtColor(H.grab(), cv2.COLOR_BGR2GRAY)
            at, what, left = V.event(g), "declined", 1300
            if not at:
                if not V.offers(g):
                    return
                if not end:                               # the way out is the last entry of a long list
                    end = True
                    H.wheel(-10, 1560, 500)
                    H.rest(1)
                    continue
                at, what, left = V.unchanged(g), "the final boss stays", 1365
                if not at:
                    H.rest(.3)
                    continue
            if at[0] > left:                              # not chosen yet
                self.tap(at[0] + (140 if left == 1300 else 0), at[1] - 40, wait=.8)
                continue
            self.say(f"event: {what}")
            self.tap(*(V.confirm(g) or (1733, at[1] + 51)))
            self.wait((), 6, gone="event")
            return
        raise Stuck("no way out of this event")

    def on_temptation(self, img):
        im = self.sure("temptation")
        if im is None:
            return
        self.report("Temptation")
        got = self.value(F.temptation, 2.0, ok=lambda v: v is not None and any(o["gain"] is not None for o in v[0]))
        offers, rolls = got or F.temptation(im)
        free = self.limit() - self.m["roster"]
        i, margin, rows = R.temptation(offers, rolls, free, self.m.get("loss", 12), self.k)
        self.say(f"Temptation, {rolls} rolls, free {free}: " + " | ".join(f"{o['gain']} for {o['rolls']}{' new' if o['new'] else ''}" for o in offers) + f", values {rows} -> {'declined' if i is None else i + 1}")
        self.m["margin"] = margin
        if i is not None and offers[i]["new"] and free > 0:
            self.m["roster"] += 1
        self.save()
        self.tap(1529 if i is None else offers[i]["x"], 500, wait=.6)
        self.tap(1673, 905)
        self.wait((), 6, gone="temptation")


# what is done on which screen
SCREENS = {
    "lobby": Player.on_lobby,
    "start_team": Player.on_start_team,
    "result": Player.on_result,
    "map": Player.on_map,
    "node_panel": Player.on_node_panel,
    "panel_retry": Player.on_panel_retry,
    "panel_deploy": Player.on_panel_deploy,
    "team": Player.on_team,
    "popup_order": Player.on_popup_order,
    "fight": Player.on_fight,
    "success": Player.on_success,
    "report": Player.on_report,
    "pack_choice": Player.on_pack_choice,
    "cards": Player.on_cards,
    "popup_pick": Player.on_popup_pick,
    "popup_replace": Player.on_popup_replace,
    "popup_replace_ego": Player.on_popup_replace_ego,
    "popup_exchange": Player.on_popup_exchange,
    "popup_pass": Player.on_popup_pass,
    "panel_unreachable": Player.on_panel_unreachable,
    "popup_full": Player.on_popup_full,
    "elite_reward": Player.on_elite_reward,
    "upgrade": Player.on_upgrade,
    "elite_replace": Player.on_elite_replace,
    "boss_reward": Player.on_boss_reward,
    "boss_reward4": Player.on_boss_reward4,
    "sinner_packs": Player.on_sinner_packs,
    "respite": Player.on_respite,
    "universal": Player.on_universal,
    "respite_upgrade": Player.on_respite_upgrade,
    "popup_menu": Player.on_popup_menu,
    "popup_forfeit": Player.on_popup_forfeit,
    "popup_ask": Player.on_popup_ask,
    "popup_ended": Player.on_popup_ended,
    "popup_closed": Player.on_popup_closed,
    "popup_again": Player.on_popup_again,
    "notice": Player.on_notice,
    "popup_unclaimed": Player.on_popup_unclaimed,
    "threadspin": Player.on_threadspin,
    "details": Player.on_details,
    "tutorial": Player.on_tutorial,
    "event": Player.on_event,
    "temptation": Player.on_temptation,
}
