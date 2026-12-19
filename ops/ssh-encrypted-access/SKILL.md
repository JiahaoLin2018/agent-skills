---
name: ssh-encrypted-access
description: >-
  每台 Linux 服务器独立 Ed25519 密钥（一机一密）+ 禁密码登录 + 加密隧道接入（关闭公网 22 端口暴露）+ 小内存新机 2GB Swap 防 OOM 基线的标准化 SSH 安全加密方案：国内云服务器（阿里云/腾讯云）默认采用 wg-easy v14 Docker Compose 搭建多人可分配的 WireGuard 管理内网与 VPC 跳板网关（Web 管理台锁死 127.0.0.1 仅 SSH 隧道访问，支持扫码分发、一键吊销与跨界节点最小权限白名单；无 Docker 小机备选宿主机 wg-quick），海外 VPS（德/日/美等）走 Cloudflare Tunnel SSH (cloudflared) 避开跨国裸 WireGuard DPI 丢包黑洞，与本地 VPN/Clash 及服务端代理 100% 共存。
  当用户提到新服务器 SSH 加密接入、SSH 加固、一机一密、配置独立 SSH 密钥、用 WireGuard / wg-easy 或 Cloudflare Tunnel (cloudflared) 关闭公网 22 端口、多人分配 WireGuard 接入、关闭 SSH 密码登录、给小内存服务器开 2GB Swap，或新建/接管任意国内云服务器与海外 VPS 并配置安全连接时，务必使用此技能。
---

# SSH 安全加密接入标准方案（一机一密 + 加密隧道）

把任意 Linux 服务器改造为**「每台服务器一把独立 Ed25519 密钥 + 禁用 SSH 密码登录 + 公网彻底隐身 22 端口」**，同时保证**完全不影响本地 Mac 的 VPN/Clash 代理与服务器自身运行的代理/业务服务**，并支持团队多人独立分发与秒级吊销。

---

## 第 0 步（先选路线）：按服务器所在地决定加密通道

**核心实战结论**：

| 服务器位置 | 推荐加密通道 | 适用模式与原因 |
| :--- | :--- | :--- |
| **中国大陆云服务器**<br>（阿里云 / 腾讯云等） | **路线 A：WireGuard 加密管理内网** | 流量不出国，不经过跨国防火墙，点对点加密稳定低延迟：<br>• **默认（推荐，多人分发 + VPC 跳板）**：`ghcr.io/wg-easy/wg-easy:14` Docker Compose，Web 管理台仅监听 `127.0.0.1:51821`（SSH 隧道访问），支持按人开号/扫码/秒吊销、VPC 跳板转发及跨界 CI Runner 最小权限白名单（容器常驻约 40–60MB 内存）<br>• **轻量备选（无 Docker / 极低内存纯个人单机）**：宿主机裸装 `wg-quick` |
| **海外 VPS**<br>（德国 / 日本 / 美国等） | **路线 B：Cloudflare Tunnel SSH (`cloudflared`)** | 无论容器还是宿主机，裸 WireGuard 跨国直连都易在握手 1–2 分钟后被国际出口 DPI 静默丢包黑洞；`cloudflared` 走标准 HTTPS 443 / QUIC 加密隧道，国内稳连且服务端零公网开放端口 |

> **防锁死铁律（所有路线共用）**：在「新终端通过加密通道（WireGuard 或 Cloudflare Tunnel）+ 独立私钥实测连续登录成功」且「确认服务已开机自启 + 云端 VNC/Workbench 救援可用」之前，**严禁**删除公网 22 端口！
> **禁用密码可以先行**：一旦独立公钥登录实测通过，即可先落 `/etc/ssh/sshd_config.d/99-key-only.conf` 禁用密码登录，再安心部署加密通道，最后才封公网 22。

---

## 核心设计原则（为什么这样设计）

