# setup-transfer-clash — 一键 VPS 代理节点部署

> ⚠️ **法律声明**：本 Skill 仅供学习和研究目的使用。用户应遵守当地法律法规；对于用户违反当地法律的行为，开发者概不负责。

一键部署 VPS 代理节点：安装 3x-ui + 开启 BBR + 部署 VLESS-Reality 订阅转换服务。支持随机端口防扫描、升级保留原端口、线程安全限流，以及为 Clash Verge Rev（Mihomo 内核）定制的极简零维护配置模板。

## 安装

```bash
# 安装 skill
bash ops/setup-transfer-clash/install.sh

# 安装依赖
pip3 install paramiko
```

## 使用

### 一键部署

```
/setup-transfer-clash deploy
```

或直接运行脚本：

```bash
# 首次全流程部署
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py

# 仅更新订阅服务与 Clash 模板（保留原端口与配置）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-sub
```

脚本支持命令行传参（`--host` / `--port` / `--user` / `--key`）或交互式输入：
- 服务器 IP（必填）
- SSH 端口（默认 22）
- 用户名（默认 root）
- 密码（留空则自动尝试本机 SSH 密钥）

自动完成：
1. 安装 3x-ui 面板
2. 幂等开启 BBR 加速（`/etc/sysctl.d/99-bbr.conf`）
3. 部署订阅服务（首次随机未占用端口 10000-65535，升级自动复用原端口）
4. 输出部署报告（自动读取 3x-ui 真实面板端口与用户订阅链接）

### 检查状态

```
/setup-transfer-clash status
```

或直接运行：

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/status_check.py
```

## 目录结构

```
setup-transfer-clash/
├── SKILL.md                  # Skill 主文件
├── README.md                 # 使用说明
├── CHANGELOG.md              # 更新日志
├── actions/
│   ├── deploy.md             # 一键部署指引
│   └── status.md             # 状态检查指引
├── scripts/
│   ├── full_deploy.py        # 一键部署/更新脚本
│   ├── status_check.py       # 状态检查脚本
│   └── sub_server.py         # VPS 端订阅服务
└── install.sh                # 安装脚本
```

## 功能特点

| 特点 | 说明 |
|------|------|
| **一键部署/热更新** | 支持全流程初始化与 `--only-sub` 仅更新订阅模板，升级保留原端口 |
| **随机端口防扫描** | 10000-65535 随机生成并检测远程端口未占用 |
| **安全速率限制** | 线程安全滑动窗口 + 过期记录自动清理；仅对 `TRUSTED_PROXIES` 信任转发头 |
| **只读数据库 + 流量头** | 只读读取 3x-ui SQLite、过滤禁用用户，自动透传 `Subscription-Userinfo` 流量与到期时间 |
| **真实 IP 模式** | 移除臃肿 Fake-IP 黑名单，零维护，彻底兼容局域网与向日葵 |
| **Sniffer 嗅探** | 识别 TLS/HTTP/QUIC 真实域名，跳过局域网与远程控制软件 |
| **AI 硬绑定** | OpenAI/Claude/Gemini 用 `DOMAIN-SUFFIX` 强制走节点，不依赖第三方 geosite 分类 |
| **国内完整直连** | `GEOSITE,private/cn,DIRECT` 拦截国内域名 + `GEOIP,CN,DIRECT,no-resolve` 兜底纯 IP |
| **P2P 与断流优化** | BT/下载客户端强制直连保护 VPS 带宽；拒绝 UDP 443 (QUIC) 走稳定 TCP |

## 配置文件 (config.conf)

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| SERVER_IP | - | 服务器公网 IP |
| SUB_PORT | 随机 | 订阅服务端口 (10000-65535) |
| DB_PATH | /etc/x-ui/x-ui.db | 3x-ui 数据库路径 |
| LOG_FILE | /opt/sub-server/sub.log | 滚动日志文件路径 (5MB × 3) |
| REQUEST_TIMEOUT | 10 | 请求超时时间（秒） |
| RATE_LIMIT | 10 | 每个 IP 窗口内最大请求数 |
| RATE_WINDOW | 60 | 速率限制窗口（秒） |
| TRUSTED_PROXIES | 127.0.0.1,::1 | 允许读取 `X-Real-IP` / `X-Forwarded-For` 的反代来源 IP |

## 规则结构

```yaml
rules:
  # 0. P2P 保护：避免 P2P 流量占用 VPS 带宽
  - PROCESS-NAME,Thunder.exe,DIRECT
  - PROCESS-NAME,qBittorrent.exe,DIRECT
  # ...

  # 1. 协议降级：拒绝 UDP 443 (QUIC)，强制走稳定 TCP
  - AND,((NETWORK,UDP),(DST-PORT,443)),REJECT

  # 2. 局域网直连
  - GEOIP,lan,DIRECT,no-resolve

  # 3. AI 与 Google 专项 (硬绑定节点，防 IP 跳动)
  - DOMAIN-SUFFIX,openai.com,VLESS-Reality
  - DOMAIN-SUFFIX,chatgpt.com,VLESS-Reality
  - DOMAIN-SUFFIX,claude.ai,VLESS-Reality
  # ...

  # 4. 国内直连兜底 (域名优先 + 纯 IP 兜底)
  - GEOSITE,private,DIRECT
  - GEOSITE,cn,DIRECT
  - GEOIP,CN,DIRECT,no-resolve

  # 5. 终极兜底
  - MATCH,🔰 节点选择
```

## 订阅地址

部署成功后：

```
http://<server_ip>:<random_port>/sub/<subId>
```

在 Clash Verge Rev 中：订阅 → 新建 → 远程 → 填入订阅地址 → 保存导入。

## 常见问题

### 3x-ui 安装需要交互

脚本会尝试自动应答，但部分情况可能需要手动 SSH 执行：

```bash
bash <(curl -Ls https://raw.githubusercontent.com/MHSanaei/3x-ui/master/install.sh)
```

### 查看日志

```bash
ssh root@<server> "journalctl -u sub-server -f"
```

### 套 Nginx/Caddy 反代

默认已将 `127.0.0.1` 和 `::1` 加入 `TRUSTED_PROXIES`，本机 Nginx/Caddy 反代传入的 `X-Real-IP` / `X-Forwarded-For` 会自动识别；如果反代在另一台机器上，请在 `/opt/sub-server/config.conf` 中把反代 IP 追加到 `TRUSTED_PROXIES`。
