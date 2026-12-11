#!/usr/bin/env bash
# cheap-research 一键装/同步到 ~/.claude/skills/icode/mcp/cheap-research + 注册 MCP
# 使用:
#   ./install.sh                  # 增量同步+注册（开发期改完代码后跑这条同步）
#   ./install.sh --full           # 完整重装: 清旧 venv、删旧安装目录、重新同步
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
TARGET="${CHEAP_RESEARCH_TARGET:-$HOME/.claude/skills/icode/mcp/cheap-research}"

# 守卫: 防止脚本被复制到其他目录(如 /tmp)错误执行,导致污染 target。
# 合法工程根必须同时存在 server.py 和 providers/。
if [ ! -f "$HERE/server.py" ] || [ ! -d "$HERE/providers" ]; then
  echo "❌ 当前目录不是 cheap-research 工程根目录"
  echo "   source: $HERE"
  echo "   请 cd 到 mcp/cheap-research 目录后重跑"
  exit 1
fi

echo "📦 cheap-research 安装"
echo "   source: $HERE"
echo "   target: $TARGET"

# 完整重装模式
if [ "${1:-}" = "--full" ]; then
  echo "🧹 --full: 清旧 venv 与旧 target"
  rm -rf "$HERE/.venv" "$TARGET"
fi

# 1. 同步代码到 target (rsync 不存在则用 cp -u)
mkdir -p "$TARGET"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --delete \
    --exclude='.venv/' --exclude='__pycache__/' \
    --exclude='config.json' --exclude='.env' --exclude='.cache/' \
    "$HERE/" "$TARGET/"
else
  cd "$HERE"
  # 从已安装位置运行时 HERE 与 TARGET 同路径,同步是恒等操作:跳过同文件
  # cp,否则 `cp a a` 报 "are the same file" 使 set -e 中断安装。
  for f in $(find . -type f -not -path './.venv/*' -not -path '*/__pycache__/*' -not -path './config.json'); do
    dst="$TARGET/${f#./}"
    if [ "$HERE/${f#./}" = "$dst" ]; then
      continue
    fi
    mkdir -p "$(dirname "$dst")"
    cp "$f" "$dst"
  done
fi
echo "✅ 代码已同步到 $TARGET"
cd "$TARGET"

# 探测 Python 解释器,避免 Git Bash 下命中 WindowsApps 的 python3 stub。
# WindowsApps stub 跑 --version 无输出但 exit 0;真 Python 必有版本字符串。
# Linux/macOS 的 python3 --version 永远有输出,逻辑等价无副作用。
PYTHON_BIN=""
for _py in python3 py python; do
  if command -v "$_py" >/dev/null 2>&1; then
    _bin="$(command -v "$_py")"
    if [ -n "$("$_bin" --version 2>&1 | grep -i 'python')" ]; then
      PYTHON_BIN="$_bin"
      break
    fi
  fi
done
if [ -z "$PYTHON_BIN" ]; then
  echo "❌ 未找到可用的 python 或 python3"
  exit 1
fi

# 2. venv (在 target 里建, 解耦开发仓)
if [ ! -d "$TARGET/.venv" ]; then
  echo "📦 创建 venv..."
  if "$PYTHON_BIN" -m venv "$TARGET/.venv"; then
    :
  else
    echo "⚠ $PYTHON_BIN -m venv 失败,降级到 virtualenv"
    if ! "$PYTHON_BIN" -c "import virtualenv" 2>/dev/null; then
      echo "❌ virtualenv pip 包也未装。请二选一:"
      echo "   • sudo apt install python3.10-venv"
      echo "   • pip install --user virtualenv"
      echo "装好后重跑 ./install.sh"
      exit 1
    fi
    "$PYTHON_BIN" -m virtualenv "$TARGET/.venv"
  fi
fi

# 探测 venv 可执行目录
if [ -d "$TARGET/.venv/Scripts" ]; then
  PYBIN="$TARGET/.venv/Scripts"
else
  PYBIN="$TARGET/.venv/bin"
fi

echo "📦 装依赖..."
"$PYBIN/python" -m pip install --quiet --disable-pip-version-check -U pip

