"""Agent 7 — Graphics & Materials. Also image-upload checks (size/blank/duplicate)."""
import os, re
from .common import finding, image_info, IMAGE_EXTS

ID, NAME, ROLE = "graphics", "Graphics & Materials Agent", "Textures (size/NPOT/duplicate), invisible sprites/meshes"
F = lambda *a, **k: finding(ID, *a, **k)


def run(p):
    out = []
    # uploaded images
    seen = {}
    for img in p.images:
        info = image_info(img)
        if info["blank"]:
            out.append(F("high", f"Image '{info['name']}' looks completely blank (one flat colour)",
                         evidence=f"{info['width']}x{info['height']} {info['format']}",
                         fix="Re-capture the screenshot; the game may have rendered a blank screen."))
        if info["md5"] in seen:
            out.append(F("medium", f"Image '{info['name']}' is an exact duplicate of '{seen[info['md5']]}'",
                         fix="Upload different screens (menu, gameplay, game over)."))
        seen[info["md5"]] = info["name"]
        if info["width"] > 4096 or info["height"] > 4096:
            out.append(F("medium", f"Image '{info['name']}' is huge ({info['width']}x{info['height']})",
                         fix="Resize to at most 2048px for mobile."))
    if not p.has_project:
        if p.images and not out:
            out.append(F("info", f"{len(p.images)} image(s) look valid (not blank/duplicate)",
                         evidence="Image-level checks only; gameplay cannot be judged from images alone"))
        return out
    for rel in p.by_ext(*IMAGE_EXTS):
        if rel.endswith(".svg"):
            continue
        info = image_info(os.path.join(p.root, rel))
        if info["width"] > 2048 or info["height"] > 2048:
            out.append(F("medium", f"Texture '{rel}' is {info['width']}x{info['height']} — heavy for mobile GPU/memory",
                         rel, evidence=f"{info['bytes']//1024} KB",
                         fix="Resize to 1024 or 2048 max, enable VRAM compression in Import."))
        if info["bytes"] > 4 * 1024 * 1024:
            out.append(F("medium", f"Texture '{rel}' is {info['bytes']//1024//1024} MB", rel,
                         fix="Compress (WebP/lossy) or resize."))
        if not p.exists(rel + ".import"):
            out.append(F("low", f"Texture '{rel}' has no .import file (not imported by Godot yet)", rel,
                         fix="Open the project in Godot 4.7 once so it imports assets."))
    for rel in p.scenes():
        for n in p.scene_nodes(rel):
            if n["type"] in ("Sprite2D", "TextureRect", "TextureButton") and "texture" not in n["props"] \
                    and "texture_normal" not in n["props"]:
                out.append(F("high", f"{n['type']} '{n['name']}' has no texture — invisible in game",
                             rel, n["line"], fix="Assign a texture in the inspector."))
            mod = n["props"].get("modulate", "")
            m = re.match(r'Color\([^,]+,[^,]+,[^,]+,\s*0(?:\.0+)?\s*\)', mod)
            if m:
                out.append(F("medium", f"'{n['name']}' modulate alpha is 0 — fully invisible", rel, n["line"],
                             fix="Set alpha to 1 unless code fades it in."))
    for rel in p.by_ext(".tres", ".material"):
        for line, txt in p.find_in(rel, r'shader\s*='):
            for ref in re.findall(r'res://[^"\s]+', txt):
                if not p.res_exists(ref):
                    out.append(F("high", f"Material uses missing shader {ref}", rel, line,
                                 fix="Restore the shader file or remove the material."))
    tex_md5={}
    for rel in p.by_ext(*IMAGE_EXTS):
        if rel.endswith(".svg"): continue
        info=image_info(os.path.join(p.root,rel))
        w,h=info["width"],info["height"]
        if w>=512 and h>=512 and (w&(w-1) or h&(h-1)):
            out.append(F("low",f"Texture '{rel}' is {w}x{h} (not power-of-two) — mipmaps/compression suffer on mobile",rel,
                         evidence=f"{w}x{h}",fix="Resize to 512/1024/2048 square-ish sizes for 3D textures."))
        if info["md5"] in tex_md5 and info["bytes"]>20000:
            out.append(F("low",f"Texture '{rel}' duplicates '{tex_md5[info['md5']]}' (same file content)",rel,
                         fix="Keep one copy and reference it everywhere."))
        tex_md5.setdefault(info["md5"],rel)
        imp=p.text.get(rel+".import","")
        if imp and "compress/mode=0" in imp.replace(" ","") and info["bytes"]>1024*1024:
            out.append(F("low",f"Large texture '{rel}' uses no VRAM compression in Import",rel+".import",
                         evidence="compress/mode=0",fix="Import dock: Compress > VRAM Compressed for 3D textures."))
    for rel in p.scenes():
        for n in p.scene_nodes(rel):
            if n["type"]=="MeshInstance3D" and "mesh" not in n["props"]:
                out.append(F("high",f"MeshInstance3D '{n['name']}' has no mesh — invisible in game",rel,n["line"],
                             fix="Assign a mesh resource in the inspector."))
            if n["type"]=="WorldEnvironment" and "environment" not in n["props"]:
                out.append(F("low",f"WorldEnvironment '{n['name']}' has no Environment resource (default sky/light)",rel,n["line"],
                             fix="Assign an Environment for sky, fog and tonemapping."))

    if not out:
        out.append(F("info", "Textures/materials look present and mobile-sized"))
    return out
