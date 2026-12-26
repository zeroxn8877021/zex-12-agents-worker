#!/usr/bin/env python3
"""Coordinator: runs the 12 agents, scores, builds report + Floto-style Fix Prompt."""
import os, re, json, subprocess, tempfile, zipfile, shutil, time
from concurrent.futures import ThreadPoolExecutor
from agents import AGENTS, AGENT_LIST
from agents.common import Project

GODOT_BIN = os.environ.get("ZEX_GODOT_BIN",
                           os.path.expanduser("~/workspace/tools/godot-4.7/godot"))
WEIGHTS = {"critical": 15, "high": 8, "medium": 3, "low": 1, "info": 0}
_TMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".tmp")
os.makedirs(_TMP, exist_ok=True); tempfile.tempdir = _TMP


_GV = None
def godot_version():
    global _GV
    if _GV is not None:
        return _GV
    try:
        r = subprocess.run([GODOT_BIN, "--version"], capture_output=True, text=True, timeout=30)
        _GV = (r.stdout + r.stderr).strip().splitlines()[0] if (r.stdout + r.stderr).strip() else ""
    except Exception:
        _GV = ""
    return _GV


def headless_run(project_root, seconds=8):
    """Import + short headless run. Returns (ran, exit_code, log)."""
    if not os.path.isfile(GODOT_BIN):
        return False, None, "Godot binary not found"
    log = ""
    try:
        imp = subprocess.run([GODOT_BIN, "--headless", "--import", "--path", project_root],
                             capture_output=True, text=True, timeout=60)
        log += imp.stdout + imp.stderr
    except subprocess.TimeoutExpired as e:
        log += (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        log += "\n[import timeout]"
    # names that exist in project context but not in standalone --check-only:
    # autoload singletons + class_name globals -> "Identifier not found" for
    # these is a false positive, filter it out.
    known_globals = set()
    try:
        pg = open(os.path.join(project_root, "project.godot"), encoding="utf-8", errors="replace").read()
        in_auto = False
        for ln in pg.splitlines():
            if ln.strip().startswith("["):
                in_auto = ln.strip() == "[autoload]"
            elif in_auto and "=" in ln:
                known_globals.add(ln.split("=")[0].strip())
    except OSError:
        pass
    for dirpath, dirnames, filenames in os.walk(project_root):
        dirnames[:] = [d for d in dirnames if d not in (".godot", ".git")]
        for fn in filenames:
            if fn.endswith(".gd"):
                try:
                    txt = open(os.path.join(dirpath, fn), encoding="utf-8", errors="replace").read()
                    m = re.search(r"^class_name\s+(\w+)", txt, re.M)
                    if m: known_globals.add(m.group(1))
                except OSError:
                    pass
    # parse-check every script with the real engine (catches errors even with no main scene)
    scripts = []
    for dirpath, dirnames, filenames in os.walk(project_root):
        dirnames[:] = [d for d in dirnames if d not in (".godot", ".git")]
        for fn in filenames:
            if fn.endswith(".gd"):
                scripts.append("res://" + os.path.relpath(os.path.join(dirpath, fn), project_root).replace(os.sep, "/"))
    def _check(s):
        try:
            chk = subprocess.run([GODOT_BIN, "--headless", "--path", project_root,
                                  "--check-only", "--script", s],
                                 capture_output=True, text=True, timeout=15)
            out = chk.stdout + chk.stderr
            err_lines = [ln.strip() for ln in out.splitlines()
                         if "SCRIPT ERROR" in ln or "Parse Error" in ln or "Failed to load script" in ln]
            real = []
            for ln in err_lines:
                m = re.search(r'Identifier not found:\s*(\w+)', ln)
                if m and m.group(1) in known_globals:
                    continue
                real.append(ln)
            if real and all("Failed to load script" in ln for ln in real) and len(real) < len(err_lines):
                real = []
            return "".join(f"\n[{s}] {ln}" for ln in real)
        except Exception:
            return ""
    todo = sorted(scripts)[:30]
    if todo:
        with ThreadPoolExecutor(max_workers=min(6, len(todo))) as ex:
            for part in ex.map(_check, todo):
                log += part
    # run main scene briefly; many games never quit, so timeout = started OK
    try:
        run = subprocess.run([GODOT_BIN, "--headless", "--path", project_root,
                              "--quit-after", "120"],
                             capture_output=True, text=True, timeout=30)
        log += "\n" + run.stdout + run.stderr
        return True, run.returncode, log[-20000:]
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        return True, 0, (log + "\n" + out + err + "\n[run timeout: game kept running, treated as started]")[-20000:]
    except Exception as e:
        return False, None, log + f"\n[run failed: {e}]"


def find_project_root(folder):
    """If zip wraps project in one subfolder, descend into it."""
    if os.path.isfile(os.path.join(folder, "project.godot")):
        return folder
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if d not in (".godot", ".git")]
        if "project.godot" in filenames:
            return dirpath
    return folder


