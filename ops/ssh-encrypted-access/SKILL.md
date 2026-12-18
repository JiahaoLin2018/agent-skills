---
name: ssh-encrypted-access
description: >-
  每台 Linux 服务器独立 Ed25519 密钥（一机一密）+ 禁密码登录 + 加密隧道接入（关闭公网 22 端口暴露）+ 小内存新机 2GB Swap 防 OOM 基线的标准化 SSH 安全加密方案：国内云服务器（阿里云/腾讯云）走 WireGuard 分流管理内网，海外 VPS（德/日/美等）走 Cloudflare Tunnel SSH (cloudflared) 避开跨国裸 WireGuard DPI 丢包黑洞，与本地 VPN/Clash 及服务端代理 100% 共存。
  当用户提到新服务器 SSH 加密接入、SSH 加固、一机一密、配置独立 SSH 密钥、用 WireGuard 或 Cloudflare Tunnel (cloudflared) 关闭公网 22 端口、关闭 SSH 密码登录、给小内存服务器开 2GB Swap，或新建/接管任意国内云服务器与海外 VPS 并配置安全连接时，务必使用此技能。
---

# SSH 安全加密接入标准方案（一机一密 + 加密隧道）

把任意 Linux 服务器改造为**「每台服务器一把独立 Ed25519 密钥 + 禁用 SSH 密码登录 + 公网彻底隐身 22 端口」**，同时保证**完全不影响本地 Mac 的 VPN/Clash 代理与服务器自身运行的代理/业务服务**。

---

## 第 0 步（先选路线）：按服务器所在地决定隐身通道

**核心实战结论（2026-12-17 德国 VPS 实测验证）**：

| 服务器位置 | 推荐隐身通道 | 原因 |
| :--- | :--- | :--- |
| **中国大陆云服务器**（阿里云 / 腾讯云等） | **路线 A：WireGuard 分流管理内网** | 流量不出国，不经过跨国防火墙，纯点对点加密内网 100% 稳如老狗；每台独立 `/24` 网段按需开关 |
| **海外 VPS**（德国 / 日本 / 美国等） | **路线 B：Cloudflare Tunnel SSH (`cloudflared`)** | 裸 WireGuard 包头无伪装（`0x01/0x04` 固定特征 + UDP 51820），跨国直连常在握手 1–2 分钟后被国际出口 DPI 静默丢包黑洞；`cloudflared` 走标准 HTTPS 443 / QUIC 加密隧道，国内稳连且服务端零公网开放端口 |

> **防锁死铁律（两条路线共用）**：在「新终端通过隐身通道（WireGuard 或 Cloudflare Tunnel）+ 独立私钥实测连续登录成功」且「确认服务已 `systemctl enable` 开机自启 + 云端 VNC 救援可用」之前，**严禁**封死公网 22 端口！
> **禁用密码可以先行**：一旦独立公钥登录实测通过，即可先落 `/etc/ssh/sshd_config.d/99-key-only.conf` 禁用密码登录，再安心部署隐身通道，最后才封公网 22。

---

## 核心设计原则（为什么这样设计）

1. **一机一密 + 规范命名（隔离爆炸半径）**：每台服务器单独生成一把 `ed25519` 密钥，统一命名 `id_ed25519_<机器类型>_<厂商>_<项目或地域>[_<角色>]`（如 `id_ed25519_vps_overseas_de`、`id_ed25519_ecs_aliyun_prod_app`），配套 WireGuard 配置命名 `wg_<同上标识>.conf`（如 `wg_vps_overseas_de.conf`）；并在 `~/.ssh/config` 显式声明 `IdentitiesOnly yes`，避免单机沦陷波及其他机器，也避免 SSH 客户端挨个试密钥触发 `Too many authentication failures`。
2. **纯管理通道（Split-Tunnel 分流，不干扰任何 VPN 代理）**：
   - **本地客户端（Mac）**：WireGuard 的 `AllowedIPs` **只填管理私网段**（如 `10.66.x.0/24`），绝不写 `0.0.0.0/0`；只有访问 `10.66.x.1` 的 SSH 流量进 WireGuard，其余全部上网流量照常走 Clash/Mihomo。
   - **服务端（Linux）**：`wg0` **不开 IP 转发、不做 NAT/MASQUERADE、不改默认路由**，纯粹作为点对点内网网卡；监听的 UDP 端口（如 `51820`）必须避开服务器上已有业务/代理端口（如 Hysteria2 的 `443` 与端口跳跃区间 `20000-50000`）。
