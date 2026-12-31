SolidWorks MCP - Windows 便携版
================================

一个 EXE 即可运行：内置 Python 与全部依赖，不需要单独安装 Python。
支持 SOLIDWORKS 2019 SP5 与 SOLIDWORKS 2024 SP5（Windows 10/11 x64）。

使用前请先启动 SOLIDWORKS 并打开/准备一个文档，保持 SOLIDWORKS 运行。


一、方式 A：本地 stdio（大多数 Agent 软件的“本地命令”）
-----------------------------------------------------------
在 Agent 软件的 MCP 配置中使用“本地命令 / stdio”，填写：

  命令 (command):  <本目录的完整路径>\solidworks-mcp.exe
  参数 (args):     （留空）
  环境变量:        可选 PYTHONIOENCODING=utf-8

示例（通用 mcpServers 格式，路径请改为实际解压目录）：

{
  "mcpServers": {
    "solidworks": {
      "command": "C:\\Tools\\solidworks-mcp\\solidworks-mcp.exe",
      "args": []
    }
  }
}

说明：
- 不要用 start-http.cmd 作为 stdio 命令；stdio 模式直接运行 solidworks-mcp.exe。
- MCP 工具的完整说明内置在 EXE 中，支持按需加载，共 110 个 CAD 工具。
- 每次升级只需替换 solidworks-mcp.exe。


二、方式 B：统一 URL（Streamable HTTP MCP）
------------------------------------------
适用：Agent 软件支持“添加 MCP 服务器 → URL / Streamable HTTP”，例如
Cherry Studio、Cursor、Claude 等支持远程 MCP 的客户端。

1) 仅本机使用（推荐，无需令牌）
   双击 start-http.cmd，或在命令行运行：

     solidworks-mcp.exe --transport streamable-http --host 127.0.0.1 --port 8765

   在 Agent 软件里填写：
     MCP URL:  http://127.0.0.1:8765/mcp
     认证:     无 (None)
   （如果客户端支持 Streamable HTTP / HTTP 远程 MCP，选择该类型；旧客户端可选 SSE，
     SSE 地址为 http://127.0.0.1:8765/sse，启动参数 --transport sse）

2) 局域网内其他电脑/其他 Agent 软件访问（带 Bearer 令牌）
   双击 start-http-lan.cmd。脚本会自动生成随机令牌并显示：

     MCP URL:      http://192.168.x.x:8765/mcp
     Bearer token: xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

   在 Agent 软件里填写：
     连接方式: URL
     URL:      http://<运行本程序的电脑IP>:8765/mcp
     认证:     Bearer 令牌 / Authorization: Bearer <上面显示的令牌>
     （或在请求头里添加：Authorization: Bearer <令牌>）

   也可以固定令牌：
     set SOLIDWORKS_MCP_HTTP_TOKEN=你的固定令牌
     start-http-lan.cmd
   或手动：
     solidworks-mcp.exe --transport streamable-http --host 0.0.0.0 --port 8765 --token 你的令牌

   安全提示：
   - 默认只监听 127.0.0.1，只有本机能访问。
   - 监听 0.0.0.0 时必须提供令牌（程序会拒绝无令牌的非回环监听）。
   - 令牌只通过 Authorization: Bearer 发送，不会写入日志。
   - 访问 URL 时需带 /mcp 路径；GET /healthz 可检查服务是否在线（不需要令牌）。
   - Windows 防火墙首次可能询问是否允许 Python/EXE 访问网络，仅局域网使用请勾选“专用网络”。

3) HTTPS（可选）
   若 Agent 软件只接受 https:// 地址，可在前面放一个 HTTPS 反向代理
   （例如 Caddy / Nginx / cloudflared），将 https://你的域名/mcp 转发到
   http://127.0.0.1:8765/mcp，并在代理或本程序上配置 Bearer 令牌。
   本程序也支持直接指定证书：
     solidworks-mcp.exe --transport streamable-http --host 0.0.0.0 --port 8765 ^
       --token 你的令牌 --ssl-certfile cert.pem --ssl-keyfile key.pem


三、常用命令
------------
  solidworks-mcp.exe --selftest
      在已运行的 SOLIDWORKS 上做 15 项自检（会创建临时文档并关闭，不保存）。

  solidworks-mcp.exe --help
      查看所有启动参数。

  selftest.cmd
      双击运行自检并暂停显示结果。

  start-http.cmd
      在本机 8765 端口启动统一 URL MCP 服务（无需令牌）。

  start-http-lan.cmd
      对局域网启动带随机/固定 Bearer 令牌的 MCP 服务。

API：
  POST /mcp        MCP Streamable HTTP 端点（需要 Bearer 令牌时带 Authorization 头）
  GET  /healthz    健康检查 JSON（公开）


四、Agent 软件配置速查
----------------------
1. 本地命令（stdio）：命令填 solidworks-mcp.exe 的绝对路径，参数留空。
2. 本机 URL：http://127.0.0.1:8765/mcp ，认证选“无”。
3. 局域网 URL：http://<本机IP>:8765/mcp ，认证选“Bearer 令牌”，粘贴令牌。
4. 客户端只支持 env 方式的 MCP 配置时，可用：
     {"command":"C:\\...\\solidworks-mcp.exe","args":[],"env":{}}
5. 示例配置文件在 examples 目录，可按客户端要求修改路径/地址。

注意：同一时间只让一个 MCP 服务/客户端操作同一个 SOLIDWORKS 会话时最稳定；
多个客户端可以同时连接同一个 HTTP 端点（工具调用会串行执行）。
SolidWorks MCP 不会替你启动 SOLIDWORKS。
