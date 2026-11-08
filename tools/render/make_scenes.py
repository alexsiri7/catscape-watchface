#!/usr/bin/env python3
"""Time-of-day and weather scenes (issue #5): writes the scene <Condition> blocks into watchface.xml and checks them.

The face picks its layers with WFF <Condition>s on the clock and the system weather data source. Those
expressions are long and repetitive, so they are generated here from one table, between the
"BEGIN/END generated scenes" markers in watchface/src/main/res/raw/watchface.xml, and then checked:
every generated expression is evaluated (translated to Python) for every combination of hour, weather
availability, error, day/night flags and condition value (0..15 plus an unknown 16), and the branch
WFF would pick must give exactly the layers the reference model below says. It also checks that every
resource named exists in res/drawable-nodpi.

Usage:
  python3 make_scenes.py           # regenerate the block in watchface.xml, then check
  python3 make_scenes.py --check   # only check (CI): fails if the XML is stale or a scene is wrong
"""
import ast
import itertools
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
XML = ROOT / "watchface" / "src" / "main" / "res" / "raw" / "watchface.xml"
RES = ROOT / "watchface" / "src" / "main" / "res" / "drawable-nodpi"
BEGIN = "<!-- BEGIN generated scenes (tools/render/make_scenes.py) -->"
END = "<!-- END generated scenes -->"

# ---------------------------------------------------------------- reference model (plain Python)
PHASES = ["dawn", "dusk", "day", "night"]  # Compare order; night is the Default

# WFF WEATHER.CONDITION enum (v2+) -> scene weather. Every value is mapped, as the spec recommends.
CONDITIONS = {
    0: "none",        # UNKNOWN_VALUE
    1: "clear",       # CLEAR
    2: "cloudy",      # CLOUDY
    3: "fog",         # FOG
    4: "heavyrain",   # HEAVY_RAIN
    5: "heavysnow",   # HEAVY_SNOW
    6: "rain",        # RAIN
    7: "snow",        # SNOW
    8: "clear",       # SUNNY
    9: "storm",       # THUNDERSTORM
    10: "sleet",      # SLEET
    11: "snow",       # LIGHT_SNOW
    12: "rain",       # LIGHT_RAIN
    13: "fog",        # MIST
    14: "partly",     # PARTLY_CLOUDY
    15: "partly",     # WINDY (scudding clouds)
}
WEATHERS = ["none", "clear", "partly", "cloudy", "fog", "rain", "heavyrain", "storm", "snow", "heavysnow", "sleet"]
SKY_VISIBLE = {"none", "clear", "partly"}               # sun / moon / stars show
DECK = {"cloudy", "rain", "heavyrain", "snow", "heavysnow", "sleet"}  # overcast cloud deck
WET = {"rain", "heavyrain", "storm", "sleet"}           # under the umbrella: loaf by day, asleep at night
PRECIP = {"rain": ["wx_rain"], "heavyrain": ["wx_heavyrain"], "storm": ["wx_heavyrain", "wx_bolt"],
          "snow": ["wx_snow"], "heavysnow": ["wx_heavysnow"], "sleet": ["wx_sleet"]}
MOMENTS_DRY = ["trot", "bird", "mew", "thought", "stretch", "loaf"]
MOMENTS_WET = ["mew", "thought", "stretch"]                 # stays put: no trot, no bird in the rain
MOMENTS_NIGHT = ["trot", "mew", "thought", "stretch"]       # wakes up and back to sleep; birds roost
MOMENTS_NIGHT_WET = ["mew", "thought", "stretch"]           # asleep under the umbrella: no trot in the rain


def avail(v):
    return v["WEATHER.IS_AVAILABLE"] and not v["WEATHER.IS_ERROR"]


def phase_of(v):
    h = v["HOUR_0_23"]
    if not avail(v):
        return "dawn" if 6 <= h < 8 else "day" if 8 <= h < 18 else "dusk" if 18 <= h < 20 else "night"
    nxt = v["WEATHER.HOURS.1.IS_DAY"] if v["WEATHER.HOURS.1.IS_AVAILABLE"] else None
    if v["WEATHER.IS_DAY"]:
        return "dusk" if nxt is False else "day"     # last hour of daylight
    return "dawn" if nxt is True else "night"        # last hour before sunrise


def weather_of(v):
    return CONDITIONS.get(v["WEATHER.CONDITION"], "none") if avail(v) else "none"


