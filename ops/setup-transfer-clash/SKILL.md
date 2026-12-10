---
name: setup-transfer-clash
description: 一键部署 VPS 代理节点：安装 3x-ui + 开启 BBR + 部署 VLESS-Reality 订阅转换服务。支持全流程自动化、单更新订阅模板、随机端口防扫描，内置线程安全速率限制与可信反代校验。当用户需要初始化 VPS、部署/更新订阅服务、检查服务状态时使用此 skill。
argument-hint: "deploy | status"
disable-model-invocation: true
---

# setup-transfer-clash — 一键 VPS 代理节点部署

> ⚠️ **法律声明**：本 Skill 仅供学习和研究目的使用。用户应遵守当地法律法规；对于用户违反当地法律的行为，开发者概不负责。

## 快速开始

```
/setup-transfer-clash deploy   # 全流程部署：3x-ui + BBR + 订阅服务（支持 --only-sub 仅更新模板）
/setup-transfer-clash status   # 检查服务运行状态
```

## 脚本文件

- `scripts/full_deploy.py` — 一键部署/更新脚本（支持密码与 SSH 密钥，重装默认复用原端口）
- `scripts/sub_server.py` — VPS 端订阅服务（只读查询 3x-ui SQLite，输出流量头与 Mihomo YAML）
- `scripts/status_check.py` — VPS 服务状态与用户巡检脚本

## 功能特点

- **交互式 / 参数化双支持**：默认交互输入 SSH 信息，也支持 `--host` / `--key` / `--only-sub`
- **随机端口 & 升级不掉线**：首次部署随机挑选未占用端口（10000-65535），后续重装自动复用原端口
- **安全速率限制**：线程安全滑动窗口 + 过期 IP 自动清理防内存泄漏；仅信任 `TRUSTED_PROXIES` 传来的代理头
- **严格校验与只读数据库**：`subId` 正则校验防注入，只读模式读取 3x-ui SQLite，自动过滤已禁用用户并透传流量/到期时间
- **极简 Mihomo 配置模板（真实 IP + KISS 原则）**：
  - 真实 IP 模式：移除臃肿 Fake-IP 黑名单，零维护，不干扰局域网与向日葵
  - Sniffer 嗅探：识别 TLS/HTTP/QUIC 真实域名
  - AI 硬绑定：OpenAI / Claude / Gemini 使用 `DOMAIN-SUFFIX` 强制走节点
  - 完整国内直连：`GEOSITE,private/cn,DIRECT` 拦截国内域名 + `GEOIP,CN,DIRECT,no-resolve` 兜底纯 IP
  - 协议降级与 P2P 保护：屏蔽 UDP 443 (QUIC) 防跨国断流，BT/下载软件强制直连

## 配置特点

| 特点 | 说明 |
|------|------|
| **高稳定性** | AI 规则用 `DOMAIN-SUFFIX`，不依赖非标准第三方 geosite 分类 |
| **精准分流** | 国内域名直连（不查海外 DNS）、国内纯 IP 兜底直连、AI 硬绑定节点、其余走代理 |
| **无视伪装** | 无论 Reality SNI 伪装成什么，自动落入 `MATCH` |
| **流量可见** | 自动读取 `client_traffics` 返回 `Subscription-Userinfo`，Clash 客户端直接展示流量与到期时间 |

## 配置文件 (config.conf)

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| SERVER_IP | - | 服务器公网 IP |
| SUB_PORT | 随机 | 订阅服务端口 (10000-65535) |
| DB_PATH | /etc/x-ui/x-ui.db | 3x-ui 数据库路径 |
| LOG_FILE | /opt/sub-server/sub.log | 滚动日志文件路径 (5MB × 3) |
| REQUEST_TIMEOUT | 10 | 请求超时时间（秒） |
| RATE_LIMIT | 10 | 每个 IP 窗口内最大请求数 |
| RATE_WINDOW | 60 | 速率限制窗口（秒） |
| TRUSTED_PROXIES | 127.0.0.1,::1 | 允许信任 `X-Real-IP` / `X-Forwarded-For` 的反代来源 IP |

## 管理命令

```bash
systemctl status sub-server      # 查看状态
systemctl restart sub-server     # 重启服务
journalctl -u sub-server -f      # 查看日志
```