3. **多机网段隔离**：不同服务器分配不同的 `/24` 私网段（`10.66.1.0/24`、`10.66.2.0/24`…），支持 Mac 同时连多台服务器不冲突。
4. **防锁死铁律**：在「新终端通过 WireGuard 内网 IP + 独立私钥登录成功」且「确认重启自动拉起 `wg0` + 云端 VNC 救援可用」之前，**严禁**关闭公网 22 端口或禁用密码登录。

---

## 执行前只读盘点（第 0 步，严禁跳过）

动手修改任何配置前，先只读收集目标机信息：

```bash
# 远程 Linux（只读）
uname -a
cat /etc/os-release | head -n 4
ss -tulnp
nft list ruleset 2>/dev/null || ufw status verbose 2>/dev/null || iptables -S 2>/dev/null
which wg wg-quick 2>/dev/null || echo "wireguard-not-installed"
systemctl status ssh sshd 2>/dev/null | head -n 10
```

核对清单：
- [ ] **端口冲突检查**：选定的 WireGuard UDP 端口（默认建议 `51820`）未与现有监听端口或 `nftables`/`iptables` 端口跳跃规则（如 `20000-50000`）重叠。
- [ ] **网段冲突检查**：查阅 `~/.ssh/KEYS.md` 与本地已有 WireGuard 配置，分配一个未占用的 `10.66.<N>.0/24` 网段（服务端 `.1`，Mac 客户端 `.2`）。
- [ ] **云端救援确认**：确认 VPS/云厂商控制台支持 VNC / 救援终端（万一误配可救回）。
- [ ] **代理共存检查（若服务器跑着代理服务）**：记录现有代理端口与服务名（如 `x-ui`、`hysteria-server`、`sub-server`），变更后必须逐项复验零影响。

---

## 标准实施流程（严格按序执行）

所有配置模板见 [references/templates.md](references/templates.md)，按需加载填写。

### 第 1 步：本地 Mac 生成该服务器独立 Ed25519 密钥

在**本地 Mac**执行（`<target>` 遵循 `<机器类型>_<厂商>_<项目或地域>[_<角色>]`，如 `vps_overseas_de`、`ecs_aliyun_prod_app`，不要用无意义代号）：

```bash
TARGET="<target>"          # 例：vps_overseas_de
IP="<公网IP>"

ssh-keygen -t ed25519 -a 64 -f ~/.ssh/id_ed25519_${TARGET} -C "${TARGET}-${IP}"
chmod 600 ~/.ssh/id_ed25519_${TARGET}
chmod 644 ~/.ssh/id_ed25519_${TARGET}.pub
ssh-add --apple-use-keychain ~/.ssh/id_ed25519_${TARGET}
```

将公钥推到服务端并**立即验证私钥登录成功**（同时保留一个**不断开的应急 SSH 窗口**）：

```bash
ssh-copy-id -i ~/.ssh/id_ed25519_${TARGET}.pub root@${IP}
ssh -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519_${TARGET} root@${IP} 'echo KEY_LOGIN_OK'
```

### 第 2 步：服务端安装并启动 WireGuard（纯管理内网）

在**远程 Linux**执行：

```bash
apt-get update && apt-get install -y wireguard wireguard-tools
umask 077
wg genkey | tee /etc/wireguard/server.key | wg pubkey > /etc/wireguard/server.pub
wg genkey | tee /etc/wireguard/mac.key | wg pubkey > /etc/wireguard/mac.pub
```

1. 按 [references/templates.md](references/templates.md) 写入 `/etc/wireguard/wg0.conf`（权限 `600`），注意：**不写 `PostUp/PostDown` NAT 转发规则**。
2. 若存在云厂商安全组或本机防火墙，先放行入方向 **UDP `<WG_PORT>`**（默认 `51820`）。
3. 启动并设为开机自启：

