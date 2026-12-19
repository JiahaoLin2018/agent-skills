# SSH 安全加密接入配置模板（WireGuard / Cloudflare Tunnel 双路线）

> 所有 `<占位符>` 与 `CHANGE_ME_*` 在落地时替换为真实值；私钥、密码哈希与凭据仅存本地/服务端 `0600` 配置文件，绝不写入文档、聊天记录或 Git 仓库。

---

## 1. 国内云默认方案（路线 A）：`wg-easy:14` Docker Compose（多人分发 + VPC 跳板）

### 1.1 服务端 `/opt/wireguard-<env>/docker-compose.yml`

```yaml
services:
  wireguard:
    image: ghcr.io/wg-easy/wg-easy:14
    container_name: wireguard-${WG_ENV}
    environment:
      - LANG=chs
      - WG_HOST=${WG_HOST}
      - PASSWORD_HASH=${WG_PASSWORD_HASH}
      - WG_PORT=${WG_PORT:-58219}
      - WG_DEFAULT_ADDRESS=${WG_DEFAULT_ADDRESS}
      - WG_DEFAULT_DNS=${WG_DEFAULT_DNS:-}
      - WG_ALLOWED_IPS=${WG_ALLOWED_IPS}
      - WG_MTU=${WG_MTU:-1420}
      - WG_PERSISTENT_KEEPALIVE=25
      # 默认放行 WG 网段访问本机及同 VPC 内网；若需对跨界节点做最小权限限制，在 .env 中覆写 WG_POST_UP / WG_POST_DOWN
      - WG_POST_UP=${WG_POST_UP:-iptables -t nat -A POSTROUTING -s ${WG_SUBNET} -o eth0 -j MASQUERADE}
      - WG_POST_DOWN=${WG_POST_DOWN:-iptables -t nat -D POSTROUTING -s ${WG_SUBNET} -o eth0 -j MASQUERADE}
    volumes:
      - ./data:/etc/wireguard
    ports:
      - "${WG_PORT:-58219}:${WG_PORT:-58219}/udp"
      # 管理台严格锁死本机回环，仅允许通过 SSH 隧道访问
      - "127.0.0.1:${WG_UI_PORT:-51821}:51821/tcp"
    cap_add:
      - NET_ADMIN
      - SYS_MODULE
    sysctls:
      - net.ipv4.conf.all.src_valid_mark=1
      - net.ipv4.ip_forward=1
    restart: unless-stopped
    deploy:
      resources:
        limits:
          memory: 256M
```

### 1.2 服务端 `/opt/wireguard-<env>/.env`（权限 `600`）

```env
# 环境标识（例：prod / test）
WG_ENV=prod

# 跳板服务器公网固定 IP 或域名
WG_HOST=CHANGE_ME_PUBLIC_IP

# 监听 UDP 端口（生产建议高位非标端口，如 58219，避开代理/业务端口）
WG_PORT=58219

# Web 管理台本机监听端口（仅绑定 127.0.0.1）
WG_UI_PORT=51821

# wg-easy v14 bcrypt 密码哈希
# 生成命令：docker run --rm ghcr.io/wg-easy/wg-easy:14 wgpw '<你的强密码>'
# 关键避坑：Docker Compose .env 中所有 "$" 必须双写为 "$$"（如 $$2a$$12$$...），去掉外层单引号
WG_PASSWORD_HASH=CHANGE_ME_BCRYPT_HASH

# WireGuard 虚拟网段（按环境隔离：生产 10.88.1.0/24，测试 10.88.2.0/24）
WG_DEFAULT_ADDRESS=10.88.1.x
WG_SUBNET=10.88.1.0/24

# 默认留空（不推送 DNS，100% 不抢本地 Mac 的 Clash 分流与系统 DNS）
# 若确实需要解析阿里云 PrivateZone 内网域名，再显式改为 100.100.2.136 并在 WG_ALLOWED_IPS 追加 ,100.100.2.136/32
WG_DEFAULT_DNS=

# 关键分流：只填 WG 网段 + 目标云 VPC 网段，严禁写 0.0.0.0/0
WG_ALLOWED_IPS=10.88.1.0/24,172.16.0.0/16

# ================= 可选：跨界节点最小权限白名单（仅生产按需启用）=================
# 示例：限制跨界 CI Runner（固定 IP 10.88.1.10）仅能访问应用主服 172.16.1.1 的发版端口（如 22/5000），
# 严禁访问生产数据库/Redis/其他内网服务：
# WG_POST_UP=iptables -t nat -A POSTROUTING -s 10.88.1.0/24 -o eth0 -j MASQUERADE; iptables -I FORWARD 1 -s 10.88.1.10/32 -j DROP; iptables -I FORWARD 1 -s 10.88.1.10/32 -d 172.16.1.1/32 -p tcp -m multiport --dports 22,5000 -j ACCEPT
# WG_POST_DOWN=iptables -t nat -D POSTROUTING -s 10.88.1.0/24 -o eth0 -j MASQUERADE; iptables -D FORWARD -s 10.88.1.10/32 -d 172.16.1.1/32 -p tcp -m multiport --dports 22,5000 -j ACCEPT; iptables -D FORWARD -s 10.88.1.10/32 -j DROP
```

