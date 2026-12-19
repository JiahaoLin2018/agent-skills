# ops

运维 / DevOps skill —— 监控排查、网络代理、CI/CD、部署、容器编排。

## 子分类

### 🔍 监控排查
线上问题定位、日志检索、链路追踪 —— 减少排查时间。

| Skill | 描述 |
|-------|------|
| [elk](./elk/) | 自然语言查 Elasticsearch 日志,traceId 关联追踪,AI 根因诊断 |

### 🌐 网络代理
VPS 节点部署、订阅服务 —— 自建代理工具链。

| Skill | 描述 |
|-------|------|
| [setup-transfer-clash](./setup-transfer-clash/) | 一键部署 VPS 四节点全栈（3x-ui VLESS-Reality + BBR + Hysteria 2 + 日本家宽自动池/钉死 + 统一 HTTPS 订阅） |

### 🔐 安全加固
服务器 SSH 一机一密、加密隧道接入与公网 22 端口收口。

| Skill | 描述 |
|-------|------|
| [ssh-encrypted-access](./ssh-encrypted-access/) | Linux 服务器 SSH 一机一密 + 禁用密码 + 加密隧道关闭公网 22（国内云 `wg-easy:14` 多人分发与 VPC 跳板 / 海外 VPS Cloudflare Tunnel SSH 双路线 + 2GB Swap 基线） |

### 🚀 CI/CD · 部署 · 容器
独立微服务基础设施部署方案 —— 多环境隔离、全栈中间件、可观测性。

| Skill | 描述 |
|-------|------|
| [auto-web-deploy](./auto-web-deploy/) | 一句话全自动网站上线与下线标准流程（GitHub 零密钥 + Cloudflare Workers Builds 主动拉取持续部署 + 腾讯云国际站 EdgeOne 免费 4 站点 CDN 加速 + Cloudflare DNS 灰云 CNAME + 自动免费 HTTPS + 零打扰独立浏览器规范） |
| [tech-stack-setup ↗](https://github.com/JiahaoLin2018/tech-stack-setup) | FinTech 级多环境隔离微服务基础设施一键部署:Spring Boot 3.5 + Spring Cloud 2025.0 + JDK 21,Docker Compose + K3s 混合架构;DNS / Nginx / GitLab / Nexus / Harbor / Apollo / MySQL / Redis / MongoDB / RabbitMQ / Consul / K3s / LGT 可观测性栈等 20+ 服务,每个对应一个 `setup-*` skill,经 SSH(paramiko)远程部署。**外部独立 repo,引用收录**(源码在其自身仓库维护)。 |