# pip 装包:清华源优先,fallback 默认 PyPI
pip_install() {
  if "$PYBIN/pip" install --quiet --disable-pip-version-check \
       -i https://pypi.tuna.tsinghua.edu.cn/simple "$@" 2>/dev/null; then
    return 0
  fi
  echo "⚠ 清华源装包失败,重试默认 PyPI..."
  "$PYBIN/pip" install --quiet --disable-pip-version-check "$@"
}
pip_install -r "$TARGET/requirements.txt"

# 3. 引导 config
if [ ! -f "$TARGET/config.json" ]; then
  cp "$TARGET/config.example.json" "$TARGET/config.json"
  echo ""
  echo "⚠️ 首次安装:已生成 $TARGET/config.json 模板"
  echo "👉 请编辑 $TARGET/config.json 填 base_url / api_key / model 后重启 Claude Code"
  echo ""
fi

# Git Bash resolves the .exe suffix; MCP hosts need the actual executable path.
PY="$("$PYBIN/python" -c 'import sys; print(sys.executable)')"
SERVER="$TARGET/server.py"

# 4. 传输适配器：回环被拦且 Node/npm 可用时注册共享 Node proxy
ADAPTER="fastmcp"
ENTRY_FILE=""
LIB_TARGET="$(dirname "$TARGET")/_lib"
if [ -f "$LIB_TARGET/transport_adapter.py" ]; then
  ADAPTER="$("$PYBIN/python" "$LIB_TARGET/transport_adapter.py" select \
    --override "${ICODE_MCP_ADAPTER:-auto}" --format value)" || {
    echo "❌ cheap-research adapter 选择失败" >&2
    exit 1
  }
  echo "   cheap-research adapter: $ADAPTER"
  if [ "$ADAPTER" = "node" ]; then
    if ! "$PYBIN/python" "$LIB_TARGET/transport_adapter.py" write-schema \
        --server "$SERVER" --config-env CHEAP_RESEARCH_CONFIG \
        --config "$TARGET/config.json" --output "$TARGET/tools_schema.json" >/dev/null; then
      echo "⚠️ cheap-research tools_schema.json 生成失败" >&2
      [ "${ICODE_MCP_ADAPTER:-auto}" != "auto" ] && exit 1
      ADAPTER="fastmcp"
    fi
    if [ "$ADAPTER" = "node" ] \
      && ! "$PYBIN/python" "$LIB_TARGET/transport_adapter.py" prepare-node >/dev/null; then
      echo "⚠️ cheap-research Node proxy 依赖安装失败" >&2
      [ "${ICODE_MCP_ADAPTER:-auto}" != "auto" ] && exit 1
      ADAPTER="fastmcp"
    fi
    if [ "$ADAPTER" = "node" ]; then
      ENTRY_FILE="$TARGET/.adapter-entry.json"
      if ! "$PYBIN/python" "$LIB_TARGET/transport_adapter.py" entry \
          --server-name cheap-research --server "$SERVER" \
          --config-env CHEAP_RESEARCH_CONFIG --config "$TARGET/config.json" \
          --schema "$TARGET/tools_schema.json" --python "$PY" \
          --output "$ENTRY_FILE" >/dev/null; then
        echo "❌ 无法生成 cheap-research Node proxy 入口" >&2
        exit 1
      fi
    fi
  elif [ "$ADAPTER" = "cli" ]; then
    echo "⚠️ cheap-research: 回环被拦且 Node/npm 不可用；保留 FastMCP 注册（会 fail-fast）" >&2
    ADAPTER="fastmcp"
  fi
fi

# 5. 注册到 ~/.claude.json
if [ -n "$ENTRY_FILE" ]; then
  "$PYTHON_BIN" "$LIB_TARGET/register_python_mcp.py" cheap-research \
    "$PY" "$SERVER" "$TARGET" CHEAP_RESEARCH_CONFIG --entry-file "$ENTRY_FILE"
  rm -f "$ENTRY_FILE"
else
  "$PYTHON_BIN" "$TARGET/scripts/register_mcp.py" "$PY" "$SERVER" "$TARGET"
fi
echo "   cheap-research adapter: $ADAPTER"

echo ""
echo "🎉 完成！"
echo "   装好: $TARGET"
echo "   修改工程内代码后, 再次跑 ./install.sh 增量同步即可。"
