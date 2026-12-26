"""Agent 3 — Scene Integrity. Role idea: tscn_check style scene parsing."""
import re
from .common import finding

ID, NAME, ROLE = "scene", "Scene Integrity Agent", "Broken references, NodePaths, signal endpoints, camera"
F = lambda *a, **k: finding(ID, *a, **k)

KNOWN = set("""Node Node2D Node3D CanvasLayer Control Sprite2D AnimatedSprite2D CharacterBody2D
CharacterBody3D RigidBody2D RigidBody3D StaticBody2D StaticBody3D Area2D Area3D CollisionShape2D
CollisionShape3D CollisionPolygon2D Camera2D Camera3D Label Button TextureButton TextureRect
ColorRect Panel Container VBoxContainer HBoxContainer MarginContainer CenterContainer GridContainer
AnimationPlayer AnimationTree AudioStreamPlayer AudioStreamPlayer2D AudioStreamPlayer3D Timer
TileMap TileMapLayer Marker2D Marker3D RayCast2D RayCast3D GPUParticles2D GPUParticles3D
CPUParticles2D Light2D DirectionalLight2D DirectionalLight3D OmniLight3D SpotLight3D MeshInstance3D
CSGBox3D WorldEnvironment ParallaxBackground ParallaxLayer Path2D PathFollow2D NavigationAgent2D
NavigationAgent3D TouchScreenButton ProgressBar HSlider VSlider LineEdit RichTextLabel NinePatchRect
Polygon2D Line2D RemoteTransform2D VisibleOnScreenNotifier2D AudioListener2D""".split())


def run(p):
    out = []
    if not p.has_project:
        return out
    for rel in p.scenes():
        nodes = p.scene_nodes(rel)
        if not nodes:
            out.append(F("high", "Scene has no nodes (empty or unreadable)", rel,
                         fix="Open in Godot and re-save the scene."))
            continue
        for ext in p.ext_resources(rel):
            if ext["path"].startswith("res://") and not p.res_exists(ext["path"]):
                sev = "critical" if ext["type"] in ("Script", "PackedScene") else "high"
                out.append(F(sev, f"Scene references missing {ext['type']}: {ext['path']}",
                             rel, ext["line"], fix="Restore the file or re-assign it in the editor."))
        # duplicate sibling names
        seen = {}
        for n in nodes:
            key = (n["parent"], n["name"])
            if key in seen:
                out.append(F("medium", f"Duplicate node name '{n['name']}' under same parent",
                             rel, n["line"], fix="Rename one node; $Name lookups become ambiguous."))
            seen[key] = n
            if n["type"] and n["type"] not in KNOWN and not n["props"].get("script"):
                out.append(F("low", f"Unusual node type '{n['type']}' ({n['name']})", rel, n["line"],
                             evidence="Not a common built-in type; may be a plugin/custom class",
                             fix="Confirm the plugin/custom class exists in the project."))
            if n["props"].get("visible", "").lower() == "false" and n["parent"] in (None, "."):
                out.append(F("medium", f"Root-level node '{n['name']}' is invisible", rel, n["line"],
                             fix="If intentional (hidden menu), ignore; otherwise set visible=true."))
        # signal connections to missing methods (same-scene script approximation)
        scene_scripts = [e["path"].replace("res://", "") for e in p.ext_resources(rel)
                         if e["type"] == "Script" and p.res_exists(e["path"])]
        all_funcs = set()
        for s in scene_scripts:
            all_funcs |= set(p.script_funcs(s).keys())
        for c in p.connections(rel):
            if c["method"] and all_funcs and c["method"] not in all_funcs:
                out.append(F("high", f"Signal '{c['signal']}' connects to missing method '{c['method']}'",
                             rel, c["line"], evidence=f"from {c['from']} to {c['to']}",
                             fix=f"Create func {c['method']}() in the target script."))
    # broken NodePaths in code: $Name / %Unique not present in any scene
    node_names={n["name"] for n in p.all_nodes()}
    unique_names=set()
    for rel in p.scenes():
        for n in p.scene_nodes(rel):
            if n["props"].get("unique_name_in_owner","").lower()=="true": unique_names.add(n["name"])
    if node_names:
        reported=set()
        for rel in p.scripts():
            raw=re.sub(r'"(?:\\.|[^"\\])*"','""',p.text.get(rel,""))
            for m in re.finditer(r'\$([A-Za-z_]\w*)',raw):
                if m.group(1) not in node_names and m.group(1) not in reported:
                    reported.add(m.group(1))
                    out.append(F("medium",f"NodePath ${m.group(1)} not found in any scene (may be created in code)",rel,raw[:m.start()].count("\n")+1,
                                 evidence=m.group(0),fix="Check the node name spelling, or create the node in the scene."))
            for m in re.finditer(r'%([A-Z]\w*)',raw):
                if m.group(1) not in unique_names and m.group(1) not in reported:
                    reported.add(m.group(1))
                    out.append(F("medium",f"Unique node %{m.group(1)} has no unique_name_in_owner node in any scene",rel,raw[:m.start()].count("\n")+1,
                                 evidence=m.group(0),fix="Mark the node 'Access as Unique Name' in the editor or fix the name."))
    # signal connection endpoints must exist in the scene
    for rel in p.scenes():
        nodes=p.scene_nodes(rel)
        paths={"."}|{n["name"] if n["parent"] in (None,".") else f"{n['parent']}/{n['name']}" for n in nodes}
        names={n["name"] for n in nodes}
        for c in p.connections(rel):
            for end in (c["from"],c["to"]):
                if end and end not in paths and end.split("/")[-1] not in names:
                    out.append(F("high",f"Signal connection points at missing node '{end}'",rel,c["line"],
                                 evidence=f"{c['signal']} from {c['from']} to {c['to']}",fix="Reconnect the signal to an existing node."))

    # main scene camera check
    main = p.main_scene.replace("res://", "") if p.main_scene else ""
    if main and p.exists(main):
        types = [n["type"] for n in p.scene_nodes(main)]
        is_3d = any(t.endswith("3D") for t in types)
        if is_3d and "Camera3D" not in types:
            out.append(F("high", "Main scene is 3D but has no Camera3D — player will see nothing",
                         main, fix="Add a Camera3D and mark it current."))
        if not is_3d and "Camera2D" not in types and any(t in ("Sprite2D", "CharacterBody2D") for t in types):
            out.append(F("low", "Main scene has no Camera2D (fine for fixed-screen games)",
                         main, fix="Add Camera2D if the world scrolls or is bigger than the screen."))
    if p.scenes() and not out:
        out.append(F("info", f"{len(p.scenes())} scene(s) passed integrity checks"))
    return out
