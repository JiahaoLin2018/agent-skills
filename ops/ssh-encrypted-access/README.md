# ssh-encrypted-access — Linux 服务器 SSH 加密接入标准方案

每台 Linux 服务器独立 Ed25519 密钥（一机一密）+ 禁用 SSH 密码登录 + 加密隧道关闭公网 22 端口的标准化运维方案，按服务器所在地域提供双路线：

| 服务器位置 | 推荐加密隧道 | 原因 |
| :--- | :--- | :--- |
| **中国大陆云服务器**（阿里云 / 腾讯云等） | **路线 A：WireGuard 分流管理内网** | 流量不出国，不经过跨国防火墙，纯点对点内网稳定低延迟；每台独立 `/24` 网段按需开关 |
| **海外 VPS**（德 / 日 / 美等） | **路线 B：Cloudflare Tunnel SSH (`cloudflared`)** | 避开跨国裸 WireGuard DPI 丢包黑洞；走标准 HTTPS 443 / QUIC 隧道，服务端零公网开放端口 |

## 核心特性

- **一机一密 + 规范命名**：统一采用 `id_<算法>_<渠道或机器类型>_<归属或标识>` 与 `wg_<同上标识>.conf`，所有私钥在 `~/.ssh/config` 显式绑定 `IdentitiesOnly yes`，同步维护 `~/.ssh/KEYS.md` 密钥台账。
- **与 VPN/Clash 100% 共存**：WireGuard 客户端 `AllowedIPs` 仅填管理私网段（不写 `0.0.0.0/0`、不接管 DNS），服务端不开 NAT/不改默认路由；Cloudflare Tunnel 仅按需由 `ProxyCommand` 临时拉起，零常驻内存。
- **防锁死与防误删防火墙**：先验通独立私钥与加密隧道再封公网 22；`nftables` 仅通过独立 systemd 服务加载隔离表（`table inet ssh_wg_only` / `table inet ssh_local_only`），绝不执行 `flush ruleset`，避免误删宿主机既有规则（如 Hysteria 2 端口跳跃表）。
- **小内存新机 2GB Swap 防 OOM 基线（可选）**：针对 `<=2GB` 内存云服务器 / VPS 提供幂等创建 2GB `/swapfile` + `/etc/fstab` 持久化 + `vm.swappiness=10`（Redis/数据库机 `1`）标准模板与安全扩容/回滚命令。

## 目录结构

```
ssh-encrypted-access/
├── SKILL.md                  # 主流程规范（第 0 步选路线 + 双路线实操 + 5 项验收）
├── README.md                 # 本说明文件
└── references/
    └── templates.md          # WireGuard / Cloudflare Tunnel / sshd / nftables 全套配置模板
```

## 安装（软链推荐）

```bash
ln -s ~/agent-skills/ops/ssh-encrypted-access ~/.claude/skills/ssh-encrypted-access
```
