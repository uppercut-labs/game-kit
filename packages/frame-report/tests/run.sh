#!/usr/bin/env bash
# Runs the shared cases through each language's reader.
#
#   tests/run.sh                    every language
#   tests/run.sh python rust        only these
#
# A language whose tool is missing fails. Name the ones you have to leave it out on purpose.
# Tools: uv, node 22.18 or later with npx, cargo, godot 4.4 or later (or GODOT=/path/to/it), swiftc or docker, kotlinc.
# Godot is stopped after GODOT_SECONDS (120 unless given) in each of its two runs.
# Exit codes: 0 every reader named agrees, 1 one does not, 2 wrong use.
# shellcheck disable=SC2329 # each run_ function is called by its language's name at the end
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
command -v uvx >/dev/null || { echo "run.sh: needs uv to judge the answers" >&2; exit 2; }
scratch=$(mktemp -d)
running=''
trap 'stop_running; rm -rf "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

need() { command -v "$1" >/dev/null || { echo "  no $1 here" >&2; return 1; }; }
cases() { uvx -q --python 3.12 --with jsonschema python tests/shared_cases.py "$@"; }

run_python() {
  need uvx || return 1
  uvx -q --python 3.9 --with pytest pytest -q -p no:cacheprovider python/tests >&2 || return 1
  uvx -q --python 3.9 python tests/run_cases.py
}

run_typescript() {
  need node && need npx || return 1
  npx -y -p typescript@5.9.3 tsc --noEmit --strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes \
    --target es2022 --module esnext --lib es2022 typescript/frame-report.ts >&2 || return 1
  node --disable-warning=ExperimentalWarning tests/run-cases.ts
}

run_rust() {
  need cargo || return 1
  # In a copy, because Cargo writes a lock file beside the manifest.
  cp -R rust "$scratch/rust"
  cargo run -q --manifest-path "$scratch/rust/Cargo.toml" --example cases
}

stop_running() {
  [ -z "$running" ] || kill -KILL -- "-$running" 2>/dev/null || true
}

# Runs a command with nothing on standard input, and stops it with all it started after so many seconds. macOS has no
# timeout command. Exit code: the command's own, or 124 when it was stopped.
limited() {
  local seconds=$1 status=0
  shift
  local end=$((SECONDS + seconds))
  set -m # a process group of its own
  "$@" </dev/null &
  running=$!
  set +m
  while kill -0 "$running" 2>/dev/null; do
    if [ "$SECONDS" -ge "$end" ]; then
      stop_running
      wait "$running" 2>/dev/null || true
      running=''
      return 124
    fi
    sleep 0.2
  done
  wait "$running" || status=$?
  running=''
  return "$status"
}

find_godot() {
  local app=/Applications/Godot.app/Contents/MacOS/Godot
  if [ -n "${GODOT:-}" ]; then
    command -v "$GODOT" || { echo "  GODOT is $GODOT, which is not a program" >&2; return 1; }
  else
    command -v godot || { [ -x "$app" ] && echo "$app"; } || { echo "  no godot here" >&2; return 1; }
  fi
}

# Why a run of Godot is no answer: its exit code, or the limit, and the end of what it printed.
godot_failed() { # what, exit code, seconds, file with the output
  case $2 in
    124) echo "  Godot did not finish $1 in $3 seconds and was stopped. It printed:" >&2 ;;
    *) echo "  Godot ended $1 with exit code $2. It printed:" >&2 ;;
  esac
  tail -n 15 "$4" | sed 's/^/    /' >&2
}

run_gdscript() {
  local godot version status=0 seconds=${GODOT_SECONDS:-120}
  godot=$(find_godot) || return 1
  version=$(limited 20 "$godot" --version 2>/dev/null) || { echo "  $godot does not say its version" >&2; return 1; }
  echo "  $godot, version $version" >&2
  mkdir -p "$scratch/godot"
  cp gdscript/frame_report.gd tests/run_cases.gd tests/project.godot "$scratch/godot/"
  # Godot reads the cases from a file, since it has no plain stdin loop.
  cp "$scratch/cases.txt" "$scratch/godot/"
  # The import is what makes class_name known. An editor that did that and then stays open is no reason to fail the reader.
  limited "$seconds" "$godot" --headless --path "$scratch/godot" --import >"$scratch/import.txt" 2>&1 || status=$?
  if [ "$status" -ne 0 ]; then
    godot_failed "the import" "$status" "$seconds" "$scratch/import.txt"
    [ "$status" -eq 124 ] && grep -qs FrameReport "$scratch/godot/.godot/global_script_class_cache.cfg" || return 1
    echo "  It had written its list of classes, so the cases are tried all the same" >&2
    status=0
  fi
  limited "$seconds" "$godot" --headless --path "$scratch/godot" --script res://run_cases.gd >"$scratch/answers.txt" 2>"$scratch/errors.txt" || status=$?
  if [ "$status" -ne 0 ]; then
    godot_failed "the cases" "$status" "$seconds" "$scratch/errors.txt"
    return 1
  fi
  cat "$scratch/answers.txt"
}

run_swift() {
  mkdir -p "$scratch/swift"
  # swiftc runs top-level code only from a file called main.swift.
  cp swift/FrameReport.swift "$scratch/swift/"
  cp tests/run_cases.swift "$scratch/swift/main.swift"
  local build='swiftc -swift-version 6 -warnings-as-errors FrameReport.swift main.swift -o cases'
  if command -v swiftc >/dev/null; then
    (cd "$scratch/swift" && $build >&2 && ./cases)
  else
    need docker && docker run --rm -i -v "$scratch/swift":/p -w /p swift:6.3 bash -c "$build >&2 && ./cases"
  fi
}

run_kotlin() {
  need kotlinc && need kotlin || return 1
  kotlinc -Werror kotlin/FrameReport.kt tests/RunCases.kt -d "$scratch/kotlin" >&2 || return 1
  kotlin -cp "$scratch/kotlin" framereport.RunCasesKt
}

[ $# -gt 0 ] || set -- python typescript rust gdscript swift kotlin
for language in "$@"; do
  declare -F "run_$language" >/dev/null || { echo "run.sh: no reader for $language" >&2; exit 2; }
done

cases lines >"$scratch/cases.txt"
failed=0
for language in "$@"; do
  echo "$language"
  if "run_$language" <"$scratch/cases.txt" >"$scratch/$language.txt"; then
    cases check "$scratch/$language.txt" || failed=1
  else
    echo "  FAIL the reader did not run"
    failed=1
  fi
done
exit "$failed"
