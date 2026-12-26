"""Agent 6 — UI / Canvas Audit. Role idea: UI audit checks from Godot MCP tools."""
import re
from .common import finding, image_info

ID, NAME, ROLE = "ui", "UI & Canvas Agent", "Dead/untappable buttons, touch targets, anchors, overflow"
F = lambda *a, **k: finding(ID, *a, **k)
BUTTONS = ("Button", "TextureButton", "CheckBox", "OptionButton")


def run(p):
    out = []
    # images-only: screenshot dimension sanity
    for img in p.images:
        info = image_info(img)
        if info["width"] and (info["width"] < 320 or info["height"] < 240):
            out.append(F("medium", f"Screenshot '{info['name']}' is very small ({info['width']}x{info['height']})",
                         evidence="UI text/buttons cannot be judged at this size",
                         fix="Upload a full-resolution phone screenshot (e.g. 1080px wide)."))
    if not p.has_project:
        return out
    all_code = "\n".join(p.text.get(s, "") for s in p.scripts())
    for rel in p.scenes():
        nodes = p.scene_nodes(rel)
        conns = p.connections(rel)
        connected_from = {c["from"] for c in conns}
        for n in nodes:
            if n["type"] in BUTTONS:
                path = n["name"] if n["parent"] in (None, ".") else f"{n['parent']}/{n['name']}"
                wired = (path in connected_from or n["name"] in connected_from
                         or f"${n['name']}" in all_code or f'"{n["name"]}"' in all_code
                         or n["props"].get("script"))
                if not wired:
                    out.append(F("high", f"Button '{n['name']}' does nothing — no pressed signal connected",
                                 rel, n["line"], evidence="No [connection] and no code reference",
                                 fix="Connect pressed() to a function, e.g. _on_%s_pressed." % n["name"].lower()))
                if n["type"] == "Button" and not n["props"].get("text", "").strip(' "'):
                    out.append(F("medium", f"Button '{n['name']}' has no text", rel, n["line"],
                                 fix="Set button text so players know what it does."))
            if n["type"] in ("Label", "RichTextLabel") and not n["props"].get("text", "").strip(' "'):
                if n["name"] not in all_code:
                    out.append(F("low", f"Label '{n['name']}' has no text and code never sets it",
                                 rel, n["line"], fix="Set text in editor or from code."))
            fs = n["props"].get("theme_override_font_sizes/font_size", "")
            if fs.isdigit() and int(fs) < 12:
                out.append(F("medium", f"'{n['name']}' font size {fs}px is too small to read on a phone",
                             rel, n["line"], fix="Use at least 16px for body text on mobile."))
            for key in ("custom_minimum_size", "size"):
                v = n["props"].get(key, "")
                m = re.match(r'Vector2\(\s*([\d.]+)\s*,\s*([\d.]+)\s*\)', v)
                if n["type"] in BUTTONS and m and (float(m.group(1)) < 44 or float(m.group(2)) < 44):
                    out.append(F("medium", f"Button '{n['name']}' is smaller than 44px touch target ({m.group(1)}x{m.group(2)})",
                                 rel, n["line"], fix="Make touch targets at least 48x48px."))
                    break
    vw=p.setting("display","window/size/viewport_width"); vh=p.setting("display","window/size/viewport_height")
    for rel in p.scenes():
        names={n["name"] for n in p.scene_nodes(rel)}
        for n in p.scene_nodes(rel):
            if n["type"] in BUTTONS and n["props"].get("mouse_filter","").strip()=="2":
                out.append(F("high",f"Button '{n['name']}' mouse_filter=Ignore — it can never be tapped",rel,n["line"],
                             fix="Set Mouse Filter to Stop on the button."))
            for key in ("focus_neighbor_left","focus_neighbor_right","focus_neighbor_top","focus_neighbor_bottom"):
                v=n["props"].get(key,"").strip(' "')
                if v and v not in (".","") and v.split("/")[-1] not in names:
                    out.append(F("medium",f"'{n['name']}' {key} points at missing node '{v}'",rel,n["line"],
                                 fix="Fix or clear the focus neighbour path."))
            if vw.isdigit() and n["parent"] in (None,"."):
                off=n["props"].get("offset_right","")
                try:
                    if off and float(off)>int(vw)*1.5:
                        out.append(F("medium",f"'{n['name']}' extends far beyond the {vw}px viewport (offset_right={off})",rel,n["line"],
                                     fix="Use anchors/containers so UI fits phone screens."))
                except ValueError: pass

    stretch = p.setting_str("display", "window/stretch/mode")
    if p.scenes() and not stretch:
        out.append(F("medium", "No window stretch mode — UI may not fit different phone screens",
                     "project.godot", fix="Display > Window > Stretch Mode: canvas_items, Aspect: expand."))
    if p.scenes() and not out:
        out.append(F("info", "UI buttons are wired and sizes look phone-safe"))
    return out
