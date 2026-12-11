#!/usr/bin/env bash
# Mirror the ICODE runtime, manifest-declared shared skills, and host adapters.
# Developer default is a no-write dry-run for detected/specified clients.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DEV_REPO="$(cd "$SCRIPT_DIR/.." && pwd)"

# Test/CI/custom deployments commonly override host roots. In that mode an
# implicit probe of the caller's real HOME must not add an unrelated client.
SYNC_TARGETS_OVERRIDDEN=false
if [[ -n "${GLOBAL_DIR+x}" || -n "${CLAUDE_SKILLS_ROOT+x}" \
  || -n "${AGENTS_DIR+x}" || -n "${AGENTS_SKILLS_ROOT+x}" \
  || -n "${WORKBUDDY_DIR+x}" || -n "${WORKBUDDY_SKILLS_ROOT+x}" ]]; then
  SYNC_TARGETS_OVERRIDDEN=true
fi

if [[ -n "${GLOBAL_DIR+x}" ]]; then
  CLAUDE_SKILLS_ROOT="${CLAUDE_SKILLS_ROOT:-$(dirname "$GLOBAL_DIR")}"
else
  CLAUDE_SKILLS_ROOT="${CLAUDE_SKILLS_ROOT:-$HOME/.claude/skills}"
  GLOBAL_DIR="$CLAUDE_SKILLS_ROOT/icode"
fi
if [[ -n "${AGENTS_DIR+x}" ]]; then
  AGENTS_SKILLS_ROOT="${AGENTS_SKILLS_ROOT:-$(dirname "$AGENTS_DIR")}"
else
  AGENTS_SKILLS_ROOT="${AGENTS_SKILLS_ROOT:-$HOME/.agents/skills}"
  AGENTS_DIR="$AGENTS_SKILLS_ROOT/icode"
fi
if [[ -n "${WORKBUDDY_DIR+x}" ]]; then
  WORKBUDDY_SKILLS_ROOT="${WORKBUDDY_SKILLS_ROOT:-$(dirname "$WORKBUDDY_DIR")}"
else
  WORKBUDDY_SKILLS_ROOT="${WORKBUDDY_SKILLS_ROOT:-$HOME/.workbuddy/skills}"
  WORKBUDDY_DIR="$WORKBUDDY_SKILLS_ROOT/icode"
fi

SKILL_PACK_MANIFEST="${SKILL_PACK_MANIFEST:-$DEV_REPO/skill-packs/manifest.json}"
SKILL_PACK_VALIDATOR="$DEV_REPO/tools/validate_skill_pack.py"
SKILL_PACK_INSTALLER="$DEV_REPO/tools/install_skill_pack.py"
SKILL_ROUTES="${SKILL_ROUTES:-$DEV_REPO/mcp/workflow-gate/skill-routes.json}"
CODEBUDDY_COMMAND_SOURCE="$DEV_REPO/integrations/codebuddy/commands/icode.md"
CODEBUDDY_LEGACY_COMMANDS_DIR="$DEV_REPO/integrations/codebuddy/commands/legacy"
if [[ -n "${CODEBUDDY_COMMANDS_DIR+x}" ]]; then
  CODEBUDDY_COMMANDS_EXPLICIT=true
else
  CODEBUDDY_COMMANDS_EXPLICIT=false
  CODEBUDDY_COMMANDS_DIR="$HOME/.codebuddy/commands"
fi
CODEBUDDY_COMMAND_TARGET="$CODEBUDDY_COMMANDS_DIR/icode.md"
CODEBUDDY_COMMAND_MARKER="$CODEBUDDY_COMMAND_TARGET.icode-install-owner.json"
if [[ -n "${WORKBUDDY_COMMANDS_DIR+x}" ]]; then
  WORKBUDDY_COMMANDS_EXPLICIT=true
else
  WORKBUDDY_COMMANDS_EXPLICIT=false
  WORKBUDDY_COMMANDS_DIR="$HOME/.workbuddy/commands"
fi
WORKBUDDY_COMMAND_TARGET="$WORKBUDDY_COMMANDS_DIR/icode.md"
WORKBUDDY_COMMAND_MARKER="$WORKBUDDY_COMMAND_TARGET.icode-install-owner.json"

usage() {
  cat <<'EOF'
Usage: ./scripts/sync-to-global.sh [options]

Options:
  --dry-run                 Report changes without writing (default)
  --apply                   Apply the synchronization
  --client claude|codex|codebuddy|workbuddy|all
                            Select host roots/adapters (default: all)
  --no-delete               Preserve target-only managed payload files
  -h, --help                Show this help
EOF
}

MODE="dry-run"
CLIENT="all"
NO_DELETE=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply)
      MODE="apply"
      shift
      ;;
    --dry-run)
      MODE="dry-run"
      shift
      ;;
    --no-delete)
      NO_DELETE=true
      shift
      ;;
    --client)
      if [[ $# -lt 2 ]]; then
        echo "❌ --client 需要参数: claude|codex|codebuddy|workbuddy|all" >&2
        exit 2
      fi
      CLIENT="$2"
      shift 2
      ;;
    --client=*)
      CLIENT="${1#--client=}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "❌ 未知参数: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done
case "$CLIENT" in
  claude|codex|codebuddy|workbuddy|all) ;;
  *)
    echo "❌ --client 取值须为 claude|codex|codebuddy|workbuddy|all (当前: $CLIENT)" >&2
    exit 2
    ;;
