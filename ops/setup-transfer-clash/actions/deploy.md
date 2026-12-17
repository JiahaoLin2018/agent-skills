# Action: deploy — 一键全流程四节点部署与无感升级

## 目标

一键完成 VPS 标准四节点全栈部署或无感升级：
1. 安装 3x-ui 并自动初始化标准 `VLESS-Reality` 入站 + 默认初始客户端（已有入站自动跳过，0 影响）。
2. 应用跨国高延迟内核调优（BBR + `fq`/`mq` + 32MB 缓冲 + `initcwnd 32` + 持久化 systemd）。
3. 部署 Hysteria 2（UDP 443 + `20000-50000` 端口跳跃 + `acme.sh` Let's Encrypt ECDSA 真证书或自签兜底）。
4. 部署日本家宽裸机网关（`openvpn` + SHA-256 校验版 `mihomo` + `vpngate-gw` 仅监听 `127.0.0.1` + `vpngate-edge` TCP `2083` VLESS+WS+TLS 1.3 加密入口 + 30 分钟实测收割 + 1 分钟 watchdog + 每日证书指纹重载）。
5. 部署/更新 Clash 四节点统一订阅服务（保留原 HTTP 随机端口，同时在 **5 位随机端口** 开启原生 HTTPS TLS 1.3 订阅，并自动同步 3x-ui 面板 `subURI` 方便直接扫码）。

## 执行步骤

### 场景 A：全新 VPS 四节点全流程部署（推荐配海外二级域名）

> 前置：在 Porkbun / Cloudflare 等 DNS 后台，把二级子域名（如 `hy.yourdomain.com`）添加一条 **A 记录**直指 VPS IP，**务必关闭 CDN 代理加速（灰云 / 仅 DNS）**。

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --hy2-domain hy.yourdomain.com
```

如暂时没有域名，可先用自签证书部署标准四节点：

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --hy2-self-signed
```

### 场景 B：已有 VPS 单独补装/更新日本家宽双节点网关

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-jp
```

### 场景 C：已有 3x-ui 的 VPS 补齐 BBR + HY2 + HTTPS 订阅

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-hy2 --hy2-domain hy.yourdomain.com
```

### 场景 D：仅更新 `sub_server.py` 订阅模板（保留原端口与配置）

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-sub
```

> 支持可选参数：`--host`、`--port`、`--user`、`--key`、`--password-file`、`--hy2-ports`、`--jp-edge-port`、`--tls-port`、`--new-port`、`--skip-hy2`、`--skip-jp`。所有修改前都会自动备份到 `/root/vpn-backups/<timestamp>/`。

## 执行流程

```
[0/6] 自动备份 (/root/vpn-backups/<timestamp>/)
[1/6] 检查/安装 3x-ui & 自动初始化默认 VLESS-Reality 入站（已有入站则跳过）
[2/6] 内核与网络调优 (99-xui-tune.conf + BBR + fq/mq + initcwnd 32 + net-tune-vpn.service)
[3/6] 部署 Hysteria 2 (UDP 443 + 20000-50000 跳跃 + acme.sh ECDSA 自动续签 / 自签兜底)
[4/6] 部署日本家宽网关 (vpngate-gw 仅 127.0.0.1 + vpngate-edge TCP 2083 TLS + 30m cron + 1m watchdog)
[5/6] 部署四节点统一订阅服务 (保留 HTTP 随机端口 + 5 位随机端口 HTTPS TLS 1.3 + 同步 3x-ui subURI)
[6/6] 输出四节点全栈部署报告与客户端订阅链接
```

## 部署后管理客户端

新 VPS 部署后即可直接使用输出的默认客户端订阅链接；如需新增/停用设备或了解 3x-ui 各项参数含义，请阅读 [../references/3xui-guide.md](../references/3xui-guide.md)。