### 1.3 跨界节点专用客户端模板（`/etc/wireguard/wg-prod.conf`，权限 `600`）

适用于另一机房/另一云厂商的 CI Runner 等需要受控接入生产内网的 Linux 节点：

```ini
# 启动命令：systemctl enable --now wg-quick@wg-prod
# 安全要点：
#   1. 禁止写 DNS = 行，避免覆盖原宿主机 DNS 解析
#   2. AllowedIPs 仅填写最小目标内网 IP（/32），不劫持任何其他流量
#   3. 开启 PersistentKeepalive = 25，穿透 NAT 保持长连接

[Interface]
PrivateKey = CHANGE_ME_CLIENT_PRIVATE_KEY
Address = 10.88.1.10/32
MTU = 1420
# 切勿配置 DNS 行！

[Peer]
PublicKey = CHANGE_ME_SERVER_PUBLIC_KEY
PresharedKey = CHANGE_ME_PRESHARED_KEY
Endpoint = CHANGE_ME_PROD_WG_PUBLIC_IP:58219
AllowedIPs = CHANGE_ME_TARGET_VPC_IP/32
PersistentKeepalive = 25
```

### 1.4 本地 Mac `~/.ssh/config`（连 VPC 内网 IP）与管理台访问命令

```sshconfig
# 注意：wg-easy 跑在 Docker bridge 中，HostName 必须填宿主机/目标机的 VPC 内网 IP（不要填 10.88.1.1）
Host <alias>
    HostName 172.16.1.2
    User root
    Port 22
    IdentityFile ~/.ssh/id_ed25519_<target>
    IdentitiesOnly yes
    AddKeysToAgent yes
    UseKeychain yes
    ServerAliveInterval 30
    ServerAliveCountMax 3
```

日常打开 `wg-easy` 管理台给同事加号 / 扫码 / 停用（本地 Mac 执行）：

```bash
# 连上 WireGuard 后通过 SSH 端口转发访问，用完 Ctrl+C 关闭
ssh -N -L 51821:127.0.0.1:51821 <alias>
# 浏览器打开：http://127.0.0.1:51821
```

---

## 2. 国内云轻量备选（无 Docker 单机）：宿主机裸装 `wg-quick`

### 2.1 服务端 `/etc/wireguard/wg0.conf`（权限 `600`）

纯点对点运维管理通道，**不写 `PostUp/PostDown` NAT 转发**，零干扰服务端现有路由：

```ini
[Interface]
Address = 10.66.<N>.1/24
ListenPort = <WG_PORT>          # 例：58219，避开现有业务/代理端口
PrivateKey = <SERVER_PRIVATE_KEY>

[Peer]
PublicKey = <MAC_PUBLIC_KEY>
AllowedIPs = 10.66.<N>.2/32
```

### 2.2 本地 Mac 客户端配置（`~/.ssh/wg_<target>.conf`，权限 `600`）

```ini
[Interface]
PrivateKey = <MAC_PRIVATE_KEY>
Address = 10.66.<N>.2/32
# 故意不设置 DNS，避免与 Clash/Mihomo 代理 DNS 冲突

[Peer]
PublicKey = <SERVER_PUBLIC_KEY>
Endpoint = <SERVER_PUBLIC_IP>:<WG_PORT>
# 关键：只分流管理私网段，绝不写 0.0.0.0/0
AllowedIPs = 10.66.<N>.0/24
PersistentKeepalive = 25
```

### 2.3 Clash Verge Rev / Mihomo TUN 模式共存提示（两种模式通用）

仅当本地开启 **TUN 模式** 时，将 WireGuard 网段与目标云 VPC 网段排除出 TUN 接管（同时保留 `GEOSITE,private,DIRECT`）：

```yaml
tun:
  enable: true
  route-exclude-address:
    - 10.88.0.0/16
    - 10.66.0.0/16
    - 172.16.0.0/16
```

### 2.4 宿主机裸装专用 `nftables` 隔离表（仅限裸装 `wg0`，**严禁**用于 Docker `wg-easy`）

写入 `/etc/nftables.d/ssh-wg-only.nft`，绝不调用 `flush ruleset`：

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

---

## 3. 服务端 SSH 纯公钥加固与应急回滚（全路线通用）

### 3.1 `/etc/ssh/sshd_config.d/99-key-only.conf`

```sshdconfig
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
ChallengeResponseAuthentication no
PermitRootLogin prohibit-password
MaxAuthTries 3
```

校验与热重载（保留应急窗口）：

```bash
sshd -t && systemctl reload ssh
```

### 3.2 应急回滚命令（经应急窗口或云端 VNC / Workbench 执行）

```bash
# 1. 若使用了本机 nftables 隔离表，临时移除
nft delete table inet ssh_wg_only 2>/dev/null || true
nft delete table inet ssh_local_only 2>/dev/null || true

# 2. 若需临时恢复密码登录，移走加固 drop-in 并重载
mv /etc/ssh/sshd_config.d/99-key-only.conf /root/99-key-only.conf.bak 2>/dev/null || true
sshd -t && systemctl reload ssh
```

