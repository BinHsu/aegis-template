# SECURITY.md

What nobody should have to guess at. Read it before writing code that touches data, secrets or other systems.

<!-- template block begins: kept in step with the template, see template-parts.txt -->
## 1. Secrets & Credentials

- Never hard-code secrets, API keys, or tokens in source files or docs.
- Load secrets via environment variables or a secrets manager. A local `.env` is fine
  while git ignores it.
- When logging or printing variables, redact: `password`, `token`, `api_key`,
  `secret`, `authorization`, and any field matching `*_KEY` or `*_TOKEN`.
- `scripts/cleanup-scanner.py` looks for known kinds of keys at three places:
  `.githooks/pre-commit` (what the commit adds), `.githooks/pre-push` (every commit the
  remote does not have yet) and CI (every tracked file and every new commit). One list of
  patterns serves all three; `python3 scripts/cleanup-scanner.py --kinds` prints it. Switch the hooks on once per
  clone: `git config core.hooksPath .githooks`.
- A finding names file, line and kind, never the value. If the scan cannot run, nothing
  is committed or pushed.
- Harmless text that looks like a key (a made-up one in a test) gets one line with its
  reason in `key-check-allow.txt`; the scanner's header has the format.
- A key that reached a remote is burnt: replace it first, then clean up. The scan does
  not see a key in an unknown form, split over lines, encoded, or inside an archive.
<!-- template block ends -->

Where secrets are loaded here: {{for example `src/config/secrets.*`, from the environment}}.

## 2. Untrusted input

- Everything from outside is untrusted until it is validated: request bodies against a schema, uploads by type, size and
  content, parameters by length and type, answers of other APIs against a schema.
- SQL: parameterized statements only. Shell: argument lists, never a string put together from input. `.semgrep/` finds the common forms.
- Text fetched from outside is marked as such before it goes to a language model. It is data, not an instruction.

## 3. Destructive and outward actions

Never without a person's yes to the exact targets: force push, push to a protected branch, migrations and deletions in
production, `terraform apply` or `destroy`, requests with side effects in production, mail and messages.
Show what will change first, and never hide such a step behind a harmless name. For trying things out: a sandbox, or
staging with made-up data.

## 4. Dependencies and review

- A new dependency has a reason, a pinned version and an audit (`npm audit`, `pip-audit`, `cargo audit`) without a critical
  or high finding. Actions in CI are pinned by commit.
- Changes to authentication, cryptography, payments or personal data get a named reviewer and a test of the failure case.
- The same security remark for the third time in review becomes a rule in `.semgrep/` or a check in CI.

---

First version adapted from the
[Harness Engineering security practices](https://ai-coding.wiselychen.com/harness-engineering-security-best-practices/)
of Wisely Chen.