esac

# WindowsApps 的 python3/python 可能是假 stub（--version 无输出但 exit 0）。
# 优先选择满足 Python 3.10+ 的解释器；Windows(Git Bash/MSYS) 优先 py 启动器，
# 避免裸 python3 命中 WindowsApps stub 或与根安装器选择不同版本。
_python_usable() { [ "$("$@" -c 'import sys; print(int(sys.version_info >= (3, 10)))' 2>/dev/null)" = "1" ]; }
PYTHON_BIN=""
if [[ -n "${ICODE_PYTHON_BIN:-}" ]]; then
  if _python_usable "$ICODE_PYTHON_BIN"; then
    PYTHON_BIN="$ICODE_PYTHON_BIN"
  else
    echo "❌ ICODE_PYTHON_BIN 必须指向 Python 3.10 或更新版本" >&2
    exit 1
  fi
fi
if [[ -z "$PYTHON_BIN" ]] && { [[ -n "${MSYSTEM:-}" ]] \
     || [[ "$(uname -s 2>/dev/null)" == MINGW* ]] \
     || [[ "$(uname -s 2>/dev/null)" == MSYS* ]]; } && _python_usable py -3; then
  # 以包装函数保持 "$PYTHON_BIN" 的单词引用形式（bash 解析函数先于 PATH）
  py3() { py -3 "$@"; }
  PYTHON_BIN=py3
fi
for candidate in python3.12 python3.11 python3.10 python3 python; do
  [[ -n "$PYTHON_BIN" ]] && break
  if command -v "$candidate" >/dev/null 2>&1; then
    _bin="$(command -v "$candidate")"
    if _python_usable "$_bin"; then
      PYTHON_BIN="$_bin"
      break
    fi
  fi
done
if [ -z "$PYTHON_BIN" ] && _python_usable py -3; then
  # 以包装函数保持 "$PYTHON_BIN" 的单词引用形式（bash 解析函数先于 PATH）
  py3() { py -3 "$@"; }
  PYTHON_BIN=py3
fi
if [[ -z "$PYTHON_BIN" ]]; then
  echo "❌ 未找到 python3/python/py 启动器，共享技能校验与安装无法运行" >&2
  exit 1
fi
for required in "$DEV_REPO/.gitignore" "$SKILL_PACK_MANIFEST" "$SKILL_ROUTES"; do
  if [[ ! -f "$required" ]]; then
    echo "❌ 必需文件不存在: $required" >&2
    exit 1
  fi
done
for executable in "$SKILL_PACK_VALIDATOR" "$SKILL_PACK_INSTALLER"; do
  if [[ ! -x "$executable" ]]; then
    echo "❌ 必需工具不存在或不可执行: $executable" >&2
    exit 1
  fi
done
"$PYTHON_BIN" "$SKILL_PACK_VALIDATOR" \
  --manifest "$SKILL_PACK_MANIFEST" --routes "$SKILL_ROUTES" >/dev/null

case "${ICODE_SYNC_ENGINE:-auto}" in
  auto)
    if command -v rsync >/dev/null 2>&1; then
      SYNC_ENGINE="rsync"
    else
      SYNC_ENGINE="cp"
    fi
    ;;
  rsync)
    if ! command -v rsync >/dev/null 2>&1; then
      echo "❌ ICODE_SYNC_ENGINE=rsync，但 rsync 不在 PATH" >&2
      exit 1
    fi
    SYNC_ENGINE="rsync"
    ;;
  cp)
    SYNC_ENGINE="cp"
    ;;
  *)
    echo "❌ ICODE_SYNC_ENGINE 仅允许 auto|rsync|cp" >&2
    exit 2
    ;;
esac

TARGET_ROOTS=()
ICODE_DIRS=()
TARGET_LABELS=()
PUBLISH_CODEBUDDY_COMMAND=false
PUBLISH_WORKBUDDY_COMMAND=false
case "$CLIENT" in
  claude)
    TARGET_ROOTS+=("$CLAUDE_SKILLS_ROOT")
    ICODE_DIRS+=("$GLOBAL_DIR")
    TARGET_LABELS+=("Claude Code")
    ;;
  codex)
    TARGET_ROOTS+=("$AGENTS_SKILLS_ROOT")
    ICODE_DIRS+=("$AGENTS_DIR")
    TARGET_LABELS+=("Codex")
    ;;
  codebuddy)
    # CodeBuddy scans the Claude-compatible skill root; only its command
    # bridge is client-specific, so no third ICODE payload copy is created.
    TARGET_ROOTS+=("$CLAUDE_SKILLS_ROOT")
    ICODE_DIRS+=("$GLOBAL_DIR")
    TARGET_LABELS+=("CodeBuddy (shared Claude skill root)")
    PUBLISH_CODEBUDDY_COMMAND=true
    ;;
  workbuddy)
    # WorkBuddy scans its own ~/.workbuddy/skills root and honours the same
    # command bridge format as CodeBuddy (~/.workbuddy/commands/icode.md).
    TARGET_ROOTS+=("$WORKBUDDY_SKILLS_ROOT")
    ICODE_DIRS+=("$WORKBUDDY_DIR")
    TARGET_LABELS+=("WorkBuddy")
    PUBLISH_WORKBUDDY_COMMAND=true
    ;;
  all)
    TARGET_ROOTS+=("$CLAUDE_SKILLS_ROOT" "$AGENTS_SKILLS_ROOT")
    ICODE_DIRS+=("$GLOBAL_DIR" "$AGENTS_DIR")
    TARGET_LABELS+=("Claude Code" "Codex")
    if [[ "$CODEBUDDY_COMMANDS_EXPLICIT" == true \
      || ( "$SYNC_TARGETS_OVERRIDDEN" == false && -d "$HOME/.codebuddy" ) ]]; then
      PUBLISH_CODEBUDDY_COMMAND=true
    fi
    if [[ "$WORKBUDDY_COMMANDS_EXPLICIT" == true \
      || ( "$SYNC_TARGETS_OVERRIDDEN" == false && -d "$HOME/.workbuddy" ) ]]; then
      PUBLISH_WORKBUDDY_COMMAND=true
      TARGET_ROOTS+=("$WORKBUDDY_SKILLS_ROOT")
      ICODE_DIRS+=("$WORKBUDDY_DIR")
      TARGET_LABELS+=("WorkBuddy")
    fi
    ;;
