"""Create a small, offline GP-4601T project from a strict, reviewable blueprint."""
from __future__ import annotations

from pathlib import Path
import re
import tempfile

from .address import PROFILES, parse, require
from .files import json_bytes, json_input, output, sha
from .diagnostics import label_estimate
from .plan import digest

WORD = {"write": 0, "add": 1, "subtract": 2}
BIT = {"set": 0, "reset": 1, "momentary": 2, "reverse": 3}
FORMATS = {"dec16": (5, 16), "dec32": (10, 32)}


def _keys(obj, needed, optional=()):
    require(isinstance(obj, dict), "Object expected")
    require(set(needed) <= obj.keys(), f"Missing fields: {sorted(set(needed)-obj.keys())}")
    extra = obj.keys() - set(needed) - set(optional)
    require(not extra, f"Unknown fields: {sorted(extra)}")


def _label(text, size=32):
    require(isinstance(text, str) and text.strip() and text.isprintable()
            and len(text.encode("utf-16-le")) <= size * 2, "Invalid or long label")
    return text


def _integer(value, low, high):
    require(type(value) is int and low <= value <= high, f"Integer {low}..{high} expected")
    return value


def _expected(driver, part):
    """Build the required read-back independently of the C# authoring code."""
    common = {"type", "x", "y"}
    require(isinstance(part, dict) and common <= part.keys(), "Part type and x,y required")
    kind = part["type"]
    x = _integer(part["x"], 0, 799)
    y = _integer(part["y"], 0, 599)
    if kind == "text":
        _keys(part, common | {"text"})
        return dict(x=x, y=y, type="text", indexed=False, text=_label(part["text"], 80))

    common |= {"address", "width", "height"}
    require(common <= part.keys(), "Address and size required")
    w = _integer(part["width"], 8, 800 - x)
    h = _integer(part["height"], 8, 600 - y)
    slots = {}
    expected = dict(x=x, y=y, width=w, height=h, addresses=slots)

    def bind(source, target, width, write=False):
        require(isinstance(part[source], str), "Address must be text")
        addr = parse(driver, part[source], width)
        require(addr.node == "PLC1", "Starter projects use [PLC1]")
        require(not write or addr.writable, "Cannot write an input")
        slots[target] = addr.normalized

    def paint(key, color):
        require(isinstance(color, str) and re.fullmatch("#[0-9a-fA-F]{6}", color),
                "Use #RRGGBB colors")
        expected[key] = color.upper()

    if kind == "numeric_display":
        _keys(part, common | {"data_type", "digits"})
        require(part["data_type"] in FORMATS, "Expected dec16 or dec32")
        code, width = FORMATS[part["data_type"]]
        bind("address", "word_address", width)
        expected.update(type="data_display", data_code=code, address_type=0, allow_input=False,
                        digits=_integer(part["digits"], 1, 5 if width == 16 else 10))
        return expected

    require(kind in ("word_switch", "bit_lamp", "word_lamp", "bit_switch"),
            "Unsupported part type")
    feedback = kind == "bit_switch" and "lamp_address" in part
    lamp = kind.endswith("_lamp") or feedback
    expected.update(type="switch_lamp", sw=kind.endswith("_switch"), lamp=lamp)
    labels, colors = [], []
    if kind == "word_switch":
        _keys(part, common | {"action", "value", "label"}, {"base_address", "color", "frame_color"})
        action = part["action"]
        require(action in WORD, "Use write, add or subtract")
        arithmetic = action != "write"
        require(arithmetic == ("base_address" in part), "Only arithmetic requires a base_address")
        bind("address", "word_address", 16, True)
        if arithmetic:
            bind("base_address", "base_address", 16)
        expected.update(actions=1, word_action_code=WORD[action], word_format=3 if arithmetic else 0,
                        word_length_code=0, word_constant=_integer(part["value"], 0, 32767))
    elif kind == "word_lamp":
        _keys(part, common | {"labels"}, {"colors", "frame_color"})
        bind("address", "lamp_word_address", 16)
        labels = part["labels"]
        colors = part.get("colors", [])
        require(isinstance(labels, list) and len(labels) == 2, "Expected two labels")
        require(isinstance(colors, list) and ("colors" not in part or len(colors) == 2),
                "Expected two colors")
    else:
        if kind == "bit_switch":
            common |= {"action"}
            require(part.get("action") in BIT, "Unsupported bit switch action")
            bind("address", "bit_address", 1, True)
            expected.update(actions=1, bit_action_code=BIT[part["action"]])
        if lamp:
            if feedback:
                common.add("lamp_address")
            _keys(part, common | {"label_off", "label_on"}, {"color_off", "color_on", "frame_color"})
            require(("color_off" in part) == ("color_on" in part), "Specify both state colors")
            bind("lamp_address" if feedback else "address", "lamp_bit_address", 1)
            labels = [part["label_off"], part["label_on"]]
            if "color_off" in part:
                colors = [part["color_off"], part["color_on"]]
        else:
            _keys(part, common | {"label"}, {"color", "frame_color"})
    if lamp:
        expected.update(lamp_mode=int(kind == "word_lamp"), lamp_bit_count=2, lamp_word_count=2)
    else:
        labels = [part["label"]]
        if "color" in part:
            colors = [part["color"]]
    expected["labels"] = [_label(label) for label in labels]
    for i, color in enumerate(colors):
        paint(f"fill_{i}", color)
    if "frame_color" in part:
        for i in range(len(labels)):
            paint(f"frame_{i}", part["frame_color"])
    return expected


