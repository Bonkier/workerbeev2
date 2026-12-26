"""No text in the app speaks as a person: it says what a thing does."""
import ast
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERSON = re.compile(r"(?<![\w'./-])(I|I'll|I'm|I've|I'd|me|my|My|we|We|we'll|us|our|Our)(?![\w'-])")
# The guide sheet's and the game's own words, and what people type into the search.
QUOTED = {"presets.py", "grace_info.py", "pack_search_catalog.py", "search_aliases.py",
          "search_engine.py"}


def _texts(path):
    with open(path, encoding="utf-8-sig") as f:
        tree = ast.parse(f.read())
    quiet = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            quiet.add(id(body[0].value))
        if isinstance(node, ast.Call) and ast.unparse(node.func).startswith(("logging.", "log.")):
            quiet |= {id(inner) for inner in ast.walk(node)}
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and " " in node.value
                and "{\n" not in node.value and id(node) not in quiet):
            yield node.lineno, node.value


def test_the_windows_and_messages_name_no_person():
    found = []
    for path in (glob.glob(os.path.join(ROOT, "gui_v2", "*.py"))
                 + glob.glob(os.path.join(ROOT, "src", "**", "*.py"), recursive=True)):
        if os.path.basename(path) in QUOTED:
            continue
        found += ["%s:%d %s" % (os.path.basename(path), line, text) for line, text in _texts(path)
                  if PERSON.search(text) and "Dante, we failed" not in text]
    assert not found


def test_the_page_and_the_help_name_no_person():
    spoken = re.compile(r"\b(?:I'll|I'm|I've|we'll|we're)\b|\bI [a-z]{2,}\b(?!\()|\b(?:my|our) [a-z]+")
    for path in glob.glob(os.path.join(ROOT, "gui_v2", "web", "src", "*.js")):
        with open(path, encoding="utf-8") as f:
            assert not spoken.findall(f.read()), path
    with open(os.path.join(ROOT, "Help.txt"), encoding="utf-8") as f:
        assert not PERSON.findall(f.read())


def test_the_discord_is_reached_by_name_only():
    """The server has no public invite: no link to it anywhere, and the About
    text of both windows and the Help say whom to add."""
    from gui_v2.copy import HELP_ABOUT_BODY
    from gui_v2.help_page import DISCORD_NAME
    paths = [os.path.join(ROOT, "Help.txt")]
    for ext in ("py", "js", "json", "html"):
        paths += glob.glob(os.path.join(ROOT, "gui_v2", "**", "*." + ext), recursive=True)
    for path in paths:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
        assert not re.search(r"discord(?:\.gg|(?:app)?\.com/invite)/", text), path
    line, = [p for p in HELP_ABOUT_BODY.split("\n\n") if "@" + DISCORD_NAME in p]
    with open(os.path.join(ROOT, "gui_v2", "web", "src", "data.json"), encoding="utf-8") as f:
        assert line in json.load(f)["about"]
    with open(paths[0], encoding="utf-8") as f:
        assert "@" + DISCORD_NAME in f.read()
    with open(os.path.join(ROOT, "gui_v2", "web", "src", "pages3.js"), encoding="utf-8") as f:
        assert "Copies %s, the name to add on Discord." % DISCORD_NAME in f.read()
