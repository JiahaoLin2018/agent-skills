# setup-transfer-clash — 更新日志

## 2026-12-18 (v3.1): 小内存 VPS 默认 Swap 保护升级至 2GB

- `scripts/full_deploy.py`:
  - 将小内存自动 Swap 保护从 `<=1GB 内存建 1GB Swap` 升级为 **`<=2GB 内存自动创建 2GB /swapfile`**（配套已有 `vm.swappiness = 10`）
  - 增加系统盘可用空间安全检查（剩余 `>= 4GB` 才创建）及 `fallocate` 失败自动回退 `dd` 兜底，避免部分虚拟化文件系统报错或撑爆系统盘
- `SKILL.md`: 同步更新 2GB Swap 保护说明

---

## 2026-12-17 (v3): 升级为标准四节点全栈部署（内置日本家宽网关自动池 + 钉死入口）

**重大升级（日本家宽双节点成为默认标配，不再作为外部可选组件）**

- `scripts/full_deploy.py`:
  - 新增 `deploy_jp_home_gateway()` 作为全流程 `[4/6]` 必装步骤：自动安装 `openvpn` + SHA-256 校验版 `mihomo v1.19.35`（支持 `x86_64` / `aarch64`）+ `vpngate-auto-sub` 脚本（强制修补仅绑定 `127.0.0.1`，公网零裸 SS 暴露）
  - 自动部署前端加密入口 `vpngate-edge`（TCP `2083` VLESS+WS+TLS 1.3，复用已有真证书或 HY2 自签证书，按 UUID 分流到自动池与钉死入口），配置 `MemoryMax`/`CPUQuota` 硬限额、30 分钟 `harvest` cron（JP + `--risk-scoring`）、1 分钟 `vpngate-watchdog.timer` 与每日只读证书指纹重载（不改动 `acme.sh`）
  - 新增 `--only-jp`（单独补装/更新日本家宽网关）、`--jp-edge-port`（自定义加密入口端口）与 `--skip-jp`（紧急排障）；自动备份新增 `jp-edge-secrets.json` 与 `harvest_state.json`
- `scripts/sub_server.py`:
  - 新增 `get_jp_home_proxy_config()` 与 `format_jp_home_yaml()`（兼容真证书与自签证书 `skip_cert_verify`），所有订阅默认输出四节点：**`Hysteria2`** + **`VLESS-Reality`** + **`🇯🇵 日本家宽-自动池`** + **`📌 日本家宽-钉死(注册专用)`**
  - 将 16 条 AI 与 Google 域名规则保留在 `GEOSITE,cn,DIRECT` 之前防误掉入国内直连，并将出口目标由硬绑定 `VLESS-Reality` 改为跟随 **`🔰 节点选择`**，使切换日本家宽时 Google/AI 同步切至日区
- `scripts/status_check.py`:
  - 新增 `🇯🇵 日本家宽网关` 全栈巡检段：核对 `vpngate-gw` / `vpngate-edge` / `vpngate-watchdog.timer` 状态、后端 `127.0.0.1` 隔离、当前日本钉死 IP 与风险分、watchdog 探活计数与最新收割摘要
- `SKILL.md` / `README.md` / `actions/deploy.md` / `actions/status.md`: 全面升级为四节点标准架构文档

---

## 2026-12-11 (v2): 双节点加速 (Hysteria 2 + Reality)、3x-ui 自动初始化与 HTTPS TLS 1.3 订阅

**重大新功能**