1. **一机一密 + 规范命名（隔离爆炸半径）**：每台服务器单独生成一把 `ed25519` 密钥，统一命名 `id_ed25519_<机器类型>_<厂商>_<项目或地域>[_<角色>]`（如 `id_ed25519_ecs_aliyun_prod_jump`、`id_ed25519_vps_overseas_de`），配套本地 WireGuard 配置命名 `wg_<同上标识>.conf`；并在 `~/.ssh/config` 显式声明 `IdentitiesOnly yes`，避免单机沦陷波及其他机器或触发 `Too many authentication failures`。
2. **严格分流，100% 不影响本地 Clash / 上网**：
   - 客户端 `AllowedIPs` **只填管理私网段 + 目标云 VPC 内网段**（如 `10.88.1.0/24,172.16.0.0/16`），**严禁写 `0.0.0.0/0`**；只有访问内网的流量走 WireGuard，公网上网照常走本地宽带/Clash。
   - **`WG_DEFAULT_DNS` 默认留空**（不强推 DNS，避免覆盖本机 Clash 或原机房 DNS）；仅当确实需要解析阿里云 PrivateZone 内网域名时才显式填写 `100.100.2.136` 并加入 `WG_ALLOWED_IPS`；跨界节点（如另一机房的 CI Runner）客户端 `.conf` **强制禁止写 `DNS =` 行**。
3. **多环境 / 多云网段隔离**：不同云或环境分配互不冲突的 `/24` 网段（如生产 `10.88.1.0/24`、测试 `10.88.2.0/24`），支持本地同时连多套环境不冲突；服务端 UDP 端口建议避开默认 `51820` 与代理端口跳跃区间（生产推荐高位非标端口如 `58219`）。
4. **管理台与敏感数据红线**：`wg-easy` 管理台固定锁死 `127.0.0.1:${WG_UI_PORT}:51821/tcp`，严禁暴露公网；服务端 `./data` 目录含所有成员私钥，须加密离线备份、禁止提交 Git。

---

## 执行前只读盘点（严禁跳过）

动手修改任何配置前，先只读收集目标机信息：

```bash
# 远程 Linux（只读）
uname -a
cat /etc/os-release | head -n 4
free -h && swapon --show && df -h /
ip -4 addr show | grep inet
ss -tulnp
docker --version 2>/dev/null && docker compose version 2>/dev/null || echo "docker-not-installed"
modprobe wireguard 2>/dev/null && lsmod | grep wireguard || echo "check-kernel-wg"
nft list ruleset 2>/dev/null || ufw status verbose 2>/dev/null || iptables -S 2>/dev/null
systemctl status ssh sshd 2>/dev/null | head -n 10
```

核对清单：
- [ ] **网段与私网 IP 核对**：记录目标机 VPC 内网 IP（如 `172.16.1.2`）与 VPC 网段（如 `172.16.0.0/16`）；查阅 `~/.ssh/KEYS.md` 分配一个未冲突的 WireGuard `/24` 网段。
- [ ] **端口冲突检查**：选定的 UDP 端口（推荐高位如 `58219`）与 `127.0.0.1:51821` 未被占用，且不与现有业务/代理端口重叠。
- [ ] **云端救援确认**：确认云控制台支持 VNC / Workbench 救援终端。
- [ ] **现有服务共存检查**：记录现有运行服务（如代理、Redis、Docker 容器网段），变更后逐项复验零影响。

---

## 公共第 1 步：本地 Mac 生成该服务器独立 Ed25519 密钥

在**本地 Mac**执行（`<target>` 遵循 `<机器类型>_<厂商>_<项目或地域>[_<角色>]`，如 `ecs_aliyun_prod_jump`、`vps_overseas_de`）：