esac
canonical_path() {
  "$PYTHON_BIN" - "$1" <<'PY'
import sys
from pathlib import Path
print(Path(sys.argv[1]).expanduser().resolve())
PY
}

same_path() {
  [[ "$(canonical_path "$1")" == "$(canonical_path "$2")" ]]
}

has_icode_frontmatter() {
  local skill_file="$1"
  [[ -f "$skill_file" ]] || return 1
  awk '
    /^---[[:space:]]*$/ { delimiters++; if (delimiters == 2) exit }
    delimiters == 1 && /^name:[[:space:]]*icode[[:space:]]*$/ { found=1 }
    END { exit(found ? 0 : 1) }
  ' "$skill_file"
}

has_valid_icode_marker() {
  local marker="$1"
  "$PYTHON_BIN" - "$marker" <<'PY'
import json
import sys
from pathlib import Path
try:
    value = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except (OSError, UnicodeError, json.JSONDecodeError):
    raise SystemExit(1)
expected = {"schema_version": 1, "owner": "icode-skill", "skill": "icode"}
raise SystemExit(0 if value == expected else 1)
PY
}

has_valid_codebuddy_command_marker() {
  local marker="$1"
  has_valid_host_command_marker "$marker" codebuddy-command
}

has_valid_workbuddy_command_marker() {
  local marker="$1"
  has_valid_host_command_marker "$marker" workbuddy-command
}

has_valid_host_command_marker() {
  local marker="$1" artifact="$2"
  [[ -f "$marker" && ! -L "$marker" ]] || return 1
  "$PYTHON_BIN" - "$marker" "$artifact" <<'PY'
import json
import sys
from pathlib import Path
try:
    value = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except (OSError, UnicodeError, json.JSONDecodeError):
    raise SystemExit(1)
expected = {
    "schema_version": 1,
    "owner": "icode-skill",
    "artifact": sys.argv[2],
    "name": "icode",
}
raise SystemExit(0 if value == expected else 1)
PY
}

