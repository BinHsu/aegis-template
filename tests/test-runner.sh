#!/usr/bin/env bash
# bin/test must be able to tell a skip from a pass, and say so in its exit status.
#
# The runner is the only thing here that can see across suites, so it is the only place
# where "ran, found nothing to check, exited 0" can be caught. That makes its own behaviour
# worth testing against outcomes known in advance rather than against the real suites.
#
# Case 3 is the one that makes the rest worth having: the same fixtures under --strict must
# go red. If they do not, the runner cannot distinguish coverage from its absence and every
# other assertion here is decoration.

set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

fail() { echo "FAIL: $*" >&2; exit 1; }

bash -n "$REPO/bin/test" || fail "bin/test is not valid bash"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# mk_sh / mk_py <dir> <name> <exit> [skip-count] — both languages, because the marker
# contract is language-agnostic and a runner that only understood shell would silently
# ignore this repo's actual test.
mk_sh() {
  local dir="$1" name="$2" code="$3" skips="${4:-0}" i
  mkdir -p "$dir"
  {
    echo '#!/usr/bin/env bash'
    for ((i = 1; i <= skips; i++)); do
      echo "echo '## SKIP $name/case$i — fixture reason'"
    done
    echo "echo 'ok: $name'"
    echo "exit $code"
  } >"$dir/$name.sh"
}

mk_py() {
  local dir="$1" name="$2" code="$3" skips="${4:-0}" i
  mkdir -p "$dir"
  {
    echo 'import sys'
    for ((i = 1; i <= skips; i++)); do
      echo "print('## SKIP $name/case$i — fixture reason')"
    done
    echo "print('ok: $name')"
    echo "sys.exit($code)"
  } >"$dir/$name.py"
}

run() {  # run <dir> [args...] -> sets OUT and RC
  local dir="$1"; shift
  set +e
  OUT="$(TESTS_DIR="$dir" bash "$REPO/bin/test" "$@" 2>&1)"
  RC=$?
  set -e
}

# 1. Everything clean, in both languages: exit 0.
mk_sh "$TMP/clean" test_alpha 0 0
mk_py "$TMP/clean" test_beta 0 0
run "$TMP/clean"
[[ $RC -eq 0 ]] || fail "all-clean run should exit 0, got $RC ($OUT)"
grep -q 'test_alpha .*PASS' <<<"$OUT" || fail "shell suite not reported PASS: $OUT"
grep -q 'test_beta .*PASS' <<<"$OUT" || fail "python suite not run or not PASS: $OUT"
grep -q '2 suite(s): 2 clean, 0 with skips, 0 empty, 0 failed' <<<"$OUT" || fail "wrong tally: $OUT"
echo "  ok: both languages discovered and run; all clean -> exit 0"

# 2. A suite that exits 0 having declined a case is NOT a pass, and the case is named.
mk_sh "$TMP/skipping" test_alpha 0 0
mk_py "$TMP/skipping" test_vacuous 0 2
run "$TMP/skipping"
[[ $RC -eq 0 ]] || fail "default mode should tolerate a skip, got $RC"
grep -q 'test_vacuous .*SKIP(2)' <<<"$OUT" || fail "a skipping suite was reported as PASS: $OUT"
grep -q 'test_vacuous/case1' <<<"$OUT" || fail "the declined case was not named: $OUT"
grep -q '2 case(s) skipped' <<<"$OUT" || fail "skips not counted: $OUT"
echo "  ok: a suite exiting 0 with declined cases is SKIP, and the cases are named"

# 3. The discriminator.
run "$TMP/skipping" --strict
[[ $RC -ne 0 ]] || fail "--strict exited 0 with 2 declined cases — a skip is passing as coverage"
echo "  ok: --strict turns a declined case into a non-zero exit"

# 4. A real failure fails in both modes, and the suite's own output survives.
mk_sh "$TMP/failing" test_alpha 0 0
mk_py "$TMP/failing" test_delta 1 0
run "$TMP/failing"
[[ $RC -ne 0 ]] || fail "a failing suite exited 0"
grep -q 'test_delta .*FAIL' <<<"$OUT" || fail "failure not reported: $OUT"
grep -q 'ok: test_delta' <<<"$OUT" || fail "a failing suite's own output was swallowed: $OUT"
run "$TMP/failing" --strict
[[ $RC -ne 0 ]] || fail "a failing suite exited 0 under --strict"
echo "  ok: a failing suite is non-zero in both modes, with its output shown"

# 5. An empty tests directory is an error, not a pass. A scaffolded repo that deletes its
#    only suite must not inherit a green runner.
mkdir -p "$TMP/empty"
run "$TMP/empty"
[[ $RC -eq 2 ]] || fail "an empty tests dir should exit 2, got $RC ($OUT)"
echo "  ok: no suites at all is an error"

