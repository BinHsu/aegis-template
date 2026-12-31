#!/usr/bin/env python3
"""Each rule in .semgrep/ still fires on a bad line and leaves the good one alone. A rule that never fires reads as a pass
for ever. Without semgrep on PATH this declares a skip, which `bin/test --strict` (CI) counts as a failure."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
BAD = {
    "raw-sql-string-concat-python": ("a.py", 'cur.execute(f"select * from t where id = {x}")\n'),
    "shell-exec-with-interpolation-python": ("b.py", 'import os\nos.system("ls " + x)\n'),
    "raw-sql-string-concat-js": ("c.js", 'db.query("select * from t where id = " + x)\n'),
    "shell-exec-with-interpolation-js": ("d.js", 'child_process.exec("ls " + x)\n'),
}
GOOD = {"e.py": 'import subprocess\ncur.execute("select * from t where id = %s", (x,))\nsubprocess.run(["ls", x])\n',
        "f.js": 'db.query("select * from t where id = $1", [x])\nchild_process.execFile("ls", [x])\n'}

semgrep = shutil.which("semgrep")
if not semgrep:
    print("## SKIP test_semgrep_rules/rules-fire — semgrep is not on PATH")
    sys.exit(0)
with tempfile.TemporaryDirectory() as t:
    for name, text in list(BAD.values()) + list(GOOD.items()):
        (pathlib.Path(t) / name).write_text(text)
    r = subprocess.run([semgrep, "scan", "--config", str(REPO / ".semgrep"), "--json", "--quiet", "--metrics=off", "--disable-version-check", "--no-git-ignore", t],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
try:
    answer = json.loads(r.stdout)
except ValueError:
    sys.exit("semgrep gave no result (exit %d): %s" % (r.returncode, r.stderr[-500:]))
hits = {(x["check_id"].split(".")[-1], pathlib.Path(x["path"]).name) for x in answer["results"]}
want = {(rule, name) for rule, (name, _) in BAD.items()}
rules = {x.split("id:")[1].strip() for f in (REPO / ".semgrep").glob("*.yml") for x in f.read_text().splitlines() if x.strip().startswith("- id:")}
for text, wrong in (("did not fire", want - hits), ("fired on a good line", hits - want), ("has no example here", rules - set(BAD))):
    if wrong:
        print("FAIL: %s: %s" % (text, sorted(wrong)))
for rule, name in sorted(want & hits):
    print("ok   %s fires on %s" % (rule, name))
sys.exit(1 if want != hits or rules != set(BAD) or answer["errors"] else 0)
