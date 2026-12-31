# aegis-template

A GitHub template for a new repository that people and coding agents work in together. It brings four things:

1. **Known kinds of keys are stopped** at the commit and at the push, and CI looks again. One list of patterns for all three.
2. **Every dot file is ignored** until you allow it, so the next tool's credential file is not one `git add .` away.
3. **One rule file for all agents**, `AGENTS.md`, and a check that it reaches them.
4. **A test run that does not pass by doing nothing.** In CI a skip that a suite reports is a failure, and so is a suite that
   names no case. [Tests](#tests) says which reports are read.

Needs git, Python 3.9 or newer and bash. No other dependency on your machine; CI installs semgrep.

## Start a repository

```bash
gh repo create <you>/<name> --private --clone --template BinHsu/aegis-template
cd <name>
git config core.hooksPath .githooks       # git does not take hooks from a clone by itself: once in every clone
```

Without `gh`: the button "Use this template" on GitHub, then clone.

See the key check refuse once, with a made-up key:

```bash
printf 'k = "ghp_%s"\n' "$(printf 'A%.0s' $(seq 36))" > planted.txt
git add planted.txt && git commit -m planted     # refused: planted.txt:1: GitHub token
git rm -qf planted.txt                           # takes the planted file away
```

Then make it yours:

- Fill the `{{...}}` places: `grep -rn '{{' AGENTS.md SECURITY.md`
- Replace this README.
- `.semgrep/injection.yml`: keep the rules for your languages; delete the others together with their examples in
  `tests/test_semgrep_rules.py`.
- `.github/workflows/checks.yml`: add the linter and the dependency audit of your language.
- A new dot file you do want in git: one `!` line in `.gitignore`.

## What is in it

| File | What it does |
|---|---|
| `scripts/cleanup-scanner.py` | The key check. `--kinds` prints what it knows. |
| `.githooks/pre-commit`, `.githooks/pre-push` | Run it over what a commit adds, and over every commit the remote does not have yet. |
| `.github/workflows/key-check.yml` | Runs it on every push and pull request: every tracked file, every new commit and its message. |
| `.github/workflows/checks.yml` | semgrep, `bin/check`, `bin/test --strict`. Yours to extend. |
| `.semgrep/injection.yml` | Finds common forms of SQL and shell commands built from strings in the call itself (Python, JavaScript, TypeScript). Not every form. |
| `AGENTS.md`, `CLAUDE.md`, `.claude/settings.json` | Rules for agents; the import and the permission lists for Claude Code. |
| `SECURITY.md` | Secrets, untrusted input, destructive actions, dependencies. |
| `bin/check` | `AGENTS.md` is small enough for Codex to read whole, and `CLAUDE.md` imports it. |
| `bin/test`, `tests/` | Runs `tests/test*.sh` and `tests/test*.py`, lists the skips they report and every suite that names no case. |
| `template-parts.txt`, `template-version.txt` | What stays in step with this template, see below. |

## The key check

A finding looks like `src/a.py:12: GitHub token`: file, line and kind, never the value. If the scan cannot run, nothing is
committed or pushed. Text that is harmless for certain, such as a made-up key in a test, gets one line in
`key-check-allow.txt` at the top of the repo. Its third part is exactly the text that the pattern matches.

```
GitHub token | tests/* | <the matched text> | made up for a test
```

It looks for:

- **Keys and tokens** of Anthropic, OpenAI and others that start with `sk-`, AWS, GitHub, Google, Slack and Telegram, Bearer
  tokens, webhooks of Lark and Slack, private key blocks.
- **Files** that hold secrets by their name: environment files, session files, private SSH keys, `.netrc` and the like.
- **Passwords and secrets** that stand in a file with their name.

It finds known forms, not every form; the exact patterns are in `scripts/cleanup-scanner.py`. Not found: another kind of key,
many passwords, and anything split or encoded. CI does not read the names of branches and the messages of tags.

A hook can be skipped, so CI looks again. A key that has left must be replaced.

Your own kind of key: one line in `KINDS` in the scanner, one example in `tests/test_cleanup_scanner.py`,
and a `differs:` line for the scanner (see below).

## Tests

```bash
bin/test             # everything; reported skips are listed
bin/test --strict    # a reported skip or an empty suite is a failure (this is what CI runs; needs semgrep)
bin/check
```

A suite prints `ok <case>` for each case that passed (the summary lines of unittest and pytest count too). One that cannot
run a case prints `## SKIP <suite>/<case> — <reason>` and may still exit 0. The skips in the summary of unittest and pytest
are counted, without the names of the cases. A skip told in any other form is not seen.

## Keeping a grown repo in step

`template-parts.txt` names the five files a repo made from here keeps the same, and their version. `template-version.txt` in
your repo says at which version it stands. To follow, compare the two versions now and then and copy the parts. A part you
changed on purpose gets a line with the reason:

```
aegis-template 1
differs: .githooks/pre-push | also runs our release check
```

What is found good in one repo goes into the template first, with a higher version, and from there to the others.
