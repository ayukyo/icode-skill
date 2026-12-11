#!/usr/bin/env bash
# 共享安装器: install_local_python_mcp.sh <name> <config-env> <source-dir> [--full]
set -e

NAME="${1:?缺少 MCP 名称}"
CONFIG_ENV="${2:?缺少配置环境变量名}"
SOURCE_DIR="${3:?缺少源码目录}"
MODE="${4:-}"
TARGET_BASE="${ICODE_MCP_TARGET_BASE:-$HOME/.claude/skills/icode/mcp}"
TARGET="$TARGET_BASE/$NAME"
LIB_SOURCE="$(cd "$SOURCE_DIR/../_lib" && pwd)"
LIB_TARGET="$TARGET_BASE/_lib"

if [ ! -f "$SOURCE_DIR/server.py" ] || [ ! -f "$SOURCE_DIR/tools_manifest.json" ]; then
  echo "❌ $NAME 源码目录缺少 server.py 或 tools_manifest.json: $SOURCE_DIR" >&2
  exit 1
fi
if [ "$TARGET" = "/" ] || [ "$TARGET" = "$HOME" ] || [ "$(basename "$TARGET")" != "$NAME" ]; then
  echo "❌ 拒绝不安全的安装目标: $TARGET" >&2
  exit 1
