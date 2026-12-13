#!/bin/sh
# Opens the herdr loop panel. Use this as the command of a herdr popup:
#   command = "sh /full/path/to/herdr-loop/panel.sh"
# It finds a working Python 3.9+ even when the popup's PATH is minimal, and if anything
# fails it keeps the popup open so you can read the error (also saved to panel.log).
DIR="$(cd "$(dirname "$0")" && pwd)"
LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/herdr-loop"
mkdir -p "$LOGDIR"
PY=""
for cand in "$HERDR_LOOP_PYTHON" python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  [ -n "$cand" ] || continue
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    PY="$cand"
    break
  fi
done
if [ -z "$PY" ]; then
  echo "herdr loop: no working Python 3.9+ found. Set HERDR_LOOP_PYTHON to its full path." | tee "$LOGDIR/panel.log"
  status=1
else
  "$PY" "$DIR/herdr_loop.py" panel "$@" 2>"$LOGDIR/panel.stderr"
  status=$?
  if [ -s "$LOGDIR/panel.stderr" ]; then cat "$LOGDIR/panel.stderr"; fi
fi
if [ "$status" -ne 0 ]; then
  printf "\n(the panel exited with status %s; details in %s) Press Enter to close. " "$status" "$LOGDIR"
  read _
fi