```bash
TARGET="<target>"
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

---

## 路线 A（国内云服务器）：WireGuard 加密管理内网

所有配置模板见 [references/templates.md](references/templates.md)，按需加载填写。

### A-默认（推荐，多人分发 + VPC 跳板）：`wg-easy:14` Docker Compose

适用场景：已装 Docker 的国内云服务器（阿里云 / 腾讯云等），需要**给多位同事或跨界 CI 节点独立分发 WireGuard 配置、随时扫码导入、离职一键吊销**，或通过一台跳板机安全访问整片 VPC 内网。

#### A-1. 生成管理台 bcrypt 密码哈希（远程 Linux）

```bash
docker run --rm ghcr.io/wg-easy/wg-easy:14 wgpw '<强密码>'
```

> **防踩坑**：Docker Compose 读取 `.env` 时会展开 `$` 变量，务必将生成结果 `PASSWORD_HASH='...'` 中的**每一个 `$` 双写为 `$$`**（如 `$$2a$$12$$...`），并去掉外层单引号再写入 `.env`。

#### A-2. 部署并启动 `wg-easy:14` 容器（远程 Linux）

1. 创建部署目录 `/opt/wireguard-<env>/data`（如 `/opt/wireguard-prod/data`），按 [references/templates.md](references/templates.md) 第 1 节写入 `docker-compose.yml` 与 `.env`（权限 `600`）：
   - 锁定镜像大版本 **`ghcr.io/wg-easy/wg-easy:14`**（禁止 `latest`），设 `memory: 256M`。
   - Web UI 严格映射 **`127.0.0.1:${WG_UI_PORT}:51821/tcp`**（绝不暴露 `0.0.0.0`）。
   - `WG_ALLOWED_IPS` 仅填 `<WG网段>,<VPC网段>`（如需阿里云 PrivateZone 再追加 `,100.100.2.136/32`），绝不写 `0.0.0.0/0`。
   - 如需接入跨界发布节点（如另一机房的 CI Runner），在 `.env` 的 `WG_POST_UP` 中追加精确 `FORWARD` 白名单规则，仅放行该固定 IP 访问目标发版端口，其余生产数据库/SSH 一律 `DROP`。
2. 在云厂商安全组入方向放行 **`UDP ${WG_PORT}`**（此时**切勿**删除公网 `TCP 22`）。
3. 启动容器并核对监听：
   ```bash
   cd /opt/wireguard-<env> && docker compose up -d
   docker ps --filter name=wireguard-<env>
   ss -tulnp | grep -E "51821|${WG_PORT}"
   ```

#### A-3. 通过 SSH 隧道打开管理台，按人创建并分发配置

1. 在**本地 Mac** 建立临时端口转发（用完 `Ctrl+C` 关闭）：
   ```bash
   ssh -N -L 51821:127.0.0.1:51821 -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519_${TARGET} root@${IP}
   ```
2. 浏览器打开 `http://127.0.0.1:51821`，输入强密码登录中文管理台：
   - **给运维/研发同事开号**：点击「新建客户端」（建议命名规范 `<人名>-<设备>`，如 `alice-mac`），下载 `.conf` 或直接展示二维码扫码导入官方 WireGuard 客户端。
   - **给跨界 CI 节点开号**（如另一机房 Runner）：创建专用客户端记录其固定 IP（如 `10.88.1.5`），按 [references/templates.md](references/templates.md) 第 1.3 节**删除 `DNS =` 行**、缩小 `AllowedIPs` 到最小目标 IP，放置于节点 `/etc/wireguard/wg-prod.conf`（权限 `600`）并以 `systemctl enable --now wg-quick@wg-prod` 启动。
   - **人员离职 / 临时权限回收**：打开管理台点击对应客户端的禁用开关或删除按钮，**秒级生效踢下线**，无需影响其他人。

#### A-4. 本地配置 `~/.ssh/config` 并实测打通

1. 若本机开着 **Clash Verge Rev / Mihomo TUN 模式**：确认 `GEOSITE,private,DIRECT` 在前，并将 WG 网段与云 VPC 网段加入 `tun.route-exclude-address`。
2. 本地开启 WireGuard 隧道，按 [references/templates.md](references/templates.md) 第 1.4 节在 `~/.ssh/config` 登记目标机：
   - **关键**：Docker bridge 模式下 `10.x.0.1` 是容器内部 IP（无 `sshd`），`HostName` **必须填写服务器的 VPC 内网 IP**（如 `172.16.1.2`），绝不能填 `10.x.0.1`！
3. 新开终端实测验证（全部通过才允许进入封口）：
   ```bash
   ssh <alias> 'echo WG_EASY_SSH_OK && hostname && ip -4 addr show | grep 172\.'
   ```
   同时访问公网测速/IP 站点，确认本机上网/Clash 出口未受影响。

#### A-5. 禁用密码登录与封禁公网 22 端口（高危操作，执行前必须获用户确认）

**暂停并向用户列出影响范围与回滚方式**（保留应急 SSH 窗口 + 云控制台安全组 30 秒恢复 / VNC 救援）。获确认后执行：

1. **SSH 纯公钥加固**：写入 `/etc/ssh/sshd_config.d/99-key-only.conf`（模板见第 3 节），执行 `sshd -t && systemctl reload ssh`。
2. **关闭公网 22 端口（优先云安全组收口）**：
   - 在**阿里云安全组 / 腾讯云防火墙**直接删除公网 `TCP 22` 入站规则（仅保留 `UDP ${WG_PORT}` 与业务 `TCP 80/443`）；同 VPC 内网与跳板 Docker 网桥访问完全不受公网安全组影响。
   - **严禁误操作**：在 Docker bridge 模式下宿主机没有 `wg0` 网卡，**切勿**套用宿主机 `iifname "wg0" tcp dport 22 accept; tcp dport 22 drop` 的 `nftables` 规则，否则会把 Docker 网桥转进来的 SSH 流量一并封死导致锁机！

