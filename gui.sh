#!/bin/sh
# Opens the ResLoop app. Optional: bind it to a herdr key (the app also has its own icon after install_app.sh):
#   [[keys.command]]
#   key = "prefix+alt+l"
#   type = "shell"
#   command = "sh /full/path/to/herdr-loop/gui.sh"
DIR="$(cd "$(dirname "$0")" && pwd)"
LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/herdr-loop"
mkdir -p "$LOGDIR"
if [ "$(uname)" = "Darwin" ] && [ -d "$HOME/Applications/ResLoop.app" ]; then
  open "$HOME/Applications/ResLoop.app" && exit 0
fi
VENV_PY="${HERDR_LOOP_VENV:-$HOME/.local/share/herdr-loop/venv}/bin/python"
for cand in "$VENV_PY" "$HERDR_LOOP_PYTHON" python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  [ -n "$cand" ] || continue
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    nohup "$cand" "$DIR/herdr_loop.py" app >"$LOGDIR/gui.log" 2>&1 &
    exit 0
  fi
done
msg="herdr loop: no working Python 3.9+ found (set HERDR_LOOP_PYTHON)"
command -v osascript >/dev/null 2>&1 && osascript -e 'on run argv' -e 'display notification (item 1 of argv) with title "ResLoop"' -e 'end run' "$msg"
echo "$msg" | tee "$LOGDIR/gui.log"
exit 1
