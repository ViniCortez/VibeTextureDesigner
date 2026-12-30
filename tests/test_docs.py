"""The docs say what the tools do: every command, option, file, key, rule and count they name exists.

An agent copies commands and JSON out of these pages. A command that is gone costs it a failed run, and a key
that is gone changes nothing without a word. Nothing here runs a tool: options are read from the source.

Run from the repo root:  python -m pytest tests/test_docs.py -q
"""

from __future__ import annotations

import ast
import functools
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_brief  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_frieze  # noqa: E402
import vtd_molded  # noqa: E402
import vtd_recipe  # noqa: E402

SKILL = ROOT / "skills/vtd-texturing/SKILL.md"
REFERENCES = SKILL.parent / "references"
DOCS = [ROOT / "README.md", *sorted(p for folder in ("skills", "docs", "library") for p in (ROOT / folder).rglob("*.md"))]
EXAMPLES = sorted((ROOT / "examples").glob("*/README.md"))
PLACEHOLDER = re.compile(r"[<>*{}$]|\.\.")

every_page = pytest.mark.parametrize("page", DOCS + EXAMPLES, ids=lambda p: str(p.relative_to(ROOT)))
our_page = pytest.mark.parametrize("page", DOCS, ids=lambda p: str(p.relative_to(ROOT)))


# ---------------------------------------------------------------- reading a page
def read(page: Path) -> str:
    return page.read_text(encoding="utf-8")


def inline(text: str) -> list:
    """The code inside the sentences and tables of a page."""
    prose = re.sub(r"^```[^\n]*\n.*?^```", "", text, flags=re.M | re.S)
    return [" ".join(piece.split()) for piece in re.findall(r"`([^`]+)`", prose)]


def code(text: str) -> list:
    """Every piece of code of a page: the lines of its fenced blocks, continued ones joined, and the code in its sentences."""
    blocks = re.findall(r"^```[^\n]*\n(.*?)^```", text, re.M | re.S)
    return [line for block in blocks for line in re.sub(r"\\\n\s*", " ", block).splitlines()] + inline(text)


def json_blocks(text: str) -> list:
    return re.findall(r"^```json\n(.*?)^```", text, re.M | re.S)


# ---------------------------------------------------------------- what the tools take
@functools.lru_cache(maxsize=None)
def options(script: Path) -> tuple:
    """(options, subcommands) of a tool, from the argparse calls in its source."""
    flags, commands, loops = {"--help"}, set(), {}
    tree = ast.parse(read(script))
    for loop in (node for node in ast.walk(tree) if isinstance(node, ast.For)):  # for name in ("measure", "compare"): add_parser(name)
        for name in (n for n in ast.walk(loop.target) if isinstance(n, ast.Name)):
            loops.setdefault(name.id, set()).update(c.value for c in ast.walk(loop.iter) if isinstance(c, ast.Constant) and isinstance(c.value, str))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        words = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if node.func.attr == "add_argument":
            flags |= {w for w in words if w.startswith("--")}
        elif node.func.attr == "add_parser":
            commands |= set(words) | {w for a in node.args if isinstance(a, ast.Name) for w in loops.get(a.id, [])}
    return flags, commands


def find_script(name: str) -> Path | None:
    """A script as the docs name it: from the repo root, from an example's folder, or by its bare name."""
    name = re.sub(r"^(?:\.\./)+", "", name)
    places = [ROOT] if "/" in name else [ROOT / "tools", ROOT / "tools/blender", ROOT / "tools/blender/experiments", ROOT / "tests",
                                         *(p.parent for p in EXAMPLES)]
    return next((folder / name for folder in places if (folder / name).is_file()), None)


@functools.lru_cache(maxsize=None)
def rust() -> tuple:
    """(options, commands) of the vtd binary, from src/main.rs."""
    source = read(ROOT / "src/main.rs")
    kebab = lambda name: re.sub(r"(?<=[a-z])(?=[A-Z])", "-", name).replace("_", "-").lower()  # noqa: E731
    flags = {"--" + kebab(name) for name in re.findall(r"#\[arg\((?:short, )?long[^\n]*\)\]\s*(\w+):", source)}
    commands = {kebab(name) for body in re.findall(r"enum \w*Command \{(.*?)\n\}", source, re.S)
                for name in re.findall(r"^    ([A-Z]\w+)", body, re.M)}
    return flags, commands


