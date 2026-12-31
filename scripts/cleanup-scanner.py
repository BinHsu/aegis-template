#!/usr/bin/env python3
"""cleanup-scanner.py: find keys, tokens and passwords before they leave this machine.

    python3 scripts/cleanup-scanner.py             every tracked file (CI)
    python3 scripts/cleanup-scanner.py --commits B [B2]    every commit that B does not have, with its message (CI);
                                                   when there is no commit B: B2; without either: the whole history
    python3 scripts/cleanup-scanner.py --staged    what the next commit adds (.githooks/pre-commit)
    python3 scripts/cleanup-scanner.py --push R    what a push to remote R adds; reads git's lines (.githooks/pre-push)
    python3 scripts/cleanup-scanner.py --kinds     what it knows

The hooks and CI share this one list. Commits are read one by one, so a key that one commit adds and the next one removes
is found too. Names of files, branches and tags are read as well. A finding names file, line and kind, never the value:
logs are copied.

Exit 0: looked and found nothing. Exit 1: a finding, or it could not look. An error is never a pass.

Known harmless text, such as a made-up key in a test, goes into key-check-allow.txt at the top of the repo, one per line:

    <kind> | <file, * allowed> | <the whole harmless text, exactly> | <why it is harmless>

Not seen: a key in a form that is not listed, split over lines, encoded, or inside an archive or an image."""
from __future__ import annotations

import errno
import fnmatch
import itertools
import os
import re
import subprocess
import sys

ALLOW = "key-check-allow.txt"
GENERIC = "password or secret"
# a prefix must start a word ("risk-assessment-..." is no "sk-" key); an escape such as \n or %20 in front is no letter

def begins(prefix):
    """The prefix, where a word starts. It stands first in the pattern, because a search for a fixed text is quick."""
    return prefix + r"(?:(?<![A-Za-z0-9_]%s)|(?<=\\[nrt]%s)|(?<=%%[0-9A-Fa-f]{2}%s))" % (prefix, prefix, prefix)


NAME = r"(?:secret|passw(?:or)?d|passphrase|api[_-]?key|access[_-]?key|token)"
MIXED = r"(?=[^\s\"']*[0-9])(?=[^\s\"']*[A-Za-z])"

