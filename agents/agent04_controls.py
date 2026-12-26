"""Agent 4 — Player & Controls. Role idea: deterministic playtesting input checks."""
import re
from .common import finding

ID, NAME, ROLE = "controls", "Player & Controls Agent", "Input actions, player body, Android touch controls"
F = lambda *a, **k: finding(ID, *a, **k)
BUILTIN_ACTIONS = {f"ui_{x}" for x in
                   "accept cancel left right up down select focus_next focus_prev page_up page_down home end".split()}


def run(p):
    out = []
    if not p.has_project:
        return out
    used = {}
    for rel in p.scripts():
        for m in re.finditer(r'Input\.(?:is_action_pressed|is_action_just_pressed|is_action_just_released|get_axis|get_vector|get_action_strength)\(\s*"([^"]+)"', p.text.get(rel, "")):
            used.setdefault(m.group(1), (rel, p.text[rel][:m.start()].count("\n") + 1))
        for m in re.finditer(r'event\.is_action_pressed\(\s*"([^"]+)"', p.text.get(rel, "")):
            used.setdefault(m.group(1), (rel, p.text[rel][:m.start()].count("\n") + 1))
    for action, (rel, line) in sorted(used.items()):
        if action not in p.input_actions and action not in BUILTIN_ACTIONS:
            out.append(F("critical", f"Input action '{action}' is used but not defined in Input Map",
                         rel, line, evidence=f'Input action "{action}" missing from project.godot [input]',
                         fix=f"Project Settings > Input Map: add '{action}' with keys/touch, or fix the spelling."))
    nodes = p.all_nodes()
    types = [n["type"] for n in nodes]
    has_player = any(t in ("CharacterBody2D", "CharacterBody3D", "RigidBody2D", "RigidBody3D") for t in types)
    all_code = "\n".join(p.text.get(s, "") for s in p.scripts())
    moves = bool(re.search(r'move_and_slide|move_and_collide|linear_velocity|apply_impulse|position\s*\+=', all_code))
    if p.scenes() and not has_player:
        out.append(F("medium", "No player physics body (CharacterBody/RigidBody) in any scene",
                     fix="If the player is a plain Node2D moved by code, ignore; otherwise add CharacterBody2D."))
    if has_player and not moves:
        out.append(F("high", "Player body exists but no movement code found (move_and_slide etc.)",
                     fix="Add movement in _physics_process with move_and_slide()."))
    if has_player and "gravity" not in all_code.lower() and "CharacterBody" in " ".join(types):
        out.append(F("low", "No gravity handling found for CharacterBody (fine for top-down games)",
                     fix="Platformer: apply gravity when not is_on_floor()."))
    # Android touch readiness
    touch_code = bool(re.search(r'InputEventScreenTouch|InputEventScreenDrag|TouchScreenButton', all_code)) \
        or "TouchScreenButton" in types
    emulate = p.setting("input_devices", "pointing/emulate_touch_from_mouse")
    if used and not touch_code:
        out.append(F("high", "Keyboard/gamepad input only — no touch controls for Android players",
                     evidence=f"Actions used: {', '.join(sorted(used)[:6])}; no TouchScreenButton/screen-touch code",
                     fix="Add on-screen TouchScreenButtons or virtual joystick for Android."))
    if not used and not touch_code and p.scripts():
        out.append(F("high", "No input handling at all — player cannot control anything",
                     fix="Add Input actions + movement, or touch controls."))
    if not out:
        out.append(F("info", "Controls look wired", evidence=f"Actions: {', '.join(sorted(used)) or 'touch'}"))
    return out