```bash
chmod 600 /etc/wireguard/wg0.conf /etc/wireguard/server.key /etc/wireguard/mac.key
systemctl enable --now wg-quick@wg0
wg show
```

> 安全提醒：客户端私钥（`mac.key`）安全导入 Mac 的 WireGuard 客户端后，**立即删除服务端残留的 `/etc/wireguard/mac.key`**，避免私钥多处落盘。

### 第 3 步：本地 Mac 配置 WireGuard 分流隧道 + `~/.ssh/config`

1. 按 [references/templates.md](references/templates.md) 生成本地客户端配置，核心字段：
   - `Address = 10.66.<N>.2/32`
   - `AllowedIPs = 10.66.<N>.0/24`（**关键：仅分流管理私网，严禁写 `0.0.0.0/0`**）
   - `Endpoint = <公网IP>:<WG_PORT>`
   - `PersistentKeepalive = 25`
   - **不填 `DNS = ...`**（避免接管系统 DNS 干扰代理分流）
2. 若本机开着 **Clash Verge Rev / Mihomo TUN 模式**：确认配置中 `GEOSITE,private,DIRECT` 在前，且在 TUN 配置里将 `10.66.0.0/16` 加入 `route-exclude-address`（详见 [references/templates.md](references/templates.md)）。
3. 启用 WireGuard 隧道并验证连通：

```bash
ping -c 3 10.66.<N>.1
```

4. 在本地 `~/.ssh/config` 追加该服务器条目（指向 `10.66.<N>.1`，显式绑定 `IdentityFile` 与 `IdentitiesOnly yes`），然后**新开终端验证免密直连**：

```bash
ssh ${ALIAS} 'echo WG_SSH_OK && who am i'
```

> **红线检查点**：只有上面输出 `WG_SSH_OK` 且来源 IP 为 `10.66.<N>.2`，才允许进入第 4 步！

### 第 4 步：收口公网 22 端口与禁用密码登录（高危操作，执行前必须获用户确认）

**暂停并向用户列出**：将关闭公网 22 端口、禁止 SSH 密码登录、以及回滚方式（保留应急 SSH 窗口 + 云端 VNC 救援）。获确认后执行：

1. **SSH 纯公钥加固**（写入 drop-in 文件 `/etc/ssh/sshd_config.d/99-wg-hardening.conf`，不直接覆盖主配置，便于回滚）：
   - `PubkeyAuthentication yes`
   - `PasswordAuthentication no`
   - `KbdInteractiveAuthentication no`
   - `ChallengeResponseAuthentication no`
   - `PermitRootLogin prohibit-password`
   - 校验并热重载：`sshd -t && systemctl reload ssh`（Debian/Ubuntu 服务名通常为 `ssh`，CentOS/Rocky 为 `sshd`）。
2. **封禁公网 22 端口（优先防火墙级封禁，防重启启动竞态）**：
   - 为什么优先用防火墙/安全组而不是单靠 `ListenAddress 10.66.<N>.1`：重启时若 `sshd` 比 `wg-quick@wg0` 早启动几毫秒，硬绑内网 IP 可能导致 `sshd` 绑定失败而失联；用**云安全组移除公网 22 放行 + 本机 `nftables`（独立隔离表，不污染现有表如 `hy2_hopping`）或 `ufw` 仅允许 `wg0` 接口访问 TCP 22**，重启 100% 稳健。
   - 若同时希望 `sshd` 仅监听内网 IP，务必先开启 `net.ipv4.ip_nonlocal_bind = 1` 并给 `ssh.service` 配 `After=wg-quick@wg0.service`。

---

### 路线 B（海外 VPS 推荐）：Cloudflare Tunnel SSH（`cloudflared`）隐身 22 端口

前提：你有一个托管在自己 Cloudflare 账号下的域名（如 `example.com`）。全程无需在聊天中粘贴 Cloudflare API Token，走浏览器一次性 OAuth 授权即可。