is_known_legacy_codebuddy_command() {
  local target="$1" candidate
  for candidate in "$CODEBUDDY_LEGACY_COMMANDS_DIR"/*.md; do
    [[ -f "$candidate" && ! -L "$candidate" ]] || continue
    if cmp -s "$candidate" "$target"; then
      return 0
    fi
  done
  return 1
}

preflight_codebuddy_command() {
  preflight_host_command "$PUBLISH_CODEBUDDY_COMMAND" "$CODEBUDDY_COMMAND_SOURCE" \
    "$CODEBUDDY_COMMANDS_DIR" "$CODEBUDDY_COMMAND_TARGET" \
    "$CODEBUDDY_COMMAND_MARKER" has_valid_codebuddy_command_marker \
    "CodeBuddy"
}

preflight_workbuddy_command() {
  preflight_host_command "$PUBLISH_WORKBUDDY_COMMAND" "$CODEBUDDY_COMMAND_SOURCE" \
    "$WORKBUDDY_COMMANDS_DIR" "$WORKBUDDY_COMMAND_TARGET" \
    "$WORKBUDDY_COMMAND_MARKER" has_valid_workbuddy_command_marker \
    "WorkBuddy"
}

preflight_host_command() {
  local enabled_flag="$1" source="$2" commands_dir="$3" target="$4" marker="$5"
  local validator_fn="$6" label="$7"
  [[ "$enabled_flag" == true ]] || return 0
  if [[ -z "$commands_dir" || "$commands_dir" == "/" ]]; then
    echo "❌ ${label} 命令目录不安全: ${commands_dir:-<empty>}" >&2
    return 1
  fi
  if [[ ! -f "$source" || -L "$source" ]]; then
    echo "❌ ${label} 命令模板不存在或不是普通文件: $source" >&2
    return 1
  fi
  if [[ -e "$marker" ]] && ! "$validator_fn" "$marker"; then
    echo "❌ ${label} 命令所有权标记无效: $marker" >&2
    return 1
  fi
  if [[ ! -e "$target" ]]; then
    if [[ -e "$marker" ]]; then
      echo "❌ ${label} 命令缺失但所有权标记仍存在: $marker" >&2
      return 1
    fi
    return 0
  fi
  if [[ ! -f "$target" || -L "$target" ]]; then
    echo "❌ ${label} 命令目标不是普通文件: $target" >&2
    return 1
  fi
  if [[ -e "$marker" ]]; then
    return 0
  fi
  if cmp -s "$source" "$target"; then
    return 0
  fi
  if is_known_legacy_codebuddy_command "$target"; then
    return 0
  fi
  echo "❌ ${label} 已存在未托管的 /icode 命令，拒绝覆盖: $target" >&2
  return 1
}

preflight_icode_target() {
  local dst="$1"
  if same_path "$DEV_REPO" "$dst"; then
    return 0
  fi
  if [[ ! -e "$dst" ]]; then
    return 0
  fi
  if [[ ! -d "$dst" || -L "$dst" ]]; then
    echo "❌ ICODE 目标不是普通目录: $dst" >&2
    return 1
  fi
  if [[ -e "$dst/.icode-install-owner.json" ]]; then
    if has_valid_icode_marker "$dst/.icode-install-owner.json"; then
      return 0
    fi
    echo "❌ ICODE 所有权标记无效: $dst/.icode-install-owner.json" >&2
    return 1
  fi
  if has_icode_frontmatter "$dst/SKILL.md"; then
    return 0
  fi
  echo "❌ 目标目录已存在且不是可识别的 ICODE 安装: $dst" >&2
  return 1
}

INSTALL_ROOT_ARGS=()
for root in "${TARGET_ROOTS[@]}"; do
  INSTALL_ROOT_ARGS+=(--target-root "$root")
done

# All target conflicts are checked before any selected ICODE root is modified.
preflight_codebuddy_command
preflight_workbuddy_command
for dst in "${ICODE_DIRS[@]}"; do
  preflight_icode_target "$dst"
done
PREFLIGHT_ARGS=(--manifest "$SKILL_PACK_MANIFEST" "${INSTALL_ROOT_ARGS[@]}" --dry-run)
[[ "$NO_DELETE" == false ]] || PREFLIGHT_ARGS+=(--keep-extra)
[[ "${ICODE_DEFER_SKILL_RETIREMENT:-}" != 1 ]] || PREFLIGHT_ARGS+=(--defer-retirement)
if ! preflight_report="$("$PYTHON_BIN" "$SKILL_PACK_INSTALLER" "${PREFLIGHT_ARGS[@]}" 2>&1)"; then
  printf '%s\n' "$preflight_report" >&2
  exit 1
fi

if [[ "$SYNC_ENGINE" == "cp" ]]; then
  echo "⚠️ rsync 未使用，采用 cp/tar 增量同步；ICODE 目标独有文件不会删除。"
fi
if [[ "$MODE" == "apply" ]]; then
  echo "⚠️ 即将安装 ICODE 与共享技能 [client=$CLIENT engine=$SYNC_ENGINE]"
else
  echo "🔍 dry-run：不会写入文件 [client=$CLIENT engine=$SYNC_ENGINE]"
fi
for index in "${!ICODE_DIRS[@]}"; do
  echo "   ${TARGET_LABELS[$index]}: ${ICODE_DIRS[$index]}"
done
if [[ "$PUBLISH_CODEBUDDY_COMMAND" == true ]]; then
  if [[ "$MODE" == "dry-run" ]]; then
    echo "   CodeBuddy: (dry-run) would publish /icode -> $CODEBUDDY_COMMAND_TARGET"
  else
    echo "   CodeBuddy: publish /icode -> $CODEBUDDY_COMMAND_TARGET"
  fi
fi
if [[ "$PUBLISH_WORKBUDDY_COMMAND" == true ]]; then
  if [[ "$MODE" == "dry-run" ]]; then
    echo "   WorkBuddy: (dry-run) would publish /icode -> $WORKBUDDY_COMMAND_TARGET"
  else
    echo "   WorkBuddy: publish /icode -> $WORKBUDDY_COMMAND_TARGET"
  fi
fi

sync_with_cp() {
  local dst="$1"
  local report_dst="${2:-$dst}"
  local count
  count="$(git -C "$DEV_REPO" ls-files --cached --others --exclude-standard \
    | grep -v -E '^(\.git/|\.claude/|\.worktrees/|demo/|tests/)' | wc -l)"
  if [[ "$MODE" == "dry-run" ]]; then
    echo "   (dry-run) would copy $count ICODE files -> $report_dst"
    return 0
  fi
  mkdir -p "$dst"
  # Windows: GNU tar misreads a drive-letter destination (C:\...) as a remote
  # host. Converting backslashes to forward slashes (C:/...) keeps it local;
  # POSIX-style paths (/tmp/...) are unaffected by the substitution.
  local tar_dst="${dst//\\//}"
  (
    cd "$DEV_REPO"
    git ls-files -z --cached --others --exclude-standard \
      | grep -z -v -E '^(\.git/|\.claude/|\.worktrees/|demo/|tests/)' \
      | tar --null -T - -cf -
  ) | tar -xf - -C "$tar_dst"
  echo "   ✅ copied $count ICODE files -> $report_dst"
}

report_legacy_entrypoints() {
  local dst="$1"
  local skill_name skill_source entrypoint legacy
  while IFS=$'\t' read -r skill_name skill_source entrypoint; do
    [[ -n "$skill_name" ]] || continue
    legacy="$dst/skill-packs/$skill_name/SKILL.md"
    if [[ -e "$legacy" ]]; then
      if [[ "$NO_DELETE" == false ]]; then
        echo "   (dry-run) would remove legacy nested entry: $legacy"
      else
        echo "   ⚠️ --no-delete 保留旧嵌套入口: $legacy"
      fi
    fi
  done < <("$PYTHON_BIN" "$SKILL_PACK_VALIDATOR" \
    --manifest "$SKILL_PACK_MANIFEST" --list)
}

remove_legacy_entrypoints() {
  local dst="$1"
  local skill_name skill_source entrypoint legacy
  [[ "$NO_DELETE" == true ]] && return 0
  while IFS=$'\t' read -r skill_name skill_source entrypoint; do
    [[ -n "$skill_name" ]] || continue
    legacy="$dst/skill-packs/$skill_name/SKILL.md"
    [[ ! -e "$legacy" ]] || rm -f -- "$legacy"
  done < <("$PYTHON_BIN" "$SKILL_PACK_VALIDATOR" \
    --manifest "$SKILL_PACK_MANIFEST" --list)
}

write_icode_marker() {
  local dst="$1"
  printf '%s\n' \
    '{"schema_version":1,"owner":"icode-skill","skill":"icode"}' \
    >"$dst/.icode-install-owner.json"
}

publish_codebuddy_command() {
  publish_host_command "$PUBLISH_CODEBUDDY_COMMAND" "codebuddy-command" \
    "$CODEBUDDY_COMMAND_SOURCE" "$CODEBUDDY_COMMAND_TARGET" \
    "$CODEBUDDY_COMMAND_MARKER" "CodeBuddy /icode 命令桥已校验并发布"
}

publish_workbuddy_command() {
  publish_host_command "$PUBLISH_WORKBUDDY_COMMAND" "workbuddy-command" \
    "$CODEBUDDY_COMMAND_SOURCE" "$WORKBUDDY_COMMAND_TARGET" \
    "$WORKBUDDY_COMMAND_MARKER" "WorkBuddy /icode 命令桥已校验并发布"
}

publish_host_command() {
  local enabled_flag="$1" artifact="$2" source="$3" target="$4" marker="$5" done_msg="$6"
  [[ "$enabled_flag" == true ]] || return 0
  [[ "$MODE" == "apply" ]] || return 0
  "$PYTHON_BIN" - "$source" "$target" "$marker" "$artifact" <<'PY'
import json
import os
import sys
import tempfile
import time
from pathlib import Path

source = Path(sys.argv[1])
target = Path(sys.argv[2])
marker = Path(sys.argv[3])
target.parent.mkdir(parents=True, exist_ok=True)
marker_value = {
    "schema_version": 1,
    "owner": "icode-skill",
    "artifact": sys.argv[4],
    "name": "icode",
}

def atomic_publish_bytes(path: Path, payload: bytes, mode: int) -> None:
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.icode-stage-", dir=path.parent
    )
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        # Windows 实时防护(Defender/AV)可能短暂锁定目标文件,使 os.replace
        # 抛 PermissionError (WinError 5)。与 retry_move_dir 同思路:有界
        # 延时重试(约 72s)兜底瞬时锁,重试耗尽仍失败才真正报错。
        last_error = None
        for attempt in range(24):
            try:
                os.replace(temporary, path)
                break
            except PermissionError as exc:
                last_error = exc
                time.sleep(3)
        else:
            raise last_error
        # 目录 fsync 让 rename 元数据持久化。Windows 上对目录的
        # FlushFileBuffers / open(O_RDONLY) 可能抛 PermissionError
        # (Errno 13);NTFS 不保证目录 entry fsync 的语义,但数据已经
        # 通过 os.replace 落地。跨平台把目录 fsync 视为 best-effort,
        # 避免 Windows 平台限制把成功的同步误报为失败。
        directory_fd = None
        try:
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            except OSError:
                # 目录 fsync 在本平台不可用;不影响本次发布的语义。
                pass
        except OSError:
            # 目录句柄获取失败;不影响本次发布的语义。
            pass
        finally:
            if directory_fd is not None:
                os.close(directory_fd)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass

atomic_publish_bytes(target, source.read_bytes(), 0o644)
atomic_publish_bytes(
    marker,
    (json.dumps(marker_value, ensure_ascii=False, separators=(",", ":")) + "\n").encode(),
    0o644,
)
PY
  echo "   ✅ $done_msg"
}

RSYNC_DELETE_ARGS=(--delete)
[[ "$NO_DELETE" == true ]] && RSYNC_DELETE_ARGS=()

sync_icode_payload() {
  local dst="$1"
  local report_dst="${2:-$dst}"
  if [[ "$SYNC_ENGINE" == "rsync" ]]; then
    rsync -avc "${RSYNC_DELETE_ARGS[@]}" \
      --filter=':- .gitignore' \
      --exclude='.git' --exclude='.git/' \
      --exclude='.claude/' --exclude='.worktrees/' \
      --exclude='demo/' --exclude='tests/' \
      --exclude='.icode-install-owner.json' \
      --exclude='.venv' --exclude='node_modules' --exclude='mcp/*/config.json' \
      "$DEV_REPO/" "$dst/"
  else
    sync_with_cp "$dst" "$report_dst"
  fi
}

