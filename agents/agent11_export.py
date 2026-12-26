"""Agent 11 — Android / Export Readiness. Role idea: headless-ci/export checks."""
import re
from .common import finding

ID, NAME, ROLE = "export", "Android & Export Agent", "Export presets, package name, orientation, stretch, icon"
F = lambda *a, **k: finding(ID, *a, **k)


def run(p):
    out = []
    if not p.has_project:
        return out
    if not p.exists("export_presets.cfg"):
        out.append(F("high", "No export_presets.cfg — game cannot be exported to Android yet",
                     fix="Editor > Project > Export > Add Android preset and save."))
    else:
        txt = p.text.get("export_presets.cfg", "")
        if 'platform="Android"' not in txt:
            out.append(F("high", "Export presets exist but no Android preset", "export_presets.cfg",
                         fix="Add an Android export preset."))
        m = re.search(r'package/unique_name\s*=\s*"([^"]*)"', txt)
        if m:
            pkg = m.group(1)
            if not re.match(r'^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$', pkg):
                out.append(F("medium", f"Android package name '{pkg}' looks invalid", "export_presets.cfg",
                             fix="Use reverse-domain style, e.g. com.zex.mygame (lowercase, dots)."))
            if "godot" in pkg or "example" in pkg:
                out.append(F("low", f"Android package name still default-ish: '{pkg}'", "export_presets.cfg",
                             fix="Set your own package name before publishing."))
        if "arm64" not in txt.lower() and 'platform="Android"' in txt:
            out.append(F("medium", "Android preset may not include arm64 (required by Play Store)",
                         "export_presets.cfg", fix="Enable arm64-v8a architecture in the Android preset."))
    w = p.setting("display", "window/size/viewport_width")
    h = p.setting("display", "window/size/viewport_height")
    if w.isdigit() and h.isdigit():
        if int(w) < 320 or int(h) < 320:
            out.append(F("low", f"Viewport {w}x{h} is very small", "project.godot",
                         fix="Use e.g. 720x1280 portrait or 1280x720 landscape."))
    orient = p.setting_str("display", "window/handheld/orientation")
    if not orient:
        out.append(F("low", "Handheld orientation not set (phone may rotate mid-game)", "project.godot",
                     fix="Display > Window > Handheld Orientation: portrait or landscape."))
    if not p.setting_str("display", "window/stretch/mode"):
        out.append(F("medium", "Stretch mode not set — game may not fill phone screens", "project.godot",
                     fix="Stretch Mode canvas_items + Aspect expand."))
    icon = p.setting_str("application", "config/icon")
    if not icon:
        out.append(F("low", "No project icon set", "project.godot",
                     fix="Set a 512x512 icon for Android launcher."))
    if not out:
        out.append(F("info", "Export settings look Android-ready"))
    return out
