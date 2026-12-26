"""Agent 12 — Gameplay Logic & Playtest (headless engine run evidence)."""
import re
from .common import finding

ID, NAME, ROLE = "gameplay", "Gameplay & Playtest Agent", "Headless run errors, score/health/win-lose loop, softlock signals"
F = lambda *a, **k: finding(ID, *a, **k)


def run(p):
    out = []
    if not p.has_project:
        if p.images:
            out.append(F("info", "Gameplay cannot be judged from images alone",
                         evidence="Upload the Godot project zip for a real headless playtest run",
                         fix="Zip the project folder (with project.godot) and upload it."))
        return out
    # engine run evidence from coordinator
    if p.godot_ran:
        # script/parse errors are reported by Agent 2; here only other engine errors
        benign = ("resources still in use at exit", "still in use at exit",
                  "ObjectDB instances leaked", "RID allocations")
        errors = [ln.strip() for ln in p.godot_log.splitlines()
                  if re.search(r'\b(ERROR|CRASH)\b', ln)
                  and "SCRIPT ERROR" not in ln and "Parse Error" not in ln
                  and "Failed to load script" not in ln
                  and not any(b in ln for b in benign)]
        # de-dupe, cap
        seen, uniq = set(), []
        for e in errors:
            if e not in seen:
                seen.add(e); uniq.append(e)
        for e in uniq[:8]:
            out.append(F("critical", "Engine error during headless run", evidence=e[:300],
                         fix="Reproduce in Godot 4.7 editor; fix the first error first."))
        if p.godot_exit not in (0, None) and not uniq:
            out.append(F("high", f"Headless run exited with code {p.godot_exit}",
                         evidence=p.godot_log[-300:], fix="Check the run log tail in the full report."))
        if not uniq and p.godot_exit == 0:
            out.append(F("info", "Headless Godot run started and exited cleanly (no engine errors)"))
    else:
        out.append(F("info", "Headless engine run not available for this job (static checks only)"))
    code = "\n".join(p.text.get(s, "") for s in p.scripts()).lower()
    scene_text = "\n".join(p.text.get(s, "") for s in p.scenes()).lower()
    blob = code + scene_text
    checks = [
        ("score", r'\bscore\b', "No score system found", "Add score variable + HUD label if the game is score-based."),
        ("health/lives", r'\b(health|hp|lives|life)\b', "No health/lives system found", "Add health/lives so the player can lose."),
        ("win/lose", r'(game[ _]?over|you[ _]?(win|lose)|victory|defeat|level[ _]?complete)',
         "No win/lose/game-over state found", "Add a game-over / level-complete screen with restart."),
        ("restart", r'(reload_current_scene|restart|retry)', "No restart/retry found",
         "Add restart (get_tree().reload_current_scene()) on game over."),
        ("pause", r'\bpause', "No pause handling found", "Add pause for the Android back button / pause button."),
    ]
    for label, pat, title, fix in checks:
        if not re.search(pat, blob):
            out.append(F("medium" if label in ("win/lose", "restart") else "low", title, fix=fix))
    if p.scripts() and not re.search(r'func\s+_ready', code):
        out.append(F("low", "No _ready() in any script — setup code may be missing",
                     fix="Use _ready() for initial setup."))
    # softlock signal: buttons exist but no scene change anywhere
    if "button" in scene_text and not re.search(r'change_scene|reload_current_scene', code):
        out.append(F("medium", "Buttons exist but code never changes scene — menu may be a dead end",
                     fix="Wire Play button to get_tree().change_scene_to_file(...)."))
    return out