- `scripts/full_deploy.py`:
  - **3x-ui 自动初始化**：新 VPS 若无启用的 VLESS-Reality 入站，自动调用 `xray x25519` 生成密钥对、8 组 ShortID，创建 TCP 443 + `xtls-rprx-vision` + Sniffing 标准入站及 1 个默认客户端（已有入站自动跳过，保证 0 影响）
  - **跨国高延迟内核调优**（参考 `vpn-speed-harden`）：写入 `/etc/sysctl.d/99-xui-tune.conf`（BBR + `fq` + 32MB 缓冲 + `tcp_mtu_probing=2` + `tcp_reordering=16`），自动适配单队列 `fq` / 多队列 `mq`，持久化 `net-tune-vpn.service`（含 `initcwnd 32` 与 UDP 端口跳跃），自动为 <=1GB 内存添加 1GB Swap 保护
  - **一键部署 Hysteria 2**：UDP 443 + `20000-50000 -> 443` 端口跳跃 + 伪装站点；同时支持自有海外域名 `acme.sh` Let's Encrypt ECDSA 真证书自动续签（`--hy2-domain`）与无域名自签证书兜底（`--hy2-self-signed`）
  - **3x-ui 面板订阅二维码联动 & 5 位随机 HTTPS 端口**：HTTPS TLS 1.3 订阅端口改用 5 位随机端口 (`10000-65535`，防 `2096` 高频扫描，重装默认复用，新增 `--new-tls-port`)；自动将 3x-ui 官方订阅监听收拢至 `127.0.0.1:2097`（零公网暴露）并设置 `subURI` 指向 `sub-server`，在 3x-ui 面板点击客户端二维码即可直接扫码/复制双节点 HTTPS 订阅链接
  - 新增 `--only-hy2`、`--password-file` 与全量修改前自动备份到 `/root/vpn-backups/`
- `scripts/sub_server.py`:
  - **修复 Google Play 分流死锁**：在 `GEOSITE,cn,DIRECT` 之前加入 `gvt1/2/3.com`、`ggpht.com`、`xn--ngstr-lra8j.com`、`googleapis.cn`、`dl.google.com` 走 `🔰 节点选择`（支持 Hysteria2 满速下载，避免海外 VPS 回连中国 GGC 节点超时）
  - **双节点动态下发**：自动输出 `Hysteria2`（含端口跳跃与 `8MB/16MB/20MB/32MB` 大 QUIC 窗口调优）+ `VLESS-Reality`（IP 直连 + `xudp`），AI/Google 仍硬绑定 `VLESS-Reality`；未配 HY2 时无缝回退单节点
  - **原生 HTTP + HTTPS (TLS 1.3) 双监听**：保留原 HTTP 随机端口 0 影响兼容，同时在 5 位随机 `TLS_PORT` 启用原生 TLS 1.3 加密订阅，零 Nginx 内存开销
  - 新增 `geodata-mode: true`、`geo-auto-update: true` 与 `PROFILE_NAME` 持久化兼容
- `references/3xui-guide.md`: 新增 3x-ui 入站与客户端全字段释义及新增/停用客户端教程
- `scripts/status_check.py`: 新增 BBR/qdisc、`hysteria-server`、UDP 端口跳跃、ACME 证书到期时间及 HTTPS 双监听巡检

---

## 2026-12-11: 修复国内分流与部署脚本缺陷，全面安全与健壮性优化

**Bug 修复**

- `scripts/sub_server.py`:
  - **修复国内域名全走代理问题**：在 `GEOIP,CN,DIRECT,no-resolve` 前补齐 `GEOSITE,private,DIRECT` 与 `GEOSITE,cn,DIRECT`，避免系统代理模式下域名请求因 `no-resolve` 全部穿透至 `MATCH`
  - **修复 YAML 类型误解析风险**：`PROXY_TEMPLATE` 中 `server` / `uuid` / `flow` / `servername` / `network` / `public-key` / `short-id` / `client-fingerprint` 强制加双引号并转义，防止纯数字或科学计数法 `short-id` 解析异常
  - **修复速率限制并发安全与内存泄漏**：引入 `threading.Lock` 保护滑动窗口，并在超过 IP 上限时自动清理过期记录
  - **修复伪造转发头绕过限流**：新增 `TRUSTED_PROXIES`（默认 `127.0.0.1,::1`），仅当来源 IP 在信任列表中时才读取 `X-Real-IP` / `X-Forwarded-For`
  - 补充 `RATE_LIMIT` / `RATE_WINDOW` / `TRUSTED_PROXIES` 环境变量覆盖与默认配置写入
- `scripts/full_deploy.py`:
  - **修复 `get_users()` 运行时崩溃**：修复外层 f-string 未转义 `{email}` / `{sub_id}` 导致的 `NameError`
  - **修复重装覆盖订阅端口**：重装/更新时默认复用 `/opt/sub-server/config.conf` 已有 `SUB_PORT` 和限流配置（新增 `--new-port` 按需轮换）
  - **修复 3x-ui 面板端口硬编码**：改为从 `x-ui.db` 读取真实 `webPort` 与 `webBasePath`