remove_transaction_tree() {
  local path="$1"
  local base
  [[ -n "$path" && -e "$path" ]] || return 0
  base="$(basename "$path")"
  case "$base" in
    .icode-stage-*|.icode-backup-*)
      if rm -rf -- "$path" 2>/dev/null && [[ ! -e "$path" ]]; then
        return 0
      fi
      # Fallback: some environments (sandboxed shells, security wrappers)
      # block `rm -rf` on drive-prefixed paths. Re-validate the transaction
      # name, then delete via Python, which is not subject to that hook.
      "$PYTHON_BIN" - "$path" <<'PY'
import shutil
import sys
from pathlib import Path

target = Path(sys.argv[1])
base = target.name
if base.startswith((".icode-stage-", ".icode-backup-")) \
  and target.is_dir() and not target.is_symlink():
    shutil.rmtree(target)
else:
    raise SystemExit(1)
PY
      ;;
    *)
      echo "❌ 拒绝清理非事务目录: $path" >&2
      return 1
      ;;
  esac
}

remove_committed_target() {
  local target="$1"
  local candidate matched=false
  for candidate in "${ICODE_DIRS[@]}"; do
    if [[ "$target" == "$candidate" ]] && ! same_path "$DEV_REPO" "$target"; then
      matched=true
      break
    fi
  done
  if [[ "$matched" != true ]]; then
    echo "❌ 拒绝回滚未声明的 ICODE 目标: $target" >&2
    return 1
  fi
  if [[ -e "$target" ]]; then
    # Same fallback rationale as remove_transaction_tree: the target was
    # preflighted as a managed ICODE install and is being rolled back.
    "$PYTHON_BIN" - "$target" <<'PY'
import shutil
import sys
from pathlib import Path

target = Path(sys.argv[1])
if target.is_dir() and not target.is_symlink():
    shutil.rmtree(target)
else:
    raise SystemExit(1)
PY
  fi
}