> 云安全组收口回滚：登录阿里云/腾讯云控制台，在安全组临时放行自己当前公网 IP `/32` 访问 `TCP 22` 即可 30 秒恢复。

---

## 4. 海外 VPS 专用（路线 B）：Cloudflare Tunnel SSH 模板

### 4.1 服务端 `/etc/cloudflared/config.yml`（权限 `600`）

```yaml
tunnel: <TUNNEL_ID>
credentials-file: /etc/cloudflared/<TUNNEL_ID>.json
ingress:
  - hostname: <ssh_subdomain>    # 例：ssh-vps.example.com
    service: ssh://127.0.0.1:22
  - service: http_status:404
```

### 4.2 服务端 `/etc/systemd/system/cloudflared-ssh.service`

```ini
[Unit]
Description=Cloudflare Tunnel for Encrypted SSH (<ssh_subdomain>)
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

### 4.3 服务端隔离 `nftables` 表：`/etc/nftables.d/ssh-local-only.nft` + `ssh-local-only.service`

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

## 5. 小内存新机 2GB Swap 幂等配置模板（`<=2GB` 内存推荐）

### 5.1 一键幂等创建 2GB `/swapfile` + 开机挂载 + `vm.swappiness=10`（远程 Linux 执行）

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

### 5.2 已有 1GB `/swapfile` 安全扩容到 2GB（零重启）

```bash
# 先确认物理可用内存 > 当前 Swap 已用量，避免 swapoff 时 OOM
free -h
swapoff /swapfile && rm -f /swapfile
# 然后直接运行上方 5.1 的第 2~5 步即可
```

### 5.3 回滚（彻底关闭并移除 `/swapfile`）

```bash
swapoff /swapfile 2>/dev/null || true
rm -f /swapfile /etc/sysctl.d/99-swap.conf
sed -i '\|^/swapfile |d' /etc/fstab
sysctl --system >/dev/null
```

---

## 6. 应急临时接入与恢复命令速查模板（服务端通道异常救场）

### 6.1 路线 A（国内云 WireGuard / `wg-easy:14` 异常）

```bash
# [本地 Mac] 1. 查当前公网出口 IP，仅将该 <MY_IP>/32 临时加入云安全组 TCP 22 入站规则（严禁 0.0.0.0/0）
curl -s https://api.ipify.org

# [本地 Mac] 2. 用原独立 Ed25519 私钥直连公网 IP 进机救场
ssh -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519_<target> root@<公网IP>

# [远程 Linux] 3. 排查并重建 wg-easy 容器（或重启裸装 wg-quick）
docker ps -a --filter name=wireguard
docker logs --tail 80 wireguard-<env>
cd /opt/wireguard-<env> && docker compose up -d --force-recreate
docker exec wireguard-<env> wg show
# （无 Docker 裸装模式用：systemctl status wg-quick@wg0 && systemctl restart wg-quick@wg0 && wg show）

# [收口必做] 4. WireGuard 恢复登录后，立即在云控制台删除 <MY_IP>/32 -> TCP 22 临时规则，并验证封口：
nc -zv -w 4 <公网IP> 22
```

### 6.2 路线 B（海外 VPS Cloudflare Tunnel `cloudflared` 异常）

```bash
# [本地 Mac] 0. 先试借道代理（应对本地 DNS 污染或运营商链路抖动，0 改服务端）
HTTPS_PROXY=http://127.0.0.1:7897 ssh <alias>

# [VPS 网页 VNC 终端] 1. 优先原地排查并重启 cloudflared-ssh（不暴露公网 22）
systemctl status cloudflared-ssh --no-pager
journalctl -u cloudflared-ssh -n 60 --no-pager
systemctl restart cloudflared-ssh
journalctl -u cloudflared-ssh -n 20 --no-pager | grep 'Registered tunnel connection'

# [VPS 网页 VNC 终端] 2. 若 UDP 7844 受阻导致 QUIC 失败，可临时切 HTTP/2 (TCP 443)：
# 在 /etc/systemd/system/cloudflared-ssh.service 的 ExecStart 中加入 --protocol http2，然后：
# systemctl daemon-reload && systemctl restart cloudflared-ssh

# [VPS 网页 VNC 终端] 3. 若 CF 故障急需临时公网直连：仅在内存放行单个源 IP（绝不放 0.0.0.0/0，不改磁盘文件）
nft insert rule inet ssh_local_only input ip saddr <MY_IP> tcp dport 22 accept
nft list table inet ssh_local_only

# [本地 Mac] 4. 绕过 ProxyCommand 用原独立私钥直连公网 IP
ssh -o ProxyCommand=none -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519_<target> root@<公网IP>

# [远程 VPS] 5. 故障恢复后一键清掉内存临时规则，还原纯净封口状态（不触碰其他 nftables 表）
systemctl restart ssh-local-only.service
nft list table inet ssh_local_only

# [本地 Mac] 6. 复验 CF 隧道恢复且公网 22 重新不可达
ssh <alias> 'hostname && systemctl is-active cloudflared-ssh'
nc -zv -w 4 <公网IP> 22
```
