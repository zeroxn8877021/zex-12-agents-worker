"""Agent 8 — Animation."""
import re
from .common import finding

ID, NAME, ROLE = "animation", "Animation Agent", "AnimationPlayer/AnimatedSprite setup, missing clips, autoplay"
F = lambda *a, **k: finding(ID, *a, **k)


def run(p):
    out = []
    if not p.has_project:
        return out
    all_code = "\n".join(p.text.get(s, "") for s in p.scripts())
    anim_nodes = 0
    for rel in p.scenes():
        txt = p.text.get(rel, "")
        anim_names = set(re.findall(r'resource_name\s*=\s*"([^"]+)"', txt))
        for n in p.scene_nodes(rel):
            if n["type"] == "AnimationPlayer":
                anim_nodes += 1
                if "libraries" not in n["props"] and "AnimationLibrary" not in txt:
                    out.append(F("high", f"AnimationPlayer '{n['name']}' has no animation library/clips",
                                 rel, n["line"], fix="Create at least one animation in the Animation panel."))
                auto = n["props"].get("autoplay", "").strip(' "')
                if auto and anim_names and auto not in anim_names:
                    out.append(F("high", f"Autoplay animation '{auto}' does not exist in this scene",
                                 rel, n["line"], evidence=f"Animations found: {', '.join(sorted(anim_names))}",
                                 fix="Fix autoplay name or create the animation."))
            if n["type"] in ("AnimatedSprite2D", "AnimatedSprite3D"):
                anim_nodes += 1
                if "sprite_frames" not in n["props"]:
                    out.append(F("high", f"AnimatedSprite '{n['name']}' has no SpriteFrames — nothing to animate",
                                 rel, n["line"], fix="Assign SpriteFrames with at least one animation."))
    for m in re.finditer(r'\.play\(\s*"([^"]+)"\s*\)', all_code):
        pass  # name existence across scenes is too fuzzy; engine log covers runtime errors
    if p.scenes() and anim_nodes == 0:
        out.append(F("low", "No animation nodes anywhere — game may feel static",
                     fix="Add AnimatedSprite2D/AnimationPlayer for player and UI feedback."))
    if anim_nodes and not out:
        out.append(F("info", f"{anim_nodes} animation node(s) look set up"))
    return out