---

### A-备选（无 Docker / 极低内存单机）：宿主机裸装 `wg-quick`

若国内服务器未安装 Docker 且仅个人单机运维（无需多人分发与 VPC 跳板）：

1. 服务端安装 `apt-get update && apt-get install -y wireguard wireguard-tools`，生成 `server.key`/`mac.key`（`umask 077`），按 [references/templates.md](references/templates.md) 第 2 节写入 `/etc/wireguard/wg0.conf`（权限 `600`，**不开 NAT 转发**），执行 `systemctl enable --now wg-quick@wg0`。
2. 客户端导入 `~/.ssh/wg_<target>.conf` 后立即删除服务端残留的 `mac.key`；验证 `ssh <alias>` 经 `10.66.<N>.1` 登录成功。
3. 获确认后落 `/etc/ssh/sshd_config.d/99-key-only.conf` 禁密码，并经云安全组删公网 `TCP 22`（或按第 2.4 节加载独立 `table inet ssh_wg_only` 仅放行 `lo`/`wg0`）。

---

### 路线 A 实战踩坑速查（`wg-easy:14` 必看）

| # | 现象 | 根因 | 处理方式 |
|---|---|---|---|
| 1 | `ssh root@10.x.0.1` 报 `Connection refused` | `wg-easy` 跑在 Docker bridge 内，`10.x.0.1` 是容器内 `wg0` 地址，容器里没有 `sshd` | SSH 改连**宿主机的 VPC 内网 IP**（如 `172.16.1.2`），并确保 VPC 网段在 `WG_ALLOWED_IPS` 中 |
| 2 | `.env` 填了 bcrypt 哈希后管理台密码总报错 | Docker Compose 将 `$2`、`$12` 展开为空变量 | 把 `WG_PASSWORD_HASH` 里的每个 `$` 双写为 `$$`（`$$2a$$12$$...`） |
| 3 | 连上生产 WireGuard 解析不了 PrivateZone / RDS 内网域名 | `WG_DEFAULT_DNS` 留空或用了 `1.1.1.1`，未放行阿里云内网 DNS | 显式设置 `WG_DEFAULT_DNS=100.100.2.136` 并在 `WG_ALLOWED_IPS` 追加 `100.100.2.136/32` |
| 4 | 跨界节点（如 CI Runner）连上后解析不了原机房内网域名 | 客户端配置里带了 `DNS =` 行，覆盖了原宿主机 DNS | 跨界节点 `/etc/wireguard/wg-*.conf` **删除 `DNS =` 行**，仅通过 `AllowedIPs` 路由目标 IP |
| 5 | 宿主机 Nginx 配 `allow 10.x.0.0/24` 仍返回 403 | 容器内 `MASQUERADE` 后宿主机看到的来源 IP 是 Docker 网桥 IP 而非 WG 客户端 IP | 内部管理台改走仅监听内网 / VPC 隔离，不要依赖公网 Nginx 的 `allow <WG网段>` |

---

## 路线 B（海外 VPS 推荐）：Cloudflare Tunnel SSH（`cloudflared`）关闭公网 22

前提：你有一个托管在自己 Cloudflare 账号下的域名（如 `example.com`）。全程无需在聊天中粘贴 Cloudflare API Token，走浏览器一次性 OAuth 授权即可。

> **工作原理（两份凭据与双端进程）**：
> - `cert.pem` 是账号级临时授权证（仅初始化建隧道/写 DNS 用，用完即删）；`<TUNNEL_ID>.json` 是单条隧道专属凭据（只传给服务端，Mac 端不留存任何 CF 凭据）。
> - 服务端常驻 `cloudflared-ssh.service` 主动向外与 CF 边缘机房维持 4 条加密 QUIC 长连接（默认 `--ha-connections 4` 高可用冗余），并把流量转发至本机 `ssh://127.0.0.1:22`。
> - Mac 端**无常驻后台进程**：仅在执行 `ssh <alias>` 时由 `ProxyCommand` 临时拉起 `cloudflared access ssh --hostname <ssh_subdomain>`（走 TLS 1.3 + WebSocket 透明搬运字节流），真正的身份认证仍由本机独立 Ed25519 私钥完成端到端 SSH 验签；退出 SSH 后子进程自动销毁。

