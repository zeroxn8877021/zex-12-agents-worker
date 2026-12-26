"""Agent 2 — GDScript Compile/Lint. Role idea: gdlint / gd4_lint style checks."""
import re
from .common import finding

ID, NAME, ROLE = "gdscript", "GDScript Compile & Lint Agent", "Syntax, naming/unused lint, broken connects, res:// save traps"
F = lambda *a, **k: finding(ID, *a, **k)


def _strip_code(txt):
    txt = re.sub(r'"""(?:.|\n)*?"""', '""', txt)
    txt = re.sub(r'"(?:\\.|[^"\\])*"', '""', txt)
    txt = re.sub(r"'(?:\\.|[^'\\])*'", "''", txt)
    return re.sub(r'#.*', '', txt)


def run(p):
    out = []
    if not p.has_project:
        return out
    for rel in p.scripts():
        raw = p.text.get(rel, "")
        code = _strip_code(raw)
        # unbalanced brackets (whole file)
        for a, b, label in [("(", ")", "parentheses"), ("[", "]", "brackets"), ("{", "}", "braces")]:
            if code.count(a) != code.count(b):
                out.append(F("critical", f"Unbalanced {label} — script will not parse", rel,
                             evidence=f"{code.count(a)} x '{a}' vs {code.count(b)} x '{b}'",
                             fix=f"Find the missing '{b}' (Godot editor shows the exact line)."))
        lines = raw.splitlines()
        funcs = p.script_funcs(rel)
        for i, ln in enumerate(lines):
            s = ln.strip()
            if re.match(r'func\s+\w+\s*\([^)]*\)\s*$', s):
                out.append(F("critical", "Function header missing ':'", rel, i + 1, evidence=s,
                             fix="Add ':' at the end of the func line."))
            if "\t" in ln[:len(ln) - len(ln.lstrip())] and " " in ln[:len(ln) - len(ln.lstrip())]:
                out.append(F("medium", "Mixed tabs and spaces in indentation", rel, i + 1,
                             evidence=repr(ln[:40]), fix="Use tabs everywhere (Godot default)."))
                break
        for line, txt in p.find_in(rel, r'\bprint\s*\('):
            if "_process" in txt or True:
                out.append(F("low", "Debug print() left in code", rel, line, evidence=txt[:120],
                             fix="Remove prints before release (they slow mobile builds)."))
                break
        for line, txt in p.find_in(rel, r'(TODO|FIXME|XXX)'):
            out.append(F("low", "TODO/FIXME left unfinished", rel, line, evidence=txt[:120],
                         fix="Finish or remove this before shipping."))
        # connect("signal", Callable(self, "_missing")) / .connect(_missing)
        for m in re.finditer(r'Callable\(\s*self\s*,\s*"(_?\w+)"\s*\)', raw):
            if m.group(1) not in funcs:
                line = raw[:m.start()].count("\n") + 1
                out.append(F("high", f"Signal connects to missing method '{m.group(1)}'", rel, line,
                             evidence=m.group(0), fix=f"Create func {m.group(1)}() or fix the name."))
        for m in re.finditer(r'\.connect\(\s*(_on_\w+)\s*\)', raw):
            if m.group(1) not in funcs:
                line = raw[:m.start()].count("\n") + 1
                out.append(F("high", f"Signal connects to missing method '{m.group(1)}'", rel, line,
                             evidence=m.group(0), fix=f"Create func {m.group(1)}() or fix the name."))
        # empty _process/_physics_process bodies (only pass)
        for fname in ("_process", "_physics_process"):
            if fname in funcs:
                start = funcs[fname]
                body = [l.strip() for l in lines[start:start + 4] if l.strip() and not l.strip().startswith("#")]
                if body and body[0] == "pass":
                    out.append(F("low", f"{fname}() is empty (only pass) — wasted per-frame call",
                                 rel, start, fix=f"Remove {fname}() if unused."))
        if "extends" not in raw and funcs:
            out.append(F("medium", "Script has no 'extends' line", rel, 1,
                         fix="Add e.g. 'extends Node2D' matching the node it attaches to."))
    # gdlint-style checks (Scony/godot-gdscript-toolkit ideas, MIT)
    for rel in p.scripts():
        raw=p.text.get(rel,""); lines=raw.splitlines(); code=_strip_code(raw)
        for m in re.finditer(r'^\s*func\s+([A-Za-z_]\w*)\s*\(',raw,re.M):
            if re.search(r'[A-Z]',m.group(1)):
                out.append(F("low",f"Function name '{m.group(1)}' is not snake_case (GDScript style)",rel,raw[:m.start()].count("\n")+1,
                             evidence=m.group(0).strip(),fix="Rename to snake_case, e.g. my_function().")); break
        for m in re.finditer(r'^\s*(?:@export\s+)?var\s+([A-Za-z_]\w*)',raw,re.M):
            name=m.group(1)
            if not name.startswith("_") and len(re.findall(r'\b'+re.escape(name)+r'\b',code))<=1:
                out.append(F("low",f"Variable '{name}' is declared but never used",rel,raw[:m.start()].count("\n")+1,
                             evidence=m.group(0).strip(),fix="Use it or remove it (prefix with _ if intentional).")); break
        for m in re.finditer(r'^signal\s+(\w+)',raw,re.M):
            if len(re.findall(r'\b'+m.group(1)+r'\b',code))<=1:
                out.append(F("low",f"Signal '{m.group(1)}' is defined but never emitted/connected in this script",rel,raw[:m.start()].count("\n")+1,
                             evidence=m.group(0),fix="Emit/connect it, or remove the unused signal.")); break
        long_lines=[i+1 for i,l in enumerate(lines) if len(l)>120]
        if long_lines:
            out.append(F("low",f"{len(long_lines)} line(s) over 120 characters (hard to read/review)",rel,long_lines[0],
                         evidence=lines[long_lines[0]-1][:120],fix="Break long lines (gdlint max-line-length style)."))
        for m in re.finditer(r'FileAccess\.open\(\s*"(res://[^"]+)"\s*,\s*FileAccess\.WRITE',raw):
            out.append(F("high","Saving to res:// will fail after export (read-only)",rel,raw[:m.start()].count("\n")+1,
                         evidence=m.group(0)[:120],fix="Save to user:// instead, e.g. user://save.dat."))

    # engine-reported script errors from headless run
    seen_err = set()
    for ln in p.godot_log.splitlines():
        if ln.strip() in seen_err:
            continue
        seen_err.add(ln.strip())
        if "SCRIPT ERROR" in ln or ("Parse Error" in ln) or ("Failed to load script" in ln):
            out.append(F("critical", "Godot engine reported a script error", evidence=ln.strip()[:300],
                         fix="Open the script in Godot 4.7; the editor marks the exact line."))
    if p.scripts() and not out:
        out.append(F("info", f"{len(p.scripts())} script(s) passed lint checks"))
    return out