fi
_py_ok() { [ "$("$@" -c 'print(1)' 2>/dev/null)" = "1" ]; }
if [ "$NAME" = "icode-local" ]; then
  PROFILE_PYTHON=()
  if [ -n "${ICODE_PYTHON_BIN:-}" ] && _py_ok "$ICODE_PYTHON_BIN"; then
    PROFILE_PYTHON=("$ICODE_PYTHON_BIN")
  elif _py_ok python3; then
    PROFILE_PYTHON=(python3)
  elif _py_ok python; then
    PROFILE_PYTHON=(python)
  elif _py_ok py -3; then
    PROFILE_PYTHON=(py -3)
  fi
  if [ ${#PROFILE_PYTHON[@]} -eq 0 ]; then echo "Python is required for local profile preflight" >&2; exit 1; fi
  "${PROFILE_PYTHON[@]}" "$SOURCE_DIR/profile.py" preflight --target "$TARGET" \
    --hosts "${ICODE_MCP_SELECTED_HOSTS:-claude}"
fi
if [ "$MODE" = "--full" ]; then
  if [ "$NAME" = "icode-local" ]; then
    # Rebuild the one runtime without destroying the validated module profile.
    rm -rf "$TARGET/.venv"
  else
    rm -rf "$TARGET/.venv" "$TARGET"
  fi
elif [ -n "$MODE" ]; then
  echo "❌ 不支持的参数: $MODE" >&2
  exit 2
fi

mkdir -p "$TARGET" "$LIB_TARGET"
if command -v rsync >/dev/null 2>&1; then
  delete_args=(--delete)
  # A unified profile can reference custom config files inside this directory.
  [ "$NAME" != "icode-local" ] || delete_args=()
  rsync -a "${delete_args[@]}" --exclude='.venv/' --exclude='__pycache__/' --exclude='node_modules/' --exclude='config.json' "$SOURCE_DIR/" "$TARGET/"
  rsync -a --delete --exclude='__pycache__/' --exclude='node_modules/' "$LIB_SOURCE/" "$LIB_TARGET/"
else
  # 从已安装位置运行时 SOURCE_DIR 与 TARGET 可能同路径(顶层 install.sh
  # 调用的是已安装副本),此时同步是恒等操作:跳过同文件 cp,否则
  # `cp a a` 报 "are the same file" 使 set -e 中断安装。
  while IFS= read -r -d '' source; do
    relative="${source#"$SOURCE_DIR"/}"
    destination="$TARGET/$relative"
    if [ "$source" = "$destination" ]; then
      continue
    fi
    mkdir -p "$(dirname "$destination")"
    cp "$source" "$destination"
  done < <(find "$SOURCE_DIR" -type f -not -path '*/.venv/*' -not -path '*/__pycache__/*' -not -path '*/node_modules/*' -not -name config.json -print0)
  while IFS= read -r -d '' source; do
    relative="${source#"$LIB_SOURCE"/}"
    destination="$LIB_TARGET/$relative"
    if [ "$source" = "$destination" ]; then
      continue
    fi
    mkdir -p "$(dirname "$destination")"
    cp "$source" "$destination"
  done < <(find "$LIB_SOURCE" -type f -not -path '*/__pycache__/*' -not -path '*/node_modules/*' -print0)
fi
if [ "$NAME" = "icode-local" ]; then
  "${PROFILE_PYTHON[@]}" "$SOURCE_DIR/stage_payload.py" --source "$SOURCE_DIR" --target "$TARGET"
fi
if [ ! -f "$TARGET/config.json" ]; then
  cp "$TARGET/config.example.json" "$TARGET/config.json"
fi

PYTHON_BIN=()
if [ "$NAME" = "icode-local" ]; then
  # Freeze the validated command, including a possible py -3 launcher prefix.
  PYTHON_BIN=("${PROFILE_PYTHON[@]}")
else
  # Windows may expose a python3 stub without a real interpreter; validate by
  # output and keep the py launcher as the last resort.
  if [ -n "${ICODE_PYTHON_BIN:-}" ] && _py_ok "$ICODE_PYTHON_BIN"; then
    PYTHON_BIN=("$ICODE_PYTHON_BIN")
  elif _py_ok python3; then
    PYTHON_BIN=(python3)
  elif _py_ok python; then
    PYTHON_BIN=(python)
  elif _py_ok py -3; then
    PYTHON_BIN=(py -3)
  fi
fi
if [ ${#PYTHON_BIN[@]} -eq 0 ]; then
  echo "❌ 未找到可用 Python" >&2
  exit 1
fi
if [ ! -d "$TARGET/.venv" ]; then
  "${PYTHON_BIN[@]}" -m venv "$TARGET/.venv"
fi
if [ -x "$TARGET/.venv/bin/python" ]; then
  VENV_PY="$TARGET/.venv/bin/python"
  VENV_PIP="$TARGET/.venv/bin/pip"
else
  VENV_PY="$TARGET/.venv/Scripts/python.exe"
  VENV_PIP="$TARGET/.venv/Scripts/pip.exe"
fi
"$VENV_PIP" install --quiet --disable-pip-version-check -r "$TARGET/requirements.txt"
if [ "$NAME" = "icode-local" ]; then
  "${PYTHON_BIN[@]}" "$TARGET/profile.py" setup-profile --target "$TARGET" \
    --hosts "${ICODE_MCP_SELECTED_HOSTS:-claude}"
fi

# Transport adapter selection. FastMCP stays the default; Node proxy is used
# only when the loopback guard reports a blocked/unknown loopback and Node+npm
# are usable. The CLI remains the manual fallback when neither is available.
ADAPTER="fastmcp"
ENTRY_FILE=""
if [ "$NAME" = "icode-local" ]; then
  ADAPTER="$("$VENV_PY" "$TARGET/adapter.py" select --target "$TARGET" \
    --override "${ICODE_LOCAL_ADAPTER:-auto}" --format value)" || {
    echo "❌ icode-local adapter 选择失败" >&2
    exit 1
  }
  echo "   icode-local adapter: $ADAPTER"
  case "$ADAPTER" in
    fastmcp) ;;
    node)
      if ! "$VENV_PY" "$TARGET/adapter.py" write-schema --target "$TARGET" >/dev/null; then
        echo "⚠️ tools_schema.json 生成失败" >&2
        if [ "${ICODE_LOCAL_ADAPTER:-auto}" != "auto" ]; then exit 1; fi
        ADAPTER="cli"
      fi
      if [ "$ADAPTER" = "node" ] \
        && ! "$VENV_PY" "$TARGET/adapter.py" prepare-node --target "$TARGET" >/dev/null; then
        echo "⚠️ Node proxy 依赖安装失败" >&2
        if [ "${ICODE_LOCAL_ADAPTER:-auto}" != "auto" ]; then exit 1; fi
        ADAPTER="cli"
      fi
      if [ "$ADAPTER" = "node" ]; then
        ENTRY_FILE="$TARGET/.adapter-entry.json"
        if ! "$VENV_PY" "$TARGET/adapter.py" entry --target "$TARGET" \
            --python "$VENV_PY" --output "$ENTRY_FILE" >/dev/null; then
          echo "❌ 无法生成 Node proxy 入口" >&2
          exit 1
        fi
      fi
      ;;
    cli) ;;
    *)
      echo "❌ 未知 adapter: $ADAPTER" >&2
      exit 1
      ;;
  esac
  if [ "$ADAPTER" = "cli" ]; then
    # The orchestrated install still verifies a managed registration. Keep the
    # fail-fast FastMCP entry and surface the working CLI path; automated
    # unregistration belongs to the reconcile finish milestone.
    echo "⚠️ icode-local: 回环被拦且 Node/npm 不可用；保留 FastMCP 注册（会 fail-fast），请使用 $TARGET/cli.py" >&2
    ADAPTER="fastmcp"
  fi
