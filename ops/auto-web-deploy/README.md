# auto-web-deploy

> 一句话全自动网站上线与下线标准 Skill：**GitHub 零密钥建库 + Cloudflare Workers Builds 主动拉取持续部署 + 腾讯云国际站 EdgeOne 免费 CDN 加速 + Cloudflare DNS 灰云 CNAME + 自动免费 HTTPS**。

## 解决什么问题？

1. **`*.workers.dev` 国内打不开**：直接使用 Cloudflare Workers 官方后缀在国内无法直连。
2. **Cloudflare 免费版国内延迟偏高**：直连常绕道欧美，晚高峰抖动明显；叠加腾讯云国际站 EdgeOne 免费版（「全球可用区（不含中国大陆）」，免 ICP 备案）后，国内可走亚太/香港优质回国线路秒开。
3. **跨平台手工点控制台太繁琐**：把建库、绑定 CF Workers Builds、建 EdgeOne 加速域名（通过 `tccli` 直接指定 `IP_DOMAIN` 回源与 `HostHeader`，免建源站组）、写 CF DNS 灰云 CNAME、自动签发 EdgeOne 免费 SSL 和 HTTPS 200 验活全部沉淀为幂等一键脚本。
4. **GitHub 仓库绝对零密钥**：采用 Cloudflare Workers Builds 原生主动拉取 GitHub 模式，仓库里**不存任何 Cloudflare Token/Account ID**，也不生成 `.github/workflows/*.yml`，后续轮换 Token 零维护成本。

## 架构链路

```text
用户（国内外）
  └─ HTTPS ─▶ 腾讯云国际站 EdgeOne 免费版（全球不含大陆区，免备案）
                └─ HTTPS 回源（自动设 HostHeader，免建源站组）
                     └─ Cloudflare Workers（静态站 / 全栈 / API / D1 / R2 / KV）
                          ▲
                          │ Cloudflare Workers Builds 主动监听 main 分支拉取构建
                          └─ GitHub 仓库（零 Secrets / 零 Actions 文件）
```

## 前置准备

1. **本机 CLI**：`gh`（已登录）、`wrangler`（`npm i -g wrangler`）、`tccli`（`pip3 install tccli`）、`jq`、`curl`、`dig`。
2. **Cloudflare**：主域名 NS 托管在 Cloudflare，并已连接过一次 Cloudflare Workers & Pages GitHub App。
3. **腾讯云国际站 EdgeOne（免备案免费加速）**：
   - 若尚未注册：建议先注册腾讯云国际站账号；
   - 若账号下尚无免费站点：Agent 会通过内置/独立浏览器打开 **`https://edgeone.ai/zh/get-free-plan`**（或 `https://edgeone.ai/`），引导用户完成登录后，**自动化代为领取免费的 4 个站点（Free Plan）**、按 **CNAME 接入 + 全球可用区（不含中国大陆）** 创建主域名站点并提取 `ZoneId`。
4. **零打扰浏览器规范**：涉及云控制台建 Token、建 CAM 子账号或补授 GitHub App 仓库权限时，优先使用 Agent 内置独立浏览器或闲置独立浏览器 Profile，避免占用用户正在使用的主力 Chrome 窗口。

## 安装方式

```bash
# 方式 1：软链到 Claude Code / Agent skills 目录（推荐）
ln -s ~/agent-skills/ops/auto-web-deploy ~/.claude/skills/auto-web-deploy
```

## 快速配置与使用

```bash
# 1. 创建仅本机可读的凭证文件（绝不入任何 Git 仓库）
mkdir -p ~/.config/auto-web-deploy && chmod 700 ~/.config/auto-web-deploy
cp templates/env.example ~/.config/auto-web-deploy/env
chmod 600 ~/.config/auto-web-deploy/env
# 填入 Cloudflare 最小权限 Token 及腾讯云国际站 QcloudTEOFullAccess 子账号密钥

# 2. 三端 API 连通性自检
bash scripts/check-auth.sh

# 3. 一键部署上线（支持自动推断静态/Vite/pnpm/npm 构建命令）
bash scripts/deploy-site.sh \
  --dir /path/to/project \
  --name my-site \
  --subdomain my-site

# 4. 需要即时刷新 EdgeOne CDN 缓存时（如同名替换了图片/视频等长缓存资源）
bash scripts/purge-cache.sh --host my-site.example.com
# 或按单文件精确刷新：
bash scripts/purge-cache.sh --url https://my-site.example.com/media/hero.mp4

# 5. 一键下线清理（强制需确认 --yes；默认保留 GitHub 仓库）
bash scripts/destroy-site.sh \
  --name my-site \
  --subdomain my-site \
  --yes
```

## 目录结构

```text
auto-web-deploy/
├── SKILL.md                # Agent 执行指令与全流程规范
├── README.md               # 本文件
├── templates/
│   └── env.example         # 最小权限凭证配置模板（chmod 600）
└── scripts/
    ├── check-auth.sh       # GitHub / Cloudflare / EdgeOne 三端自检
    ├── deploy-site.sh      # 一键建库、CF Workers Builds 绑定、EdgeOne 加速与验活
    ├── purge-cache.sh      # 一键刷新 EdgeOne CDN 缓存（整站 / 前缀 / URL）
    └── destroy-site.sh     # 一键清理 EdgeOne 域名、CF DNS 与 Worker
```