# (kind, a fixed text that must be there or "", pattern). Add yours here; tests/test_cleanup_scanner.py wants an example.
KINDS = [(kind, fixed, re.compile(pattern, re.M)) for kind, fixed, pattern in [
    ("Anthropic key", "sk-ant-", begins("sk-ant-") + r"[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9-]{90,}"),
    ("sk- key", "sk-", begins("sk-") + r"(?!ant-)[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{48,}"),
    ("Bearer token", "Bearer ", begins("Bearer ") + r" *[A-Za-z0-9._-]{16,}"),
    # not in the middle of a long run of letters and digits: that is an image or a hash in base64
    ("AWS access key", "", r"A[KS]IA[0-9A-Z]{16}(?![A-Za-z0-9+/]{20})"),
    ("AWS secret key", "", r"(?i:secret[_-]?(?:access[_-]?)?key)[\"']?\s*(?:=>|[:=])\s*[\"']?[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+=])"),
    ("GitHub token", "", r"gh[pousr]_[A-Za-z0-9]{36,}"),
    ("GitHub fine-grained token", "github_pat_", r"github_pat_[A-Za-z0-9_]{40,}"),
    ("Telegram bot token", "", r"(?<!\d)\d{6,12}(?::|%3[Aa])[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])"),
    ("Lark webhook", "/hook/", r"/open-apis/bot/(?:v\d/)?hook/[A-Za-z0-9_-]{16,}"),
    ("Slack webhook", "hooks.slack.com", r"hooks\.slack\.com/(?:services|workflows|triggers)/[A-Za-z0-9/_-]{20,}"),
    ("Slack token", "xox", begins("xox") + r"[abeoprs]-[A-Za-z0-9-]{20,}"),
    ("Google API key", "AIza", begins("AIza") + r"[A-Za-z0-9_-]{35}"),
    ("private key block", "PRIVATE KEY", r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    # name = "value": 16 letters and digits, or 8 and more characters with both and no sign of a placeholder
    (GENERIC, "", r"(?i:" + NAME + r")[\"']?\s*(?:=>|[:=])\s*[\"'](?:[A-Za-z0-9]{16,}|" + MIXED + r"[^\s\"'${}<>()\\]{8,}(?=[\"']))"),
    # NAME=value, as in an environment file
    (GENERIC, "", r"^[^\S\n]*(?:export\s+)?[A-Z0-9_]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_?KEY|ACCESS_?KEY)[A-Z0-9_]*=" + MIXED
     + r"[^\s\"'${}<>()\\`]{12,}\s*$"),
]]
KEY_FILES = {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", ".netrc", ".pgpass", ".git-credentials"}
KEY_PATHS = (".aws/credentials", ".ssh/config", ".gcloud/credentials.json")
SHA = re.compile(rb"[0-9a-f]{40,64}\Z")
HUNK = re.compile(rb"(@@+) .*?\+(\d+)(?:,\d+)? @@")
DIFF = ["-U0", "-M", "--text", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/"]


class CannotLook(Exception):
    """Why the scan could not be done, in words that hold no content of a file."""


def git(*args: str, given: bytes | None = None, ok: bool = False) -> bytes | None:
    try:
        r = subprocess.run(["git", "-c", "core.quotePath=false", "--no-replace-objects", *args], input=given, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CannotLook("git %s gave no answer (%s)" % (args[0], type(e).__name__))
    if r.returncode and not ok:
        raise CannotLook("git %s failed (exit %d)" % (args[0], r.returncode))
    return r.stdout if r.returncode == 0 else None


def masked(text: str) -> str:
    """For what is printed: a file or folder can have a key for a name."""
    for _, _, pattern in KINDS:
        text = pattern.sub("***", text)
    return text


def file_kind(path: str) -> str:
    name = path.split("/")[-1]
    if name.endswith((".example", ".sample", ".template")):
        return ""
    if name.startswith(".env.") or name == ".envrc" or name.endswith(".env"):
        return "environment file"
    if name.endswith((".session", ".session-journal")):
        return "session file"
    return "key file" if name in KEY_FILES or ("/" + path).endswith(tuple("/" + p for p in KEY_PATHS)) else ""


def added_lines(diff: bytes):
    """(commit, path, line number, text) for each line a diff adds; of a merge only what neither side had."""
    commit = path = ""
    width = number = 0          # width 0: not inside a hunk. Inside, every line starts with a sign; a header never does.
    for line in diff.split(b"\n"):
        if width and line[:1] in (b"+", b"-", b" ", b"\\"):
            sign = line[:width]
            if b"-" in sign or sign[:1] == b"\\":
                continue
            if sign == b"+" * width:
                yield commit, path, number, line[width:].decode("utf-8", "replace")
            number += 1
            continue
        hunk = HUNK.match(line)
        if hunk:
            width, number = len(hunk.group(1)) - 1, int(hunk.group(2))
            continue
        width = 0
        if SHA.match(line):
            commit = line[:7].decode()
        elif line.startswith(b"+++ "):
            path = line[4:].decode("utf-8", "replace").rstrip("\t").strip('"')
            path = path[2:] if path.startswith("b/") else path


class Scan:
    def __init__(self, allow: bytes | None):
        self.found: list[str] = []
        self.lines = 0
        self.rules = []
        for n, line in enumerate((allow or b"").decode("utf-8", "replace").splitlines(), 1):
            if not line.strip() or line.startswith("#"):
                continue
            p = [x.strip() for x in line.split(" | ", 3)]
            if len(p) != 4 or len(p[3]) < 8 or len(p[2]) < 8 or p[0] not in {k for k, _, _ in KINDS}:
                raise CannotLook("%s line %d is not `kind | file | text | reason`" % (ALLOW, n))
            self.rules.append(p)

    def harmless(self, kind: str, path: str, text: str) -> bool:
        return any(k == kind and t in (text.strip(), " ".join(text.split())) and (path == ALLOW or fnmatch.fnmatchcase(path, glob)) for k, glob, t, _ in self.rules)

    def name(self, path: str, where: str = "") -> None:
        if file_kind(path):
            self.found.append("%s%s: %s" % (masked(path), where, file_kind(path)))
        self.text(path, [("name of %s%s" % (masked(path), where), path)] if path else [], count=False)

    def text(self, path: str, rows: list[tuple[str, str]], count: bool = True) -> None:
        """rows: (where, text). Each kind first over all rows at once, which is quick, then row by row if it hits."""
        self.lines += len(rows) if count else 0
        # UTF-16 has a zero byte beside each letter: such a line is read a second time without them
        rows = rows + [(where, text.replace("\0", "")) for where, text in rows if "\0" in text]
        whole = "\n".join(text for _, text in rows)
        for kind, fixed, pattern in KINDS:
            if fixed not in whole or not pattern.search(whole):
                continue
            for where, text in rows:
                named = kind == GENERIC and any(x.startswith(where + ": ") for x in self.found)     # one place, one finding
                if not named and any(not self.harmless(kind, path, m.group(0)) for m in pattern.finditer(text)):
                    self.found.append("%s: %s" % (where, kind))
            for m in pattern.finditer(whole):               # name = on one line, the value on the next
                if "\n" in m.group(0).strip() and not self.harmless(kind, path, m.group(0)):
                    start = m.start() + len(m.group(0)) - len(m.group(0).lstrip())
                    self.found.append("%s: %s" % (rows[whole.count("\n", 0, start)][0], kind))

    def diff(self, diff: bytes) -> None:
        for (commit, path), rows in itertools.groupby(added_lines(diff), key=lambda x: x[:2]):
            at = " (%s)" % commit if commit else ""
            self.text(path, [("%s:%d%s" % (masked(path), number, at), text) for _, _, number, text in rows])


def scan_tree() -> Scan:
    top = git("rev-parse", "--show-toplevel").decode().rstrip("\n")
    tracked = {}                                            # path: (mode, blob)
    for x in git("-C", top, "ls-files", "-s", "-z").split(b"\0"):
        if x:
            entry, _, path = x.partition(b"\t")
            tracked[os.fsdecode(path)] = entry.decode().split()[:2]
    if not tracked:
        raise CannotLook("git tracks no file here")

    def read(path: str) -> bytes:
        if os.path.islink(os.path.join(top, path)):         # git holds the target of a link as its content
            return os.fsencode(os.readlink(os.path.join(top, path)))
        try:
            with open(os.path.join(top, path), "rb") as f:
                return f.read()
        except OSError as e:        # not on this disk under this name: then what git holds; a submodule has no text here
            if e.errno not in (errno.ENOENT, errno.EISDIR, errno.ENOTDIR, errno.EILSEQ):
                raise
            mode, blob = tracked.get(path, ("160000", ""))
            return b"" if mode == "160000" else git("cat-file", "blob", blob)
    scan = Scan(read(ALLOW))
    for path in tracked:
        scan.name(path)
        scan.text(path, [("%s:%d" % (masked(path), n), x) for n, x in enumerate(read(path).decode("utf-8", "replace").split("\n"), 1)])
    unsafe_files(scan, top)
    return scan


def unsafe_files(scan: Scan, top: str) -> None:
    """A secret file that git neither tracks nor ignores is one `git add .` away. An ignored .env is where it belongs."""
    for x in git("-C", top, "ls-files", "-z", "--others", "--exclude-standard").split(b"\0"):
        scan.name(x.decode("utf-8", "replace"), " (not ignored by git)")


def scan_staged() -> Scan:
    top = git("rev-parse", "--show-toplevel").decode().rstrip("\n")
    scan = Scan(git("show", ":" + ALLOW, ok=True))
    for x in git("-C", top, "diff", "--cached", "--name-only", "--diff-filter=d", "--no-renames", "-z").split(b"\0"):
        scan.name(x.decode("utf-8", "replace"))
    scan.diff(git("-C", top, "diff", "--cached", *DIFF))
    unsafe_files(scan, top)
    return scan


def at_top(state: str, name: str) -> bytes | None:
    """The file at the top of the repo in this commit, or None when it is not there."""
    text = git("show", "%s:%s" % (state, name), ok=True)
    if text is None and git("ls-tree", "--full-tree", "--name-only", state, name).strip():
        raise CannotLook("%s cannot be read" % name)
    return text


def message(scan: Scan, where: str, text: str) -> None:
    scan.text("", [("%s, line %d" % (where, n), w) for n, w in enumerate(text.split("\n"), 1) if w])


def scan_commits(tip: str, commits: bytes) -> Scan:
    """Names, added lines and messages of each of these commits. The list of harmless text is the one of the tip."""
    scan = Scan(at_top(tip, ALLOW))
    if not commits:
        return scan
    commit = ""
    for x in git("diff-tree", "--stdin", "-r", "-c", "--root", "--name-only", "--diff-filter=d", "-z", given=commits).split(b"\0"):
        if SHA.match(x):
            commit = x[:7].decode()
        elif x:
            scan.name(x.decode("utf-8", "replace"), " (%s)" % commit)
    scan.diff(git("diff-tree", "--stdin", "-r", "-c", "--root", "-p", *DIFF, given=commits))
    for entry in git("log", "--stdin", "--no-walk", "--format=%H%n%B", "-z", given=commits).split(b"\0"):
        sha, _, body = entry.partition(b"\n")
        message(scan, "message of " + sha[:7].decode(), body.decode("utf-8", "replace"))
    return scan


def scan_push(remote: str, given: bytes) -> Scan:
    total = Scan(None)
    for x in given.splitlines():
        p = x.split()
        if len(p) != 4 or not SHA.match(p[1]) or not SHA.match(p[3]):
            raise CannotLook("this is not what git gives a pre-push hook")
        tip, there = p[1].decode(), p[3].decode()
        if not tip.strip("0"):
            continue                                        # a branch is deleted
        total.text("", [("name of the branch or tag", p[2].decode("utf-8", "replace"))], count=False)
        while git("cat-file", "-t", tip).strip() == b"tag":     # a tag can hold another tag
            words = git("cat-file", "-p", tip).decode("utf-8", "replace")
            message(total, "message of the tag", words)
            tip = words.split("\n", 1)[0].split()[-1]
        if git("cat-file", "-t", tip).strip() != b"commit":
            raise CannotLook("a branch or tag of this push does not point at a commit")
        old = ["^" + there] if there.strip("0") and git("cat-file", "-t", there, ok=True) else []
        scan = scan_commits(tip, git("rev-list", tip, *old, "--not", "--remotes=" + remote))
        total.found += scan.found
        total.lines += scan.lines
    return total


def main(args: list[str]) -> int:
    if args == ["--kinds"]:
        print("\n".join(dict.fromkeys([k for k, _, _ in KINDS] + ["environment file", "session file", "key file"])))
        return 0
    if not args:
        scan = scan_tree()
    elif args[0] == "--commits" and len(args) < 4:
        base = [x for x in args[1:] if x and git("rev-parse", "--verify", "--quiet", "--end-of-options", x + "^{commit}", ok=True)][:1]
        commits = git("rev-list", "HEAD", *["^" + x for x in base], "--")
        print("cleanup-scanner: %d commit(s), %s" % (len(commits.split()), "those that %s does not have" % base[0] if base else "the whole history"))
        scan = scan_commits("HEAD", commits)
    elif args == ["--staged"]:
        scan = scan_staged()
    elif args[0] == "--push" and len(args) > 1:
        scan = scan_push(args[1], sys.stdin.buffer.read())
    else:
        raise CannotLook("unknown arguments, see the top of this file")
    found = list(dict.fromkeys(scan.found))
    if not found:
        print("cleanup-scanner: %d lines read, no key found" % scan.lines)
        return 0
    print("cleanup-scanner: %d finding(s). Take them out; a key that was real must also be replaced (SECURITY.md)." % len(found), file=sys.stderr)
    for x in found[:50]:
        print("  " + x, file=sys.stderr)
    if len(found) > 50:
        print("  and %d more" % (len(found) - 50), file=sys.stderr)
    print("  Harmless for certain? One line with the reason in %s." % ALLOW, file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:      # never the text of an unexpected error: it could hold a value
        print("cleanup-scanner: could not look: %s. That is not a pass." % (e if isinstance(e, CannotLook) else type(e).__name__), file=sys.stderr)
        sys.exit(1)
