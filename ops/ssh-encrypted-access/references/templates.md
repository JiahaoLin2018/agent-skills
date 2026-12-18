# SSH 安全加密接入配置模板（WireGuard / Cloudflare Tunnel 双路线）

> 所有 `<占位符>` 在落地时替换为真实值；私钥与密码仅存本地/服务端 `0600` 配置文件，绝不写入文档或聊天记录。

---

## 1. 服务端 WireGuard 配置：`/etc/wireguard/wg0.conf`（权限 `600`）

纯点对点运维管理通道，**不写 `PostUp/PostDown` NAT 转发**，零干扰服务端现有代理与路由：

```ini
[Interface]
Address = 10.66.<N>.1/24
ListenPort = <WG_PORT>          # 默认 51820，务必避开现有代理/端口跳跃区间（如 20000-50000）
PrivateKey = <SERVER_PRIVATE_KEY>

[Peer]
# Mac 运维客户端
PublicKey = <MAC_PUBLIC_KEY>
AllowedIPs = 10.66.<N>.2/32
```

---

## 2. 本地 Mac WireGuard 客户端配置（Split-Tunnel 分流）

保存为 `~/.ssh/wg_<target>.conf`（权限 `600`，例：`~/.ssh/wg_vps_overseas_de.conf`），导入 macOS 官方 WireGuard App 或 `wg-quick`：

```ini
[Interface]
PrivateKey = <MAC_PRIVATE_KEY>
Address = 10.66.<N>.2/32
# 故意不设置 DNS，避免与 Clash/Mihomo 代理 DNS 冲突

[Peer]
PublicKey = <SERVER_PUBLIC_KEY>
Endpoint = <SERVER_PUBLIC_IP>:<WG_PORT>
# 关键：只分流管理私网段，绝不写 0.0.0.0/0，确保不影响 VPN 代理！
AllowedIPs = 10.66.<N>.0/24
PersistentKeepalive = 25
```

---

## 3. Clash Verge Rev / Mihomo 共存配置提示（仅当开启 TUN 模式时需要）

若本地开启了系统代理模式，默认不影响 WireGuard；若开启了 **TUN 模式**，确保 Mihomo 配置中排除 WireGuard 管理网段（且保留 `GEOSITE,private,DIRECT`）：

```yaml
tun:
  enable: true
  route-exclude-address:
    - 10.66.0.0/16
```

如服务器公网 IP 本身是你的代理节点，可在 Clash 规则顶部确认其直连，避免 WireGuard UDP 握手套进代理回环：

```yaml
rules:
  - IP-CIDR,<SERVER_PUBLIC_IP>/32,DIRECT,no-resolve
```

---

## 4. 本地 Mac `~/.ssh/config` 条目

```sshconfig
Host <alias>
    HostName 10.66.<N>.1
    User root
    Port 22
    IdentityFile ~/.ssh/id_ed25519_<alias>
    IdentitiesOnly yes
    AddKeysToAgent yes
    UseKeychain yes
    ServerAliveInterval 30
    ServerAliveCountMax 3
```

---

## 5. 服务端 SSH 加固 Drop-in：`/etc/ssh/sshd_config.d/99-wg-hardening.conf`

```sshdconfig
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
ChallengeResponseAuthentication no
PermitRootLogin prohibit-password
MaxAuthTries 3
```

校验与热重载（先保留应急会话）：

```bash
sshd -t && systemctl reload ssh
```

---

## 6. 服务端 `nftables` 仅允许 WireGuard 访问 22 端口（独立隔离表，Debian 12/13 推荐）

新建独立表 `table inet ssh_wg_only`，**绝不触碰**已有表（如 `table inet hy2_hopping`），不影响 443 / 20000-50000 / 36902 等其他端口：

写入 `/etc/nftables.d/ssh-wg-only.nft`（或并入 `/etc/nftables.conf` 并确保 `systemctl enable nftables`）：

```nft
table inet ssh_wg_only {
    chain input {
        type filter hook input priority 0; policy accept;
        iifname "lo" accept
        iifname "wg0" tcp dport 22 accept
        tcp dport 22 drop
    }
}
```

加载与持久化核验：

```bash
nft -c -f /etc/nftables.d/ssh-wg-only.nft
nft -f /etc/nftables.d/ssh-wg-only.nft
nft list table inet ssh_wg_only
```