### B-1. 双端安装 `cloudflared`
- **本地 Mac**：`brew install cloudflared`
- **远程海外 Linux（Debian/Ubuntu amd64）**：
  ```bash
  curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o /tmp/cloudflared.deb
  dpkg -i /tmp/cloudflared.deb && rm -f /tmp/cloudflared.deb
  cloudflared --version
  ```

### B-2. 本地 Mac 授权并创建命名隧道 + 绑定子域名
```bash
# 1. 弹出浏览器登录 Cloudflare，选中域名点 Authorize（自动生成 ~/.cloudflared/cert.pem）
cloudflared tunnel login

# 2. 创建命名隧道（例：overseas-vps-ssh），记住返回的 <TUNNEL_ID>
cloudflared tunnel create <tunnel_name>

# 3. 自动在 Cloudflare DNS 添加代理 CNAME（例：ssh-vps.example.com）
cloudflared tunnel route dns --overwrite-dns <tunnel_name> <ssh_subdomain>
```

### B-3. 仅上传隧道凭据到服务端并启动 `cloudflared-ssh.service`
1. 将 `~/.cloudflared/<TUNNEL_ID>.json` 上传至服务端 `/etc/cloudflared/<TUNNEL_ID>.json`（权限 `600`），**上传完立即删除本机 `~/.cloudflared/cert.pem` 与 `~/.cloudflared/<TUNNEL_ID>.json`**（最小权限，服务端自始至终不接触 `cert.pem`）。
2. 按 [references/templates.md](references/templates.md) 第 4 节在服务端写入 `/etc/cloudflared/config.yml`（将 `<ssh_subdomain>` 转发至 `ssh://127.0.0.1:22`，兜底 `http_status:404`）与 `/etc/systemd/system/cloudflared-ssh.service`（配 `MemoryMax=128M` / `CPUQuota=30%`），执行 `systemctl enable --now cloudflared-ssh.service`，在 `journalctl -u cloudflared-ssh` 确认出现 `Registered tunnel connection`。

### B-4. 本地 Mac 配置 `~/.ssh/config` 并实测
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

> **排障避坑（刚切完域名的 24 小时内常见）**：如果本机路由器/ISP DNS 仍缓存旧注册商泛解析（返回 `websocket: bad handshake`），先用 `dig @1.1.1.1 <ssh_subdomain>` 与 `dig @223.5.5.5 <ssh_subdomain>` 确认全球解析已生效；缓存过期前可用 `HTTPS_PROXY=http://127.0.0.1:7897 ssh <alias>` 借道代理（或将 Mac DNS 设为 `223.5.5.5` / `1.1.1.1`）立即直通。

### B-5. 禁密码登录并封禁公网 22 端口（独立隔离表，绝不 `flush ruleset`）
仅在 B-4 实测通过且获用户确认后：
1. 写入 `/etc/ssh/sshd_config.d/99-key-only.conf`，执行 `sshd -t && systemctl reload ssh`。
2. 按 [references/templates.md](references/templates.md) 第 4.3 节部署 `ssh-local-only.service` 加载独立表 `table inet ssh_local_only`（仅放行 `lo` 访问 TCP 22、丢弃全部外部 TCP 22），**绝不启用带 `flush ruleset` 的默认 `nftables.service`**，避免误删宿主机既有表（如 `table inet hy2_hopping`）。

---

## 可选顺手基线：小内存新机启用 2GB Swap（推荐 `<=2GB` 内存标配）

对 **1C1G / 1C2G / 2C2G** 等小内存 Linux 服务器，2GB Swap 是防止突发峰值（`apt upgrade`、`docker build`、`npm/pip` 安装、Redis `fork()` 持久化、并发飙升）触发 OOM Killer 强杀核心进程（甚至失联 SSH）的黄金安全气囊（盘剩余 `<4GB` 或已有 `>=2GB` Swap 时跳过）：

