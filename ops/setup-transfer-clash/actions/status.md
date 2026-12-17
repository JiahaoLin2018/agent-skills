# Action: status — 四节点全栈服务状态巡检

## 目标

一键巡检 VPS 上 3x-ui (VLESS-Reality)、BBR/fq 调优、Hysteria 2、UDP 端口跳跃、ACME 证书到期时间、日本家宽网关 (`vpngate-gw` / `vpngate-edge` / `watchdog` / `127.0.0.1` 隔离 / 当前钉死 IP 与风险分)、HTTP/HTTPS 四节点统一订阅服务、已启用客户端及最近日志。

## 执行步骤

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/status_check.py
```

支持可选参数（省略则交互式提示，密码留空会自动尝试本机 SSH 密钥）：

```bash
python3 ~/.claude/skills/setup-transfer-clash/scripts/status_check.py \
  --host <server_ip> --port 22 --user root --key ~/.ssh/id_ed25519
```

### 输出示例

```
=======================================================
  📊 服务状态检查
=======================================================

📋 系统信息
  主机名: vps-server
  运行时间: up 51 days
  内存: 393Mi/967Mi
  内核: 6.12.0-amd64

🚀 内核与网络调优
  拥塞控制: ✅ bbr
  队列调度: qdisc fq 8001: root ...
  持久化服务: enabled

🔧 3x-ui (VLESS-Reality)
  服务状态: ✅ active

⚡ Hysteria 2
  服务状态: ✅ active
  绑定域名: hy.example.com
  证书到期: notAfter=Mar 11 13:00:09 2027 GMT
  UDP 跳跃: ✅ iifname "eth0" udp dport 20000-50000 counter packets 128 bytes 65432 redirect to :443

🇯🇵 日本家宽网关 (自动池 + 钉死入口)
  网关核心: ✅ vpngate-gw=active / vpngate-edge=active / watchdog=active
  加密入口: VLESS+WS+TLS 1.3 (hy.example.com 2083)
  当前钉死: 153.212.167.132 risk=5%
  探活状态: health_fails=0 pinned_dead=0
  后端隔离: ✅ 仅 127.0.0.1（零裸 SS 暴露）
  最近收割: [2026-12-17 09:38:53] harvest done[JP]: candidates=26 alive=11 ... pool=6 pinned=153.212.167.132

📡 统一四节点订阅服务
  服务状态: ✅ active
  HTTP  (:38472): ✅ pong
  HTTPS (:36902): ✅ pong

👤 已启用客户端 (subId)
  • init_a1b2c3: abc123def4567890

📜 最近日志
  Dec 17 09:57:33 server python3[1234]: 生成订阅 [HY2+Reality+JP家宽x2]: 邮箱=init_a1b2c3 UUID=1234abcd...

=======================================================
🔒 HTTPS 订阅: https://hy.example.com:36902/sub/<subId>
📡 HTTP  订阅: http://1.2.3.4:38472/sub/<subId>
=======================================================
```
