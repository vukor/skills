#!/usr/bin/env bash
# Set up everything the search-sessions skill needs. Safe to run again; a rerun
# also updates the CLI to its latest release.
#
# Usage: setup.sh [--yes] | --check | --uninstall [--yes]
#   (no flag)    install the episodic-memory CLI, link the wrapper and the search
#                agent into ~/.claude, add the sync hook and the permissions to
#                ~/.claude/settings.json (shows the diff and asks first)
#   --check      report what is in place, change nothing; exit 1 if incomplete
#   --uninstall  undo the above; the search index is kept
#   --yes        do not ask before changing settings.json
#
# Installs into EPISODIC_HOME (default ~/.local/share/episodic-memory).
# Runs on the stock macOS bash 3.2.
set -euo pipefail

UPSTREAM=https://github.com/obra/episodic-memory
SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SKILL="$(dirname "$SCRIPTS")"
PREFIX="${EPISODIC_HOME:-$HOME/.local/share/episodic-memory}"
SETTINGS="$HOME/.claude/settings.json"
WRAPPER_LINK="$HOME/.claude/bin/episodic-memory"
AGENT_LINK="$HOME/.claude/agents/search-conversations.md"
STAMP="$(date +%Y%m%d%H%M%S)"

usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; }
say() { printf '%-9s%s\n' "$1" "$2"; }
die() { echo "error: $*" >&2; exit 1; }

MODE=""
YES=0
set_mode() {
  if [ -n "$MODE" ] && [ "$MODE" != "$1" ]; then echo "error: use --check or --uninstall, not both" >&2; exit 2; fi
  MODE="$1"
}
for arg in "$@"; do
  case "$arg" in
    --check) set_mode check ;;
    --uninstall) set_mode uninstall ;;
    --yes) YES=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
MODE="${MODE:-install}"

PLAN="" # would-be settings.json, see change_settings
trap '[ -z "$PLAN" ] || rm -f "$PLAN"' EXIT

# Real path of the Node to use, asked from $HOME so that a version pin in the
# current project does not decide it (shims resolve per directory).
find_node() { (cd "$HOME" && node -p process.execPath 2>/dev/null) || true; }

# Move something we created out of the way: to the Trash where there is one.
DISCARDED=0
discard() {
  DISCARDED=$((DISCARDED + 1)) # keeps names in the Trash unique within a run
  if [ -d "$HOME/.Trash" ]; then
    mv "$1" "$HOME/.Trash/$(basename "$1")-$STAMP-$$-$DISCARDED"
    say TRASHED "$1"
  elif [ -L "$1" ]; then
    rm "$1"
    say REMOVED "$1"
  else
    say KEPT "$1 (delete it yourself)"
  fi
}

run_cli() { # <release dir> <args...>
  local dir="$1"; shift
  "$(cat "$dir/.node-path")" "$dir/lib/node_modules/episodic-memory/cli/episodic-memory.js" "$@"
}

# The CLI starts, reads the index if there is one, and its native modules load.
# `stats` opens the index read-only (SQLite may leave empty -wal and -shm files
# next to it), but it creates a missing index directory unless it is given the
# path, resolved here as the CLI does it.
loads() {
  local config="${EPISODIC_MEMORY_CONFIG_DIR:-${PERSONAL_SUPERPOWERS_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/superpowers}}"
  local db="${EPISODIC_MEMORY_DB_PATH:-${TEST_DB_PATH:-$config/conversation-index/db.sqlite}}"
  [ -f "$1/.node-path" ] && [ -x "$(cat "$1/.node-path")" ] || return 1
  EPISODIC_MEMORY_DB_PATH="$db" run_cli "$1" stats >/dev/null 2>&1 || return 1
  "$(cat "$1/.node-path")" -e '
    const load = require("module").createRequire(process.argv[1]);
    const Database = load("better-sqlite3");
    load("sqlite-vec").load(new Database(":memory:"));
    load("@huggingface/transformers");
  ' "$1/lib/node_modules/episodic-memory/package.json" >/dev/null 2>&1
}

# A real search, with the embedding model. Creates or migrates the index.
works() { loads "$1" && run_cli "$1" search "setup check" --limit 1 >/dev/null 2>&1; }

