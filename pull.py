"""One-click ratings pulls. GitHub Actions runs this in the private data repo
(.github/workflows/pull.yml there) when the app asks for one.

It runs mynba_tools.py and keeps two files per pull on the data repo's "pulls"
branch, which the app reads:
    <id>.status.json   progress, rewritten every few seconds
    <id>.json          the finished pull, the same file "ratings --out" saves
The branch holds one commit that is replaced each time, so it never grows, and
only the last few pulls are kept. League data (the main branch) isn't touched.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.abspath("pulls")
KEEP = 4
PID = os.environ.get("PULL_ID", "")
TEAMS = os.environ.get("PULL_TEAMS", "")
PLAYERS = os.environ.get("PULL_PLAYERS", "")
if not re.fullmatch(r"[a-z0-9]{6,40}", PID):
    sys.exit("Bad pull id")
if not all(re.fullmatch(r"[a-z0-9,'.-]{0,30000}", x) for x in (TEAMS, PLAYERS)):
    sys.exit("Bad team or player list")


def git(*a, check=True):
    return subprocess.run(["git", "-C", DIR, *a], check=check, capture_output=True, text=True)


def setup():
    url = "https://x-access-token:%s@github.com/%s.git" % (os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"])
    os.makedirs(DIR, exist_ok=True)
    git("init", "-q", "-b", "pulls")
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    git("remote", "add", "origin", url)
    if git("fetch", "-q", "--depth", "1", "origin", "pulls", check=False).returncode == 0:
        git("checkout", "-q", "FETCH_HEAD", "--", ".", check=False)
    done = sorted(glob.glob(os.path.join(DIR, "*.status.json")), key=lambda f: json.load(open(f, encoding="utf-8")).get("at", 0))
    for f in done[:-(KEEP - 1)]:
        for g in (f, f.replace(".status.json", ".json")):
            if os.path.exists(g):
                os.remove(g)


ST = {"id": PID, "at": int(time.time() * 1000), "state": "running", "status": "Opening 2kratings", "count": 0, "fails": 0, "prog": 0, "log": []}
LAST = [0.0]


def push(force=False):
    """Replace the branch's single commit with what's in the folder now."""
    if not force and time.time() - LAST[0] < 6:
        return
    LAST[0] = time.time()
    ST["seen"] = int(time.time() * 1000)
    with open(os.path.join(DIR, PID + ".status.json"), "w", encoding="utf-8") as f:
        json.dump(ST, f, ensure_ascii=False)
    for k in range(4 if force else 1):
        git("add", "-A")
        head = git("rev-parse", "-q", "--verify", "HEAD", check=False).returncode == 0
        git("commit", "-q", "--allow-empty", *(["--amend"] if head else []), "-m", "Latest pull", check=False)
        if git("push", "-q", "-f", "origin", "HEAD:pulls", check=False).returncode == 0:
            return
        time.sleep(3)


def event(line):
    m = re.match(r"^@@(\{.*\})\s*$", line)
    if not m:
        return
    e = json.loads(m.group(1))
    t = e.get("t")
    if t == "team":
        ST.update(team=e["team"], i=e["i"], n=e["n"], prog=(e["i"] - 1) / e["n"])
        ST["status"] = "Team %d of %d" % (e["i"], e["n"])
    elif t == "player":
        ST["count"] += 1
        ST["detail"] = "%s %s" % (e["name"], e["ovr"])
        part = e["j"] / max(1, e["m"])
        ST["prog"] = (ST["i"] - 1 + part) / ST["n"] if ST.get("n") else part
        if not ST.get("n"):
            ST["status"] = "Player %d of %d" % (e["j"], e["m"])
    elif t == "fail":
        ST["fails"] += 1
        ST["log"].append("Skipped %s: %s" % (e["url"], e["msg"]))
    elif t == "error":
        ST["error"] = e["msg"]
    elif t == "log":
        ST["log"].append(e["msg"])
    ST["log"] = ST["log"][-60:]


def main():
    setup()
    push(True)
    out = os.path.abspath("result.json")
    cmd = [sys.executable, "-u", os.path.join(HERE, "mynba_tools.py"), "ratings", "--out", out]
    cmd += ["--players", PLAYERS] if PLAYERS else ["--teams", TEAMS] if TEAMS else []
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    for line in p.stdout:
        print(line, end="", flush=True)
        event(line)
        push()
    code = p.wait()
    n = 0
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            j = json.load(f)
        n = len(j["players"])
    if n and code == 0:
        with open(os.path.join(DIR, PID + ".json"), "w", encoding="utf-8") as f:
            json.dump(j, f, ensure_ascii=False)
        ST.update(state="done", status="Done", prog=1)
    else:
        ST.update(state="error", status="Stopped", error=ST.get("error") or "The scraper stopped before it finished.")
    push(True)
    return 0 if ST["state"] == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
