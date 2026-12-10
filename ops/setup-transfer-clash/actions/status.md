# Action: status — 检查服务状态

## 目标

检查 VPS 上 3x-ui、BBR、订阅服务健康状态、已配置用户及最近日志。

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
  运行时间: up 2 days
  内存: 317Mi/967Mi
  内核: 6.1.0-18-amd64

🔧 3x-ui
  服务状态: ✅ active

🚀 BBR
  拥塞控制: ✅ bbr

📡 订阅服务
  服务状态: ✅ active
  监听端口: 38472
  健康检查: ✅ pong

👤 已配置用户 (subId)
  • user@example.com: abc123def456

📜 最近日志
  Mar 27 10:00:01 server sub_server.py[1234]: 生成订阅: 邮箱=user@example.com UUID=1234abcd...

=======================================================
📡 订阅地址: http://1.2.3.4:38472/sub/<subId>
=======================================================
```