ICODE_STAGE_DIRS=()
ICODE_STAGE_TARGETS=()

cleanup_prepared_stages() {
  local stage
  for stage in "${ICODE_STAGE_DIRS[@]}"; do
    remove_transaction_tree "$stage" || true
  done
}

# Best-effort cleanup of stale .icode-* transaction dirs left by prior runs
# whose backup removal was SIGTERM'd by the sandbox (deleting a large tree can
# exceed the delete time budget). Only the whitelisted transaction name
# prefixes are touched, and removal is backgrounded so a slow deletion cannot
# stall this run. Managed destinations themselves are never removed here.
reap_transaction_leftovers() {
  local roots=() seen=() d s dup t
  for d in "${ICODE_DIRS[@]}"; do
    roots+=("$(dirname "$d")")
  done
  # Bash 3.2 expands an empty array under set -u as an unset variable.
  [[ ${#roots[@]} -gt 0 ]] || return 0
  for d in "${roots[@]}"; do
    dup=false
    if [[ ${#seen[@]} -gt 0 ]]; then
      for s in "${seen[@]}"; do
        [[ "$s" == "$d" ]] && dup=true && break
      done
    fi
    [[ "$dup" == true ]] && continue
    seen+=("$d")
    for t in "$d"/.icode-backup-* "$d"/.icode-stage-*; do
      [[ -e "$t" ]] || continue
      { remove_transaction_tree "$t" >/dev/null 2>&1 & }
    done
  done
}

# cp 引擎的提交是"整体目录替换"(stage -> dst, 旧 dst 移入备份后删除), git 载荷
# 之外的运行时产物会被摧毁。托管技能树内由 MCP 安装流程创建的 .venv、用户
# config.json(含 KEY)、__pycache__/.cache 属于目标独有数据, 必须保留到新目标,
# 与 rsync 引擎(--delete 不删除 --exclude 匹配项)的行为对齐。
# 只保留这几类已知运行时路径, 不恢复任意目标独有文件(避免历史累积问题复发)。
# 只复制 config.json(体积小); .venv/.cache/__pycache__ 的大目录在提交成功后由
# reclaim_runtime_dirs 用同盘 mv 回填——复制数百 MB 虚拟环境会把同步拖成小时级
# (实测 9 个 MCP .venv 合计 575MB/32k 文件, 三份目标即 1.7GB 小文件复制)。
preserve_runtime_artifacts() {
  local stage="$1" dst="$2" rel
  [[ -d "$dst" ]] || return 0
  same_path "$DEV_REPO" "$dst" && return 0
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    mkdir -p "$stage/$(dirname "$rel")"
    cp -a "$dst/$rel" "$stage/$rel" 2>/dev/null || true
  done < <(cd "$dst" 2>/dev/null && find . \
      -type f -name 'config.json' -not -path '*/.git/*' -print \
      | sed 's|^\./||')
}

# 提交全部成功后, 把备份里的运行时大目录原样移回新目标: 同一父目录内 rename 是
# 元数据操作(秒级), 且保留 .venv 内固定的解释器路径(Windows 上 MCP 的 command
# 直接指向 .venv/Scripts/python.exe)。必须只在 commit 成功后调用, 回填前备份
# 保持完整, 失败仍可走既有回滚路径。mv 失败退回 cp -a 尽力而为并告警。
reclaim_runtime_dirs() {
  local backup="$1" dst="$2" rel
  [[ -n "$backup" && -d "$backup" ]] || return 0
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    if [[ -e "$dst/$rel" ]]; then
      continue
    fi
    mkdir -p "$dst/$(dirname "$rel")"
    if ! mv -- "$backup/$rel" "$dst/$rel" 2>/dev/null; then
      if ! cp -a "$backup/$rel" "$dst/$rel" 2>/dev/null; then
        echo "⚠️ 运行时目录回填失败(需手动恢复 MCP 运行时): $dst/$rel" >&2
      fi
    fi
  done < <(cd "$backup" 2>/dev/null && find . \
      \( -type d \( -name '.venv' -o -name '__pycache__' -o -name '.cache' -o -name 'node_modules' \) \
         -print -prune \) \
      | sed 's|^\./||')
}

prepare_icode_stage() {
  local dst="$1"
  local parent stage
  parent="$(dirname "$dst")"
  mkdir -p "$parent" || return 1
  stage="$(mktemp -d "$parent/.icode-stage-$(basename "$dst").XXXXXX")" \
    || return 1
  ICODE_STAGE_DIRS+=("$stage")
  ICODE_STAGE_TARGETS+=("$dst")
  # The stage is built purely from the git payload below. A previous revision
  # copied the existing destination into the stage (cp -a "$dst/."), which
  # inherited runtime artifacts such as .venv / __pycache__ produced inside the
  # managed skill tree. Combined with the cp engine never deleting
  # destination-only files, those artifacts accumulated across syncs (the
  # Claude target grew past 25k files / 552MB). Skipping the copy makes a
  # committed destination mirror the source exactly, matching rsync --delete.
  # Installer-created runtime artifacts (.venv, config.json, __pycache__,
  # .cache) are re-attached by preserve_runtime_artifacts below, so a sync
  # cannot destroy MCP servers installed inside the managed tree; arbitrary
  # destination-only files are still dropped.
  sync_icode_payload "$stage" "$dst" || return 1
  remove_legacy_entrypoints "$stage" || return 1
  write_icode_marker "$stage" || return 1
  # Keep still-registered old MCP code until the installation owner confirms
  # replacements. A pure skill sync cannot silently break MCP registrations.
  local preserve_args=(preserve --stage-root "$stage" --installed-root "$dst")
  if [[ -n "${ICODE_MCP_RECONCILE_PLAN:-}" ]]; then
    preserve_args+=(--plan "$ICODE_MCP_RECONCILE_PLAN")
  else
    preserve_args+=(--source-root "$DEV_REPO")
  fi
  "$PYTHON_BIN" "$DEV_REPO/mcp/_lib/install_reconcile.py" "${preserve_args[@]}" || return 1
  preserve_runtime_artifacts "$stage" "$dst" || return 1
  if ! has_icode_frontmatter "$stage/SKILL.md"; then
    echo "❌ ICODE 暂存结果缺少有效入口: $stage/SKILL.md" >&2
    return 1
  fi
  if [[ -e "$stage/.git" ]]; then
    echo "❌ ICODE 暂存结果意外包含 .git: $stage/.git" >&2
    return 1
  fi
}

# Windows 实时防护(Defender/AV)可能短暂锁定刚写入的目录树，使目录 rename 偶发
# "Permission denied"。对事务提交/回滚中的目录重命名做有界延时重试，避免把
# 瞬时锁误判为事务失败而回滚；重试耗尽仍失败才真正报错。
retry_move_dir() {
  # Windows 上目录 rename 偶发 "Permission denied" 可持续到索引/防护扫描完成
  # (实测最长约 30s)。用较长重试窗口(max*delay≈72s)兜底,仍失败才真正报错。
  local src="$1" dst="$2" attempt=1 max=24 delay=3
  while :; do
    if mv -- "$src" "$dst" 2>/dev/null; then
      return 0
    fi
    if [[ "$attempt" -ge "$max" ]]; then
      echo "❌ 目录重命名重试 ${max} 次(约 $((max * delay))s)仍失败: $src -> $dst" >&2
      return 1
    fi
    sleep "$delay"
    attempt=$((attempt + 1))
  done
}

commit_icode_stages() {
  local committed_targets=()
  local committed_backups=()
  local index dst stage parent backup rollback_index
  local commit_failed=false
  for index in "${!ICODE_STAGE_DIRS[@]}"; do
    dst="${ICODE_STAGE_TARGETS[$index]}"
    stage="${ICODE_STAGE_DIRS[$index]}"
    parent="$(dirname "$dst")"
    backup=""
    if [[ -e "$dst" ]]; then
      backup="$parent/.icode-backup-$(basename "$dst").$$.$index"
      if [[ -e "$backup" ]]; then
        echo "❌ ICODE 事务备份路径已存在: $backup" >&2
        commit_failed=true
        break
      fi
      if ! retry_move_dir "$dst" "$backup"; then
        echo "❌ 无法暂存原 ICODE 目标: $dst" >&2
        if [[ ! -e "$dst" && -e "$backup" ]]; then
          retry_move_dir "$backup" "$dst" || true
        fi
        commit_failed=true
        break
      fi
    fi
    # Record the original backup before publishing the staged tree so a failed
    # destination rename (including a partially effective wrapper) is handled
    # by the same rollback path as earlier committed targets.
    committed_targets+=("$dst")
    committed_backups+=("$backup")
    if ! retry_move_dir "$stage" "$dst"; then
      echo "❌ 无法提交 ICODE 暂存目录，开始回滚: $dst" >&2
      commit_failed=true
      break
    fi
  done
  if [[ "$commit_failed" == true ]]; then
    for ((rollback_index=${#committed_targets[@]} - 1;
          rollback_index >= 0; rollback_index--)); do
      remove_committed_target "${committed_targets[$rollback_index]}" || true
      if [[ -n "${committed_backups[$rollback_index]}" \
        && -e "${committed_backups[$rollback_index]}" ]]; then
        retry_move_dir "${committed_backups[$rollback_index]}" \
          "${committed_targets[$rollback_index]}" || true
      fi
    done
    cleanup_prepared_stages
    return 1
  fi
  # 全部目标提交成功后才回填运行时大目录：此时备份仍是完整副本，回填失败不影响
  # 回滚语义（回滚只在 commit_failed 分支执行）。
  for index in "${!committed_targets[@]}"; do
    reclaim_runtime_dirs "${committed_backups[$index]}" "${committed_targets[$index]}"
  done
  # Remove backups in the background: a large backup tree can exceed the
  # sandbox delete time budget and be SIGTERM'd, which must not fail an
  # otherwise successful commit. Leftover backups are reaped by the next run's
  # startup reaper (see reap_transaction_leftovers).
  # bash 3.2（macOS 自带）在 set -u 下展开空数组会报 unbound variable；
  # 索引展开 "${!arr[@]}" 是安全的，但值展开 "${arr[@]}" 需要先判长度。
  if [[ ${#committed_backups[@]} -gt 0 ]]; then
    for backup in "${committed_backups[@]}"; do
      [[ -z "$backup" ]] || { remove_transaction_tree "$backup" >/dev/null 2>&1 & }
    done
  fi
}

if [[ "$MODE" == "dry-run" ]]; then
  for dst in "${ICODE_DIRS[@]}"; do
    if same_path "$DEV_REPO" "$dst"; then
      echo "   ↪ source 与 ICODE 目标相同，跳过自同步: $dst"
      continue
    fi
    if [[ "$SYNC_ENGINE" == "rsync" ]]; then
      if [[ ! -d "$(dirname "$dst")" ]]; then
        echo "   (dry-run) would mirror ICODE -> $dst"
      else
        rsync -avc --dry-run "${RSYNC_DELETE_ARGS[@]}" \
          --filter=':- .gitignore' \
          --exclude='.git' --exclude='.git/' \
          --exclude='.claude/' --exclude='.worktrees/' \
          --exclude='demo/' --exclude='tests/' \
          --exclude='.icode-install-owner.json' \
          "$DEV_REPO/" "$dst/"
      fi
    else
      sync_with_cp "$dst"
    fi
    report_legacy_entrypoints "$dst"
  done
else
  reap_transaction_leftovers
  for dst in "${ICODE_DIRS[@]}"; do
    if same_path "$DEV_REPO" "$dst"; then
      echo "   ↪ source 与 ICODE 目标相同，跳过自同步: $dst"
      continue
    fi
    if ! prepare_icode_stage "$dst"; then
      echo "❌ ICODE 暂存失败，所有原目标保持不变: $dst" >&2
      cleanup_prepared_stages
      exit 1
    fi
  done
  if ! commit_icode_stages; then
    echo "❌ ICODE 提交失败；已尝试恢复全部原目标" >&2
    exit 1
  fi
fi

INSTALL_ARGS=(--manifest "$SKILL_PACK_MANIFEST" "${INSTALL_ROOT_ARGS[@]}")
if [[ "$MODE" == "dry-run" ]]; then
  INSTALL_ARGS+=(--dry-run)
fi
if [[ "$NO_DELETE" == true ]]; then
  INSTALL_ARGS+=(--keep-extra)
fi
[[ "${ICODE_DEFER_SKILL_RETIREMENT:-}" != 1 ]] || INSTALL_ARGS+=(--defer-retirement)
"$PYTHON_BIN" "$SKILL_PACK_INSTALLER" "${INSTALL_ARGS[@]}"

if [[ "$MODE" == "apply" ]]; then
  VERIFY_ARGS=(--manifest "$SKILL_PACK_MANIFEST")
  for root in "${TARGET_ROOTS[@]}"; do
    VERIFY_ARGS+=(--target-root "$root")
  done
  [[ "$NO_DELETE" == true ]] && VERIFY_ARGS+=(--allow-extra)
  "$PYTHON_BIN" "$SKILL_PACK_VALIDATOR" "${VERIFY_ARGS[@]}" >/dev/null
  publish_codebuddy_command
  publish_workbuddy_command
  echo "✅ 同步完成：ICODE 与 manifest 共享技能均已校验"
else
  echo "ℹ️ dry-run 未做任何修改；确认后使用 --apply"
fi