def safe_unzip(zip_path, dest, max_total=2500 * 1024 * 1024, max_files=20000):
    os.makedirs(dest, exist_ok=True)
    total = 0
    with zipfile.ZipFile(zip_path) as z:
        infos = z.infolist()
        if len(infos) > max_files:
            raise ValueError(f"Too many files in zip ({len(infos)} > {max_files})")
        for info in infos:
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                raise ValueError(f"Unsafe path in zip: {info.filename}")
            total += info.file_size
            if total > max_total:
                raise ValueError("Project zip is too large when extracted (limit 2.5 GB)")
            zip_size = os.path.getsize(zip_path)
            if total > max(4 * zip_size, 200 * 1024 * 1024):
                raise ValueError("Zip expands suspiciously (possible zip bomb); re-zip the project normally")
            target = os.path.join(dest, name)
            if not os.path.abspath(target).startswith(os.path.abspath(dest)):
                raise ValueError(f"Unsafe path in zip: {info.filename}")
            if name.endswith("/"):
                os.makedirs(target, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, "wb") as fh:
                    shutil.copyfileobj(src, fh)


def build_fix_prompt(report):
    lines = []
    lines.append("You are fixing my Godot 4.7 game. The Zex 12 Agents QA tested the project and found the problems below.")
    lines.append("Fix every Critical and High problem first, then Medium. Do not rewrite working systems.")
    lines.append("For each fix: show the file, the exact change, and how to verify it in Godot 4.7.")
    lines.append("After fixing, list what you changed and what still needs manual testing on a phone.")
    lines.append("")
    lines.append(f"Game: {report['project_name'] or 'Godot project'} | Score: {report['score']}/100 | Verdict: {report['verdict']}")
    lines.append("")
    n = 0
    for sev in ("critical", "high", "medium", "low"):
        items = [f for f in report["findings"] if f["severity"] == sev]
        if not items:
            continue
        lines.append(f"## {sev.upper()} ({len(items)})")
        for f in items:
            n += 1
            loc = f["file"] + (f":{f['line']}" if f["line"] else "") if f["file"] else "project"
            lines.append(f"{n}. [{f['agent_name']}] {f['title']} — {loc}")
            if f["evidence"]:
                lines.append(f"   Evidence: {f['evidence']}")
            if f["fix"]:
                lines.append(f"   Suggested fix: {f['fix']}")
        lines.append("")
    if n == 0:
        lines.append("No problems found. Suggest polish ideas only: game feel, UI, sound, difficulty balance.")
    lines.append("Rules: Godot 4.7 GDScript only. Keep Android touch controls working. No paid plugins.")
    return "\n".join(lines)


def run_qa(project_dir=None, image_paths=None, run_engine=True):
    started = time.time()
    root = find_project_root(project_dir) if project_dir else None
    p = Project(root, images=image_paths or [])
    if run_engine and p.has_project:
        # run in place: the upload is already a temp extract, copying a big
        # project again only wastes time
        ran, code, log = headless_run(root)
        p.godot_ran, p.godot_exit, p.godot_log = ran, code, log
    findings, agent_status = [], []
    name_by_id = {a["id"]: a["name"] for a in AGENT_LIST}
    def _run_agent(agent):
        t0 = time.time()
        try:
            results = agent.run(p)
            status = "done"
        except Exception as e:
            results = [{"agent": agent.ID, "severity": "info",
                        "title": f"Agent could not finish: {e}", "file": "", "line": 0,
                        "evidence": "", "fix": ""}]
            status = "error"
        for f in results:
            f["agent_name"] = name_by_id.get(f["agent"], f["agent"])
        counts = {s: sum(1 for f in results if f["severity"] == s)
                  for s in ("critical", "high", "medium", "low", "info")}
        return results, {"id": agent.ID, "name": agent.NAME, "role": agent.ROLE,
                         "status": status, "counts": counts,
                         "seconds": round(time.time() - t0, 2)}
    with ThreadPoolExecutor(max_workers=min(12, len(AGENTS))) as ex:
        for results, st in ex.map(_run_agent, AGENTS):
            findings.extend(results)
            agent_status.append(st)
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    findings.sort(key=lambda f: (order[f["severity"]], f["agent"], f["file"], f["line"]))
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in order}
    score = max(0, 100 - sum(WEIGHTS[s] * counts[s] for s in counts))
    if not p.has_project and p.images:
        verdict = "Images only — upload the project zip for a full verdict"
    elif counts["critical"]:
        verdict = "Not ready — fix Critical problems first"
    elif counts["high"]:
        verdict = "Playable with problems — fix High issues before release"
    elif counts["medium"]:
        verdict = "Mostly ready — polish Medium issues"
    else:
        verdict = "Ready for phone testing"
    report = {
        "project_name": p.setting_str("application", "config/name") if p.has_project else "",
        "has_project": p.has_project,
        "files": len(p.files), "scenes": len(p.scenes()), "scripts": len(p.scripts()),
        "images": len(p.images),
        "godot_version": godot_version(),
        "engine_ran": p.godot_ran, "engine_exit": p.godot_exit,
        "engine_log_tail": p.godot_log[-3000:] if p.godot_log else "",
        "score": score, "verdict": verdict, "counts": counts,
        "agents": agent_status, "findings": findings,
        "seconds": round(time.time() - started, 1),
        "limits": [
            "Headless run only: no GPU, so rendered visuals and real FPS are not judged.",
            "Images get image-level checks only (blank/duplicate/size); gameplay is not judged from images.",
        ],
    }
    report["fix_prompt"] = build_fix_prompt(report)
    return report
