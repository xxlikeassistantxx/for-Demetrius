#!/usr/bin/env bash
# partscribe launcher for Mac and Linux.
#   Mac:   double-click "Start-Mac.command" (the same script).
#   Linux: run ./start-linux.sh
# The first run installs everything into a private folder here (.venv), which
# takes 5 to 15 minutes. Later runs start in a few seconds.
set -uo pipefail
cd "$(dirname "$0")" || exit 1

say()  { printf '\n  %s\n' "$*"; }
fail() {
  say "Something went wrong: $*"
  say "Scroll up to see the details, or ask for help at https://github.com/xxlikeassistantxx/for-Demetrius/issues"
  read -r -p "  Press Enter to close this window. " _ || true
  exit 1
}

[ -f pyproject.toml ] || fail "this file needs the rest of the partscribe folder next to it. Unzip the whole download first."

# 1. uv: a small, official helper that downloads the right Python and packages.
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  say "First-time setup: installing uv, a small helper that sets up Python for partscribe..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh || fail "couldn't download uv. Check your internet connection."
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- https://astral.sh/uv/install.sh | sh || fail "couldn't download uv. Check your internet connection."
  else
    fail "this computer needs curl or wget to download uv."
  fi
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  command -v uv >/dev/null 2>&1 || fail "uv was installed but can't be found. Open a new terminal window and try again."
fi

# 2. Install partscribe the first time, and again whenever it's been updated.
want="$(cat pyproject.toml src/partscribe/__init__.py | cksum)"
have="$(cat .venv/.partscribe-installed 2>/dev/null || true)"
if [ ! -x .venv/bin/partscribe ] || [ "$want" != "$have" ]; then
  say "Setting up partscribe. The first time, this downloads about 1 GB and takes 5 to 15 minutes."
  say "Later starts are quick."
  uv venv --python 3.11 --allow-existing .venv || fail "couldn't set up Python 3.11."
  # On Linux, fetch the small CPU build of PyTorch unless there's a graphics card to use.
  if [ "$(uname -s)" = "Linux" ]; then export UV_TORCH_BACKEND="${UV_TORCH_BACKEND-auto}"; fi
  uv pip install --python .venv/bin/python ".[${PARTSCRIBE_EXTRAS-separate}]" || fail "couldn't install partscribe."
  printf '%s' "$want" > .venv/.partscribe-installed
fi

# 3. Run it.
say "Starting partscribe. Your browser will open in a moment."
say "Keep this window open while you use partscribe. Close it to quit."
exec .venv/bin/partscribe app "$@"