> **工作原理（一图看清两份凭据与双端进程）**：
> - `cert.pem` 是账号级临时授权证（仅初始化建隧道/写 DNS 用，用完即删）；`<TUNNEL_ID>.json` 是单条隧道专属凭据（只传给服务端，Mac 端不留存任何 CF 凭据）。
> - 服务端常驻 `cloudflared-ssh.service` 主动向外与 CF 边缘机房维持加密 QUIC 长连接，并把流量转发至本机 `ssh://127.0.0.1:22`。
> - Mac 端**无常驻后台进程**：仅在执行 `ssh <alias>` 时由 `ProxyCommand` 临时拉起 `cloudflared access ssh --hostname <ssh_subdomain>`（走 TLS 1.3 + WebSocket 透明搬运字节流），真正的身份认证仍由本机独立 Ed25519 私钥完成端到端 SSH 验签；退出 SSH 后子进程自动销毁。

#### B-1. 双端安装 `cloudflared`
- **本地 Mac**：`brew install cloudflared`
- **远程海外 Linux（Debian/Ubuntu amd64）**：
  ```bash
  curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o /tmp/cloudflared.deb
  dpkg -i /tmp/cloudflared.deb && rm -f /tmp/cloudflared.deb
  cloudflared --version
  ```

#### B-2. 本地 Mac 授权并创建命名隧道 + 绑定子域名
```bash
# 1. 弹出浏览器登录 Cloudflare，选中域名点 Authorize（自动生成 ~/.cloudflared/cert.pem）
cloudflared tunnel login

# 2. 创建命名隧道（例：overseas-vps-ssh），记住返回的 <TUNNEL_ID>
cloudflared tunnel create <tunnel_name>

# 3. 自动在 Cloudflare DNS 添加代理 CNAME（例：ssh-vps.example.com）
cloudflared tunnel route dns --overwrite-dns <tunnel_name> <ssh_subdomain>
```

#### B-3. 仅上传隧道凭据到服务端并启动 `cloudflared-ssh.service`
1. 将 `~/.cloudflared/<TUNNEL_ID>.json` 上传至服务端 `/etc/cloudflared/<TUNNEL_ID>.json`（权限 `600`），**上传完立即删除本机 `~/.cloudflared/cert.pem` 与 `~/.cloudflared/<TUNNEL_ID>.json`**（最小权限，不留多余账号证书）。
2. 按 [references/templates.md](references/templates.md) 在服务端写入 `/etc/cloudflared/config.yml`（将 `<ssh_subdomain>` 转发至 `ssh://127.0.0.1:22`，兜底 `http_status:404`）与 `/etc/systemd/system/cloudflared-ssh.service`（配 `MemoryMax=128M` / `CPUQuota=30%`），执行 `systemctl enable --now cloudflared-ssh.service`，在 `journalctl -u cloudflared-ssh` 确认出现 `Registered tunnel connection`。

#### B-4. 本地 Mac 配置 `~/.ssh/config` 并实测 3 次
```sshconfig
Host <alias>
    HostName <ssh_subdomain>
    User root
    IdentityFile ~/.ssh/id_ed25519_<target>
    IdentitiesOnly yes
    ProxyCommand /opt/homebrew/bin/cloudflared access ssh --hostname %h
    ServerAliveInterval 30
    ServerAliveCountMax 3
```
执行 `ssh <alias> 'echo CF_TUNNEL_OK && hostname'` 验证通过。

> **排障避坑（刚切完域名的 24 小时内常见）**：如果本机路由器/ISP DNS 仍缓存着旧注册商的泛解析（例如返回 `websocket: bad handshake`），先用 `dig @1.1.1.1 <ssh_subdomain>` 与 `dig @223.5.5.5 <ssh_subdomain>` 确认全球解析已生效；在本地路由器缓存过期前，可用 `HTTPS_PROXY=http://127.0.0.1:7897 ssh <alias>` 借道代理（或将 Mac DNS 设为 `223.5.5.5` / `1.1.1.1`）即可立即直通。

#### B-5. 封禁公网 22 端口（独立隔离表，绝不 `flush ruleset`）
仅在 B-4 实测通过后，按 [references/templates.md](references/templates.md) 部署 `ssh-local-only.service` 加载独立表 `table inet ssh_local_only`（仅放行 `lo` 访问 TCP 22、丢弃全部外部 TCP 22），**绝不启用带 `flush ruleset` 的默认 `nftables.service`**，避免误删服务端既有表（如 `table inet hy2_hopping`）。

