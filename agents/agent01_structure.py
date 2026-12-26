"""Agent 1 — Project Structure. Role idea: godot-project-lint style checks."""
import os, re
from .common import finding

ID, NAME, ROLE = "structure", "Project Structure Agent", "Project layout, missing files, duplicate UIDs, orphan assets"
F = lambda *a, **k: finding(ID, *a, **k)


def run(p):
    out = []
    if not p.has_project:
        if p.images:
            out.append(F("info", "Images-only upload: no Godot project to structure-check",
                         evidence=f"{len(p.images)} image(s) uploaded",
                         fix="Upload the full Godot project zip for all 12 agents."))
            return out
        out.append(F("critical", "No project.godot found — this is not a Godot project root",
                     evidence=f"{len(p.files)} files, none named project.godot",
                     fix="Zip the folder that contains project.godot, not a parent/child folder."))
        return out
    name = p.setting_str("application", "config/name")
    if not name:
        out.append(F("medium", "Project name is empty", "project.godot",
                     fix='Set application/config/name in Project Settings.'))
    if not p.main_scene:
        out.append(F("critical", "No main scene set — game will not start on export/run",
                     "project.godot", evidence="application/run/main_scene is missing",
                     fix="Project Settings > Application > Run > Main Scene: choose your first scene."))
    elif not p.res_exists(p.main_scene):
        out.append(F("critical", "Main scene file does not exist", "project.godot",
                     evidence=p.main_scene, fix="Point main_scene to an existing .tscn or restore the file."))
    features = p.setting("application", "config/features")
    if features and "4." not in features and "3." in features:
        out.append(F("high", "Project looks like Godot 3, not Godot 4", "project.godot",
                     evidence=features, fix="Open once in Godot 4.7 and let it convert, then fix conversion errors."))
    if not p.scenes():
        out.append(F("critical", "Project has no .tscn scene at all",
                     fix="Create at least a main scene."))
    if not p.scripts():
        out.append(F("high", "Project has no GDScript (.gd) files — nothing can move or react",
                     fix="Add scripts to your player/UI nodes."))
    # missing res:// references anywhere
    seen = set()
    imported_cache_refs = 0
    for rel, line, ref in p.all_res_refs():
        if ref in ("res://",) or ref.endswith("/"):
            continue
        if ref.startswith("res://.godot/"):
            # import cache: Godot regenerates these on import, not a real problem
            if not p.res_exists(ref):
                imported_cache_refs += 1
            continue
        if not p.res_exists(ref) and ref not in seen:
            seen.add(ref)
            sev = "critical" if rel == "project.godot" else "high"
            out.append(F(sev, f"Referenced file missing: {ref}", rel, line,
                         evidence=f"{ref} not found in project",
                         fix="Restore the file or fix the path (check spelling/case)."))
    if imported_cache_refs:
        out.append(F("info", f"{imported_cache_refs} import-cache reference(s) (.godot/imported) not in zip — Godot regenerates them on import",
                     evidence="res://.godot/imported/*", fix="Nothing to fix; open the project once in Godot to rebuild the import cache."))
    # Godot 3 leftovers in scripts
    for rel in p.scripts():
        for line, txt in p.find_in(rel, r'\b(KinematicBody2D|KinematicBody|Spatial|yield\s*\(|instance\s*\()'):
            out.append(F("medium", "Possible Godot 3 leftover API", rel, line, evidence=txt,
                         fix="Godot 4: CharacterBody2D/Node3D, await, instantiate()."))
    # icon
    icon = p.setting_str("application", "config/icon")
    if icon and not p.res_exists(icon):
        out.append(F("medium", "Project icon file missing", "project.godot", evidence=icon,
                     fix="Add the icon file or clear config/icon."))
    # duplicate script basenames confuse class_name / preloads
    bases = {}
    for rel in p.scripts():
        bases.setdefault(os.path.basename(rel), []).append(rel)
    for base, rels in bases.items():
        if len(rels) > 1:
            out.append(F("low", f"Duplicate script name '{base}' in {len(rels)} folders",
                         rels[0], evidence=", ".join(rels),
                         fix="Rename one to avoid preload/class confusion."))
    if p.total_size() > 200 * 1024 * 1024:
        out.append(F("medium", "Project is very large for a mobile game",
                     evidence=f"{p.total_size()//1024//1024} MB total",
                     fix="Compress textures/audio, remove unused assets."))
    # duplicate resource UIDs (godot-project-doctor style check)
    uids={}
    for rel,txt in p.text.items():
        for m in re.finditer(r'uid="(uid://[a-z0-9]+)"',txt):
            uids.setdefault(m.group(1),[]).append((rel,txt[:m.start()].count("\n")+1))
    for uid,locs in uids.items():
        files=sorted({r for r,_ in locs})
        if len(files)>1:
            out.append(F("high",f"Duplicate resource UID {uid} in {len(files)} files",locs[0][0],locs[0][1],
                         evidence=", ".join(files[:4]),fix="Delete one copy or let Godot regenerate its UID (re-save the resource)."))
    # case-mismatched res:// paths break on Android/Linux exports
    lower={f.lower():f for f in p.files}
    for rel,line,ref in p.all_res_refs():
        target=ref.replace("res://","")
        if target and not p.res_exists(ref) and target.lower() in lower:
            out.append(F("high",f"Path case mismatch: {ref} (real file: {lower[target.lower()]})",rel,line,
                         evidence="Works on Windows, breaks on Android export",fix="Fix the path spelling to match the file exactly."))
    # orphan assets: files nothing references (dead weight in export)
    referenced={ref.replace("res://","") for _,_,ref in p.all_res_refs()}
    orphans=[f for f in p.files if f.rsplit(".",1)[-1].lower() in ("png","jpg","jpeg","webp","ogg","wav","mp3","tres","glb","obj")
             and f not in referenced and not f.startswith("addons/")]
    if len(orphans)>=5:
        out.append(F("low",f"{len(orphans)} asset file(s) not referenced by any scene/script (dead weight in export)",
                     evidence=", ".join(orphans[:5]),fix="Remove unused assets or reference them; they still ship in the APK."))

    if not out:
        out.append(F("info", "Project structure looks clean",
                     evidence=f"{len(p.files)} files, main scene {p.main_scene or '-'}"))
    return out
