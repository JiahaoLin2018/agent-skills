# ssh-encrypted-access — Linux 服务器 SSH 加密接入标准方案

每台 Linux 服务器独立 Ed25519 密钥（一机一密）+ 禁用 SSH 密码登录 + 加密隧道关闭公网 22 端口 + 小内存新机 2GB Swap 基线的标准化运维方案，按服务器所在地域提供双路线：

| 服务器位置 | 推荐加密隧道 | 原因 |
| :--- | :--- | :--- |
| **中国大陆云服务器**（阿里云 / 腾讯云等） | **路线 A：WireGuard 加密管理内网**（默认 `wg-easy:14` Docker Compose，无 Docker 备选宿主机 `wg-quick`） | 流量不出国、稳定低延迟；支持中文管理台仅本机监听（SSH 隧道访问）、多人扫码开号/秒级吊销、VPC 跳板转发及跨界 CI Runner 最小权限 `FORWARD` 白名单 |
| **海外 VPS**（德 / 日 / 美等） | **路线 B：Cloudflare Tunnel SSH (`cloudflared`)** | 避开跨国裸 WireGuard DPI 丢包黑洞；走标准 HTTPS 443 / QUIC 加密隧道，服务端零公网开放端口 |

## 核心特性

- **一机一密 + 规范命名**：统一采用 `id_<算法>_<渠道或机器类型>_<归属或标识>` 与 `wg_<同上标识>.conf`，所有私钥在 `~/.ssh/config` 显式绑定 `IdentitiesOnly yes`，同步维护 `~/.ssh/KEYS.md` 密钥台账。
- **团队多人分发 + 最小权限隔离**：国内云默认使用 `ghcr.io/wg-easy/wg-easy:14`（Web UI 严格绑定 `127.0.0.1:51821`，不暴露公网），支持按人生成独立配置与二维码、离职一键踢下线，并提供跨界发布节点（如 CI Runner）最小端口 `FORWARD` 规则模板。
- **与本地 Clash / 上网 100% 共存**：`WG_ALLOWED_IPS` 仅填管理私网段 + VPC 网段（严禁 `0.0.0.0/0`），`WG_DEFAULT_DNS` 默认留空不劫持本地 DNS；Cloudflare Tunnel 仅按需由 `ProxyCommand` 临时拉起，零常驻内存。
- **防锁死与防误删防火墙**：先验通独立私钥与加密隧道再封公网 22；`wg-easy` Docker 模式明确要求连 VPC 内网 IP 并优先通过云安全组收口（防误用宿主机 `wg0` 规则锁机）；海外 VPS `nftables` 仅通过独立 systemd 服务加载隔离表（`table inet ssh_local_only`），绝不执行 `flush ruleset`。
- **小内存新机 2GB Swap 防 OOM 基线（可选）**：针对 `<=2GB` 内存云服务器 / VPS 提供幂等创建 2GB `/swapfile` + `/etc/fstab` 持久化 + `vm.swappiness=10`（Redis/数据库机 `1`）标准模板与安全扩容/回滚命令。
- **应急临时失联救场手册**：覆盖本地 30 秒自查、国内云安全组单源 IP（`<MY_IP>/32`）临时放行 + Workbench/VNC 兜底、海外 VPS VNC 原地修复 / `--protocol http2` 降级 / 内存级单 IP `nftables` 临时放行与一键还原收口。

## 目录结构

```
ssh-encrypted-access/
├── SKILL.md                  # 主流程规范（第 0 步选路线 + wg-easy/CF 双路线实操 + 踩坑速查 + 6 项验收）
├── README.md                 # 本说明文件
└── references/
    └── templates.md          # wg-easy:14 Compose / .env / 跨界节点 / wg-quick / CF Tunnel / Swap 全套模板
```

## 安装（软链推荐）

```bash
ln -s ~/agent-skills/ops/ssh-encrypted-access ~/.claude/skills/ssh-encrypted-access
```
