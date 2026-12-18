#!/usr/bin/env bash
set -euo pipefail

TARGET="codex"
CUSTOM_DIR=""
WITH_EASYEDA_CLI=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      TARGET="${2:-}"
      shift 2
      ;;
    --dir)
      CUSTOM_DIR="${2:-}"
      shift 2
      ;;
    --with-easyeda-cli)
      WITH_EASYEDA_CLI=1
      shift
      ;;
    -h|--help)
      cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --target <codex|claude|agents>  Target agent skills root (default: codex)
  --dir <path>                    Custom skills directory (overrides --target)
  --with-easyeda-cli              Also clone official easyeda/easyeda-cli-skill
  -h, --help                      Show this help message
EOF
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_SKILLS_DIR="${SCRIPT_DIR}/skills"

if [[ -n "$CUSTOM_DIR" ]]; then
  DEST_ROOT="$CUSTOM_DIR"
else
  case "$TARGET" in
    codex)  DEST_ROOT="${HOME}/.codex/skills" ;;
    claude) DEST_ROOT="${HOME}/.claude/skills" ;;
    agents) DEST_ROOT="${HOME}/.agents/skills" ;;
    *)
      echo "Invalid --target: ${TARGET} (expected codex, claude, or agents)" >&2
      exit 1
      ;;
  esac
fi

mkdir -p "$DEST_ROOT"

SKILLS=(
  "hw-mcu-workflow"
  "hw-sourcing-and-schematic"
  "hw-4layer-pcb-rules"
  "pcb-revision-release"
)

for name in "${SKILLS[@]}"; do
  src="${SOURCE_SKILLS_DIR}/${name}"
  dst="${DEST_ROOT}/${name}"
  rm -rf "$dst"
  cp -R "$src" "$dst"
  echo "[OK] Installed ${name} -> ${dst}"
done

if [[ "$WITH_EASYEDA_CLI" -eq 1 ]]; then
  eda_dst="${DEST_ROOT}/easyeda-cli"
  if [[ -d "$eda_dst" ]]; then
    echo "[SKIP] easyeda-cli already exists at ${eda_dst}"
  elif command -v git >/dev/null 2>&1; then
    echo "[INFO] Cloning official easyeda/easyeda-cli-skill..."
    git clone --depth 1 https://github.com/easyeda/easyeda-cli-skill.git "$eda_dst"
    echo "[OK] Installed easyeda-cli -> ${eda_dst}"
  else
    echo "[WARN] git not found. Please install https://github.com/easyeda/easyeda-cli-skill manually." >&2
  fi
fi

echo ""
echo "Installation complete. Target directory: ${DEST_ROOT}"