> 若云厂商控制台提供安全组（阿里云 / 腾讯云 / AWS），**同步在云安全组删除公网 `TCP 22` 入站规则、新增 `UDP <WG_PORT>` 入站规则**，实现云端 + 本机双保险。

---

## 7. 回滚命令（经应急窗口或云端 VNC 执行）

```bash
# 1. 临时放开本机 22 端口拦截
nft delete table inet ssh_wg_only 2>/dev/null || true
nft delete table inet ssh_local_only 2>/dev/null || true

# 2. 如有需要，临时移走 SSH 加固文件并重载
mv /etc/ssh/sshd_config.d/99-wg-hardening.conf /root/99-wg-hardening.conf.bak 2>/dev/null || true
mv /etc/ssh/sshd_config.d/99-key-only.conf /root/99-key-only.conf.bak 2>/dev/null || true
sshd -t && systemctl reload ssh
```

---

## 8. 海外 VPS 专用：Cloudflare Tunnel SSH 模板（路线 B）

### 8.1 服务端 `/etc/cloudflared/config.yml`（权限 `600`）

```yaml
tunnel: <TUNNEL_ID>
credentials-file: /etc/cloudflared/<TUNNEL_ID>.json
ingress:
  - hostname: <ssh_subdomain>    # 例：ssh-vps.example.com
    service: ssh://127.0.0.1:22
  - service: http_status:404
```

### 8.2 服务端 `/etc/systemd/system/cloudflared-ssh.service`

```ini
[Unit]
Description=Cloudflare Tunnel for Stealth SSH (<ssh_subdomain>)
After=network-online.target ssh.service
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/bin/cloudflared --no-autoupdate --config /etc/cloudflared/config.yml tunnel run
Restart=always
RestartSec=5
MemoryMax=128M
CPUQuota=30%

[Install]
WantedBy=multi-user.target
```

### 8.3 服务端隔离 `nftables` 表：`/etc/nftables.d/ssh-local-only.nft` + `ssh-local-only.service`

```nft
table inet ssh_local_only {
    chain input {
        type filter hook input priority 0; policy accept;
        iifname "lo" accept
        tcp dport 22 drop
    }
}
```

```ini
[Unit]
Description=Restrict SSH port 22 to loopback only (for Cloudflare Tunnel)
After=network.target cloudflared-ssh.service
Wants=cloudflared-ssh.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'nft delete table inet ssh_local_only 2>/dev/null || true; nft -f /etc/nftables.d/ssh-local-only.nft'
ExecStop=/bin/sh -c 'nft delete table inet ssh_local_only 2>/dev/null || true'

[Install]
WantedBy=multi-user.target
```

---

## 9. 小内存新机 2GB Swap 幂等配置模板（`<=2GB` 内存推荐）

### 9.1 一键幂等创建 2GB `/swapfile` + 开机挂载 + `vm.swappiness=10`（远程 Linux 执行）

```bash
# 1. 先检查当前内存、Swap 与根盘可用空间（建议根盘剩余 >= 4GB 再执行）
free -h && swapon --show && df -h /

# 2. 若尚无 /swapfile，则创建 2GB Swap 并启用（fallocate 失败自动回退 dd）
if [ ! -f /swapfile ]; then
    (fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=progress) \
    && chmod 600 /swapfile \
    && mkswap /swapfile \
    && swapon /swapfile
fi

# 3. 持久化开机挂载（幂等）
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

# 4. 降低换出倾向（通用业务/小机设 10；专跑 Redis/数据库建议设 1）
cat <<'EOF' > /etc/sysctl.d/99-swap.conf
vm.swappiness = 10
EOF
sysctl -p /etc/sysctl.d/99-swap.conf

# 5. 验收
free -h && swapon --show && sysctl vm.swappiness && grep -i swap /etc/fstab
```

### 9.2 已有 1GB `/swapfile` 安全扩容到 2GB（零重启）

```bash
# 先确认物理可用内存 > 当前 Swap 已用量，避免 swapoff 时 OOM
free -h
swapoff /swapfile && rm -f /swapfile
# 然后直接运行上方 9.1 的第 2~5 步即可
```

### 9.3 回滚（彻底关闭并移除 `/swapfile`）

```bash
swapoff /swapfile 2>/dev/null || true
rm -f /swapfile /etc/sysctl.d/99-swap.conf
sed -i '\|^/swapfile |d' /etc/fstab
sysctl --system >/dev/null
```

