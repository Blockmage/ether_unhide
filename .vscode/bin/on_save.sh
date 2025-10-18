#!/usr/bin/env bash
# shellcheck source=/dev/null

DEBUG=1

ARG0="${BASH_SOURCE[0]:-"$0"}"
HERE="$(cd "$(dirname -- "$ARG0")" && pwd)"

: "${TMPDIR:="/tmp"}"
: "${WORKSPACE_ROOT:="$(cd "$(dirname -- "$HERE")/.." && pwd)"}"

[ -f "$WORKSPACE_ROOT/.env" ] && \. "$WORKSPACE_ROOT/.env"

LOCKDIR="${TMPDIR%/}/.$(basename -- "${ARG0%.*}").lock"
mkdir -- "$LOCKDIR" || exit 0

cleanup() {
  if [ -d "$LOCKDIR" ]; then
    [ "${DEBUG:=0}" = "1" ] && printf -- "Removing lock:\n\tLOCKDIR='%s'\n\n" "$LOCKDIR"
    rmdir -- "$LOCKDIR"
  fi
}

trap cleanup EXIT INT TERM

[ "${ON_SAVE_DISABLED:=0}" -eq 0 ] || exit 0

[ "${DEBUG:=0}" -ge 2 ] && printf -- "Workspace root:\n\tWORKSPACE_ROOT='%s'\n\n" "$WORKSPACE_ROOT"

: "${XDG_DATA_HOME:="$HOME/.local/share"}"
: "${XDG_BIN_HOME:="$HOME/.local/bin"}"

: "${ON_SAVE_CFG_DIR:="$WORKSPACE_ROOT/.vscode/config"}"

: "${ON_SAVE_MARKDOWNLINT_CFG_PATH:="$ON_SAVE_CFG_DIR/.markdownlint.yml"}"
: "${ON_SAVE_PRETTIER_CFG_PATH:="$ON_SAVE_CFG_DIR/.prettierrc"}"
: "${ON_SAVE_YAMLFMT_CFG_PATH:="$ON_SAVE_CFG_DIR/yamlfmt.yml"}"
: "${ON_SAVE_BIOME_CFG_PATH:="$ON_SAVE_CFG_DIR/biome.json"}"
: "${ON_SAVE_TAPLO_CFG_PATH:="$ON_SAVE_CFG_DIR/taplo.toml"}"
: "${ON_SAVE_RUFF_CFG_PATH:="$ON_SAVE_CFG_DIR/ruff.toml"}"

: "${ON_SAVE_RUFF_EXE_PATH:="$XDG_BIN_HOME/ruff"}"
: "${ON_SAVE_TAPLO_EXE_PATH:="/opt/homebrew/bin/taplo"}"
: "${ON_SAVE_SHFMT_EXE_PATH:="/opt/homebrew/bin/shfmt"}"
: "${ON_SAVE_BIOME_EXE_PATH:="$XDG_DATA_HOME/bun/bin/biome"}"
: "${ON_SAVE_YAMLFMT_EXE_PATH:="$XDG_DATA_HOME/go/bin/yamlfmt"}"
: "${ON_SAVE_PRETTIER_EXE_PATH:="$XDG_DATA_HOME/bun/bin/prettier"}"
: "${ON_SAVE_ALEJANDRA_EXE_PATH:="$HOME/.nix-profile/bin/alejandra"}"
: "${ON_SAVE_SHELLHARDEN_EXE_PATH:="$XDG_DATA_HOME/cargo/bin/shellharden"}"
: "${ON_SAVE_DOCFORMATTER_EXE_PATH:="$WORKSPACE_ROOT/.venv/bin/docformatter"}"
: "${ON_SAVE_MARKDOWNLINT_EXE_PATH:="/opt/homebrew/bin/markdownlint-cli2"}"

get_exe() {
  local exe cmd
  for exe in "$@"; do
    [ -x "$exe" ] && echo "$exe" && return 0
    cmd="$(basename -- "$exe")"
    command -v "$cmd" >/dev/null 2>&1 && echo "$cmd" && return 0
  done
  return 1
}

run_cmd() {
  local exe result="" cmd="$1" target="$2" args=("${@:3}")

  [ ! -f "$target" ] && return 1
  [ -L "$target" ] && target="$(readlink -- "$target")"

  if exe="$(get_exe "$cmd")"; then
    if [ "$DEBUG" -ge 1 ]; then
      printf -- "Executing command: %s\n\tcmd='%s'\n\targs='%s'\n\ttarget='%s'\n\n" \
        "${exe:-} ${args[*]} -- ${target}" "${exe:-}" "${args[*]}" "${target:-}" >&2
    fi

    if [ "${#args[@]}" -gt 0 ]; then
      result="$("$exe" "${args[@]}" -- "$target" 2>&1)"
    else
      result="$("$exe" -- "$target" 2>&1)"
    fi

    if [ "$DEBUG" -ge 2 ] && [ "$result" != "" ]; then
      printf -- '%s\n' "--- COMMAND OUTPUT BELOW ---"
      printf -- '%s\n' "$result"
      printf -- '%s\n\n' "---  END COMMAND OUTPUT  ---"
    fi

  else
    if [ "$DEBUG" -ge 1 ]; then
      printf -- "Command not found:\n\tcmd='%s'\n\targs='%s'\n\ttarget='%s'\n\n" \
        "${cmd:-}" "${args[*]}" "${target:-}" >&2
    fi
    return 1
  fi
}

