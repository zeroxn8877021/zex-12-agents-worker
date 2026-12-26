"""Agent 8 — Animation."""
import re
from .common import finding

ID, NAME, ROLE = "animation", "Animation Agent", "Clips, autoplay, animation track paths, play() names"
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
    # animation track paths must point at real nodes (unslop/project-doctor style)
    for rel in p.scenes():
        names={n["name"] for n in p.scene_nodes(rel)}
        for i,ln in enumerate(p.lines(rel)):
            m=re.search(r'tracks/\d+/path\s*=\s*NodePath\("([^":]+)',ln)
            if m:
                target=m.group(1).split("/")[-1]
                if target not in names and target not in (".",""):
                    out.append(F("high",f"Animation track animates missing node '{m.group(1)}'",rel,i+1,
                                 evidence=ln.strip()[:120],fix="Fix the track path or restore the node."))
            m2=re.search(r'^length\s*=\s*([\d.]+)',ln.strip())
            if m2 and float(m2.group(1))==0 and "Animation" in p.text.get(rel,""):
                out.append(F("medium","Animation with length 0 (plays instantly, looks broken)",rel,i+1,
                             evidence=ln.strip(),fix="Set a real length in the Animation panel."))
    anim_names_all=set()
    for rel in p.scenes():
        anim_names_all|=set(re.findall(r'resource_name\s*=\s*"([^"]+)"',p.text.get(rel,"")))
    if anim_names_all:
        for rel in p.scripts():
            raw=p.text.get(rel,"")
            for m in re.finditer(r'\.play\(\s*"([^"]+)"',raw):
                if m.group(1) not in anim_names_all and m.group(1) not in ("RESET",):
                    out.append(F("medium",f"play(\"{m.group(1)}\") — no animation with that name in any scene",rel,raw[:m.start()].count("\n")+1,
                                 evidence=f"Animations found: {', '.join(sorted(anim_names_all)[:6])}",fix="Fix the animation name spelling."))

    if p.scenes() and anim_nodes == 0:
        out.append(F("low", "No animation nodes anywhere — game may feel static",
                     fix="Add AnimatedSprite2D/AnimationPlayer for player and UI feedback."))
    if anim_nodes and not out:
        out.append(F("info", f"{anim_nodes} animation node(s) look set up"))
    return out