def moment_set(phase, weather):
    """The wet sets (every phase) are rendered under the umbrella: their patch over Lyra's spot repaints it."""
    return f"{phase}_wet" if weather in WET else phase


def moments_of(mset):
    names = (MOMENTS_NIGHT_WET if mset == "night_wet" else MOMENTS_NIGHT if mset == "night"
             else MOMENTS_WET if mset.endswith("_wet") else MOMENTS_DRY)
    return [f"m_{mset}_{n}" for n in names]


def expected(v):
    """Resources each scene Condition should draw for inputs v."""
    p, w = phase_of(v), weather_of(v)
    clouds = [f"cloud_partly_{p}"] if w == "partly" else [f"cloud_deck_{p}"] if w in DECK else \
        [f"cloud_storm_{p}"] if w == "storm" else []
    return {
        "background": [f"bg_{p}"],
        "sky": [f"sky_{p}"] if w in SKY_VISIBLE else [],
        "clouds": clouds,
        "umbrella": ["umbrella"] if w in WET else [],
        "idle": ["lyra_sleep" if p == "night" else "lyra_loaf" if w in WET else "lyra_idle"],
        "moments": moments_of(moment_set(p, w)),
        "weather": PRECIP.get(w, []) + ([f"fog_{p}"] if w == "fog" else []),
    }


# ---------------------------------------------------------------- WFF expressions
# Strict-safe: the watch may treat an expression that reads an unavailable source (any WEATHER.* value
# while weather is unavailable, or HOURS.1.IS_DAY without an hourly forecast) as invalid, so not taken.
# So no expression ever mixes the clock fallback with weather terms: every branch belongs to one of
# three validity groups, each reading only sources that are valid whenever its guard is true, and
# branches are only OR-ed together inside a group.
A = "([WEATHER.IS_AVAILABLE] && !([WEATHER.IS_ERROR]))"
NA = "(!([WEATHER.IS_AVAILABLE]) || [WEATHER.IS_ERROR])"
H = "[HOUR_0_23]"
F, D1, DAY = "[WEATHER.HOURS.1.IS_AVAILABLE]", "[WEATHER.HOURS.1.IS_DAY]", "[WEATHER.IS_DAY]"
GROUPS = {  # name: (guard, {phase: expression valid under the guard}, has weather)
    "clock": (NA, {"dawn": f"({H} >= 6 && {H} < 8)", "day": f"({H} >= 8 && {H} < 18)",
                   "dusk": f"({H} >= 18 && {H} < 20)", "night": f"({H} < 6 || {H} >= 20)"}, False),
    "sun": (f"({A} && {F})", {"dawn": f"(!({DAY}) && {D1})", "day": f"({DAY} && {D1})",
                              "dusk": f"({DAY} && !({D1}))", "night": f"(!({DAY}) && !({D1}))"}, True),
    "daynight": (f"({A} && !({F}))", {"day": DAY, "night": f"!({DAY})"}, True),
}


def weather_expr(names):
    """WEATHER.CONDITION in one of the scene weathers `names` (only valid under an A guard)."""
    if "none" in names:  # 'none' also covers any value outside the enum: say what it is NOT
        codes = sorted(c for c, w in CONDITIONS.items() if w not in names)
        return "!(" + " || ".join(f"[WEATHER.CONDITION] == {c}" for c in codes) + ")" if codes else "true"
    codes = sorted(c for c, w in CONDITIONS.items() if w in names)
    return "(" + " || ".join(f"[WEATHER.CONDITION] == {c}" for c in codes) + ")"


def both(*es):
    return "(" + " && ".join(es) + ")"


def any_of(es):
    return es[0] if len(es) == 1 else "(" + " || ".join(es) + ")"


# ---------------------------------------------------------------- XML generation
FULL = 'x="0" y="0" width="426" height="426"'
IDLE_BOX = 'x="138" y="282" width="156" height="108"'
PRECIP_BOX = 'x="0" y="0" width="426" height="384"'
BOLT_BOX = 'x="330" y="228" width="60" height="108"'
UMBRELLA_BOX = 'x="150" y="264" width="138" height="120"'  # weather_art.mjs UMBRELLA: lo (25, 44), 23x20, x6


def image(name, res, box=FULL):
    return f'<PartImage name="{name}" {box}><Image resource="{res}" /></PartImage>'


