"""Agent 10 — Performance. Role idea: perf-budget / frame-time analysis."""
import re
from .common import finding

ID, NAME, ROLE = "performance", "Performance Agent", "Per-frame waste, node/mesh/body counts, texture memory"
F = lambda *a, **k: finding(ID, *a, **k)


def _func_bodies(p, rel):
    lines = p.lines(rel)
    funcs = sorted(p.script_funcs(rel).items(), key=lambda kv: kv[1])
    for idx, (name, start) in enumerate(funcs):
        end = funcs[idx + 1][1] - 1 if idx + 1 < len(funcs) else len(lines)
        yield name, start, lines[start - 1:end]


def run(p):
    out = []
    if not p.has_project:
        return out
    for rel in p.scripts():
        for name, start, body in _func_bodies(p, rel):
            if name not in ("_process", "_physics_process"):
                continue
            text = "\n".join(body)
            for pat, label, fix in [
                (r'\bload\s*\(', "load() inside per-frame function", "Preload once in _ready() or use preload()."),
                (r'get_node\s*\(|find_child\s*\(|get_tree\(\)\.get_nodes_in_group', "Node lookup every frame", "Cache the node in an @onready variable."),
                (r'\.instantiate\s*\(', "Scene instantiate() every frame", "Pool objects or instantiate on events, not per frame."),
                (r'\bprint\s*\(', "print() every frame", "Remove per-frame prints."),
            ]:
                m = re.search(pat, text)
                if m:
                    out.append(F("high" if "load" in label or "instantiate" in label else "medium",
                                 f"{label} in {name}()", rel, start + text[:m.start()].count("\n"),
                                 evidence=text[m.start():m.start() + 80].splitlines()[0].strip(), fix=fix))
    for rel in p.scenes():
        nodes = p.scene_nodes(rel)
        if len(nodes) > 500:
            out.append(F("medium", f"Scene '{rel}' has {len(nodes)} nodes — heavy for low-end phones",
                         rel, fix="Split into instanced scenes, use TileMap/MultiMesh for repeats."))
        lights = [n for n in nodes if n["type"] in ("OmniLight3D", "SpotLight3D", "PointLight2D")]
        if len(lights) > 8:
            out.append(F("medium", f"Scene '{rel}' has {len(lights)} dynamic lights", rel,
                         fix="Bake lighting or reduce dynamic lights for mobile."))
        for n in nodes:
            amt = n["props"].get("amount", "")
            if "Particles" in n["type"] and amt.isdigit() and int(amt) > 2000:
                out.append(F("medium", f"Particles '{n['name']}' amount={amt} may drop FPS on phones",
                             rel, n["line"], fix="Keep mobile particles under ~1000 per emitter."))
    all_nodes=p.all_nodes()
    if len(all_nodes)>1500:
        out.append(F("medium",f"Project has {len(all_nodes)} scene nodes total — heavy for low-end phones",
                     evidence=f"{len(p.scenes())} scenes",fix="Instance repeated scenes, use TileMap/MultiMesh."))
    meshes=[n for n in all_nodes if n["type"]=="MeshInstance3D"]
    if len(meshes)>300:
        out.append(F("medium",f"{len(meshes)} MeshInstance3D nodes — many draw calls on mobile",
                     fix="Merge static meshes or use MultiMeshInstance3D for repeats."))
    bodies=[n for n in all_nodes if "Body" in n["type"]]
    if len(bodies)>120:
        out.append(F("medium",f"{len(bodies)} physics bodies — physics step may drop FPS on phones",
                     fix="Freeze/sleep distant bodies, simplify colliders."))
    tex_total=sum(p.size(f) for f in p.by_ext(".png",".jpg",".jpeg",".webp"))
    if tex_total>80*1024*1024:
        out.append(F("medium",f"Textures total {tex_total//1024//1024} MB — long load times and big APK",
                     fix="Compress/resize textures, remove unused ones."))
    for rel in p.scripts():
        for name,start,body in _func_bodies(p,rel):
            if name in ("_process","_physics_process"):
                text="\n".join(body)
                if re.search(r'\+=\s*str\(|"[^"]*"\s*\+',text):
                    out.append(F("low",f"String building every frame in {name}() (GC churn on mobile)",rel,start,
                                 fix="Update labels only when the value changes."))

    renderer = p.setting_str("rendering", "renderer/rendering_method.mobile") or \
        p.setting_str("rendering", "renderer/rendering_method")
    if renderer == "forward_plus":
        out.append(F("medium", "Renderer is Forward+ — heavy for Android phones", "project.godot",
                     fix="Use Mobile or Compatibility renderer for Android export."))
    if not out:
        out.append(F("info", "No obvious per-frame performance traps found",
                     evidence="Static check only; real FPS needs a device/headless run"))
    return out
