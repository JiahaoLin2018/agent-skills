# setup-transfer-clash — 一键 VPS 四节点全栈部署与加速

> ⚠️ **法律声明**：本 Skill 仅供学习和研究目的使用。用户应遵守当地法律法规；对于用户违反当地法律的行为，开发者概不负责。

一键部署 **VLESS-Reality (TCP 443 稳如老狗) + Hysteria 2 (UDP 443 + 端口跳跃晚高峰暴力提速) + 日本家宽双节点（自动池 + 钉死入口，30 分钟真隧道测活保鲜）** 四节点全栈架构，附带 3x-ui 自动初始化、跨国高延迟内核调优与原生 HTTP + HTTPS (TLS 1.3) Clash 四节点统一订阅服务。

## 安装

```bash
bash ops/setup-transfer-clash/install.sh
pip3 install paramiko
```

## 快速使用

### 1. 全流程一键部署（新 VPS，默认装齐四节点，部署完即可用）

```bash
# 带海外自有二级域名（推荐：自动签发 Let's Encrypt 真证书 + 5 位随机端口 HTTPS 订阅 + 四节点全栈）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --hy2-domain hy.yourdomain.com

# 无域名时用自签证书部署四节点全栈
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --hy2-self-signed

# 交互式引导（不带参数直接运行）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py
```

### 2. 已有 3x-ui VPS 无感升级（0 影响现有客户端）

```bash
# 为已有 VPS 补装/更新日本家宽双节点网关 + 统一四节点订阅（不动 3x-ui、调优与 HY2）
python3 ~/.claude/skills/setup-transfer-clash/scripts/full_deploy.py --only-jp

# 为已有 VPS 补装 BBR/fq 调优 + Hysteria 2 + HTTPS 订阅（不动已有入站）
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

> **云厂商防火墙放行提醒**：如使用 AWS / GCP / 阿里云 / 腾讯云轻量等自带外部安全组的 VPS，请在云控制台放行 **TCP 443**、**TCP 80**（ACME 续签）、**UDP 443**、**UDP 20000-50000**（HY2 端口跳跃）、**TCP 2083**（日本家宽 VLESS+WS+TLS 加密入口）以及部署报告输出的 **订阅端口** 和 **3x-ui 面板端口**。

- `🔰 节点选择` 标准包含四节点 + 直连：**`Hysteria2`**、**`VLESS-Reality`**、**`🇯🇵 日本家宽-自动池`**、**`📌 日本家宽-钉死(注册专用)`** 和 **`DIRECT`**，一条订阅随时切换。
- AI 与 Google 域名规则置于 `GEOSITE,cn,DIRECT` 之前并统一跟随 **`🔰 节点选择`**（防止误掉入国内直连，且切日本家宽时 Google/AI 同步走日区）。
- **日本家宽双节点使用纪律**：日常查资料/比价选 **`🇯🇵 日本家宽-自动池`**；严风控注册/登录时请把客户端切至 **全局模式（Global）** 并选中 **`📌 日本家宽-钉死(注册专用)`**（fail-closed 单点锁定，节点断线即停手防跳 IP）；重要账号、密码、支付切勿走志愿者家宽线路。