**功能与健壮性优化**

- `scripts/sub_server.py`:
  - 3x-ui 数据库改为只读 URI 模式打开，自动过滤已禁用的用户（`enable=false`）
  - 自动查询 `client_traffics` 输出 `Subscription-Userinfo` 响应头，Clash 客户端可显示流量与到期时间
  - DNS 新增 `proxy-server-nameserver`，日志文件改用 `RotatingFileHandler` (5MB × 3)，新增 `SIGTERM` 优雅退出与 `daemon_threads`
  - `subId` 改为严格正则校验，防止响应头注入
- `scripts/full_deploy.py`:
  - 新增 `--only-sub`（仅更新订阅服务）、SSH 密钥登录与 CLI 参数支持
  - BBR 改为幂等写入 `/etc/sysctl.d/99-bbr.conf` 并校验内核 >= 4.9；防火墙兼容 `ufw` / `firewalld` / `iptables`；随机端口检查远程占用
- `scripts/status_check.py`: 新增独立巡检脚本，替换 `actions/status.md` 中的内联代码
- `SKILL.md` / `README.md` / `actions/deploy.md` / `actions/status.md`: 同步更新文档，移除已废弃的 Fake-IP 与自动测速描述，修正安装路径与 `python3` 命令

---

## 2026-03-27: 终极配置模板 — 无视数据库版本、永不报错

**重大更新**

- `scripts/sub_server.py`:
  - 配置模板全面重构：Fake-IP + Sniffer + AI隔离 + 自动测速
  - DNS nameserver-policy 改为纯域名后缀，零依赖 geosite 数据库
  - Rules 移除所有不稳定的 geosite 分类（google/github/telegram/apple/gfw）
  - AI 服务规则全部使用 DOMAIN-SUFFIX，永不报错
  - 节点名称自动包含用户邮箱
  - PROFILE_NAME 显示为 `Buddy.home (邮箱)`
  - 随机端口范围改为 10000-65535
- `scripts/full_deploy.py`:
  - 交互式输入 SSH 信息，无需配置文件
  - 移除 references 目录依赖
- `actions/init.md`: 删除，合并到 deploy.md
- `actions/deploy.md`: 更新为完整的部署说明
- `SKILL.md` / `README.md`: 全面更新，突出零报错特点

**配置特点**

| 特点 | 说明 |
|------|------|
| **零报错** | AI 规则用域名后缀，不依赖 geosite 数据库 |
| **高通用性** | 国内走国内，AI 走隔离，其他全部走代理 |
| **无视伪装** | 无论 Reality SNI 伪装成什么，自动落入 MATCH |

---

## 2026-03-27: 一键部署 + 随机端口 + 多线程优化

**重大更新**

- `scripts/full_deploy.py`: 新增一键全流程部署脚本，自动完成 3x-ui 安装 + BBR 开启 + 订阅服务部署
- `scripts/sub_server.py`:
  - `HTTPServer` → `ThreadingHTTPServer`，支持多线程并发
  - 新增 `setup()` 方法设置连接超时（默认 10s）
  - 新增 `handle_one_request()` 异常捕获，防止恶意扫描阻塞
  - 新增 `do_GET()` 异常处理
  - 新增 `REQUEST_TIMEOUT` 配置项
- `scripts/deploy_sub_server.py`: 新增随机端口功能（20000-50000），自动检测公网 IP
- `actions/init.md`: 重写为一键部署流程，调用 `full_deploy.py`
- `actions/deploy.md`: 更新为仅部署订阅服务
- `actions/status.md`: 更新状态检查脚本
- `references/skill_config_*.conf`: `SUB_PORT` 改为可选，不填自动随机生成
- `SKILL.md` / `README.md`: 全面更新文档

**安全性提升**

- 随机端口避免扫描
- 多线程防止服务阻塞
- 超时机制防止恶意连接

---

## 2026-03-26: 新增 init action — 安装 3x-ui + 开启 BBR

**新功能**

- `actions/init.md`: 新增，全新 VPS 环境初始化步骤：检测并安装 3x-ui 面板（官方 MHSanaei/3x-ui）、开启 BBR 拥塞控制、验证环境并引导后续步骤
- `SKILL.md`: 更新 frontmatter description 和 argument-hint，新增推荐使用顺序（init → deploy → status），补充 init 相关重要说明
- `README.md`: 全面更新，新增 init 功能介绍、推荐使用顺序流程图、init 使用示例；修正目录结构（移除旧 config.conf 引用）