1. **先只读盘点**：`free -h && swapon --show && df -h /`
2. **幂等创建 2GB `/swapfile` + 开机持久化 + 调低 `vm.swappiness`**（模板见 [references/templates.md](references/templates.md) 第 5 节）：
   - 通用小机设 `vm.swappiness = 10`；专跑 **Redis / 数据库** 的机器建议收紧为 `vm.swappiness = 1`。
3. **验证与扩容**：`free -h` 显示 `Swap: 2.0Gi`、`swapon --show` 显示 `/swapfile 2G`、`grep swap /etc/fstab` 有持久记录。若需将已有 1GB 扩为 2GB，先确认 `Mem available > Swap used` 再 `swapoff /swapfile && rm -f /swapfile` 重建（零重启）。

---

## 变更后强制验收（缺一不可）

在**本地 Mac**（保留原应急窗口直到全部通过再关）依次验证：

| # | 验证项 | 路线 A（国内云 `wg-easy:14`）命令 | 路线 B（海外 VPS CF Tunnel）命令 | 预期结果 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 加密通道密钥登录 | `ssh <alias> 'hostname && docker exec wireguard-<env> wg show'` | `ssh <alias> 'hostname && systemctl is-active cloudflared-ssh'` | 免密成功登录并看到活跃连接 |
| 2 | 公网 22 端口已隐身 | `nc -zv -w 4 <公网IP> 22` | `nc -zv -w 4 <公网IP> 22` | 超时或 `Connection refused` |
| 3 | 管理台未暴露公网 | `ssh <alias> 'ss -tlnp \| grep 51821'` + `nc -zv -w 4 <公网IP> 51821` | N/A | 仅绑定 `127.0.0.1:51821`，公网不可达 |
| 4 | 密码登录已拒绝 | `ssh -o PubkeyAuthentication=no -o PasswordAuthentication=yes <alias>` | `ssh -o PubkeyAuthentication=no -o PasswordAuthentication=yes <alias>` | `Permission denied (publickey)` |
| 5 | 本地 Clash 与既有业务零影响 | 保持 WG 与 Clash 同时开启，测本机公网出口 IP 与线上服务 | 测既有 VPN / HTTPS 订阅或线上业务 | 分流与业务均零异常 |
| 6 | 开机自启核对 | `ssh <alias> 'docker inspect -f "{{.HostConfig.RestartPolicy.Name}}" wireguard-<env> && systemctl is-enabled docker ssh'` | `ssh <alias> 'systemctl is-enabled cloudflared-ssh ssh ssh-local-only'` | `unless-stopped` / `enabled` |

---

## 应急临时处理方案（WireGuard / Cloudflare Tunnel 服务端异常失联救场）

> **救援前提红线**：禁用 SSH 密码登录（`PasswordAuthentication no`）仅限制 SSH，不影响云厂商网页 VNC / Serial Console 的本地登录。务必保留高强度 root 本地密码离线存于密码管理器，**切勿** `passwd -l root` 锁死本地密码，确保任何网络故障下都能靠 VNC 进机。

### 第 0 步：先做 30 秒本地自查（避免误开防火墙）

1. **路线 A（WireGuard 连不上）**：确认本地 WireGuard 开关已开、切换网络后重新开关触发握手、检查 Clash TUN 是否排除了 WG/VPC 网段。
2. **路线 B（CF Tunnel 连不上 / `websocket: bad handshake`）**：先用 `dig @1.1.1.1 +short <ssh_subdomain>` 核对解析；本地网络抖动或 DNS 污染时，**先借道本地代理 1 秒救急**（零改服务端）：
   ```bash
   HTTPS_PROXY=http://127.0.0.1:7897 ssh <alias>
   ```

### 场景 1：国内云服务器（WireGuard / `wg-easy:14` 服务端异常）

按 **「单 IP 临时放行（最快）→ 控制台 VNC（终极兜底）」** 两级处理，具体命令见 [references/templates.md](references/templates.md) 第 6.1 节：

1. **Level 1（首选，30 秒恢复，最小暴露面）**：
   - 本地查当前公网出口 IP：`curl -s https://api.ipify.org`（假设为 `<MY_IP>`）。
   - 去阿里云安全组 / 腾讯云防火墙，临时新增 1 条入方向规则：仅允许 **`<MY_IP>/32` 访问 `TCP 22`**（备注 `TEMP-EMERGENCY-SSH-用完必删`，**严禁放开 `0.0.0.0/0`**）。
   - 直接用原独立 Ed25519 私钥直连公网 IP（公钥认证仍有效，无需改密码配置）：
     ```bash
     ssh -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519_<target> root@<公网IP>
     ```
   - 登录后排查并恢复容器/服务：`docker logs --tail 80 wireguard-<env>` → `cd /opt/wireguard-<env> && docker compose up -d --force-recreate`（宿主机裸装则为 `systemctl restart wg-quick@wg0`）。