# 6. Naming suites runs only those.
run "$TMP/skipping" test_alpha
[[ $RC -eq 0 ]] || fail "selecting the clean suite should exit 0, got $RC"
grep -q 'test_vacuous' <<<"$OUT" && fail "an unselected suite ran anyway: $OUT"
grep -q '1 suite(s)' <<<"$OUT" || fail "selection did not narrow the run: $OUT"
echo "  ok: named suites run alone"

# 7. A suite that exits 0 without naming a case is not a pass: an empty file, one that only talks, a unittest file
#    without tests under an exit 0. And the skips that unittest counts itself are skips.
mkdir -p "$TMP/nothing" "$TMP/inner"
: >"$TMP/nothing/test_empty.sh"
echo 'echo "all is well, tokens checked"' >"$TMP/nothing/test_talk.sh"
printf 'import sys\nprint("Ran 0 tests in 0.000s", file=sys.stderr)\n' >"$TMP/nothing/test_none.py"
run "$TMP/nothing"
[[ $RC -eq 0 && "$(grep -c 'EMPTY' <<<"$OUT")" -eq 3 ]] || fail "empty suites not named, exit $RC: $OUT"
for one in test_empty test_talk test_none; do
  run "$TMP/nothing" --strict "$one"
  [[ $RC -ne 0 ]] || fail "--strict passed $one, which ran no case: $OUT"
done
printf 'import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    @unittest.skip("x")\n    def test_b(self): pass\nunittest.main()\n' >"$TMP/inner/test_u.py"
run "$TMP/inner"
grep -q 'SKIP(1)' <<<"$OUT" || fail "a skip inside unittest was not counted: $OUT"
run "$TMP/inner" --strict
[[ $RC -ne 0 ]] || fail "--strict passed a skip inside unittest"
echo "  ok: a suite that names no case is EMPTY, and unittest's own skips count"

# 8. The skips in pytest's summary are skips, also when nothing passed. A case with the word in its name is not one.
mkdir -p "$TMP/pytest" "$TMP/word"
echo 'echo "3 passed, 2 skipped in 0.1s"' >"$TMP/pytest/test_quiet.sh"
echo 'echo "==== 1 failed, 4 skipped, 1 warning in 0.10s ===="' >"$TMP/pytest/test_bars.sh"
echo 'echo "5 skipped in 0.01s"' >"$TMP/pytest/test_none_ran.sh"
run "$TMP/pytest"
for one in 'test_quiet .*SKIP(2)' 'test_bars .*SKIP(4)' 'test_none_ran .*SKIP(5)' '11 case(s) skipped'; do
  grep -q "$one" <<<"$OUT" || fail "pytest's skips: no '$one' in: $OUT"
done
for one in test_quiet test_bars test_none_ran; do
  run "$TMP/pytest" --strict "$one"
  [[ $RC -ne 0 ]] || fail "--strict passed $one, which skipped cases: $OUT"
done
echo 'echo "ok 2 skipped files stay as they are"; echo "3 passed, 0 skipped in 0.1s"' >"$TMP/word/test_word.sh"
run "$TMP/word" --strict
[[ $RC -eq 0 ]] || fail "a case that only has the word in its name counted as a skip: $OUT"
echo "  ok: the skips that pytest counts are skips"

# 9. Output that is not text hides neither a skip nor a pass: a zero byte, and a byte that is no UTF-8.
mkdir -p "$TMP/bytes" "$TMP/bytes-pass"
printf '%s\n' "printf '\\0\\n## SKIP a/one - x\\nok two\\n'" >"$TMP/bytes/test_zero.sh"
printf '%s\n' "printf '\\377\\nok a\\n3 passed, 2 skipped in 0.1s\\n'" >"$TMP/bytes/test_latin.sh"
printf '%s\n' "printf '\\0\\377\\n## SKIP a/\\377 - x\\n'" >"$TMP/bytes/test_both.sh"
printf '%s\n' "printf '\\0\\377\\nok a\\n'" >"$TMP/bytes-pass/test_fine.sh"
for one in test_zero test_latin test_both; do
  run "$TMP/bytes" --strict "$one"
  [[ $RC -eq 1 ]] && LC_ALL=C grep -aq 'case(s) skipped' <<<"$OUT" || fail "--strict missed the skip of $one: exit $RC, $OUT"
done
run "$TMP/bytes-pass" --strict
[[ $RC -eq 0 && "$OUT" != *illegal* ]] || fail "a pass with odd bytes was not read: exit $RC, $OUT"
echo "  ok: bytes that are no text hide nothing"

# 10. A suite with a lot to say is not EMPTY.
mkdir -p "$TMP/long"
echo 'for ((i = 0; i < 20000; i++)); do echo "ok case $i"; done' >"$TMP/long/test_long.sh"
run "$TMP/long" --strict
[[ $RC -eq 0 ]] || fail "a suite with 20000 cases did not pass: $OUT"
echo "  ok: a suite with 20000 lines passes"

echo "ok: test-runner (a skip is not a pass; --strict discriminates)"
