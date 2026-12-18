---
name: setup-transfer-clash
description: 一键部署与加速 VPS 四节点标准全栈：安装 3x-ui（自动初始化 VLESS-Reality 入站与默认客户端）+ 跨国高延迟内核调优 (BBR/fq) + Hysteria 2 (UDP 443 + 端口跳跃 + ACME 真证书/自签兜底) + 日本家宽裸机网关（自动池 + 日本钉死入口 + VLESS+WS+TLS 1.3 加密接入 + 30m 实测收割 + 1m watchdog）+ Clash 四节点统一订阅服务 (HTTP + HTTPS TLS 1.3 原生双监听)。当用户需要初始化 VPS、一键部署四节点、单独补装 HY2/日本家宽、学习 3x-ui 客户端配置或全栈巡检时使用此 skill。
argument-hint: "deploy | status"
disable-model-invocation: true
---

# setup-transfer-clash — 一键 VPS 四节点全栈部署与加速

> ⚠️ **法律声明**：本 Skill 仅供学习和研究目的使用。用户应遵守当地法律法规；对于用户违反当地法律的行为，开发者概不负责。

## 快速开始

```
/setup-transfer-clash deploy   # 全流程标准四节点部署：3x-ui + 内核调优 + Hysteria 2 + 日本家宽双节点 + 统一订阅
/setup-transfer-clash status   # 检查 3x-ui / BBR / HY2 / 日本家宽网关 / 证书 / 订阅服务全栈状态
```

## 文件与参考文档

- `scripts/full_deploy.py` — 一键四节点全栈部署/升级脚本（支持 `--only-sub` / `--only-hy2` / `--only-jp` / `--hy2-domain` / `--hy2-self-signed` / `--jp-edge-port` / SSH 密钥）
- `scripts/sub_server.py` — VPS 端四节点统一订阅服务（实时只读查询 3x-ui SQLite + 自动加载 HY2 与日本家宽双入口，支持 HTTP + HTTPS TLS 1.3 原生双监听）
- `scripts/status_check.py` — VPS 四节点全栈服务巡检脚本
- `references/3xui-guide.md` — **3x-ui 入站字段详解 & 新增/管理客户端保姆级教程**

## 核心能力

- **开箱即用（自动初始化 3x-ui）**：新 VPS 若无 VLESS-Reality 入站，自动生成标准入站（TCP 443 + `xtls-rprx-vision` + `xray x25519` 密钥对 + 8 组 ShortID + Sniffing）和 1 个默认客户端；已有入站则保持 0 影响跳过。
- **跨国高延迟内核调优（参考 `vpn-speed-harden`）**：BBR + `fq`/`mq` 自适应队列 + 32MB 缓冲 + `initcwnd 32` + 持久化 `net-tune-vpn.service` + **2GB Swap 保护**（`<=2GB` 内存自动创建 2GB `/swapfile` + `vm.swappiness=10` 防 OOM）。
- **Hysteria 2 暴力加速双节点**：
  - UDP 443（与 VLESS-Reality TCP 443 零冲突）+ `20000-50000 -> 443` UDP 端口跳跃抗晚高峰 QoS
  - 支持 **自有海外域名 + `acme.sh` Let's Encrypt ECDSA 真证书自动续签**，也支持无域名时**自签证书兜底**
  - Mihomo 客户端配置内置大 QUIC 接收窗口（`8MB/16MB/20MB/32MB`），解除高延迟单流限速
- **HTTP + HTTPS (TLS 1.3) 双监听订阅**：保留原有随机 HTTP 端口 0 影响兼容旧客户端，同时使用真证书在 **5 位随机端口 (10000-65535)** 提供原生 TLS 1.3 加密订阅（防 `2096` 等高频端口扫描），自动将 3x-ui 面板 `subURI` 指向该地址以便直接扫码，零 Nginx 内存开销。
- **极简 Mihomo 规则模板**：真实 IP 零维护、AI/Google 与 Google Play CDN 规则置于 `GEOSITE,cn,DIRECT` 之前并统一跟随 **`🔰 节点选择`**（既防止误掉入国内直连，又支持切日本家宽时 Google/AI 同步切日区）、`GEOSITE,private/cn,DIRECT` + `GEOIP,CN,DIRECT,no-resolve` 国内直连、P2P 进程直连、拒 UDP 443 (QUIC) 防跨国断流。
- **日本家宽双节点网关（默认标配，内置于 `full_deploy.py`）**：
  - 自动安装 `openvpn` + SHA-256 校验版 `mihomo v1.19.35`（兼容 `amd64` / `arm64`）与 `vpngate-auto-sub` 收割器，默认部署 `/opt/vpngate-gw/` 独立裸机网关（`MemoryMax=280M`、`CPUQuota=60%` 保护主力服务）；
  - 后端 `vpngate-gw` 强制仅监听 `127.0.0.1:18443/18444/9090`（零公网裸 Shadowsocks 暴露），前端 `vpngate-edge` 在 `TCP 2083` 提供 **VLESS+WS+TLS 1.3** 加密入口（复用已有真证书或自签证书），按 UUID 分流到 **`🇯🇵 日本家宽-自动池`**（每 30 分钟真 OpenVPN 实测换班 + 1 分钟 watchdog 防卡死）与 **`📌 日本家宽-钉死(注册专用)`**（`--risk-scoring` 优选低风控日本住宅 IP，fail-closed 防中途跳 IP）；
  - 与 `sub_server.py` 无缝打通，所有订阅链接默认下发完整四节点（`Hysteria2` + `VLESS-Reality` + `🇯🇵 日本家宽-自动池` + `📌 日本家宽-钉死(注册专用)`）。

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