def every_option() -> set:
    scripts = [*(ROOT / "tools").glob("*.py"), *(ROOT / "tools/blender").glob("*.py")]
    return set().union(*(options(s)[0] for s in scripts), rust()[0], {"--factory-startup", "--release"})


# ---------------------------------------------------------------- commands
@every_page
def test_every_script_and_option_exists(page):
    known, wrong = every_option(), []
    for line in code(read(page)):
        calls = list(re.finditer(r"(?<![\w/])((?:\.\./)*(?:[\w-]+/)*\w+\.py)\b", line))
        for i, call in enumerate(calls):
            script = find_script(call[1])
            if script is None:
                # A script of the example the page belongs to, named from its own folder.
                script = next((p for p in [page.parent / call[1]] if p.is_file()), None)
            if script is None:
                wrong.append(f"no script {call[1]}")
                continue
            end = calls[i + 1].start() if i + 1 < len(calls) else len(line)
            rest = re.split(r"\s(?:#|\||&&|;)|\)", line[call.end():end])[0]
            flags, commands = options(script)
            given = set(re.findall(r"(?<![\w-])--[a-z][\w-]*", rest))
            wrong += [f"{call[1]} has no {flag}" for flag in sorted(given - flags - {"--factory-startup"})]
            first = re.match(r"\s+([a-z][a-z-]+)(?=\s|$)", rest)
            if commands and first and first[1] not in commands:
                wrong.append(f"{call[1]} has no command {first[1]}")
        if line.startswith("--"):  # an option quoted on its own
            wrong += [f"no tool has {flag}" for flag in re.findall(r"(?<![\w-])--[a-z][\w-]*", line) if flag not in known]
        for words in re.findall(r"(?:^|[\s/])vtd ([a-z]+ [a-z-]+)", line):
            wrong += [f"vtd has no {word}" for word in words.split() if word not in rust()[1]]
        for recipe in re.findall(r"^\W*just ([a-z][\w-]*)", line):
            if not re.search(rf"^{recipe}(?: [^\n]*)?:(?!=)", read(ROOT / "justfile"), re.M):
                wrong.append(f"the justfile has no {recipe}")
    assert not wrong


@every_page
def test_every_path_and_link_resolves(page):
    text, wrong = read(page), []
    for path in {p.rstrip("./") for line in code(text) for p in re.findall(r"(?<![\w./<-])(?:tools|library|examples|docs|skills|tests|src)/[^\s\"'`),:;]+", line)}:
        made = re.match(r"examples/[\w-]+/(?:maps|tex|model|out|render|ref)\b", path)  # what an example's own steps write
        if not PLACEHOLDER.search(path) and not made and not (ROOT / path).exists():
            wrong.append(path)
    for path in {p for line in code(text) for p in re.findall(r"references/[\w-]+\.md", line)}:
        if not (REFERENCES / Path(path).name).is_file():
            wrong.append(path)
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r"(?:src|href)=\"([^\"]+)\"", text)
    for link in {unquote(link.split("#")[0]) for link in links if not re.match(r"https?:|mailto:|#", link)}:
        if not (page.parent / link).exists():
            wrong.append(f"link {link}")
    assert not wrong


@our_page
def test_no_command_that_works_on_one_machine_only(page):
    # "/tmp/bpyenv/bin/python" and ".venv/Scripts/python" once stood in the steps of every system.
    text = read(page)
    assert not re.findall(r"/tmp/\S+|/home/\w+\S*|C:\\Users\S*", text)
    if ".venv\\Scripts" in text:
        assert ".venv/bin/python" in text, "Windows alone is named"


