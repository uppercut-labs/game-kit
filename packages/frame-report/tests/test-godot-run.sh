#!/usr/bin/env bash
# Checks that tests/run.sh ends by itself and says why, whatever Godot does. The Godots here are small stand-ins.
# Exit codes: 0 every check passed, 1 one did not.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
failed=0

# A Godot that says its version, and otherwise does what the lines on standard input say. $1 is the word after --path.
stand_in() {
  {
    echo '#!/bin/sh'
    # shellcheck disable=SC2016 # the stand-in's own arguments
    echo '[ "$1" != --version ] || { echo 4.9.stand-in; exit 0; }'
    # shellcheck disable=SC2016
    echo 'project=$3 step=$4'
    cat
  } >"$folder/godot"
  chmod +x "$folder/godot"
}

expect() { # what, exit code, a text that must be in the output
  local status=0 began=$SECONDS
  GODOT="$folder/godot" GODOT_SECONDS=2 bash "$here/run.sh" gdscript >"$folder/output" 2>&1 || status=$?
  if [ "$status" -eq "$2" ] && grep -qF -- "$3" "$folder/output" && [ $((SECONDS - began)) -lt 25 ]; then
    echo "ok    $1"
  else
    echo "FAIL  $1: exit code $status after $((SECONDS - began)) seconds"
    sed 's/^/      /' "$folder/output"
    failed=1
  fi
}

stand_in <<EOF
while sleep 0.1; do echo beat >>"$folder/child"; done &
echo Loading the editor
wait
EOF
expect "an import that never ends is stopped" 1 "Godot did not finish the import in 2 seconds and was stopped"
expect "and the output says what Godot printed" 1 "Loading the editor"
expect "and which Godot it was" 1 "$folder/godot, version 4.9.stand-in"
beats=$(wc -l <"$folder/child")
sleep 1
if [ "$beats" -eq 0 ] || [ "$(wc -l <"$folder/child")" -ne "$beats" ]; then
  echo "FAIL  what Godot started is stopped with it"
  failed=1
else
  echo "ok    what Godot started is stopped with it"
fi

stand_in <<'EOF'
[ "$step" = --import ] || { cat; echo "SCRIPT ERROR: broken" >&2; exec sleep 300; }
EOF
expect "cases that never end are stopped, and nothing waits for standard input" 1 "Godot did not finish the cases in 2 seconds and was stopped"
expect "and the output says what was wrong" 1 "SCRIPT ERROR: broken"

stand_in <<'EOF'
echo "no such option" >&2
exit 3
EOF
expect "a Godot that fails is said to have failed" 1 "Godot ended the import with exit code 3"

stand_in <<'EOF'
if [ "$step" = --import ]; then
  mkdir "$project/.godot"
  echo '"class": &"FrameReport"' >"$project/.godot/global_script_class_cache.cfg"
  exec sleep 300
fi
echo '{"error": "stand-in"}'
EOF
expect "an editor that did its work and stays open does not stop the cases" 1 "1 answers to 22 cases"

chmod -x "$folder/godot"
expect "a Godot that is not a program is named" 1 "GODOT is $folder/godot, which is not a program"

exit "$failed"
