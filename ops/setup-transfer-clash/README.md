# setup-transfer-clash — 一键 VPS 双节点部署与加速

> ⚠️ **法律声明**：本 Skill 仅供学习和研究目的使用。用户应遵守当地法律法规；对于用户违反当地法律的行为，开发者概不负责。

一键部署 **VLESS-Reality (TCP 443 稳如老狗) + Hysteria 2 (UDP 443 + 端口跳跃晚高峰暴力提速)** 双协议自建节点，附带 3x-ui 自动初始化、跨国高延迟内核调优与原生 HTTP + HTTPS (TLS 1.3) Clash 订阅服务（若本机部署了日本家宽网关 `vpngate-gw`，订阅自动联动注入 **`🇯🇵 日本家宽-自动池`** 与 **`📌 日本家宽-钉死(注册专用)`** 双入口）。

## 安装

```bash
bash ops/setup-transfer-clash/install.sh
pip3 install paramiko
```

## 快速使用

### 1. 全流程一键部署（新 VPS，部署完即可用）

```bash
# 带海外自有二级域名（推荐：自动签发 Let's Encrypt 真证书 + 5 位随机端口 HTTPS 订阅 + HY2 双节点）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --hy2-domain hy.yourdomain.com

# 无域名时用自签证书部署 HY2 双节点
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --hy2-self-signed

# 交互式引导（不带参数直接运行）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py
```

### 2. 已有 3x-ui VPS 无感升级（0 影响现有客户端）

```bash
# 为已有 VPS 补装 BBR/fq 调优 + Hysteria 2 + HTTPS 双节点订阅（不动已有入站和原 HTTP 端口）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-hy2 --hy2-domain hy.yourdomain.com

# 仅更新订阅模板与脚本（保留原端口与所有配置）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-sub
```

### 3. 全栈状态巡检

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/status_check.py
```

## 目录结构

```
setup-transfer-clash/
├── SKILL.md                  # Skill 主文档
├── README.md                 # 使用说明
├── CHANGELOG.md              # 更新日志
├── actions/
│   ├── deploy.md             # 部署与升级操作指引
│   └── status.md             # 巡检操作指引
├── references/
│   └── 3xui-guide.md         # 3x-ui 字段详解 & 新增/管理客户端教程
├── scripts/
│   ├── full_deploy.py        # 一键部署/调优/HY2/升级脚本
│   ├── status_check.py       # 服务状态巡检脚本
│   └── sub_server.py         # 双节点 HTTP+HTTPS(TLS1.3) 订阅服务
└── install.sh                # 安装脚本
```

## 3x-ui 客户端管理

新 VPS 部署完成后会**自动创建标准 `VLESS-Reality` 入站 + 1 个默认客户端**，直接拿到订阅链接即可导入 Clash Verge Rev 使用。  
如需给新设备添加客户端或了解每个配置项的意义，请查阅 [references/3xui-guide.md](references/3xui-guide.md)。

## 订阅地址与客户端推荐

* **HTTPS 加密订阅（推荐，TLS 1.3，5 位随机端口）**：`https://<hy2_domain>:<tls_port>/sub/<subId>`
* **HTTP 兼容订阅（保留原端口）**：`http://<server_ip>:<sub_port>/sub/<subId>`
* 部署完成后，也可以直接在 **3x-ui 面板 → 入站列表 → 客户端二维码** 扫码或一键复制上述订阅链接。

**推荐客户端（原生支持 Mihomo 内核 + Hysteria 2 端口跳跃 + 双节点规则）：**
* **macOS / Windows**：Clash Verge Rev / FlClash
* **Android**：FlClash / Clash Meta for Android (CMFA)
* **iOS / iPadOS**：Clash Mi（免费）/ Stash

> **云厂商防火墙放行提醒**：如使用 AWS / GCP / 阿里云 / 腾讯云轻量等自带外部安全组的 VPS，请在云控制台放行 **TCP 443**、**TCP 80**（ACME 续签）、**UDP 443**、**UDP 20000-50000**（HY2 端口跳跃）以及部署报告输出的 **订阅端口** 和 **3x-ui 面板端口**。

- `🔰 节点选择` 默认包含 **`Hysteria2`**、**`VLESS-Reality`** 和 **`DIRECT`**，随时一键切换。
- AI 与 Google 域名始终硬绑定 **`VLESS-Reality`**，兼顾高速与账号稳定。
- **日本家宽网关自动联动（可选）**：当服务器存在 `/opt/vpngate-gw/edge/secrets.json`（基于 `vpngate-auto-sub` 搭建的本地网关 + VLESS+WS+TLS 1.3 加密入口，后端仅监听 `127.0.0.1`）时，所有订阅链接会自动多出 **`🇯🇵 日本家宽-自动池`**（日常侦察/比价）与 **`📌 日本家宽-钉死(注册专用)`**（fail-closed 单点锁定；严风控注册时建议将客户端切至全局模式并选中钉死节点）；未部署时自动跳过。