def anim(name, res, box, loop=True):
    ctrl = ('<AnimationController play="ON_VISIBLE" repeat="TRUE" resumePlayBack="TRUE" '
            'beforePlaying="FIRST_FRAME" afterPlaying="FIRST_FRAME" />')
    return (f'<PartAnimatedImage name="{name}" {box}>{ctrl}'
            f'<AnimatedImage resource="{res}" format="WEBP" /></PartAnimatedImage>')


def moments_part(mset, tag):
    items = "".join(f'\n            <AnimatedImage resource="{r}" format="WEBP" />' for r in moments_of(mset))
    return (f'<PartAnimatedImage name="moments_{mset}_{tag}" {FULL}>\n'
            f'          <AnimationController play="TAP ON_NEXT_MINUTE" loopCount="1" beforePlaying="HIDE" afterPlaying="HIDE" />\n'
            f'          <AnimatedImages change="TAP ON_NEXT_MINUTE" changeDirection="RANDOM">{items}\n'
            f'          </AnimatedImages>\n        </PartAnimatedImage>')


def condition(name, comment, branches, default=None):
    """branches: [(expr, [part xml...])]. WFF draws the first Compare whose expression is true, else Default."""
    out = [f'<!-- {comment} -->', f'<Group name="{name}" {FULL}>', '  <Condition>', '    <Expressions>']
    for i, (e, _) in enumerate(branches):
        out.append(f'      <Expression name="{name}{i}"><![CDATA[{e}]]></Expression>')
    out.append('    </Expressions>')
    for i, (_, parts) in enumerate(branches):
        out.append(f'    <Compare expression="{name}{i}">')
        out += [f'      {p}' for p in parts]
        out.append('    </Compare>')
    if default:
        out.append('    <Default>')
        out += [f'      {p}' for p in default]
        out.append('    </Default>')
    out += ['  </Condition>', '</Group>']
    return out


LAYERS = [
    ("background", "Sky bands and rooftops for the time of day."),
    ("sky", "Sun, or moon and stars, unless clouds, fog or precipitation hide them."),
    ("clouds", "Partly cloudy puffs, the overcast deck, or the dark thunderstorm deck."),
    ("umbrella", "Lyra's umbrella, behind her, in rain, heavy rain, storms and sleet (every time of day)."),
    ("idle", "Lyra idle: asleep at night, hunkered in a loaf in rain/sleet/storms, else standing."),
    ("moments", "Lyra moments (tap, and one every minute), drawn over this phase's sky."),
    ("weather", "Rain, snow, sleet, lightning and fog, in front of Lyra and behind the clock."),
]


def parts(layer, res, tag):
    if layer == "moments":
        return [moments_part(res[0].rsplit("_", 1)[0][2:], tag)]
    out = []
    for r in res:
        if r.startswith("lyra_"):
            out.append(anim(f"{r}_{tag}", r, IDLE_BOX))
        elif r == "umbrella":
            out.append(image(f"{r}_{tag}", r, UMBRELLA_BOX))
        elif r.startswith("wx_"):
            out.append(anim(f"{r}_{tag}", r, BOLT_BOX if r == "wx_bolt" else PRECIP_BOX))
        else:
            out.append(image(f"{r}_{tag}", r))
    return out


def generate():
    blocks = []
    for layer, comment in LAYERS:
        branches = []
        for g, (guard, phases, has_weather) in GROUPS.items():
            # resources -> {phase: [weathers]} within this group
            table = {}
            for p in phases:
                for w in (WEATHERS if has_weather else ["none"]):
                    v = sample(p, w)
                    res = tuple(expected(v)[layer])
                    if res:
                        table.setdefault(res, {}).setdefault(p, []).append(w)
            all_w = set(WEATHERS) if has_weather else {"none"}
            for res, by_phase in table.items():
                wsets = {frozenset(ws) for ws in by_phase.values()}
                if len(by_phase) == len(phases) and len(wsets) == 1:  # same weathers in every phase
                    ws = next(iter(wsets))
                    expr = guard if ws == all_w else both(guard, weather_expr(ws))
                else:
                    terms = [phases[p] if set(ws) == all_w else both(phases[p], weather_expr(set(ws)))
                             for p, ws in by_phase.items()]
                    expr = both(guard, any_of(terms))
                branches.append((expr, parts(layer, res, g)))
        blocks += condition(layer, comment, branches)
    return "\n".join("      " + line for line in blocks)


