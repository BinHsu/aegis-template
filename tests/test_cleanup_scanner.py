#!/usr/bin/env python3
"""Tests of scripts/cleanup-scanner.py and of the two git hooks, with real commits and pushes in scratch repositories.

Every key here is made up and put together at run time, so this file passes the scan it tests. SCANNER names another copy
to test. Each kind is also taken out of a copy once, which must then miss its example: a pattern nobody needs shows."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
SCANNER = pathlib.Path(os.environ.get("SCANNER") or REPO / "scripts/cleanup-scanner.py").resolve()


def made_up(n, alphabet="aB3dE6gH9jK2mN5pQ8sT1vW4"):
    return (alphabet * n)[:n]


EXAMPLES = [  # kind, line, the value that must not be shown
    ("Anthropic key", "x=%s", "sk" + "-ant-api03-" + made_up(95)),
    ("sk- key", "x=%s", "sk" + "-" + made_up(48)),
    ("Bearer token", "Authorization: Bearer" + " %s", made_up(20) + ".abcdef"),
    ("AWS access key", "id %s", "AK" + "IA" + made_up(16, "Q7RZ2KLM")),
    ("AWS secret key", "aws_secret_access" + "_key = %s", made_up(38) + "/+"),
    ("GitHub token", "x %s", "gh" + "p_" + made_up(36)),
    ("GitHub fine-grained token", "x %s", "github" + "_pat_" + made_up(22) + "_" + made_up(59)),
    ("Telegram bot token", "https://api.telegram.org/bot%s/getMe", "7123456789" + ":AA" + made_up(33)),
    ("Lark webhook", "https://open.larksuite.com/open-apis/bot/v2" + "/hook/%s", "0a1b2c3d-1111-2222-3333-444455556666"),
    ("Slack webhook", "https://hooks.slack" + ".com/services/%s", "T0AAAA111/B0BBBB222/" + made_up(24)),
    ("Slack token", "x %s", "xo" + "xb-1234567890-" + made_up(24)),
    ("Google API key", "x %s", "AI" + "za" + made_up(35)),
    ("private key block", "%s", "-----BEGIN OPENSSH " + "PRIVATE KEY-----"),
    ("password or secret", "pass" + "word = \"%s\"", "hunter2!Correct"),
    ("password or secret", "to" + "ken: '%s'", "abcdefghijklmnopqrst"),
    ("password or secret", "export DB_PASS" + "WORD=%s", "hunter2-Correct-9"),
    ("password or secret", "pass" + 'word = "%s$zz"', "abcdef1234567890ABCD"),
    ("password or secret", "to" + 'ken = "%s and more"', "abcdef1234567890ABCD"),
    ("GitHub token", 'x = "a\\n%s"', "gh" + "p_" + made_up(36)),
    ("AWS access key", 'x = "a\\n%s"', "AK" + "IA" + made_up(16, "Q7RZ2KLM")),
    ("AWS access key", "x%s_1", "AK" + "IA" + made_up(16, "Q7RZ2KLM")),
    ("password or secret", "to" + 'ken:\n  "%s"', "abcdef1234567890ABCD"),
    ("sk- key", "x%s", "sk" + "-" + made_up(48)),
    ("sk- key", "https://x.example/?a=1%%20%s", "sk" + "-" + made_up(30)),
]
KEY = "gh" + "p_" + made_up(36)
HARMLESS = ["risk-assessment-and-other-long-words", "ask-needs-a-number-not-a-question", "the Bearer of this letter", "at 12:30:45 of 2026-01-31",
            'password = "${DB_PASSWORD_1}"', "API_TOKEN=$(vault read item1/password)", "token = os.environ['TOKEN_1']", "commit " + made_up(40, "0123456789abcdef"),
            "data:image/png;base64," + made_up(60) + "AK" + "IA" + made_up(16, "Q7RZ2KLM") + made_up(60)]


class Scanner(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.t)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.t), GIT_CONFIG_GLOBAL="/dev/null", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        self.w = self.t / "w"
        self.run_(["git", "init", "-q", "--bare", str(self.t / "hub")], cwd=self.t)
        self.run_(["git", "init", "-q", "-b", "main", str(self.w)], cwd=self.t)
        self.run_(["git", "remote", "add", "origin", str(self.t / "hub")])
        self.scanner = self.w / "scripts/cleanup-scanner.py"
        self.write({".gitignore": ".env\n"})
        shutil.copytree(REPO / ".githooks", self.w / ".githooks")
        self.scanner.parent.mkdir()
        shutil.copy(SCANNER, self.scanner)
        self.run_(["git", "config", "core.hooksPath", ".githooks"])
        self.commit(True)
        self.push(True)

    def run_(self, cmd, cwd=None, want=0):
        r = subprocess.run(cmd, cwd=str(cwd or self.w), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if want is not None:
            self.assertEqual(r.returncode, want, r.stdout)
        return r

    def write(self, files):
        for name, text in files.items():
            p = self.w / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

    def said(self, cmd, goes, words):
        r = self.run_(cmd, want=None)
        self.assertEqual(r.returncode == 0, goes, r.stdout)
        for x in words:
            self.assertIn(x, r.stdout)
        return r.stdout

    def commit(self, goes, *words, message="m", files=None, skip=False):
        self.write(files or {})
        self.run_(["git", "add", "-A", "-f"])
        return self.said(["git", "commit", "-q", "--allow-empty", "-m", message, *(["--no-verify"] if skip else [])], goes, words)

    def push(self, goes, *words, ref="main"):
        return self.said(["git", "push", "origin", ref], goes, words)

    def tree(self, goes, *words):
        return self.said([sys.executable, str(self.scanner)], goes, words)

    def back(self):
        self.run_(["git", "reset", "-q", "--hard", "origin/main"])

    def test_each_kind_at_commit_push_and_in_the_tree_without_its_value(self):
        files = {"docs/a %d.md" % n: "one\n%s\nthree\n" % (line % value) for n, (_, line, value) in enumerate(EXAMPLES)}
        total = "%d finding(s)" % len(EXAMPLES)
        commit = self.commit(False, total, "Not committed", files=files)
        self.commit(True, skip=True)
        push = self.push(False, total, "Not pushed")
        tree = self.tree(False, total)
        for n, (kind, _, value) in enumerate(EXAMPLES):
            with self.subTest(kind=kind, n=n):
                self.assertIn("docs/a %d.md:2: %s\n" % (n, kind), commit)
                self.assertRegex(push, r"docs/a %d\.md:2 \([0-9a-f]{7}\): %s\n" % (n, kind))
                self.assertIn("docs/a %d.md:2: %s\n" % (n, kind), tree)
                self.assertNotIn(value[-12:], commit + push + tree)

    def test_without_its_pattern_each_kind_is_missed(self):
        source = self.scanner.read_text()
        for kind in dict.fromkeys(k for k, _, _ in EXAMPLES):
            with self.subTest(kind=kind):
                cut = source.replace("\n]]\n", "\n] if kind != %r]\n" % kind, 1)
                self.assertNotEqual(cut, source)
                self.write({"f%d" % n: line % value for n, (k, line, value) in enumerate(EXAMPLES) if k == kind})
                self.run_(["git", "add", "-A"])
                self.scanner.write_text(cut)
                r = self.run_([sys.executable, str(self.scanner), "--staged"], want=None)
                self.assertNotIn(": " + kind, r.stdout)
                self.assertNotIn("could not look", r.stdout)
                self.scanner.write_text(source)
                self.assertIn(": " + kind, self.run_([sys.executable, str(self.scanner), "--staged"], want=1).stdout)
                self.back()

    def test_passwords_that_are_missed(self):
        """A limit, not a wish: this says what the pattern does today."""
        name = "pass" + "word"
        missed = ['%s = "Xy9%sk2Lm8!pQ4rT"' % (name, x) for x in "$(){}<>\\ "]
        missed += ['%s = "hunter2"' % name, '%s = "correct-horse-battery"' % name, name + ": hunter2-Correct-9", name + "=hunter2-Correct-9",
                   "SECRET" + "_KEY = 'Xy9k2Lm8pQ4rT7'", "client_secret" + '_key: "Xy9k2Lm8pQ4rT7"', "PASS" + "PHRASE=hunter2-Correct-9"]
        for line in missed:
            with self.subTest(line=line):
                self.commit(True, files={"a.py": line + "\n"})
        for line in ('%s = "Xy9k2Lm8!pQ4rT"' % name, '%s = "%s"' % (name, "abcd" * 4), "SECRET" + "_KEY=hunter2-Correct-9"):
            self.commit(False, "a.py:1: password or secret", files={"a.py": line + "\n"})
            self.back()

    def test_harmless_text_is_what_the_pattern_matches(self):
        text = "pass" + 'word = "hunter2!Correct'
        rule = "password or secret | a.py | %s | made up for a test\n"
        self.commit(False, "a.py:1", files={"a.py": "db_" + text + '"\n', "key-check-allow.txt": rule % (text + '"')})
        self.back()
        self.commit(True, files={"a.py": "db_" + text + '"\n', "key-check-allow.txt": rule % text})

    def test_file_names_and_an_ignored_env(self):
        for name, kind in ((".env", "environment file"), ("x/.env.production", "environment file"), ("prod.env", "environment file"),
                           ("bot.session", "session file"), ("id_ed25519", "key file"), (".aws/credentials", "key file"), (".ssh/config", "key file")):
            with self.subTest(name=name):
                self.commit(False, "%s: %s" % (name, kind), files={name: "x"})
                self.commit(True, skip=True)
                self.push(False, name)
                self.tree(False, name)
                self.back()
        self.commit(True, files={".env.example": "A=\n", "session.py": "", "f.txt": "\n".join(HARMLESS)})
        self.push(True, "no key found")
        self.write({".env": "PASS" + "WORD=hunter2-Correct-9\n"})           # ignored: this is where a secret belongs
        self.tree(True, "no key found")
        self.write({"prod.env": "x"})
        self.tree(False, "prod.env (not ignored by git): environment file")

    def test_only_what_is_new_and_all_of_it(self):
        self.commit(True, files={"old": KEY + "\n"}, skip=True)
        self.run_(["git", "push", "-q", "--no-verify", "origin", "main"])
        self.commit(True, files={"old": KEY + "\nmore\n"})
        self.push(True, "2 lines read")                                     # the line, and the message of the commit
        self.commit(True, files={"new": KEY}, skip=True)
        self.commit(True, files={"new": "taken out"})
        self.push(False, "new:1 (")
        self.back()
        self.commit(True, message="with " + KEY)
        self.push(False, "message of ", "GitHub token")
        self.back()
        self.run_(["git", "tag", "-a", "v1", "-m", KEY])
        self.push(False, "message of the tag", ref="v1")
        self.push(False, "message of the tag", ref="v1:refs/heads/side")
        self.run_(["git", "push", "-q", "--no-verify", "origin", "main:gone"])
        self.push(True, ref=":gone")

    def test_a_tracked_file_that_cannot_be_opened_by_its_name_is_read(self):
        """A name that is not UTF-8, put into git without the disk, because macOS refuses such a file; and one only git has."""
        key, link = self.t / "key", self.run_(["git", "rev-parse", "HEAD"]).stdout.strip()
        key.write_text(KEY + "\n")
        blob = self.run_(["git", "hash-object", "-w", str(key)]).stdout.strip()
        for name in (b"a\xff.txt", b"gone/b.txt"):
            with self.subTest(name=name):
                self.run_(["git", "update-index", "--add", "--cacheinfo", b"100644,%s,%s" % (blob.encode(), name)])
                self.assertNotIn(KEY, self.tree(False, ":1: GitHub token"))
            self.run_(["git", "reset", "-q", "--hard"])
        self.run_(["git", "update-index", "--add", "--cacheinfo", "160000,%s,module" % link])    # a submodule has no text here
        self.tree(True)
        try:
            with open(os.fsencode(self.w) + b"/c\xff.txt", "w") as f:
                f.write(KEY)
        except OSError:
            return                                          # macOS
        self.run_(["git", "add", "-A"])
        self.tree(False, ":1: GitHub token")

    def test_many_blank_lines_take_no_time(self):
        self.write({"blank": "\n" * 60000 + "x\n"})
        self.run_(["git", "add", "-f", "blank"])
        r = subprocess.run([sys.executable, str(self.scanner)], cwd=str(self.w), env=self.env, stdout=subprocess.PIPE, text=True, timeout=20)
        self.assertIn("no key found", r.stdout)             # far below a second; a pattern that runs over the lines takes a minute

    def test_a_key_as_a_name_is_found_and_not_shown(self):
        files = {"d/%s/a.txt" % KEY: "x", "notes-%s.txt" % KEY: "k: " + KEY}
        told = self.commit(False, "name of d/***/a.txt: GitHub token", "notes-***.txt:1: GitHub token", files=files)
        self.commit(True, skip=True)
        told += self.push(False, "name of d/***/a.txt (") + self.tree(False, "name of notes-***.txt: GitHub token")
        self.assertNotIn(KEY, told)
        self.back()
        self.push(False, "name of the branch or tag: GitHub token", ref="main:refs/heads/" + KEY)

    def test_tags_and_a_replaced_commit(self):
        self.run_(["git", "tag", "-a", "inner", "-m", KEY])
        self.run_(["git", "tag", "-a", "outer", "-m", "fine", "inner"])
        self.push(False, "message of the tag", ref="outer")
        self.run_(["git", "tag", "file", "HEAD:.gitignore"])
        self.push(False, "does not point at a commit", ref="file")
        self.commit(True, files={"b": KEY}, skip=True)
        good = self.run_(["git", "commit-tree", "HEAD^^{tree}", "-p", "HEAD^", "-m", "good"]).stdout.strip()
        self.run_(["git", "replace", "HEAD", good])
        self.push(False, "b:1 (")

    def test_utf_16_a_link_and_a_folder_below(self):
        for code in ("utf-16-le", "utf-16-be"):
            (self.w / "w.txt").write_bytes(("one\nx " + KEY + "\n").encode(code))
            self.commit(False, "w.txt:2: GitHub token")
            self.back()
        os.symlink(KEY, self.w / "link")
        self.commit(False, "link:1: GitHub token")
        self.commit(True, skip=True)
        self.tree(False, "link:1: GitHub token")
        self.back()
        self.run_(["git", "config", "diff.relative", "true"])
        self.write({"b": KEY})
        self.run_(["git", "add", "-A"])
        r = self.run_([sys.executable, str(self.scanner), "--staged"], cwd=self.w / "scripts", want=1)
        self.assertIn("b:1: GitHub token", r.stdout)

    def test_ci_reads_the_new_commits_and_not_only_the_end(self):
        def ci(goes, *bases):
            return self.said([sys.executable, str(self.scanner), "--commits", *bases], goes, [])
        before = self.run_(["git", "rev-parse", "HEAD"]).stdout.strip()
        self.commit(True, files={"a": KEY}, skip=True)
        self.commit(True, files={"a": "taken out"})
        self.tree(True)                                                     # the end state is clean
        self.assertIn("a:1 (", ci(False, before))
        self.assertIn("a:1 (", ci(False, "0" * 40, "origin/main"))         # a new branch
        self.assertIn("the whole history", ci(False, "0" * 40, ""))
        self.assertIn("0 commit(s)", ci(True, "HEAD"))
        self.run_(["git", "reset", "-q", "--hard", before])
        self.commit(True, message="with " + KEY)
        self.assertIn("message of ", ci(False, before))
        self.assertIn("could not look", self.said([sys.executable, str(self.scanner), "--commits", "a", "b", "c"], False, []))

    def test_a_key_in_the_message_of_a_tag_is_seen_at_the_push_only(self):
        self.run_(["git", "tag", "-a", "v1", "-m", "with " + KEY])
        self.said(["git", "push", "-q", "origin", "v1"], False, ["message of the tag"])
        self.said([sys.executable, str(self.scanner), "--commits", "", ""], True, [])

    def test_a_key_that_comes_in_with_a_merge(self):
        self.run_(["git", "checkout", "-q", "-b", "side"])
        self.commit(True, files={"a": "side\n"})
        self.run_(["git", "checkout", "-q", "main"])
        self.commit(True, files={"a": "main\n"})
        self.run_(["git", "merge", "side"], want=1)
        self.commit(True, files={"a": "main\nside\n%s\n" % KEY}, skip=True)
        self.push(False, "a:3 (")

    def test_list_of_harmless_text(self):
        line = "GitHub token | tests/* | %s | made up for a test\n" % KEY
        self.commit(True, files={"key-check-allow.txt": line, "tests/a": KEY})
        self.push(True)
        self.tree(True)
        self.commit(False, "b:1: GitHub token", files={"b": KEY})
        self.back()
        self.commit(False, "tests/a:1", files={"tests/a": KEY + "0"})
        self.back()
        for bad in (line.replace(" | made up for a test", ""), line.replace("GitHub token", "Some kind"), line.replace("made up for a test", "x")):
            self.commit(False, "key-check-allow.txt line 1 is not", files={"key-check-allow.txt": bad})

    def test_it_never_passes_without_looking(self):
        self.commit(True, files={"f": "x"})
        source = self.scanner.read_text()
        for bad in (source.replace("def main(args: list[str]) -> int:", "def main(args):\n    raise KeyError(%r)" % KEY, 1),
                    source.replace('["git", ', '["no-such-git", ', 1), "syntax error("):
            self.assertNotEqual(bad, source)
            self.scanner.write_text(bad)
            self.assertNotIn(KEY, self.push(False, "Not pushed"))
            self.tree(False)
        self.scanner.unlink()
        self.push(False, "Not pushed")
        self.said(["git", "commit", "-q", "--allow-empty", "-m", "m"], False, ["Not committed"])
        self.scanner.write_text(source)
        self.push(True)
        empty = self.t / "empty"
        self.run_(["git", "init", "-q", str(empty)])
        self.run_([sys.executable, str(self.scanner)], cwd=empty, want=1)


if __name__ == "__main__":
    unittest.main()