elif [ "$NAME" = "cheap-research" ] || [ "$NAME" = "icode-device-observe" ] \
  || [ "$NAME" = "icode-mail-observe" ]; then
  ADAPTER="$("$VENV_PY" "$LIB_TARGET/transport_adapter.py" select \
    --override "${ICODE_MCP_ADAPTER:-auto}" --format value)" || {
    echo "❌ $NAME adapter 选择失败" >&2
    exit 1
  }
  echo "   $NAME adapter: $ADAPTER"
  if [ "$ADAPTER" = "node" ]; then
    if ! "$VENV_PY" "$LIB_TARGET/transport_adapter.py" write-schema \
        --server "$TARGET/server.py" --config-env "$CONFIG_ENV" \
        --config "$TARGET/config.json" --output "$TARGET/tools_schema.json" >/dev/null; then
      echo "⚠️ $NAME tools_schema.json 生成失败" >&2
      if [ "${ICODE_MCP_ADAPTER:-auto}" != "auto" ]; then exit 1; fi
      ADAPTER="fastmcp"
    fi
    if [ "$ADAPTER" = "node" ] \
      && ! "$VENV_PY" "$LIB_TARGET/transport_adapter.py" prepare-node >/dev/null; then
      echo "⚠️ $NAME Node proxy 依赖安装失败" >&2
      if [ "${ICODE_MCP_ADAPTER:-auto}" != "auto" ]; then exit 1; fi
      ADAPTER="fastmcp"
    fi
    if [ "$ADAPTER" = "node" ]; then
      ENTRY_FILE="$TARGET/.adapter-entry.json"
      if ! "$VENV_PY" "$LIB_TARGET/transport_adapter.py" entry \
          --server-name "$NAME" --server "$TARGET/server.py" \
          --config-env "$CONFIG_ENV" --config "$TARGET/config.json" \
          --schema "$TARGET/tools_schema.json" --python "$VENV_PY" \
          --output "$ENTRY_FILE" >/dev/null; then
        echo "❌ 无法生成 $NAME Node proxy 入口" >&2
        exit 1
      fi
    fi
  elif [ "$ADAPTER" = "cli" ]; then
    # These servers have no standalone CLI fallback; keep the fail-fast
    # FastMCP registration rather than registering a non-existent adapter.
    echo "⚠️ $NAME: 回环被拦且 Node/npm 不可用；保留 FastMCP 注册（会 fail-fast）" >&2
    ADAPTER="fastmcp"
  fi
fi

REGISTER_ARGS=("$NAME" "$VENV_PY" "$TARGET/server.py" "$TARGET" "$CONFIG_ENV")
[ -z "$ENTRY_FILE" ] || REGISTER_ARGS+=(--entry-file "$ENTRY_FILE")
"${PYTHON_BIN[@]}" "$LIB_TARGET/register_python_mcp.py" "${REGISTER_ARGS[@]}"
[ -z "$ENTRY_FILE" ] || rm -f "$ENTRY_FILE"
echo "🎉 $NAME 安装完成: $TARGET (adapter=$ADAPTER)"
