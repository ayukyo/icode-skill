# icode-device-observe

免 Key的嵌入式设备只读观测 MCP。仅允许配置中的命名 profile（fixture/SSH/ADB）、固定健康检查、白名单路径日志窗口和 SHA-256 对比。

它没有任意命令、部署、写文件、kill、重启或刷写工具。SSH 使用现有 ssh-agent/known_hosts 与 `BatchMode=yes`，配置中不保存密码或私钥。首次安装的 demo profile 只是占位，不会自动连接设备。

## 传输适配器（回环被拦）

安装器默认注册 FastMCP。若本机回环被 VPN/TUN/终端安全软件拦截，且 Node ≥18 + npm 可用，安装器自动改用共享 Node proxy（`mcp/_lib/node-proxy`）：生成 `tools_schema.json`，注册 node 入口，工具调用转发给 `mcp/_lib/fastmcp_worker.py`。本服务的工具都是同步函数，node 适配器下功能完整。可用 `ICODE_MCP_ADAPTER=fastmcp|node|auto` 覆盖。

