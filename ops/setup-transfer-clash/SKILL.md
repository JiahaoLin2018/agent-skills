---
name: setup-transfer-clash
description: 一键部署与加速 VPS 代理节点：安装 3x-ui（自动初始化 VLESS-Reality 入站与默认客户端）+ 跨国高延迟内核调优 (BBR/fq) + Hysteria 2 (UDP 443 + 端口跳跃 + ACME 真证书/自签兜底) + Clash 双节点订阅服务 (HTTP + HTTPS TLS 1.3 原生双监听)。当用户需要初始化 VPS、部署或升级 HY2 双节点、学习 3x-ui 客户端配置或检查服务状态时使用此 skill。
argument-hint: "deploy | status"
disable-model-invocation: true
---

# setup-transfer-clash — 一键 VPS 双节点部署与加速

> ⚠️ **法律声明**：本 Skill 仅供学习和研究目的使用。用户应遵守当地法律法规；对于用户违反当地法律的行为，开发者概不负责。

## 快速开始

```
/setup-transfer-clash deploy   # 全流程部署：3x-ui 自动初始化 + 内核调优 + Hysteria 2 + 双节点订阅
/setup-transfer-clash status   # 检查 3x-ui / BBR / HY2 / 证书 / 订阅服务运行状态
```

## 文件与参考文档

- `scripts/full_deploy.py` — 一键部署/升级脚本（支持 `--only-sub` / `--only-hy2` / `--hy2-domain` / `--hy2-self-signed` / SSH 密钥）
- `scripts/sub_server.py` — VPS 端双节点订阅服务（实时只读查询 3x-ui SQLite，支持 HTTP + HTTPS TLS 1.3 原生双监听）
- `scripts/status_check.py` — VPS 全栈服务巡检脚本
- `references/3xui-guide.md` — **3x-ui 入站字段详解 & 新增/管理客户端保姆级教程**

## 核心能力

- **开箱即用（自动初始化 3x-ui）**：新 VPS 若无 VLESS-Reality 入站，自动生成标准入站（TCP 443 + `xtls-rprx-vision` + `xray x25519` 密钥对 + 8 组 ShortID + Sniffing）和 1 个默认客户端；已有入站则保持 0 影响跳过。
- **跨国高延迟内核调优（参考 `vpn-speed-harden`）**：BBR + `fq`/`mq` 自适应队列 + 32MB 缓冲 + `initcwnd 32` + 持久化 `net-tune-vpn.service` + 1GB Swap 保护。
- **Hysteria 2 暴力加速双节点**：
  - UDP 443（与 VLESS-Reality TCP 443 零冲突）+ `20000-50000 -> 443` UDP 端口跳跃抗晚高峰 QoS
  - 支持 **自有海外域名 + `acme.sh` Let's Encrypt ECDSA 真证书自动续签**，也支持无域名时**自签证书兜底**
  - Mihomo 客户端配置内置大 QUIC 接收窗口（`8MB/16MB/20MB/32MB`），解除高延迟单流限速
- **HTTP + HTTPS (TLS 1.3) 双监听订阅**：保留原有随机 HTTP 端口 0 影响兼容旧客户端，同时使用真证书在 **5 位随机端口 (10000-65535)** 提供原生 TLS 1.3 加密订阅（防 `2096` 等高频端口扫描），自动将 3x-ui 面板 `subURI` 指向该地址以便直接扫码，零 Nginx 内存开销。
- **极简 Mihomo 规则模板**：真实 IP 零维护、AI/Google 硬绑定 `VLESS-Reality`（防风控）、`GEOSITE,private/cn,DIRECT` + `GEOIP,CN,DIRECT,no-resolve` 国内直连、P2P 进程直连、拒 UDP 443 (QUIC) 防跨国断流。
- **日本家宽网关双节点自动联动（可选）**：当本机部署了基于 `vpngate-auto-sub` 的日本家宽裸机网关且存在 `/opt/vpngate-gw/edge/secrets.json`（VLESS+WS+TLS 1.3 加密入口，后端仅监听 `127.0.0.1` 零裸 SS 暴露）时，`sub_server.py` 自动像 Hysteria 2 一样为所有订阅动态注入 **`🇯🇵 日本家宽-自动池`**（30 分钟真 OpenVPN 实测换班 + watchdog 防卡死）与 **`📌 日本家宽-钉死(注册专用)`**（fail-closed 单点锁定，注册/登录防中途跳 IP）；未部署网关的机器自动跳过，保持零侵入兼容。

## 配置文件 (`/opt/sub-server/config.conf`)

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `SERVER_IP` | 自动获取 | 服务器公网 IPv4（用于 VLESS-Reality 直连） |
| `SUB_PORT` | 随机 (复用已有) | HTTP 订阅端口 (10000-65535) |
| `DB_PATH` | `/etc/x-ui/x-ui.db` | 3x-ui 数据库路径（只读打开） |
| `PROFILE_NAME` | `Buddy` | Clash 订阅显示名称前缀 |
| `HY2_DOMAIN` | 空 | HY2 绑定的海外二级域名（留空则单节点或自签 IP 模式） |
| `HY2_PORT` / `HY2_PORTS` | `443` / `20000-50000` | HY2 UDP 监听端口与端口跳跃段 |
| `HY2_PASSWORD` | 随机 32 位 hex | HY2 认证密码（填写后自动开启双节点下发） |
| `TLS_PORT` / `TLS_CERT` / `TLS_KEY` | 5 位随机 (10000-65535) / 证书路径 | 可选 HTTPS TLS 1.3 原生加密订阅配置（升级默认复用） |
| `RATE_LIMIT` / `RATE_WINDOW` | `10` / `60` | 线程安全滑动窗口限流 |
| `TRUSTED_PROXIES` | `127.0.0.1,::1` | 允许读取转发头的受信任反代来源 IP |

## 常用运维命令

```bash
systemctl status x-ui hysteria-server sub-server net-tune-vpn
systemctl status vpngate-gw vpngate-edge vpngate-watchdog.timer  # 若启用日本家宽网关
journalctl -u sub-server -f
journalctl -u hysteria-server -f
```