fmt_md() {
  local prettier_args=() mdl_args=() file="$1"

  if [ -f "$ON_SAVE_PRETTIER_CFG_PATH" ]; then
    prettier_args=(--config "$ON_SAVE_PRETTIER_CFG_PATH" --write)
  else
    prettier_args=(--prose-wrap always --print-width 120 --end-of-line auto --parser markdown --tab-width 2 --write)
  fi

  if [ -f "$ON_SAVE_MARKDOWNLINT_CFG_PATH" ]; then
    mdl_args=(--config "$ON_SAVE_MARKDOWNLINT_CFG_PATH" --fix)
  else
    mdl_args=(--fix)
  fi

  run_cmd "$ON_SAVE_PRETTIER_EXE_PATH" "$file" "${prettier_args[@]}"
  run_cmd "$ON_SAVE_MARKDOWNLINT_EXE_PATH" "$file" "${mdl_args[@]}"
}

fmt_sh() {
  run_cmd "$ON_SAVE_SHFMT_EXE_PATH" "$1" "-s" "-ci" "-i" "2" "--write"
  run_cmd "$ON_SAVE_SHELLHARDEN_EXE_PATH" "$1" "--replace"
}

fmt_py() {
  if [ -f "$ON_SAVE_RUFF_CFG_PATH" ]; then
    run_cmd "$ON_SAVE_RUFF_EXE_PATH" "$1" "--config" "$ON_SAVE_RUFF_CFG_PATH" "check" "--fix"
    run_cmd "$ON_SAVE_DOCFORMATTER_EXE_PATH" "$1" "--in-place"
    run_cmd "$ON_SAVE_RUFF_EXE_PATH" "$1" "--config" "$ON_SAVE_RUFF_CFG_PATH" "format"
  else
    run_cmd "$ON_SAVE_RUFF_EXE_PATH" "$1" "check" "--fix"
    run_cmd "$ON_SAVE_DOCFORMATTER_EXE_PATH" "$1" "--in-place"
    run_cmd "$ON_SAVE_RUFF_EXE_PATH" "$1" "format"
  fi
}

fmt_toml() {
  local args=(format)
  [ -f "$ON_SAVE_TAPLO_CFG_PATH" ] && args+=(--config "$ON_SAVE_TAPLO_CFG_PATH")
  run_cmd "$ON_SAVE_TAPLO_EXE_PATH" "$1" "${args[@]}"
}

fmt_yaml() {
  local args=(format)
  [ -f "$ON_SAVE_YAMLFMT_CFG_PATH" ] && args=(-conf "$ON_SAVE_YAMLFMT_CFG_PATH" "${args[@]}")
  [ "$DEBUG" -eq 1 ] && args=(-debug config "${args[@]}")
  [ "$DEBUG" -eq 2 ] && args=(-debug all "${args[@]}")
  run_cmd "$ON_SAVE_YAMLFMT_EXE_PATH" "$1" "${args[@]}"
}

fmt_nix() {
  run_cmd "$ON_SAVE_ALEJANDRA_EXE_PATH" "$1"
}

fmt_json() {
  local args=(format --fix)
  [ -f "$ON_SAVE_BIOME_CFG_PATH" ] && args+=(--config-path="$ON_SAVE_BIOME_CFG_PATH")
  run_cmd "$ON_SAVE_BIOME_EXE_PATH" "$1" "${args[@]}"
}

if [ "$#" -gt 0 ] && [ -f "$1" ]; then
  case "$(basename -- "$1")" in
    *.sh | *.zsh | zsh* | .zsh* | *.bash | bash* | .bash* | profile | .profile)
      fmt_sh "$1"
      ;;
    *.json | *.jsonc)
      fmt_json "$1"
      ;;
    *.yml | *.yaml)
      fmt_yaml "$1"
      ;;
    *.toml)
      fmt_toml "$1"
      ;;
    *.nix)
      fmt_nix "$1"
      ;;
    *.md)
      fmt_md "$1"
      ;;
    *.py)
      fmt_py "$1"
      ;;
    *)
      exit 0
      ;;
  esac
fi
