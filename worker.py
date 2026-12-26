#!/usr/bin/env python3
"""VM worker for Zex 12 Agents: polls the website queue, runs the 12 agents, posts the report.

Run:  python3 ~/workspace/tools/zex-godot-qa/worker.py
Or:   ~/workspace/tools/zex-godot-qa/run-worker.sh   (background, logs to worker.log)
Restart after VM restart: run run-worker.sh again (worker does not auto-start).
Secrets: ~/workspace/tools/zex-godot-qa/secrets.json (never commit/publish).
"""
import base64, json, os, sys, tempfile, time, shutil, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from coordinator import run_qa, safe_unzip
from website_qa import run_website_qa

# Auth: GitHub Actions OIDC token (always-on worker, no stored secret),
# env WORKER_SECRET, or local secrets.json (VM backup worker).
OIDC = bool(os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"))
if OIDC or os.environ.get("WORKER_SECRET"):
    SECRETS = {"worker_secret": os.environ.get("WORKER_SECRET", ""),
               "site_url": os.environ.get("SITE_URL", "https://zex-12-agents.pages.dev")}
else:
    SECRETS = json.load(open(os.path.join(HERE, "secrets.json")))

_oidc_cache = {"token": "", "at": 0}
def auth_header():
    if OIDC:
        if time.time() - _oidc_cache["at"] > 240 or not _oidc_cache["token"]:
            url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=zex-12-agents"
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
            with urllib.request.urlopen(req, timeout=30) as r:
                _oidc_cache["token"] = json.loads(r.read())["value"]
            _oidc_cache["at"] = time.time()
        return "Authorization: Bearer " + _oidc_cache["token"]
    return "x-worker-secret: " + SECRETS["worker_secret"]
# /tmp is a small tmpfs (512 MB); large projects need the big disk
_TMP = os.path.join(HERE, ".tmp"); os.makedirs(_TMP, exist_ok=True); tempfile.tempdir = _TMP
BASE = SECRETS.get("site_url", "https://zex-12-agents.pages.dev").rstrip("/")


def api(method, path, body=None, timeout=60):
    # curl subprocess: urllib through this VM's proxy can hang on socket read;
    # curl --max-time is reliable here.
    import subprocess
    cmd = ["curl", "-s", "--max-time", str(timeout), "-A", "zex-12-agents-worker/1.0",
           "-H", "content-type: application/json",
           "-H", auth_header(),
           "-X", method]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    cmd.append(BASE + path)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 15)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"curl {method} {path} failed rc={r.returncode} {r.stderr[:200]}")
    return json.loads(r.stdout)


def progress(job_id, text):
    try:
        api("POST", "/api/worker/progress", {"id": job_id, "progress": text}, timeout=10)
    except Exception:
        pass


def process(job):
    tmp = tempfile.mkdtemp(prefix="zex-qa-job-")
    try:
        if job["kind"] == "zipchunk":
            meta = json.loads(job["payload"])
            zip_path = os.path.join(tmp, "project.zip")
            import subprocess, hashlib
            from concurrent.futures import ThreadPoolExecutor
            progress(job["id"], f"Downloading project ({meta['chunks']} parts)…")
            def _chunk(i):
                url = f"{BASE}/api/worker/chunk?upload={meta['upload_id']}&idx={i}"
                r = subprocess.run(["curl", "-s", "--max-time", "300",
                                    "-H", auth_header(), url],
                                   capture_output=True, timeout=330)
                if r.returncode != 0 or not r.stdout:
                    raise RuntimeError(f"chunk {i} download failed rc={r.returncode}")
                return r.stdout
            h = hashlib.sha256()
            with open(zip_path, "wb") as f:
                with ThreadPoolExecutor(max_workers=4) as ex:
                    for data in ex.map(_chunk, range(meta["chunks"])):
                        f.write(data); h.update(data)
            got = os.path.getsize(zip_path)
            if got != meta["size"]:
                raise RuntimeError(f"assembled zip size mismatch: {got} != {meta["size"]}")
            print(f"[worker] assembled {got} bytes sha256={h.hexdigest()[:16]}", flush=True)
            progress(job["id"], "12 agents are testing your game…")
            dest = os.path.join(tmp, "proj")
            safe_unzip(zip_path, dest)
            return run_qa(dest)
        if job["kind"] == "zip":
            zip_path = os.path.join(tmp, "project.zip")
            with open(zip_path, "wb") as f:
                f.write(base64.b64decode(job["payload"]))
            dest = os.path.join(tmp, "proj")
            safe_unzip(zip_path, dest)
            return run_qa(dest)
        if job["kind"] == "images":
            images = json.loads(job["payload"] or "[]")
            paths = []
            for i, img in enumerate(images[:6]):
                name = "".join(c for c in img.get("name", f"img{i}.png") if c.isalnum() or c in "._-") or f"img{i}.png"
                p = os.path.join(tmp, f"{i}_{name}")
                with open(p, "wb") as f:
                    f.write(base64.b64decode(img.get("data", "")))
                paths.append(p)
            return run_qa(None, image_paths=paths, run_engine=False)
        if job["kind"] == "website":
            return run_website_qa(json.loads(job["payload"])["url"])
        raise ValueError("unknown job kind " + str(job.get("kind")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    once = "--once" in sys.argv
    poll = float(os.environ.get("POLL_SECONDS", "2"))
    max_run = float(os.environ.get("MAX_RUNTIME_SECONDS", "0"))
    started = time.time()
    print(f"[worker] polling {BASE} every {poll}s oidc={OIDC}", flush=True)
    while True:
        if max_run and time.time() - started > max_run:
            print("[worker] max runtime reached, exiting for next run", flush=True)
            return
        try:
            data = api("GET", "/api/worker/next", timeout=30)
            job = data.get("job")
            if not job:
                if once:
                    print("[worker] no job"); return
                time.sleep(poll); continue
            print(f"[worker] job {job['id']} kind={job['kind']} file={job.get('filename')}", flush=True)
            try:
                report = process(job)
                report["findings"] = report["findings"][:300]
                api("POST", "/api/worker/result", {"id": job["id"], "report": report}, timeout=60)
                print(f"[worker] done {job['id']} score={report['score']} counts={report['counts']}", flush=True)
            except Exception as e:
                print(f"[worker] job failed {job['id']}: {e}", flush=True)
                try:
                    api("POST", "/api/worker/result", {"id": job["id"], "error": str(e)[:400]}, timeout=30)
                except Exception as e2:
                    print(f"[worker] result post failed: {e2}", flush=True)
            if once:
                return
        except Exception as e:
            print(f"[worker] poll error: {e}", flush=True)
            if once:
                raise
            time.sleep(3)


if __name__ == "__main__":
    main()