# ---------------------------------------------------------------- keys
@functools.lru_cache(maxsize=None)
def known_keys() -> frozenset:
    """Every key a brief, a recipe or a mask can have, and the names that stand as keys (effects, classes, parameters)."""
    groups = [*vtd_brief.KEYS.values(), *vtd_recipe.PLACES.values(), *vtd_recipe.SOURCES.values(), vtd_recipe.CHANNELS, vtd_recipe.DETAIL,
              vtd_recipe.vtd_regions.CLASSES, vtd_recipe.vtd_regions.EFFECTS, vtd_recipe.NOTES, vtd_molded.KEYS, vtd_frieze.KEYS,
              ("op", "source", "map", "mask")]
    library = vtd_brief.library("conditions")
    groups += [library["effects"], library["names"], [row["name"] for rows in library["effects"].values() for row in rows if "name" in row],
               vtd_brief.library("imperfections")["kinds"], vtd_brief.materials(), vtd_brief.library("spectra")["rows"]]
    groups += [vtd_brief.material(name).get("params", {}) for name in vtd_brief.materials()]
    groups += [json.loads(read(p)).get("params", {}) for p in (ROOT / "library/masks").glob("*.json")]
    groups += [fn[0].__code__.co_varnames[:fn[0].__code__.co_argcount + fn[0].__code__.co_kwonlyargcount] for fn in vtd_grunge.REGISTRY.values()]
    return frozenset(str(k) for group in groups for k in group)


def unknown_keys(value) -> list:
    if isinstance(value, dict):
        return [k for k in value if k not in known_keys() and not re.search(r"[*#A-Z]", k)] + [w for v in value.values() for w in unknown_keys(v)]
    return [w for v in value for w in unknown_keys(v)] if isinstance(value, list) else []


def snippets(text: str) -> list:
    """[(text, value)] of every piece of JSON on a page: whole blocks, and inline code that is an object or a "key": value."""
    found = [(block, block) for block in json_blocks(text)]
    found += [(piece, piece if piece.startswith("{") else "{" + piece + "}") for piece in inline(text) if re.match(r"\{\s*\"|\"[\w ]+\": ", piece)]
    out = []
    for shown, piece in found:
        if PLACEHOLDER.search(re.sub(r"^\{|\}$|[{}*]", "", piece)):
            continue  # it leaves something to fill in
        try:
            out.append((shown, json.loads(piece)))
        except json.JSONDecodeError as error:
            out.append((shown, error))
    return out


def problems(value) -> list:
    if isinstance(value, Exception):
        return [str(value)]
    found = [f'unknown key "{k}"' for k in unknown_keys(value)]
    if "layers" in value and "object" not in value and "parts" not in value:
        errors, warnings = vtd_recipe.check(value, ROOT)
        found += [line for line in errors + warnings if "file" not in line]
    elif "object" in value or "parts" in value:
        try:
            vtd_brief.condition(value)
        except SystemExit as error:
            found.append(str(error))
        errors, warnings = vtd_brief.check(vtd_brief.complete(value)[0])
        found += errors + warnings
    elif "source" in value:
        walk = vtd_recipe.Check()
        walk.spec(value, "it", detail=value["source"] in ("spectrum", "random") or bool(set(value) & set(vtd_recipe.DETAIL)), inside_ops="op" in value)
        found += walk.errors + walk.warnings
    return found


@our_page
def test_every_piece_of_json_can_be_copied(page):
    wrong = [f"{' '.join(shown.split())[:90]}: {', '.join(bad)}" for shown, value in snippets(read(page)) if (bad := problems(value))]
    assert not wrong


@functools.lru_cache(maxsize=None)
def words_in_use() -> frozenset:
    """Every name that stands in the tools, the library, the examples or the CLI: a page cannot name another one."""
    files = [*(ROOT / "tools").rglob("*.py"), *(ROOT / "library").rglob("*.json"), *(ROOT / "examples").rglob("*.json"), *(ROOT / "examples").rglob("*.py"),
             *(ROOT / "src").glob("*.rs"), ROOT / "justfile"]
    names = {p.stem for folder in ("tools", "library", "examples", "docs") for p in (ROOT / folder).rglob("*")} | {p.name for p in (ROOT / "examples").iterdir()}
    return frozenset(names | {word for f in files for word in re.findall(r"[A-Za-z0-9_]+", read(f))})


