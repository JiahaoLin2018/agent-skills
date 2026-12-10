# Action: deploy — 一键全流程部署

## 目标

一键完成 VPS 全流程部署：安装 3x-ui + 开启 BBR + 部署/更新订阅服务。

## 执行步骤

### 全流程部署（新 VPS）

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py
```

### 仅更新订阅服务（已有 VPS 更新 Clash 配置模板）

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-sub
```

> 默认自动复用 `/opt/sub-server/config.conf` 中已有的 `SUB_PORT` 和限流配置，**不会导致现有 Clash 订阅地址失效**；如需更换随机端口，可额外传入 `--new-port`。

脚本会提示输入 SSH 连接信息（也支持 `--host` / `--port` / `--user` / `--key` 传参）：
- 服务器 IP（必填）
- SSH 端口（默认 22）
- 用户名（默认 root）
- 密码（留空则自动尝试本机 SSH 密钥）

### 执行流程

```
[1/4] 安装 3x-ui（--only-sub 时跳过）
  ├── 检测是否已安装
  ├── 下载官方安装脚本
  └── 自动应答完成安装

[2/4] 开启 BBR（--only-sub 时跳过）
  ├── 检查内核版本（需 4.9+）
  ├── 幂等写入 /etc/sysctl.d/99-bbr.conf
  └── 验证生效

[3/4] 部署订阅服务
  ├── 自动获取公网 IPv4
  ├── 复用已有端口，或首次部署生成未占用随机端口（10000-65535）
  ├── 上传 sub_server.py + 合并保留原 config.conf
  ├── 创建 systemd 服务
  ├── 开放防火墙端口（ufw / firewalld / iptables）
  └── 启动并验证 /ping 健康检查

[4/4] 输出部署报告（自动读取 3x-ui 真实面板端口与用户订阅链接）
```

### 输出示例

```
=======================================================
  ✅ 部署完成! — 部署报告
=======================================================

📋 服务器信息
  服务器 IP: 1.2.3.4
  主机名: vps-server
  操作系统: Debian GNU/Linux 12 (bookworm)
  内核版本: 6.1.0-18-amd64

🔧 服务状态
  3x-ui:     ✅ active (端口: 2053)
  BBR:       ✅ bbr
  订阅服务:   ✅ active (端口: 38472)

📡 订阅信息
  订阅地址: http://1.2.3.4:38472/sub/<subId>

👤 已配置用户
  • user@example.com: http://1.2.3.4:38472/sub/abc123def456

🌐 管理面板
  3x-ui: http://1.2.3.4:2053/
=======================================================
```

### 前置要求

- VPS 系统：Debian / Ubuntu（推荐）/ CentOS / Rocky / AlmaLinux
- 本地已安装 paramiko：`pip3 install paramiko`

### 配置模板特点

部署后的配置模板针对 Clash Verge Rev（Mihomo 内核）优化，具有以下特点：

| 特点 | 说明 |
|------|------|
| **真实 IP 模式** | 移除臃肿 Fake-IP 黑名单，零维护，局域网与向日葵不冲突 |
| **Sniffer 嗅探** | 识别 TLS/HTTP/QUIC 流量真实域名，跳过局域网与向日葵 |
| **AI 硬绑定** | OpenAI/Claude/Gemini 使用 `DOMAIN-SUFFIX` 硬绑定节点，不依赖第三方 geosite 分类 |
| **国内完整直连** | `GEOSITE,private/cn,DIRECT` 拦截国内域名 + `GEOIP,CN,DIRECT,no-resolve` 兜底国内纯 IP |
| **协议降级防断流** | 拒绝 UDP 443 (QUIC)，强制走稳定 TCP |
| **P2P 保护** | 常见 BT/下载客户端进程强制直连，保护 VPS 带宽 |

### 部署后操作

1. 登录 3x-ui 面板创建 VLESS-Reality 入站和用户
2. 复制部署报告中输出的用户订阅链接（`http://<ip>:<port>/sub/<subId>`）
3. 在 Clash Verge Rev 中导入订阅链接，内核选择 Mihomo