def sample(phase, weather):
    """Some input that the reference model maps to (phase, weather); used to read expected layers."""
    code = next(c for c, w in CONDITIONS.items() if w == weather)
    day = phase in ("day", "dusk")
    return {"HOUR_0_23": 12, "WEATHER.IS_AVAILABLE": True, "WEATHER.IS_ERROR": False, "WEATHER.IS_DAY": day,
            "WEATHER.HOURS.1.IS_AVAILABLE": True, "WEATHER.HOURS.1.IS_DAY": phase in ("day", "dawn"),
            "WEATHER.CONDITION": code}


def write_xml():
    src = XML.read_text()
    a, b = src.index(BEGIN) + len(BEGIN), src.index(END)
    XML.write_text(src[:a] + "\n" + generate() + "\n      " + src[b:])


# ---------------------------------------------------------------- check
# WFF boolean expressions as this project writes them: [SOURCE] tokens, integers, comparisons, && || !( ) and
# whitespace. Anything else is not a scene condition and must not reach compile().
_EXPR_CHARS = re.compile(r"^[\sA-Z0-9_.\[\]()&|!=<>]+$")
_EXPR_NODES = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not,
               ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
               ast.Subscript, ast.Name, ast.Load, ast.Constant)
_TOKEN = re.compile(r"[A-Z0-9_.]+")


def to_python(expr):
    """Compile a WFF condition to a Python code object that can only read v[...] and compare integers."""
    if not expr or not _EXPR_CHARS.match(expr):
        raise SystemExit(f"unsupported characters in {expr!r}")
    e = re.sub(r"\[([A-Z0-9_.]+)\]", lambda m: f'v["{m.group(1)}"]', expr)
    e = e.replace("&&", " and ").replace("||", " or ").replace("!(", " not (")
    if "!" in e:
        raise SystemExit(f"unsupported operator in {expr}")
    try:
        tree = ast.parse(e.strip(), mode="eval")
    except SyntaxError as exc:
        raise SystemExit(f"invalid expression {expr!r}: {exc.msg}")
    for node in ast.walk(tree):
        if not isinstance(node, _EXPR_NODES):
            raise SystemExit(f"unsupported syntax {type(node).__name__} in {expr}")
        if isinstance(node, ast.Name) and node.id != "v":
            raise SystemExit(f"unsupported name {node.id} in {expr}")
        if isinstance(node, ast.Constant) and not (
                type(node.value) is int or (isinstance(node.value, str) and _TOKEN.fullmatch(node.value))):
            raise SystemExit(f"unsupported constant {node.value!r} in {expr}")
    return compile(tree, "<expr>", "eval")


def taken(code, srcs, v, strict):
    """Is this Compare taken? Lenient: plain evaluation. Strict: an expression that reads a source the
    watch can't supply right now (weather while unavailable, the next hour without a forecast) is
    invalid and not taken, whatever the rest of it says."""
    if strict:
        if not avail(v) and any(s.startswith("WEATHER.") and s not in ("WEATHER.IS_AVAILABLE", "WEATHER.IS_ERROR") for s in srcs):
            return False
        if not v["WEATHER.HOURS.1.IS_AVAILABLE"] and "WEATHER.HOURS.1.IS_DAY" in srcs:
            return False
    return bool(eval(code, {"__builtins__": {}}, {"v": v}))


# The umbrella (issue #8), checked from what the XML draws, independently of the reference model above
# (so a wrong WET set or table can't make the check agree with itself).
RAIN_CODES = {4, 6, 9, 10, 12}                     # HEAVY_RAIN, RAIN, THUNDERSTORM, SLEET, LIGHT_RAIN
SHELTERED = {"wx_rain", "wx_heavyrain", "wx_sleet"}  # rain that stops on the canopy (weather_art.mjs)


def umbrella_errors(v, drawn, umbrella_scenes):
    rain = avail(v) and v["WEATHER.CONDITION"] in RAIN_CODES
    shown = drawn["umbrella"] == ["umbrella"]
    errs = []
    if shown != rain:
        errs.append(f"umbrella {'shown' if shown else 'missing'} for {v}")
    if SHELTERED & set(drawn["weather"]) and not shown:
        errs.append(f"rain clipped to the canopy drawn without the umbrella for {v}")
    # Moments repaint Lyra's spot: under the umbrella they must be the *_wet sets, whose patch repaints
    # the umbrella too (render.mjs MOMENT_SETS umbrella: true), and those sets never show without it.
    wet_moments = all("_wet_" in r for r in drawn["moments"])
    if drawn["moments"] and (wet_moments != shown or any("_wet_" in r for r in drawn["moments"]) != wet_moments):
        errs.append(f"moments {drawn['moments']} with umbrella {'shown' if shown else 'hidden'} for {v}")
    if shown:
        umbrella_scenes.add((phase_of(v), weather_of(v)))
    return errs