@our_page
def test_every_name_in_code_is_known(page):
    # `brown_planks_05` was once named as a scan to use: there is none. Names of layers, maps, presets, scans, effects and keys all have a "_" sooner or later.
    named = {name for piece in inline(read(page)) if not PLACEHOLDER.search(piece) for name in re.findall(r"(?<![\w./-])[a-z0-9]+(?:_[a-z0-9]+)+(?![\w/-])", piece)}
    assert sorted(named - words_in_use()) == []


# ---------------------------------------------------------------- the rules
def rules() -> dict:
    """{number: (rule, why, check, more)} from the table in SKILL.md, in the order they stand."""
    rows = re.findall(r"^\| (\d+) \| (.+?) \| (.+?) \| (.+?) \| (.+?) \|$", read(SKILL), re.M)
    assert len(rows) == len({row[0] for row in rows}), "a rule stands twice"
    return {int(number): cells for number, *cells in rows}


def check_numbers() -> set:
    source = read(ROOT / "tools/vtd_check.py")
    return {int(n) for n in re.findall(r"^@check\((\d+),", source, re.M) + re.findall(r"rep\.number[^=\n]*= (\d+)", source)}


def test_the_rules_are_all_there_once_and_in_order():
    numbers = list(rules())
    assert numbers == list(range(1, len(numbers) + 1))
    assert len(numbers) >= 52  # what the owner has given so far; rules are added, never dropped


def test_every_rule_names_checks_that_exist_and_every_check_has_a_rule():
    named = {n: {int(c) for c in re.findall(r"\d+", check)} for n, (_, _, check, _) in rules().items()}
    assert {n: sorted(checks - check_numbers()) for n, checks in named.items() if checks - check_numbers()} == {}
    assert check_numbers() - set().union(*named.values()) == set()
    for number, (_, _, check, _) in rules().items():
        assert named[number] or "by eye" in check, f"rule {number} says neither a check nor \"by eye\""


def test_every_rule_says_where_to_read_more():
    for number, (_, _, _, more) in rules().items():
        pages = re.findall(r"[\w-]+\.md", more)
        assert pages, f"rule {number}"
        assert all((REFERENCES / page).is_file() for page in pages), f"rule {number}: {more}"


def test_no_page_and_no_tool_names_a_rule_that_does_not_exist():
    last = max(rules())
    for page in [*DOCS, *EXAMPLES, *(ROOT / "tools").rglob("*.py"), *(ROOT / "library").rglob("*.json")]:
        for numbers in re.findall(r"\brules? (\d+(?:(?:, | and |-|/)\d+)*)", read(page), re.I):
            assert all(1 <= int(n) <= last for n in re.findall(r"\d+", numbers)), f"{page.name}: rule {numbers}"


def test_every_reference_is_named_in_the_skill_and_every_check_is_explained():
    text = read(SKILL)
    assert [p.name for p in sorted(REFERENCES.glob("*.md")) if p.name not in text] == []
    for page in (SKILL, *REFERENCES.glob("*.md"), *(ROOT / "skills").glob("vtd-re*/SKILL.md")):  # "open wood.md": a page that is there
        names = {n for n in re.findall(r"(?<![\w/])[\w-]+\.md\b", read(page)) if n not in ("SKILL.md", "summary.md", "report.md")}
        assert [n for n in sorted(names) if not (REFERENCES / n).is_file()] == [], page
    explained = [int(n) for n in re.findall(r"^\| (\d+) \|", read(REFERENCES / "measuring.md"), re.M)]
    assert sorted(explained) == sorted(check_numbers())


def test_the_skill_stays_short():
    # It is loaded on every job. It had grown to 903 lines, a lesson at a time: long lessons go to references/.
    text = read(SKILL)
    assert len(text.splitlines()) <= 340
    assert len(text) <= 40000
    assert max(len(line) for line in text.splitlines()) <= 700


