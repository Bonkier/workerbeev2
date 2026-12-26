from .forfeit import forfeit_on_map
from .hollow import hollow_run
from .utils.utils import *

# Weights = average battle time in seconds.
priority = {"Event": 0, "Normal": 52, "Miniboss": 67, "Risky": 87, "Focused": 77}
v_list = [0.8, 0.9, 1]
d_list = [None, -0.1, -0.19]
keys_map = {0: "w", 1: "d", 2: "s"}


def is_boss(region=(624, 376, 282, 275)):
    image = screenshot(region=region)
    red_mask = cv2.inRange(image, np.array([0, 0, 180]), np.array([50, 50, 255]))
    
    if any(now.button(f"boss{i}", region, image=red_mask, conf=0.6) for i in range(2)):
        return True
    return False

def is_risky(_loc, region):
    if _loc.button("risk0", region) or \
   any(_loc.button("risk1", region, comp=(1 - 0.14*j)) for j in range(2)) or \
   any(_loc.button("risk2", region, comp=(1 - 0.14*j), v_comp=None, distort=None) for j in range(2)):
        return True
    return False

def is_focused(_loc, region):
    if any(_loc.button(f"focus{j}", region, conf=0.85) for j in range(2)) or \
       any(_loc.button(f"focus{j+2}", region, conf=0.85, v_comp=None, distort=None) for j in range(2)):
        return True
    return False

def is_event(_loc, region):
    if any(_loc.button(f"event{j}", region, conf=0.85) for j in range(2)) or \
           _loc.button("event2", region, conf=0.9, v_comp=None, distort=None):
        return True
    return False

def is_shop(_loc, region):
    if _loc.button("shop0", region) or \
       _loc.button("shop1", region, v_comp=None, distort=None) or \
       (p.HARD and (_loc.button("super0", region) or _loc.button("super1", region, v_comp=None, distort=None))):
        return True
    return False

def get_node_name(_loc, region):
    if is_boss(region):
        return "Boss"
    
    if now_rgb.button("coin", region, conf=0.9):
        if now_rgb.button("gift", region, conf=0.9):
            if is_risky(_loc, region):
                return "Risky"
            elif is_focused(_loc, region):
                return "Focused"
            else:
                return "Miniboss"
        else:
            return "Normal"
    elif is_event(_loc, region):
        return "Event"
    elif is_shop(_loc, region):
        return "Shop"
    else:
        return "Unknown"
    

def _drag_map(dx, dy):
    rest_pointer()
    x, y = win_get_position()
    win_dragTo(x + dx, y + dy, duration=0.35, hook=True, tsize=(1, 1))

def position(shift=0):
    _drag_map(-295, 100 + shift*320)

def directions(is_aligned=True):
    options = {
        0: "_up",
        1: "_forward",
        2: "_down"
    }
    regions = dict()
    dir_reg = "directions_init" if not is_aligned else "directions"
    reg_xy = (634, 80) if is_aligned else (914, 0)
    for i, suffix in options.items():
        if now.button(suffix, dir_reg, conf=0.85):
            regions[i] = (reg_xy[0], reg_xy[1] + i * 310, 282, 275)
    return regions