2. **Level 2（终极兜底：本机防火墙误封 / `sshd` 或 Docker 崩溃）**：
   - 登录云厂商免网络网页控制台：**阿里云 ECS「远程连接 → Workbench / VNC」** 或 **腾讯云「登录（OrcaTerm / VNC）」**。
   - 原地排查修复 `docker` / `wireguard-<env>` / `sshd`；若是宿主机裸装 `nftables` 误封，可执行 `nft delete table inet ssh_wg_only 2>/dev/null || true` 临时解封。
3. **修复后强制收口（严禁遗忘）**：
   - 验证 WireGuard 隧道恢复 SSH 登录 → **立刻去云控制台删除 `<MY_IP>/32 -> TCP 22` 临时规则** → 本地 `nc -zv -w 4 <公网IP> 22` 确认重新超时不可达。

### 场景 2：海外 VPS（Cloudflare Tunnel `cloudflared` 服务端异常）

> 海外 VPS 本机 `table inet ssh_local_only` 已在内核层丢弃所有公网 `TCP 22`，**直接进 VPS 厂商网页 VNC / Serial Console 处理**（具体命令见 [references/templates.md](references/templates.md) 第 6.2 节）：

1. **Step 1（原地修 `cloudflared`，不暴露公网 22）**：
   - 登录厂商网页控制台 VNC（如 VPS KVM `Screen/VNC`、AWS Serial Console、Vultr/Hetzner Console）。
   - 查日志定位原因（OOM / 凭证 / 网络）：`journalctl -u cloudflared-ssh -n 60 --no-pager`，执行 `systemctl restart cloudflared-ssh` 并确认出现 `Registered tunnel connection`。
   - 若机房临时阻断 UDP 7844 导致 QUIC 建链失败：在 `/etc/systemd/system/cloudflared-ssh.service` 的 `ExecStart` 中加 **`--protocol http2`**（改走 TCP 443），`systemctl daemon-reload && systemctl restart cloudflared-ssh`。
2. **Step 2（Cloudflare 大面积故障、急需临时公网直连 SSH）**：
   - 在 VNC 终端仅向**内存**插入一条**单源 IP 白名单**（不修改磁盘规则、不触碰 `hy2_hopping` 等其他表、**绝不放开全网 `0.0.0.0/0`**）：
     ```bash
     nft insert rule inet ssh_local_only input ip saddr <MY_IP> tcp dport 22 accept
     ```
     *(若海外云带外置安全组如 AWS/GCP，同步仅放行 `<MY_IP>/32 -> TCP 22`。)*
   - 本地 Mac 绕过 `ProxyCommand` 用原独立私钥直连公网 IP：
     ```bash
     ssh -o ProxyCommand=none -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519_<target> root@<公网IP>
     ```
3. **Step 3（恢复后一键收回临时口子）**：
   - 因为临时单 IP 规则仅在内存中，恢复后只需执行 **`systemctl restart ssh-local-only.service`** 即可按磁盘纯净模板重载并自动清掉临时放行规则（外置安全组同步删除 `<MY_IP>/32` 规则）。
   - 本地复验：`ssh <alias> 'hostname && systemctl is-active cloudflared-ssh'` 通过，且 `nc -zv -w 4 <公网IP> 22` 重新超时不可达。

---

## 台账同步（收尾必做）

1. 查看新公钥指纹：`ssh-keygen -lf ~/.ssh/id_ed25519_<target>.pub`
2. 同步更新 `~/.ssh/KEYS.md`：登记私钥文件名、算法、创建日期、SHA256 指纹、目标服务器（含 VPC 内网 IP / WireGuard 网段与 UDP 端口或 Cloudflare Tunnel 域名）及变更记录。
3. **严禁**在 `~/.ssh/KEYS.md`、`MEMORY.md` 或任何 Git 仓库中记录 SSH 私钥、Passphrase、服务器密码、`/opt/wireguard-<env>/data/` 私钥文件、`.env` 密码哈希或 Cloudflare 隧道 JSON 凭据。