OWNERS_WORDS = {  # what the owner said of a result, word for word
    24: "completely wrong",
    23: "edges always too marked, a uniform line with no breakup",
    37: "dirt masks are too hard; they should often be softer, but that does not mean blurring them, or if you blur, the detail has to come back",
    38: "the cavity dirt is placed wrong and far too marked; the original is much softer and correctly placed",
    39: "you added many more white, pale spots than the original, and placed them completely wrong; you don't seem to analyse the final renders well",
    46: "the original's dirt is much softer and placed where it makes sense; yours is spread at random and the dirt mask is still far too hard, "
        "I have said it many times",
}


def test_the_owners_words_are_kept():
    pages = [" ".join(re.sub(r"^> ?", "", read(p), flags=re.M).split()) for p in (SKILL, *REFERENCES.glob("*.md"))]
    assert [n for n, words in OWNERS_WORDS.items() if not any(words in page for page in pages)] == []
    for number, (_, why, _, _) in rules().items():  # and a short quote of him in the table is a piece of what he said
        for quote in re.findall(r"\"([^\"]+)\"", why) if "owner" in why else []:
            assert any(quote in words for words in OWNERS_WORDS.values()), f"rule {number}: {quote}"


# ---------------------------------------------------------------- counts
def test_the_counts_are_the_librarys():
    count = {"materials": len(vtd_brief.materials()), "mask presets": len(list((ROOT / "library/masks").glob("*.json"))),
             "grunges": len(vtd_grunge.REGISTRY), "scans": len(vtd_brief.library("scans")["materials"]),
             "rules": len(rules()), "numbered checks": len(check_numbers()),
             "kinds of object": len(vtd_brief.library("object_types")["types"]), "real surfaces": len(vtd_brief.library("spectra")["rows"])}
    seen = set()
    for page in DOCS:
        for number, what in re.findall(rf"\b(\d+) (?:procedural |scanned )?({'|'.join(count)})\b", read(page)):
            assert int(number) == count[what], f"{page.name}: {number} {what}"
            seen.add((page.name, what))
    for what in ("materials", "mask presets", "grunges", "scans"):
        assert ("README.md", what) in seen, f"no page says how many {what} there are"


def test_the_wear_shares_are_the_librarys():
    """The skill says how much of a surface a used, worn and heavy object has lost: an agent copies that into a brief."""
    library = vtd_brief.library("conditions")
    line = re.search(r"chips ([\d.]+) % used, ([\d.]+) worn, ([\d.]+) heavy; rubbed edges ([\d.]+), ([\d.]+), ([\d.]+); rust\s+along chips ([\d.]+), "
                     r"([\d.]+), ([\d.]+)", read(SKILL))
    said = [float(v) for v in line.groups()]
    for i, effect in enumerate(("chips", "edge_wear", "rust_edges")):
        row = next(r for r in library["effects"][effect] if "paint" in r["classes"] and r.get("over") != "wood" and r.get("name", effect) == effect)
        for j, condition in enumerate(("used", "worn", "heavy")):
            real = 100 * row["mask"]["params"]["share"] * library["conditions"][condition]["wear"].get(effect, 0)
            assert said[3 * i + j] == pytest.approx(real, rel=0.05, abs=0.01), f"{effect}, {condition}"


@pytest.mark.parametrize("folder", ["materials", "masks"])
def test_the_library_pages_list_every_file_once(folder):
    listed = re.findall(r"^\| `?(\w+)`? \|", read(ROOT / "library" / folder / "README.md"), re.M)
    listed = [name for name in listed if name != "id"]
    assert sorted(listed) == sorted(p.stem for p in (ROOT / "library" / folder).glob("*.json"))


def test_the_mask_page_gives_the_real_defaults():
    wrong = []
    for name, cell in re.findall(r"^\| `(\w+)` \|.*\| (.+?) \|$", read(ROOT / "library/masks/README.md"), re.M):
        params = json.loads(read(ROOT / f"library/masks/{name}.json"))["params"]
        for param, shown in re.findall(r"`(\w+)` ([\d.]+)", cell):
            if param not in params or float(shown) != float(params[param]["default"]):
                wrong.append(f"{name} {param} {shown}")
    assert not wrong
