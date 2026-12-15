#!/bin/sh
# Installs herdr into ~/.local/bin: the version Sloop is tested with (herdr-tested.json), downloaded from herdr's
# GitHub release and checked against the checksum GitHub publishes for it. install_app.sh runs this when herdr
# isn't installed; it never replaces a herdr you already have.
#   sh install_herdr.sh [--yes]
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${PY:-python3}"
YES=0
[ "$1" = "--yes" ] && YES=1

if command -v herdr >/dev/null 2>&1; then
  echo "herdr is already installed ($(command -v herdr)); leaving it alone."
  exit 0
fi
if [ -e "$HOME/.local/bin/herdr" ]; then
  echo "There's already a file at ~/.local/bin/herdr; leaving it alone."
  exit 1
fi
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) PLAT=macos-aarch64 ;;
  Darwin-x86_64) PLAT=macos-x86_64 ;;
  Linux-x86_64) PLAT=linux-x86_64 ;;
  Linux-aarch64 | Linux-arm64) PLAT=linux-aarch64 ;;
  *) echo "herdr has no ready-made build for $(uname -s) $(uname -m); install it from herdr.dev."; exit 1 ;;
esac
INFO="$("$PY" -c 'import json, sys
d = json.load(open(sys.argv[1]))
print(d["version"], d["release"] + "herdr-" + sys.argv[2], d["files"].get(sys.argv[2], "none"))' "$DIR/herdr-tested.json" "$PLAT")"
set -- $INFO
VERSION="$1"; URL="$2"; SUM="$3"
case "$SUM" in sha256:*) ;; *) echo "herdr-tested.json has no checksum for $PLAT; install herdr from herdr.dev."; exit 1 ;; esac

if [ "$YES" = 0 ]; then
  if [ ! -t 0 ]; then
    echo "herdr isn't installed. Run this in a terminal to install it: sh $DIR/install_herdr.sh"
    exit 1
  fi
  printf "herdr isn't installed. Install herdr %s (the version Sloop is tested with) into ~/.local/bin? [Y/n] " "$VERSION"
  read -r ANSWER
  case "$ANSWER" in n* | N*) echo "Skipped installing herdr."; exit 1 ;; esac
fi

TMP="$(mktemp "${TMPDIR:-/tmp}/herdr.XXXXXX")"
trap 'rm -f "$TMP"' EXIT
echo "Downloading herdr $VERSION for $PLAT"
curl -fsSL --proto '=https' --tlsv1.2 -o "$TMP" "$URL"
if command -v shasum >/dev/null 2>&1; then GOT="$(shasum -a 256 "$TMP" | awk '{print $1}')"
else GOT="$(sha256sum "$TMP" | awk '{print $1}')"; fi
if [ "sha256:$GOT" != "$SUM" ]; then
  echo "The download doesn't match herdr's published checksum, so it wasn't installed."
  echo "  expected ${SUM#sha256:}"
  echo "  got      $GOT"
  exit 1
fi
chmod 755 "$TMP"
mkdir -p "$HOME/.local/bin"
mv "$TMP" "$HOME/.local/bin/herdr"
trap - EXIT
echo "Installed $("$HOME/.local/bin/herdr" --version) in ~/.local/bin"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "Note: ~/.local/bin isn't on your PATH. Add it (for example in ~/.zshrc: export PATH=\"\$HOME/.local/bin:\$PATH\")." ;;
esac
