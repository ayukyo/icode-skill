"""注册一个无密钥的本地 Python MCP，或注册适配器生成的 entry。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from claude_registry import register


def _load_entry(path: Path) -> dict:
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"入口文件不可读: {exc}") from exc
    if (not isinstance(entry, dict) or not isinstance(entry.get("command"), str)
            or not isinstance(entry.get("args"), list)):
        raise ValueError("入口文件缺少 command/args")
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("python_path")
    parser.add_argument("server_path")
    parser.add_argument("cwd")
    parser.add_argument("config_env")
    parser.add_argument("--entry-file", type=Path,
                        help="adapter-generated entry JSON; overrides the Python entry")
    args = parser.parse_args()
    try:
        entry = (_load_entry(args.entry_file) if args.entry_file else {
            "command": args.python_path,
            "args": [args.server_path],
            "cwd": args.cwd,
            "env": {args.config_env: str(Path(args.cwd) / "config.json")},
        })
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1
    register(args.name, entry)
    kind = "adapter entry" if args.entry_file else "Python entry"
    print(f"✅ 已生成 {args.name} 启动条目（{kind}；配置仅保存路径，不保存密钥）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