---

## 可选顺手基线：小内存新机启用 2GB Swap（推荐 `<=2GB` 内存标配）

对 **1C1G / 1C2G / 2C2G** 等小内存 Linux 服务器，Swap 是防止突发峰值（`apt upgrade`、`docker build`、`npm/pip` 安装、Redis `fork()` 持久化、并发连接飙升）触发 OOM Killer 强杀核心进程（甚至失联 SSH）的“安全气囊”。新机接管时顺手核查并启用即可：

1. **先只读盘点**（已有 `>=2GB` Swap 或系统盘剩余 `<4GB` 时直接跳过）：
   ```bash
   free -h && swapon --show && df -h /
   ```
2. **创建并持久化 2GB `/swapfile` + 调低 `vm.swappiness`**（具体模板见 [references/templates.md](references/templates.md) 第 9 节）：
   - 创建 2GB 文件（`fallocate -l 2G /swapfile`，不支持时自动回退 `dd`），权限严格设为 `600`，`mkswap` + `swapon`，幂等写入 `/etc/fstab`（`/swapfile none swap sw 0 0`）确保重启不丢。
   - 写入 `/etc/sysctl.d/99-swap.conf` 设置 **`vm.swappiness = 10`**（平时死守物理内存、快见底时才启用 Swap 救命；若该机专跑 **Redis / 数据库**，建议收紧为 `vm.swappiness = 1`）。
3. **验证与回滚**：
   - 验证：`free -h` 显示 `Swap: 2.0Gi`、`swapon --show` 显示 `/swapfile 2G`、`sysctl vm.swappiness` 输出 `10`（或 `1`）、`grep swap /etc/fstab` 有持久记录。
   - 若需从已有 1GB 扩容到 2GB：先确认 `free -h` 中物理 `available > Swap used`，再执行 `swapoff /swapfile && rm -f /swapfile` 后按第 9 节模板重建（零重启、零业务中断）。

---

## 变更后强制验收（缺一不可）

在**本地 Mac**（保留原应急窗口直到全部通过再关）依次验证：

| # | 验证项 | 路线 A（国内云 WireGuard）命令 | 路线 B（海外 VPS CF Tunnel）命令 | 预期结果 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 隐身通道密钥登录 | `ssh <alias> 'hostname && wg show wg0 latest-handshakes'` | `ssh <alias> 'hostname && systemctl is-active cloudflared-ssh'` | 免密成功登录 |
| 2 | 公网 22 端口已隐身 | `nc -zv -w 4 <公网IP> 22` | `nc -zv -w 4 <公网IP> 22` | 超时或 `Connection refused` |
| 3 | 密码登录已拒绝 | `ssh -o PubkeyAuthentication=no -o PasswordAuthentication=yes root@10.66.<N>.1` | `ssh -o PubkeyAuthentication=no -o PasswordAuthentication=yes <alias>` | `Permission denied (publickey)` |
| 4 | VPN 代理共存无影响 | 保持 WG 与 Clash 同时开启，测出口 IP 与线上业务 | 测既有 4 节点 VPN / HTTPS 订阅服务 | 线上代理与本地 Clash 均零异常 |
| 5 | 开机自启核对 | `ssh <alias> 'systemctl is-enabled wg-quick@wg0 ssh ssh-wg-only'` | `ssh <alias> 'systemctl is-enabled cloudflared-ssh ssh ssh-local-only'` | 均为 `enabled` |

---

## 台账同步（收尾必做）

1. 查看新公钥指纹：`ssh-keygen -lf ~/.ssh/id_ed25519_<target>.pub`
2. 同步更新 `~/.ssh/KEYS.md`：登记私钥文件名、算法、创建日期、SHA256 指纹、目标服务器（含 WireGuard 内网 IP 或 Cloudflare Tunnel 域名）及变更记录。
3. **严禁**在 `~/.ssh/KEYS.md`、`MEMORY.md` 或任何文档中记录 SSH 私钥内容、Passphrase、服务器密码、WireGuard 私钥或 Cloudflare 隧道 JSON 凭据。
