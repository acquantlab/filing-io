#!/bin/sh
# filing.io installer for macOS and Linux. It installs the latest version published on GitHub (Releases); after that
# the app updates itself (updater.py). Run it again to repair or update now: your analyses and settings stay.
#
#   curl -LsSf https://raw.githubusercontent.com/acquantlab/filing-io/main/install.sh | sh
#
# Everything goes in ~/.filing-io: uv, Python 3.12, the app and its packages, your settings and analyses. Nothing is
# installed system-wide and no administrator password is asked. Then filing.io gets an icon and opens in the browser.
# To remove it:  curl -LsSf https://raw.githubusercontent.com/acquantlab/filing-io/main/install.sh | sh -s -- --uninstall
set -eu

REPO="acquantlab/filing-io"
REF="${FILINGIO_REF:-}"
DIR="${FILINGIO_HOME:-$HOME/.filing-io}"
UV_VERSION="0.13.15"

say() { printf 'filing.io: %s\n' "$*"; }
die() { say "$*" >&2; exit 1; }

download() {
  if command -v curl >/dev/null 2>&1; then curl -fsSL --retry 3 -o "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then wget -q -O "$2" "$1"
  else die "curl or wget is needed"; fi
}

sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# the tag of the latest release, from where github.com/…/releases/latest redirects; main if there is none yet
latest_release() {
  command -v curl >/dev/null 2>&1 || { echo main; return 0; }
  where="$(curl -sI -o /dev/null -m 15 -w '%{redirect_url}' "https://github.com/$REPO/releases/latest" || true)"
  tag="${where##*/releases/tag/}"
  case "$where" in */releases/tag/v[0-9]*) ;; *) tag="" ;; esac
  case "$tag" in ''|*[!A-Za-z0-9._-]*) echo main ;; *) echo "$tag" ;; esac
}

# a running filing.io is asked to quit first (its files are about to be replaced)
stop_running() {
  port="$(cat "$DIR/port" 2>/dev/null || true)"
  token="$(cat "$DIR/token" 2>/dev/null || true)"
  case "$port" in ''|*[!0-9]*) return 0 ;; esac
  case "$token" in ''|*[!A-Za-z0-9_-]*) return 0 ;; esac
  if command -v curl >/dev/null 2>&1; then
    # the token goes in through stdin, not on the command line, which other users of the computer can list
    printf 'X-Filing-Token: %s\n' "$token" | curl -fsS -m 3 -X POST -H @- -H "Content-Type: application/json" \
      -H "Origin: http://127.0.0.1:$port" --data '{}' "http://127.0.0.1:$port/api/quit" >/dev/null 2>&1 && sleep 3 || true
  fi
}

case "$DIR" in ''|/|"$HOME"|"$HOME/") die "FILINGIO_HOME must be a folder of its own" ;; esac

if [ "${1:-}" = "--uninstall" ]; then
  stop_running
  if [ -x "$DIR/venv/bin/python" ] && [ -f "$DIR/app/packaging/shortcuts.py" ]; then
    "$DIR/venv/bin/python" "$DIR/app/packaging/shortcuts.py" --remove || true
  fi
  [ -f "$DIR/app/launch.py" ] || [ ! -e "$DIR" ] || die "$DIR does not look like filing.io: not removed"
  rm -rf "$DIR"
  say "removed"
  exit 0
fi

# uv (https://github.com/astral-sh/uv) brings Python and the packages; each download is checked against its SHA-256
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)  T=aarch64-apple-darwin;      SUM=fd5de59c5e2bb987ee79ecfc4176973a0ad0befa8a8833e2dbf09a17678a6c21 ;;
  Darwin-x86_64) T=x86_64-apple-darwin;       SUM=75e3ab5a3697d6dcc63c1a164d22e1737b7f3d14f81ee0a139eae6727f95def5 ;;
  Linux-x86_64)  T=x86_64-unknown-linux-gnu;  SUM=0bfe1e1319fcf977189b2cae1e39de6525f9412714a580b5c6d209d03e7dceab ;;
  Linux-aarch64|Linux-arm64)
                 T=aarch64-unknown-linux-gnu; SUM=9c7ffc5ef480251577f6388ef1c09b5d717a61df5b23bdbd03ebf63ee9102767 ;;
  *) die "this computer ($(uname -s) $(uname -m)) is not supported" ;;
esac

mkdir -p "$DIR"
chmod 700 "$DIR"
TMP="$(mktemp -d "$DIR/tmp.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT INT TERM

UV="$DIR/uv/uv"
if [ "$("$UV" --version 2>/dev/null | cut -d' ' -f2)" != "$UV_VERSION" ]; then
  say "downloading uv $UV_VERSION"
  download "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$T.tar.gz" "$TMP/uv.tar.gz"
  [ "$(sha256 "$TMP/uv.tar.gz")" = "$SUM" ] || die "the uv download does not match its checksum: not installed"
  tar -xzf "$TMP/uv.tar.gz" -C "$TMP"
  mkdir -p "$DIR/uv"
  mv -f "$TMP/uv-$T/uv" "$UV"
  chmod 755 "$UV"
fi

if [ -n "${FILINGIO_SOURCE:-}" ]; then REF=dev; elif [ -z "$REF" ]; then REF="$(latest_release)"; fi
case "$REF" in ''|*[!A-Za-z0-9._-]*) die "not a version: $REF" ;; esac
say "downloading filing.io ($REF)"
mkdir "$TMP/app"
if [ -n "${FILINGIO_SOURCE:-}" ]; then            # a local copy instead of GitHub (tests)
  (cd "$FILINGIO_SOURCE" && tar -cf - --exclude=./.git --exclude=./bench --exclude=./.venv .) | tar -xf - -C "$TMP/app"
else
  download "https://github.com/$REPO/archive/$REF.tar.gz" "$TMP/app.tar.gz"
  tar -xzf "$TMP/app.tar.gz" -C "$TMP/app" --strip-components=1
fi
[ -f "$TMP/app/launch.py" ] || die "the download is not filing.io"
printf '%s\n' "$REF" > "$TMP/app/VERSION"        # what the updater compares with the latest release

stop_running
rm -rf "$DIR/app" "$DIR/update"
mv "$TMP/app" "$DIR/app"

say "installing Python 3.12 and the packages (a few minutes the first time)"
export UV_PYTHON_INSTALL_DIR="$DIR/python" UV_CACHE_DIR="$DIR/cache" UV_PYTHON_PREFERENCE=only-managed UV_NO_CONFIG=1
unset VIRTUAL_ENV
if ! "$DIR/venv/bin/python" -c "import sys; assert sys.version_info[:2] == (3, 12)" 2>/dev/null; then
  rm -rf "$DIR/venv"
  "$UV" venv --quiet --python 3.12 "$DIR/venv"
fi
"$UV" pip install --quiet --python "$DIR/venv/bin/python" -r "$DIR/app/requirements.txt"

"$DIR/venv/bin/python" "$DIR/app/packaging/shortcuts.py" >/dev/null
case "$(uname -s)" in
  Darwin) where="in Launchpad or Spotlight (filing.io)" ;;
  *)      where="in your applications menu (filing.io)" ;;
esac
say "installed. Open it any time $where."

if [ -z "${FILINGIO_NO_START:-}" ]; then
  nohup "$DIR/venv/bin/python" "$DIR/app/launch.py" >/dev/null 2>&1 &
  say "opening in your browser"
fi