install_cli() {
  local tag node dir releases old=""
  tag="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$UPSTREAM/releases/latest")" || die "cannot reach $UPSTREAM"
  tag="${tag##*/}"
  case "$tag" in v[0-9]*) ;; *) die "no release found at $UPSTREAM" ;; esac
  node="$(find_node)"
  [ -n "$node" ] || die "node not found; install Node.js first"

  if [ -L "$PREFIX/current" ]; then
    old="$(cd "$PREFIX/current" 2>/dev/null && pwd -P || true)"
    if [ -n "$old" ] && [ "$(cat "$old/.tag" 2>/dev/null)" = "$tag" ] && works "$old"; then
      say OK "CLI $tag is the latest release"
      return
    fi
  fi

  dir="$PREFIX/releases/$tag-$STAMP"
  mkdir -p "$dir"
  say INSTALL "CLI $tag into $dir (several hundred MB)"
  # From the release tarball: the package is not on the npm registry, and a
  # github: install can fail in its postinstall check.
  if ! (cd "$dir" && PATH="$(dirname "$node"):$PATH" npm install -g --prefix "$dir" --no-audit --no-fund \
      --allow-scripts=episodic-memory,better-sqlite3,onnxruntime-node,protobufjs \
      "$UPSTREAM/archive/refs/tags/$tag.tar.gz"); then
    discard "$dir"
    die "npm install failed; the previous version, if any, is still in use"
  fi
  printf '%s\n' "$node" > "$dir/.node-path"
  printf '%s\n' "$tag" > "$dir/.tag"
  if ! works "$dir"; then
    run_cli "$dir" search "setup check" --limit 1 || true
    discard "$dir"
    die "the new CLI does not run; the previous version, if any, is still in use"
  fi
  ln -sfn "$dir" "$PREFIX/current"
  say OK "CLI $tag, run with $node"
  releases="$(cd "$PREFIX/releases" && pwd -P)" # resolved, like $old
  case "$old" in
    ""|"$releases/${dir##*/}") ;;
    "$releases"/*) discard "$old" ;;
    *) say KEPT "$old (not in $PREFIX/releases)" ;;
  esac
}

link() { # <source> <link>
  if [ -L "$2" ]; then
    [ "$(readlink "$2")" = "$1" ] || ln -sfn "$1" "$2"
  elif [ -e "$2" ]; then
    die "$2 exists and is not a link; move it away and run this again"
  else
    mkdir -p "$(dirname "$2")"
    ln -s "$1" "$2"
  fi
  say OK "$2"
}

unlink_ours() { # <source> <link>
  if [ -L "$2" ] && [ "$(readlink "$2")" = "$1" ]; then discard "$2"; fi
}

change_settings() { # install|uninstall
  local node rc=0 answer backup
  node="$(find_node)"
  [ -n "$node" ] || die "node not found"
  PLAN="$(mktemp)"
  "$node" "$SCRIPTS/settings.mjs" plan "$1" "$SETTINGS" "$PLAN" || rc=$?
  if [ "$rc" = 3 ]; then say OK "$SETTINGS needs no change"; return; fi
  [ "$rc" = 0 ] || die "cannot read $SETTINGS"
  if [ -e "$SETTINGS" ]; then diff -u "$SETTINGS" "$PLAN" || true; else cat "$PLAN"; fi
  if [ "$YES" != 1 ]; then
    [ -t 0 ] || die "settings.json not changed: run again with --yes to apply the diff above"
    printf 'Apply this change to %s? [y/N] ' "$SETTINGS"
    read -r answer
    case "$answer" in y|Y|yes) ;; *) die "settings.json not changed" ;; esac
  fi
  backup="$HOME/.claude/backups/settings.json.$STAMP"
  mkdir -p "$(dirname "$backup")"
  "$node" "$SCRIPTS/settings.mjs" apply "$1" "$SETTINGS" "$backup"
  say OK "$SETTINGS (previous version, if any: $backup)"
}

check() {
  local bad=0 node pair
  if [ -L "$PREFIX/current" ] && loads "$PREFIX/current"; then
    say OK "CLI $(cat "$PREFIX/current/.tag")"
  else
    say MISSING "working CLI in $PREFIX (or it cannot read the index)"; bad=1
  fi
  for pair in "$SCRIPTS/episodic-memory|$WRAPPER_LINK" "$SKILL/assets/search-conversations.md|$AGENT_LINK"; do
    if [ "${pair##*|}" -ef "${pair%%|*}" ]; then say OK "${pair##*|}"; else say MISSING "${pair##*|}"; bad=1; fi
  done
  node="$(find_node)"
  if [ -n "$node" ]; then
    "$node" "$SCRIPTS/settings.mjs" check install "$SETTINGS" || bad=1
  else
    say MISSING "node"; bad=1
  fi
  return $bad
}

case "$MODE" in
  check) check ;;
  install)
    install_cli
    [ -x "$SCRIPTS/episodic-memory" ] || chmod +x "$SCRIPTS/episodic-memory"
    link "$SCRIPTS/episodic-memory" "$WRAPPER_LINK"
    link "$SKILL/assets/search-conversations.md" "$AGENT_LINK"
    change_settings install
    echo
    check
    echo
    echo "New sessions are indexed when Claude Code starts. To index the existing ones now:"
    echo "  env EPISODIC_MEMORY_SKIP_SUMMARIES=1 ~/.claude/bin/episodic-memory sync"
    ;;
  uninstall)
    change_settings uninstall
    unlink_ours "$SCRIPTS/episodic-memory" "$WRAPPER_LINK"
    unlink_ours "$SKILL/assets/search-conversations.md" "$AGENT_LINK"
    if [ -d "$PREFIX/releases" ]; then discard "$PREFIX"; fi
    say KEPT "the search index (~/.config/superpowers by default)"
    ;;
esac