---

## 2026-03-26: 修复 status action 硬编码凭据问题

**安全修复**

- `actions/status.md`: 移除硬编码的 VPS_HOST / VPS_PASSWORD，改为在运行时从 `~/.claude/skill_config_setup-transfer-clash.conf` 读取，与 deploy action 保持一致
- `actions/status.md`: 端口从硬编码 `3000` 改为读取配置中的 `SUB_PORT`
- `actions/status.md`: 异常处理表格移除已删除的 `update` action 引用
- `actions/deploy.md`: 脚本路径从项目相对路径改为 `~/.claude/skills/setup-transfer-clash/scripts/deploy_sub_server.py`，适配安装后的标准路径

---

## 2026-03-26: 遵循 skill-kit 配置文件命名规范

**规范对齐**

- `references/skill_config_setup-transfer-clash.conf`: 新增，替换原 `references/config.conf.template`，遵循 skill-kit 命名规范 `skill_config_<name>.conf`
- `references/config.conf.template`: 删除，由上方文件替代
- `scripts/deploy_sub_server.py`: 更新 `CONFIG_FILE` 路径为 `~/.claude/skill_config_setup-transfer-clash.conf`
- `actions/deploy.md`: 更新 Step 1，引用新配置路径
- `SKILL.md` / `README.md`: 同步更新配置初始化命令

---

## 2026-03-26: 移除 update action，配置模板移至 references/

**架构优化**

- `actions/update.md`: 删除，部署即重新发布，不需要独立 update action
- `references/config.conf.template`: 新增，配置模板从 `scripts/` 移至 `references/`，职责分离更清晰
- `scripts/deploy_sub_server.py`: 更新配置模板路径提示
- `SKILL.md` / `README.md`: 同步移除 update 相关内容，更新模板路径引用

---

## 2026-03-26: 敏感信息移入独立配置文件

**安全改进**

- `scripts/config.conf.template`: 新增配置模板，包含 VPS_HOST/VPS_PASSWORD/SERVER_IP 等所有敏感字段
- `scripts/deploy_sub_server.py`: 移除硬编码的 SERVER_CONFIG，改为从 `config.conf` 读取；新增配置校验，未填写时给出明确提示
- `scripts/sub_server.py`: 移除硬编码的 CONFIG 字典，改为从 `/opt/sub-server/config.conf` 读取；deploy 时自动生成服务器端配置（不含 SSH 密码）
- `SKILL.md`: 更新配置说明，标注 config.conf 不可提交
- `README.md`: 新增配置项说明表格，补充 config.conf 初始化步骤

---

## 2026-03-26: 按 skill-kit 规范重构目录结构

**架构优化**

- `SKILL.md`: 新增，从单文件 md 拆分为标准 skill 目录结构，含 frontmatter 和执行流程
- `actions/deploy.md`: 新增，首次部署步骤独立文档
- `actions/update.md`: 新增，脚本更新流程独立文档
- `actions/status.md`: 新增，状态检查流程独立文档
- `README.md`: 新增，面向用户的入门指引
- `install.sh`: 新增，通用安装脚本
- `scripts/sub_server.py`: 从根目录移入 scripts/

---

## 2026-03-26: 修复 Clash Verge 订阅名显示问题

**Bug 修复**

- `scripts/sub_server.py`: `Content-Disposition` filename 去掉引号（`filename=Buddy.home`），修复 Clash Verge 将引号也显示在订阅名中的问题

---

## 2026-03-26: 端口从 3001 改为 3000

**架构优化**

- `scripts/sub_server.py`: `CONFIG.port` 由 3001 改为 3000
- `scripts/deploy_sub_server.py`: `SERVICE_PORT` 由 3001 改为 3000，同步更新 iptables 规则

---

## 2026-03-26: 初始版本部署

**新功能**

- `scripts/sub_server.py`: 初始版本，实时读取 3x-ui SQLite，生成 Clash Meta YAML，通过 subId 动态查询用户，无需维护用户列表
- `scripts/deploy_sub_server.py`: 一键部署脚本，通过 paramiko SSH 完成上传、systemd 注册、防火墙配置、启动验证