def numeric_size(digits, width, height):
    """Measured default decimal display grid for the pinned GP-4601T starter."""
    cell = 8 * digits
    step = 8 if height <= 64 else 16
    return cell * min(8, max(1, width // cell)), min(128, height // step * step)


def blueprint(spec):
    _keys(spec, {"driver", "screens"})
    driver = spec["driver"]
    require(driver in PROFILES, "Unknown driver")
    screens = spec["screens"]
    require(isinstance(screens, list) and 1 <= len(screens) <= 32, "Use 1–32 base screens")
    seen = set()
    expected = []
    for page in screens:
        _keys(page, {"screen", "title", "parts"})
        num = _integer(page["screen"], 1, 9999)
        require(num not in seen, "Duplicate screen")
        seen.add(num)
        parts = page["parts"]
        require(isinstance(parts, list) and 1 <= len(parts) <= 100, "Use 1–100 parts per screen")
        expected.append(dict(screen=num, title=_label(page["title"], 24), screen_type="Base",
                             parts=[_expected(driver, p) for p in parts]))
    require(1 in seen, "Include initial screen 1")
    errors, warnings = [], []
    for screen in expected:
        for index, part in enumerate(screen["parts"]):
            where = f"B{screen['screen']} #{index}"
            if part["type"] == "data_display":
                width, height = part["width"], part["height"]
                w, h = numeric_size(part["digits"], width, height)
                if (w, h) != (width, height):
                    errors.append(f"{where} 数显尺寸 / display grid {width}×{height} → {w}×{h} px. "
                                  "请确认蓝图尺寸 / adjust blueprint first")
            for i, label in enumerate(part.get("labels", [])):
                w, h = label_estimate(label)
                if w > part["width"] or h > part["height"]:
                    warnings.append(f"{where} label {i} 估算 / estimated {w}×{h} px")
    return dict(status="blocked" if errors else "preview", schema=2, driver=driver, model="GP-4601T",
                approval=digest({"compose_v2": spec}) if not errors else None, pages=expected,
                errors=errors, layout_warnings=warnings, batch_errors=len(errors),
                count=sum(len(p["parts"]) for p in expected))


def compare(plan, data):
    from .native import inventory, project_check
    project_check(data)
    hw = data["hardware"]
    require(hw["hmi_model"].startswith("GP-4601T") and (hw["width"], hw["height"]) == (800, 600),
            "Unexpected HMI")
    nodes = [(p["device_name"], p["driver_id"]) for p in hw["plc_devices"] if not p["is_internal"]]
    require(nodes == [("PLC1", PROFILES[plan["driver"]].code)], "Driver mismatch")
    require(len(data["pages"]) == len(plan["pages"]), "Unexpected screen count")
    for page in plan["pages"]:
        found = [p for p in data["pages"] if all(p[k] == page[k] for k in
                 ("screen_type", "screen", "title"))]
        require(len(found) == 1, f"Missing screen B{page['screen']}")
        actual = found[0]["parts"]
        require(len(actual) == len(page["parts"]), "Part count differs")
        for n, (expected, got) in enumerate(zip(page["parts"], actual)):
            for key, value in expected.items():
                require(got.get(key) == value,
                        f"B{page['screen']} part {n}: {key} expected {value}, got {got.get(key)}")
            require(got["x"] + got["width"] <= 800 and got["y"] + got["height"] <= 600,
                    "Part extends off screen")
    inv = inventory(data)
    require(not inv.excluded and not inv.blockers, "Incomplete native inspection")
    return len(inv.rows)


def compose(path, folder=None, approval=None):
    spec = json_input(path)
    plan = blueprint(spec)
    if folder is None and approval is None:
        return plan
    require(plan["status"] == "preview", "Blueprint blocked. Correct display sizes before creation.")
    require(folder and approval == plan["approval"], "Provide a new folder and the preview approval")
    from .native import _call, project_check, snapshot
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    result = dict(plan, status="failed", verification_kind="native_composition", native_verified=False)
    with tempfile.TemporaryDirectory(prefix="guard-") as temp:
        try:
            created = _call("compose", folder=temp, **spec)
            require(created["count"] == plan["count"], "Incomplete creation")
            project_check(created)
            staged = Path(temp) / "result.prx"
            data, checksum = snapshot(staged)
            result["fields"] = compare(plan, data)
            result["native_check"] = data["check"]
            require(sha(staged) == checksum, "Staged file changed")
            output(folder / "verified.prx", staged.read_bytes())
            result.update(status="verified", output_sha256=checksum, native_verified=True)
            return result
        except Exception as exc:
            result["error"] = str(exc)
            raise
        finally:
            output(folder / "composition.json", json_bytes(result))
