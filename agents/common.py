"""Shared helpers for the 12 Zex Godot QA agents.

All checkers are deterministic, original code written for this project.
Ideas/roles were informed by open-source Godot QA tools on GitHub
(see evidence/github-licenses.md); no third-party code is copied here.
"""
import os, re, hashlib, struct

SEVERITIES = ["critical", "high", "medium", "low", "info"]
SKIP_DIRS = {".godot", ".git", "__pycache__", "node_modules"}
TEXT_EXTS = {".gd", ".tscn", ".tres", ".cfg", ".godot", ".import", ".json", ".txt", ".md", ".shader", ".gdshader"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}
AUDIO_EXTS = {".ogg", ".wav", ".mp3"}
RES_RE = re.compile(r'res://([^"\'\s\)\]]+)')


def finding(agent, severity, title, file="", line=0, evidence="", fix=""):
    return {"agent": agent, "severity": severity, "title": title,
            "file": file, "line": int(line or 0), "evidence": str(evidence)[:400], "fix": fix}


class Project:
    """Parsed view of a Godot project folder (or an images-only upload)."""

    def __init__(self, root, images=None):
        self.root = os.path.abspath(root) if root else None
        self.images = images or []          # list of absolute image paths (upload mode)
        self.files = []                     # relative paths, posix style
        self.text = {}                      # rel -> text (small text files only)
        self.settings = {}                  # project.godot: section -> {key: raw value}
        self.godot_log = ""                 # filled by coordinator after headless run
        self.godot_ran = False
        self.godot_exit = None
        if self.root and os.path.isdir(self.root):
            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
                for fn in filenames:
                    full = os.path.join(dirpath, fn)
                    rel = os.path.relpath(full, self.root).replace(os.sep, "/")
                    self.files.append(rel)
                    ext = os.path.splitext(fn)[1].lower()
                    if ext in TEXT_EXTS or fn in ("project.godot", "export_presets.cfg"):
                        try:
                            if os.path.getsize(full) <= 2_000_000:
                                self.text[rel] = open(full, encoding="utf-8", errors="replace").read()
                        except OSError:
                            pass
            self.files.sort()
            self._parse_settings()

    # ---------- basics ----------
    @property
    def has_project(self):
        return "project.godot" in self.files

    def exists(self, rel):
        return rel.replace("\\", "/").lstrip("/") in set(self.files)

    def res_exists(self, res_path):
        rel = res_path.replace("res://", "").lstrip("/")
        return rel in set(self.files)

    def by_ext(self, *exts):
        return [f for f in self.files if os.path.splitext(f)[1].lower() in exts]

    def size(self, rel):
        try:
            return os.path.getsize(os.path.join(self.root, rel))
        except OSError:
            return 0

    def total_size(self):
        return sum(self.size(f) for f in self.files)

    def lines(self, rel):
        return self.text.get(rel, "").splitlines()

    def find_in(self, rel, pattern):
        """[(lineno, line)] for regex pattern in a text file."""
        rx = re.compile(pattern)
        return [(i + 1, ln.strip()) for i, ln in enumerate(self.lines(rel)) if rx.search(ln)]

    def all_res_refs(self):
        """[(file, lineno, res://path)] across all text files."""
        out = []
        for rel, txt in self.text.items():
            for i, ln in enumerate(txt.splitlines()):
                for m in RES_RE.finditer(ln):
                    out.append((rel, i + 1, "res://" + m.group(1).rstrip('",')))
        return out

    # ---------- project.godot ----------
    def _parse_settings(self):
        section = ""
        for ln in self.lines("project.godot"):
            ln = ln.strip()
            if ln.startswith("[") and ln.endswith("]"):
                section = ln[1:-1]
                self.settings.setdefault(section, {})
            elif "=" in ln and section:
                k, v = ln.split("=", 1)
                self.settings[section][k.strip()] = v.strip()

    def setting(self, section, key, default=""):
        return self.settings.get(section, {}).get(key, default)

    def setting_str(self, section, key, default=""):
        v = self.setting(section, key, "")
        m = re.match(r'"(.*)"', v)
        return m.group(1) if m else (v or default)

    @property
    def main_scene(self):
        return self.setting_str("application", "run/main_scene")

    @property
    def input_actions(self):
        return set(self.settings.get("input", {}).keys())

    # ---------- scenes ----------
    def scenes(self):
        return self.by_ext(".tscn")

    def scene_nodes(self, rel):
        """[{name,type,parent,line,props:{}}] parsed from a .tscn."""
        nodes, cur = [], None
        for i, ln in enumerate(self.lines(rel)):
            m = re.match(r'\[node name="([^"]+)"(?: type="([^"]+)")?(?: parent="([^"]*)")?', ln)
            if m:
                cur = {"name": m.group(1), "type": m.group(2) or "", "parent": m.group(3),
                       "line": i + 1, "props": {}, "scene": rel}
                nodes.append(cur)
                continue
            if ln.startswith("["):
                cur = None
                continue
            if cur is not None and "=" in ln:
                k, v = ln.split("=", 1)
                cur["props"][k.strip()] = v.strip()
        return nodes

    def all_nodes(self):
        out = []
        for s in self.scenes():
            out.extend(self.scene_nodes(s))
        return out

    def ext_resources(self, rel):
        out = []
        for i, ln in enumerate(self.lines(rel)):
            if ln.startswith("[ext_resource"):
                t = re.search(r'type="([^"]+)"', ln)
                p = re.search(r'path="([^"]+)"', ln)
                out.append({"type": t.group(1) if t else "", "path": p.group(1) if p else "",
                            "line": i + 1, "scene": rel})
        return out

    def connections(self, rel):
        out = []
        for i, ln in enumerate(self.lines(rel)):
            if ln.startswith("[connection"):
                g = lambda k: (re.search(k + r'="([^"]*)"', ln).group(1)
                               if re.search(k + r'="([^"]*)"', ln) else "")
                out.append({"signal": g("signal"), "from": g("from"), "to": g("to"),
                            "method": g("method"), "line": i + 1, "scene": rel})
        return out

    def scripts(self):
        return self.by_ext(".gd")

    def script_funcs(self, rel):
        return {m.group(1): i + 1 for i, ln in enumerate(self.lines(rel))
                for m in [re.match(r'\s*func\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(', ln)] if m}


def image_info(path):
    """(width, height, format, bytes, md5, blank?) using PIL when available."""
    size = os.path.getsize(path)
    md5 = hashlib.md5(open(path, "rb").read()).hexdigest()
    w = h = 0
    fmt = os.path.splitext(path)[1].lstrip(".").upper()
    blank = None
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            fmt = im.format or fmt
            small = im.convert("RGB").resize((16, 16))
            px = list(small.getdata())
            blank = all(p == px[0] for p in px)
    except Exception:
        if path.lower().endswith(".png"):
            try:
                data = open(path, "rb").read(24)
                if data[:8] == b"\x89PNG\r\n\x1a\n":
                    w, h = struct.unpack(">II", data[16:24])
            except OSError:
                pass
    return {"path": path, "name": os.path.basename(path), "width": w, "height": h,
            "format": fmt, "bytes": size, "md5": md5, "blank": blank}
