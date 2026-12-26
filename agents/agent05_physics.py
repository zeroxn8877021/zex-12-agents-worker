"""Agent 5 — Physics & Collision."""
import re
from .common import finding

ID, NAME, ROLE = "physics", "Physics & Collision Agent", "Colliders, shapes, layers, falling-through-world risks"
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
    # physics tick sanity
    tps = p.setting("physics", "common/physics_ticks_per_second")
    if tps and tps.isdigit() and int(tps) < 30:
        out.append(F("low", f"Physics ticks per second is {tps} (choppy movement)", "project.godot",
                     fix="Use 60 for smooth movement."))
    if p.scenes() and not out:
        out.append(F("info", "Physics bodies all have collision shapes"))
    return out