def get_connections(region=(850, 340, 610, 370)):
    image = screenshot(region=region)
    h, w = image.shape[:2]
    crop_h = int(0.216 * h)
    crop_w = int(0.492 * w)

    images = [
        image[0:crop_h, 0:crop_w],
        image[0:crop_h, w - crop_w:w],
        image[h - crop_h:h, 0:crop_w],
        image[h - crop_h:h, w - crop_w:w]
    ]
    connections = []
    for i, image in enumerate(images):
        paths = dict()
        for j, direction in enumerate(["up", "down"]):
            paths[j] = LocateGray.get_conf(PTH[direction], image=image)
        j = max(paths, key=paths.get)
        if paths[j] >= 0.87:
            connections.append(((i % 2, (i//2) + 1 - j), (i % 2 + 1, (i//2) + j)))
    return connections

def check_connections(connections):
    levels = [y for pair in connections for (_, y) in pair]
    
    has_zero = 0 in levels
    has_two = 2 in levels
    
    if (has_zero and has_two) or (not has_zero and not has_two): return 0
    elif has_zero: return 1
    else: return -1

def next_step(nodes, extra_connections, middle=1):
    """The node to enter among those of the first column: the start of the
    way that takes the least time as far as it shows. `middle` is the floor's
    middle row."""
    L = len(nodes)
    adj = {}
    for i in range(L):
        for j in range(len(nodes[i])):
            if nodes[i][j] is not None:
                adj[(i,j)] = []
    for i in range(L-1):
        for j in range(len(nodes[i])):
            if nodes[i][j] is not None and nodes[i+1][j] is not None:
                adj[(i,j)].append((i+1, j))
    for (a,b),(c,d) in extra_connections:
        if 0 <= a < L and 0 <= b < len(nodes[a]) and 0 <= c < L and 0 <= d < len(nodes[c]):
            if nodes[a][b] is None or nodes[c][d] is None:
                continue
            if a + 1 == c:
                adj.setdefault((a,b), []).append((c,d))
            elif c + 1 == a:
                adj.setdefault((c,d), []).append((a,b))

    # HOLLOW: Faust alone ends most fights in one turn, the focused ones up
    # to floor 3 too. A miniboss, played with the fallback sinners, takes
    # minutes.
    pri = priority
    if hollow_run():
        pri = dict(priority, Normal=28, Focused=32 if p.LVL < 4 else 90,
                   Risky=100, Miniboss=150)
    elif p.RUN_SCRIPT == "saikai_ryoshu" and p.LVL > 1:
        # SAIKAI: alone by then, she is through a focused fight sooner than a
        # normal one, and a risky one takes far longer.
        pri = dict(priority, Normal=40, Focused=32, Risky=90, Miniboss=90)
    elif p.RUN_SCRIPT == "thrill":
        # THRILLVADE: one enemy with all the HP takes twice as long as a normal
        # fight's crowd. Dodging is harder against what a risky one brings.
        pri = dict(priority, Normal=50, Focused=100, Risky=75, Miniboss=130)
    unseen = pri["?"] = 0.65 * pri["Normal"]

    def dfs(i, j):
        base = pri[nodes[i][j]]
        rest = [dfs(ni, nj) for ni, nj in adj.get((i, j), []) if ni == i + 1]
        if rest:
            return base + min(rest)
        # What comes next does not show: a node like any other, the better the
        # more ways there are to choose from.
        on = sum((i, j) in link for link in extra_connections if (i + 1) in (link[0][0], link[1][0]))
        return base + (L - 1 - i) * unseen + unseen / max(1, on)

    ways = [j for j, node in enumerate(nodes[0]) if node is not None]
    if not ways:
        return None, None
    # Of ways that cost the same the one that leaves more ways on, then the
    # middle row.
    best = min(ways, key=lambda j: (dfs(0, j), -len(adj[(0, j)]), abs(j - middle)))
    return best, nodes[0][best]


# "Exploring Floor 3" at the top left of the map: the place of the number.
_FLOOR_NUMBER = (364, 126, 44, 52)
# A node's panel shows the node itself at its left. There the boss's shield
# burns red: 0.14 of the place and up, 0.05 at most on any other node.
_PANEL_NODE = (354, 330, 300, 240)
_panel_red = 0.0


def read_floor():
    """Started in the middle of a floor, no pack screen has told which one
    it is. The map's title does."""
    if getattr(p, "FLOOR_PACK", "") or p.EXTREME:
        return
    seen = {n: LocateGray.get_conf(PTH[f"floor{n}"], region=_FLOOR_NUMBER)
            for n in range(1, 6)}
    first, second = sorted(seen, key=seen.get, reverse=True)[:2]
    if first == p.LVL or seen[first] < 0.9 or seen[first] - seen[second] < 0.04:
        return
    p.LVL = first
    logging.info("The run goes on from floor %d.", first)
    from .pack import _maybe_switch_difficulty
    _maybe_switch_difficulty(first)


def enter(wait=1.2):
    global _panel_red
    if now.button("enter", wait=wait):
        red = cv2.inRange(screenshot(region=_PANEL_NODE), np.array([0, 0, 170]),
                          np.array([60, 60, 255]))
        _panel_red = float((red > 0).mean())
        gui.press("space")
        connection()
        return True
    elif p.EXTREME and now.button("secretEncounter", wait=wait):
        if p.SKIP: button = "skipEncounter"
        else: button = "secretEncounter"
        wait_while_condition(
            condition= lambda: now.button(button),
            action=lambda: click.button(button)
        )
        win_moveTo(1721, 999)
        connection()
        return True
    return False


def _ways_on():
    """The ways on from the party's node, as two looks in a row agree on."""
    before = {}
    for _ in range(12):
        ways = directions(is_aligned=False)
        if ways and ways.keys() == before.keys():
            break
        before = ways
        time.sleep(0.05)
    return ways


def _map_ready(since, fresh=False):
    """When the map that came up at `since` takes keys, clicks and drags. On
    Hard not before the fog has drawn back, after a fight and at the first
    look at a floor (`fresh`) later still."""
    if p.HARD:
        return since + (1.4 if p.FOUGHT or fresh else 1.2)
    return since + (0.25 if p.FOUGHT else 0.0)


def _pick(key, region, name):
    """Choose the node with its key and enter it, with the mouse when the key
    was lost."""
    if hollow_run() and not p.HOLLOW_CORRODED:
        hollow_run().read_map()         # the strip has faded in by now
    if p.KEY_ERRORS < 3:
        slow = name in ("Boss", "Shop", "Unknown")      # the view travels there
        gui.press(key)
        if enter(1.2 if slow else 0.6):
            p.KEY_ERRORS = 0
            return True
        if now.button("Confirm"):                       # a window came over it
            return False
        p.KEY_ERRORS += 1
    win_click(gui.center(region))
    return enter()


def _fog_gone(since):
    """Wait until the fog on Hard has drawn back: about 1.2 s after the map
    came up at `since`."""
    if p.HARD:
        time.sleep(max(0.0, since + 1.15 - time.time()))
        wait_still(_AHEAD, timer=1, looks=2)


# The map right of the party. On Hard the fog draws back one column further
# after every step, which reveals the nodes there.
_AHEAD = (820, 60, 960, 900)

# Where the party's marker stands on a map that is lined up, and where to look
# for it. A good drag ends within 20 px of the place.
_LINED_UP = (409, 480)
_MARKER_AREA = (250, 60, 620, 860)


def _left_to_drag(shift):
    """How far the map still has to go after a drag. None as soon as the
    party's marker rests in its place, or when it does not read at all."""
    left = None
    start = time.time()
    while time.time() - start < 0.6:
        marker = LocateRGB.locate(PTH["Danteh"], region=_MARKER_AREA)
        if marker is not None:
            x, y = gui.center(marker)
            now_left = int(_LINED_UP[0] - x), int(_LINED_UP[1] + shift*320 - y)
            if (left and max(map(abs, now_left)) <= 40
                    and max(abs(a - b) for a, b in zip(left, now_left)) <= 3):
                return None
            left = now_left
        time.sleep(0.05)
    if left is None or max(map(abs, left)) <= 40:
        return None
    return max(-295, min(200, left[0])), max(-220, min(420, left[1]))


# Where the nodes of the next columns stand on a map as it comes up: the
# party's own always at (704, 435). The row above it lies half behind the bars
# along the top and is told by what shows of its nodes below them. In the last
# column the icons at the side hide that as well.
_NODE_XS = (1087, 1470, 1853)
_TOP_ROW = ((1018, 95, 138, 61), (1401, 107, 138, 49))


def _top_node(column):
    """The node of the row above the party's."""
    if column >= len(_TOP_ROW):
        return "Unknown"
    x, y, w, h = _TOP_ROW[column]
    around = cv2.cvtColor(screenshot(region=(x - 26, y, w + 52, h)), cv2.COLOR_BGR2HSV)
    if cv2.inRange(around, (10, 171, 111), (30, 255, 255)).mean() > 28:
        return "Risky"                              # the orange WARNING ring
    pictures = [name for name in PTH if name.startswith(f"top{column + 1}")]
    view = screenshot(region=_TOP_ROW[column])
    view = cv2.merge([view.max(axis=2)] * 3)        # every floor has its colour
    conf, name = max((LocateGray.get_conf(PTH[name], image=view), name) for name in pictures)
    return name[4:].rstrip("0123456789") if conf >= 0.85 else "Unknown"


def _node_ahead(column, i):
    """The node `column` steps on, in the row above the party's (0), in its
    own (1) or in the one below (2)."""
    if i == 0:
        return _top_node(column)
    region = (min(_NODE_XS[column] - 173, 1638), i * 310, 282, 275)
    _loc = LocatePreset(image=screenshot(region=region), v_comp=v_list[i],
                        distort=d_list[column], conf=0.8, wait=False)
    return get_node_name(_loc, region)


def _way_ahead(ways):
    """Choose one of the `ways` on off the map as it came up. The nodes two
    rows away and most of the last column do not show there: to see them the
    map has to be dragged, which takes longer than they save. Returns the way
    and its node, None when a node beside the party does not read."""
    nodes = [[_node_ahead(0, i) if i in ways else None for i in range(3)]]
    if any(nodes[0][i] not in priority for i in ways):
        return None
    for column in range(1, 2 if p.HARD else 3):
        kinds = [_node_ahead(column, i) for i in range(3)]
        nodes.append([kind if kind in priority else "?" if column == 2 else None
                      for kind in kinds])
    links = get_connections(region=(1140, 230, 610, 370))
    return next_step(nodes, links, middle=1 - check_connections(links))


def _line_up(ways, seen):
    """Drag the map that came up at `seen` so that the nodes ahead stand where
    they are read, and see that it got there: a drag on a map that is still
    busy is dropped. Returns by how many rows it was shifted."""
    rest_pointer()
    if not p.HARD:
        wait_still(_AHEAD, timer=0.8)       # it fades in
    # A drag on a Hard map that is still busy is dropped, and no key works
    # there afterwards until something was clicked.
    time.sleep(max(0.0, _map_ready(seen) + (0.5 if p.HARD else 0.0) - time.time()))
    shift = 0
    if not (0 in ways and 2 in ways):
        shift = check_connections(get_connections(region=(1140, 230, 610, 370)))
    position(shift=shift)
    for _ in range(2):
        left = _left_to_drag(shift)
        if left is None:
            break
        logging.info("Map: the drag left %d and %d px to go; dragging again.", *left)
        _drag_map(*left)
    return shift


def _read_fork(shift):
    """The ways on from here, the links behind them and the nodes up to three
    columns ahead, read off the lined up map."""
    regions = directions()
    if shift:
        keys = [i + shift for i in regions if 0 <= i + shift <= 2]
        regions = {key: (634, 80 + key * 310, 282, 275) for key in keys}

    links = get_connections()
    nodes = [[None, None, None] for _ in range(3)]

    for depth in range(3):
        if depth == 0: srch_regions = regions.copy()
        else: srch_regions = {i: (634 + 380 * depth, 80 + i * 310, 282, 275) for i in range(3)}

        for level, region in srch_regions.items():
            _loc = LocatePreset(image=screenshot(region=region), v_comp=v_list[level], distort=d_list[depth], conf=0.8, wait=False)

            if now_rgb.button("coin", region, conf=0.9):
                if now_rgb.button("gift", region, conf=0.9):
                    if is_risky(_loc, region):
                        nodes[depth][level] = "Risky"
                        continue
                    elif is_focused(_loc, region):
                        nodes[depth][level] = "Focused"
                        continue
                    else:
                        nodes[depth][level] = "Miniboss"
                        continue
                else:
                    nodes[depth][level] = "Normal"
                    continue

            elif is_event(_loc, region):
                nodes[depth][level] = "Event"
                continue

        if not any(nodes[depth]):
            if depth != 0: nodes = nodes[:depth]
            break
    return regions, links, nodes


def _take(i, region, name):
    """Enter the node `name` one row up (0), ahead (1) or one row down (2)."""
    if not _pick(keys_map.get(i, "d"), region, name):
        return False
    logging.info(f"Entering {name} {'fight'*(name not in ('Event', 'Shop'))}")
    _entering_node(name)
    return True


def move():
    enter(wait=False)
    is_move = now.button("Move")
    fresh = bool(is_move and p.MOVE_ANIMATION)

    if fresh:
        rest_pointer()
        wait_while_condition(condition=lambda: now.button("Move"), interval=0.1)
        p.MOVE_ANIMATION = p.FOUGHT = False
        is_move = loc.button("Move", wait=2)
        time.sleep(0.2)
    
    if not is_move or \
           now.button("Confirm"): return False
    
    seen = time.time()
    # The map takes no key while it fades in. After an event it shows for a
    # moment before the window with the gift comes up over it.
    if not p.HARD:
        wait_still(_AHEAD, timer=0.8, looks=1)
    elif getattr(p, "NODE_KIND", "") != "Normal":
        time.sleep(0.2)
    if now.button("Confirm"): return False
    if p.HARD:
        # A single way on needs no look at what lies behind it. Without one
        # the question about the floors to come may be on its way.
        ways = _ways_on()
        if not ways:
            _fog_gone(seen)
        elif len(ways) > 1:
            rest_pointer()
        if now.button("suicide"): return False
    
    if forfeit_on_map(): return True
    read_floor()

    # run fail detection
    dead = LocateRGB.locate_all(PTH["0"], region=REG["alldead"], conf=0.9, threshold=40)
    p.DEAD = len(dead)
    # HOLLOW fields Faust alone most of the time: her own death ends the
    # run, a fallback sinner lost in a miniboss does not.
    squad = len(p.SELECTED)
    if hollow_run():
        squad = hollow_run().forfeit_threshold(dead, REG["alldead"])
        hollow_run().read_map()
    if p.DEAD >= squad:
        gui.press("esc")
        time.sleep(0.5)
        chain_actions(click, [
            Action("forfeit"),
            Action("ConfirmInvert", ver="connecting"),
        ])
        connection()
        return False
    # fail detection end
    if now.button("victory") or not now.button("Move"): return False

    if not now_rgb.button("Danteh"):
        gui.press("d")
        gui.press("a")

        wait_while_condition(
            condition=lambda: not now_rgb.button("Danteh"),
            action=lambda: gui.press("a"),
            timer=2)
        if not now_rgb.button("Danteh"):
            gui.press("space")
            return enter() and _entered_unknown()
    
    regions = directions(is_aligned=False)

    if len(regions) == 0:
        if input_with_fallback("space", lambda: win_click(705, 411), enter) or move_fallback():
            return _entered_unknown()
        return False
    elif len(regions) == 1:
        region_idx = next(iter(regions.keys()))
        region = regions[region_idx]
        time.sleep(max(0.0, _map_ready(seen, fresh) - 0.15 - time.time()))
        for look in range(5):
            name = _node_ahead(0, region_idx)
            if name != "Unknown": break
            time.sleep(0.05)                # the map may still fade in
        time.sleep(max(0.0, _map_ready(seen, fresh) - time.time()))
        return _take(region_idx, region, name)

    rest_pointer()
    _fog_gone(seen)
    way = _way_ahead(regions)
    if way:
        i, name = way
        time.sleep(max(0.0, _map_ready(seen) - time.time()))
        return _take(i, regions[i], name)
    shift = _line_up(regions, seen)
    regions, links, nodes = _read_fork(shift)
    if not any(nodes[0]):
        time.sleep(0.5)
        regions, links, nodes = _read_fork(shift)
    if any(nodes[0]):
        id, name = next_step(nodes, links)
        return id is not None and _take(int(id - shift), regions[id], name)
    dump_template_diag("map_unread", "Danteh", "_up", "_forward", "_down", "coin")
    return move_fallback() and _entered_unknown()


def _entered_unknown():
    node = "Boss" if _panel_red >= 0.09 else ""
    logging.info("Entering %s", node or "unknown node")
    _entering_node(node)
    return True


def _entering_node(node):
    """Note the kind of node just entered for the run scripts. HOLLOW: who
    the next fight deploys depends on it."""
    p.NODE_KIND, p.FOUGHT = str(node or ""), False
    if p.NODE_KIND in priority and p.NODE_KIND != "Event" or p.NODE_KIND == "Boss":
        rest_pointer()                      # off the portraits of the team screen
    # The map still shows for a moment. Read again now, it would be walked
    # on, with keys pressed into the screen that comes.
    wait_while_condition(lambda: now.button("Move"), interval=0.05, timer=3)
    if not hollow_run():
        return
    p.HOLLOW_NODE = node
    p.SELECTED = hollow_run().squad_for(node)
    if len(p.SELECTED) > 1:
        logging.info("%s: %s node - fielding %s.", p.RUN_SCRIPT.upper(), node,
                     p.SELECTED)


def move_fallback():
    for key in ["d", "space"]:
        gui.press(key)
        if enter():
            return True
    
    Danteh = LocateRGB.locate(PTH["Danteh"])
    if Danteh is None: return False

    Danteh = gui.center(Danteh)
    win_click(Danteh)
    if enter(): return True

    for i in range(3):
        x_click = int(Danteh[0] + 336)
        y_click = int(Danteh[1] - 241 + i * 275)
        if 57 <= x_click <= 1809 and 110 <= y_click <= 934:
            win_moveTo(x_click, y_click)
            gui.click()
            if enter(): return True
    return False