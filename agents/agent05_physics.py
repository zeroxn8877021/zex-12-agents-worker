"""Agent 5 — Physics & Collision."""
import re
from .common import finding

ID, NAME, ROLE = "physics", "Physics & Collision Agent", "Colliders, shapes, layers/masks, falling-through-world risks"
F = lambda *a, **k: finding(ID, *a, **k)
BODIES = ("CharacterBody2D", "CharacterBody3D", "RigidBody2D", "RigidBody3D",
          "StaticBody2D", "StaticBody3D", "Area2D", "Area3D")


def run(p):
    out = []
    if not p.has_project:
        return out
    for rel in p.scenes():
        nodes = p.scene_nodes(rel)
        by_path = {}
        for n in nodes:
            path = n["name"] if n["parent"] in (None, ".") else f"{n['parent']}/{n['name']}"
            by_path[path] = n
        children = {}
        for n in nodes:
            if n["parent"] and n["parent"] != ".":
                children.setdefault(n["parent"], []).append(n)
            elif n["parent"] == ".":
                root = nodes[0]["name"] if nodes else ""
                children.setdefault(root, []).append(n)
        for n in nodes:
            if n["type"] in BODIES:
                kids = children.get(n["name"], []) + children.get(
                    f"{n['parent']}/{n['name']}" if n["parent"] not in (None, ".") else n["name"], [])
                has_shape = any(k["type"].startswith("Collision") for k in kids)
                if not has_shape:
                    out.append(F("high", f"{n['type']} '{n['name']}' has no CollisionShape child — it will fall through / never collide",
                                 rel, n["line"], fix="Add CollisionShape2D/3D with a shape resource."))
            if n["type"].startswith("CollisionShape"):
                if "shape" not in n["props"]:
                    out.append(F("high", f"CollisionShape '{n['name']}' has no shape assigned",
                                 rel, n["line"], fix="Assign a Rectangle/Circle/Capsule shape in the inspector."))
                if n["props"].get("disabled", "").lower() == "true":
                    out.append(F("medium", f"CollisionShape '{n['name']}' is disabled", rel, n["line"],
                                 fix="Enable it unless code enables it later."))
            if n["type"] in BODIES and n["props"].get("collision_layer", "").strip() == "0":
                out.append(F("medium", f"'{n['name']}' collision_layer = 0 (collides with nothing)",
                             rel, n["line"], fix="Set a collision layer/mask in the inspector."))
    layers_used=set(); mask0=[]; monitoring_off=[]
    for n in p.all_nodes():
        if n["type"] in BODIES:
            if n["props"].get("collision_mask","").strip()=="0":
                mask0.append(n)
            for key in ("collision_layer","collision_mask"):
                v=n["props"].get(key,"").strip()
                if v.isdigit() and int(v)>1: layers_used.add(int(v))
            if n["type"].startswith("Area") and n["props"].get("monitoring","").lower()=="false":
                monitoring_off.append(n)
        if n["type"].startswith("CollisionShape"):
            sc=n["props"].get("scale","")
            if re.match(r'Vector[23]\(\s*0',sc):
                out.append(F("high",f"CollisionShape '{n['name']}' has zero scale — no collision",n["scene"],n["line"],
                             evidence=sc,fix="Set scale to (1, 1) and size the shape resource instead."))
    if mask0:
        out.append(F("medium",f"{len(mask0)} bod{'y' if len(mask0)==1 else 'ies'} with collision_mask = 0 (detect nothing): {', '.join(n['name'] for n in mask0[:5])}",
                     mask0[0]["scene"],mask0[0]["line"],evidence="; ".join(f"{n['scene']}:{n['line']}" for n in mask0[:5]),
                     fix="Set masks to the layers they should collide with (ignore if a separate Hitbox does detection)."))
    if monitoring_off:
        out.append(F("low",f"{len(monitoring_off)} Area(s) with monitoring off — body_entered will never fire: {', '.join(n['name'] for n in monitoring_off[:5])}",
                     monitoring_off[0]["scene"],monitoring_off[0]["line"],fix="Enable Monitoring unless code turns it on later."))
    named=[k for k in p.settings.get("layer_names",{})]
    if len(layers_used)>=2 and not named:
        out.append(F("low","Multiple physics layers used but none are named","project.godot",
                     evidence=f"Layer values used: {sorted(layers_used)}",fix="Name layers in Project Settings > Layer Names > 2D/3D Physics."))

    # physics tick sanity
    tps = p.setting("physics", "common/physics_ticks_per_second")
    if tps and tps.isdigit() and int(tps) < 30:
        out.append(F("low", f"Physics ticks per second is {tps} (choppy movement)", "project.godot",
                     fix="Use 60 for smooth movement."))
    if p.scenes() and not out:
        out.append(F("info", "Physics bodies all have collision shapes"))
    return out
