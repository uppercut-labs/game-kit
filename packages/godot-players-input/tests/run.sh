#!/usr/bin/env bash
# Runs this package's tests in Godot, in a project of their own that treats untyped code as an error.
#
#   tests/run.sh
#
# Godot comes from $GODOT, else godot on PATH, and has to be 4.5 or later: the tests listen to its errors.
# Each run of Godot may take $GODOT_SECONDS, 120 by default. One that takes longer is stopped and fails the tests.
# Godot exits 0 when a script does not even load, so a run only passes when its last line says so too.
# Exit codes: 0 every test passed, 1 one did not, 2 no fitting Godot.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
seconds=${GODOT_SECONDS:-120}
running=''
scratch=$(mktemp -d)

stop_running() {
  [ -z "$running" ] || kill -KILL -- "-$running" 2>/dev/null || true
}
trap 'stop_running; rm -rf "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Runs a command and stops it, with all it started, after so many seconds: exit code 124. macOS has no timeout command.
limited() {
  local limit=$1 status=0
  shift
  local end=$((SECONDS + limit))
  set -m # a process group of its own
  "$@" </dev/null &
  running=$!
  set +m
  while kill -0 "$running" 2>/dev/null; do
    if [ "$SECONDS" -ge "$end" ]; then
      stop_running
      wait "$running" 2>/dev/null || true
      running=''
      echo "run.sh: Godot was stopped after $limit seconds" >&2
      return 124
    fi
    sleep 0.1
  done
  wait "$running" || status=$?
  running=''
  return "$status"
}

godot=${GODOT:-godot}
command -v "$godot" >/dev/null || { echo "run.sh: no $godot here; set GODOT to the Godot program" >&2; exit 2; }
limited 30 "$godot" --headless --version >"$scratch/version.txt" 2>/dev/null || true
version=$(tail -n 1 "$scratch/version.txt")
[[ $version =~ ^4\.([0-9]+) ]] && [ "${BASH_REMATCH[1]}" -ge 5 ] \
  || { echo "run.sh: needs Godot 4.5 or later, and $godot is ${version:-silent}" >&2; exit 2; }
echo "Godot $version"

mkdir -p "$scratch/project/addons" "$scratch/home"
cp "$here"/*.gd "$here/project.godot" "$scratch/project/"
cp -R "$here"/../uppercut_* "$scratch/project/addons/"
# Its user:// folder, editor settings and caches stay in the scratch folder.
export HOME="$scratch/home" XDG_DATA_HOME="$scratch/home" XDG_CONFIG_HOME="$scratch/home" XDG_CACHE_HOME="$scratch/home"

# The import makes the class names known.
limited "$seconds" "$godot" --headless --path "$scratch/project" --import >"$scratch/import.txt" 2>&1 \
  || { cat "$scratch/import.txt" >&2; exit 1; }
# It also writes a .uid file for each script that came without one, and every computer would make up another.
if ! diff -r -x .DS_Store "$here/../uppercut_players" "$scratch/project/addons/uppercut_players"; then
  echo "run.sh: an import changes the addon, so it is not complete" >&2
  exit 1
fi

status=0
limited "$seconds" "$godot" --headless --path "$scratch/project" --script res://run_tests.gd >"$scratch/output.txt" 2>&1 || status=$?
cat "$scratch/output.txt"
if [ "$status" -ne 0 ] || ! grep -q '^ALL_TESTS_PASSED [1-9]' "$scratch/output.txt"; then
  echo "run.sh: failed (Godot exited $status)" >&2
  exit 1
fi