def _check_stale(src: str) -> list[str]:
    a, b = src.index(BEGIN) + len(BEGIN), src.index(END)
    if src[a:b].strip() != generate().strip():
        return ["watchface.xml scene block is stale: run python3 tools/render/make_scenes.py"]
    return []


def _parse_groups(root: ET.Element) -> dict:
    groups = {}
    for g in root.iter("Group"):
        cond = g.find("Condition")
        if cond is None:
            continue
        exprs = {e.get("name"): (to_python(e.text), set(re.findall(r"\[([A-Z0-9_.]+)\]", e.text)))
                 for e in cond.find("Expressions")}
        branches = [(*exprs[c.get("expression")], c) for c in cond.findall("Compare")]
        groups[g.get("name")] = (branches, cond.find("Default"))
    return groups


def _check_reachability(resources: set, seen: dict, umbrella_scenes: set) -> list[str]:
    errors = []
    missing = [r for r in sorted(resources) if not list(RES.glob(r + ".*"))]
    if missing:
        errors.append(f"missing drawables: {missing}")
    want_umbrella = {(p, w) for p in PHASES for w in ("rain", "heavyrain", "storm", "sleet")}
    if umbrella_scenes != want_umbrella:
        errors.append(f"umbrella scenes {sorted(umbrella_scenes)} != every phase x rain-type weather")
    if len(seen) != len(PHASES) * len(WEATHERS):
        errors.append(f"only {len(seen)} of {len(PHASES) * len(WEATHERS)} phase x weather scenes reachable")
    return errors


def check():
    src = XML.read_text()
    errors = _check_stale(src)
    root = ET.fromstring(src.encode())
    groups = _parse_groups(root)
    for name in expected({"HOUR_0_23": 0, "WEATHER.IS_AVAILABLE": False, "WEATHER.IS_ERROR": False,
                          "WEATHER.IS_DAY": False, "WEATHER.HOURS.1.IS_AVAILABLE": False,
                          "WEATHER.HOURS.1.IS_DAY": False, "WEATHER.CONDITION": 0}):
        if name not in groups:
            errors.append(f"no Condition group {name}")
    resources = set()
    combos = 0
    seen = {}
    umbrella_scenes = set()
    for strict, hour, av, err, day, f1, d1, cnd in itertools.product((False, True), range(24), *[(False, True)] * 5, range(17)):
        v = {"HOUR_0_23": hour, "WEATHER.IS_AVAILABLE": av, "WEATHER.IS_ERROR": err, "WEATHER.IS_DAY": day,
             "WEATHER.HOURS.1.IS_AVAILABLE": f1, "WEATHER.HOURS.1.IS_DAY": d1, "WEATHER.CONDITION": cnd}
        combos += 1
        exp = expected(v)
        seen.setdefault((phase_of(v), weather_of(v)), 0)
        drawn = {}
        for name, want in exp.items():
            branches, default = groups[name]
            hits = [node for code, srcs, node in branches if taken(code, srcs, v, strict)]
            if len(hits) > 1:
                errors.append(f"{name}: {len(hits)} branches true for {v}")
            node = hits[0] if hits else default
            got = [] if node is None else [el.get("resource") for el in node.iter() if el.get("resource")]
            resources.update(got)
            drawn[name] = got
            if got != want:
                errors.append(f"{name}: got {got}, want {want} for {v}")
        errors += umbrella_errors(v, drawn, umbrella_scenes)
        if len(errors) > 20:
            break
    errors += _check_reachability(resources, seen, umbrella_scenes)
    if errors:
        print("\n".join(errors[:20]))
        raise SystemExit(1)
    print(f"scenes OK (lenient and strict source semantics): {combos // 2} input combinations, {len(seen)} phase x weather scenes, {len(resources)} resources")


if __name__ == "__main__":
    if "--check" not in sys.argv:
        write_xml()
    check()
