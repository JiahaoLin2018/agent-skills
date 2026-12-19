---
name: auto-web-deploy
description: 一句话全自动网站上线与下线标准流程（GitHub 建库零密钥 + Cloudflare Workers Builds 主动拉取持续部署 + 腾讯云国际站 EdgeOne 加速域名 + Cloudflare DNS 灰云 CNAME + 自动免费 HTTPS）。当用户要求“部署一个新网站到 xxx.example.com”、“把本地项目发布到国内外都能访问”、“新建 GitHub 仓库并自动发布到 CF Workers + EdgeOne”，或要求下线/清理已部署子域名站点时，务必使用此技能。
---

# Auto Web Deploy（GitHub 零密钥 + CF Workers Builds + EdgeOne 全自动上站）

本技能将个人/独立网站的上线与持续部署标准化为 **「GitHub 零密钥 + Cloudflare Workers Builds 主动拉取 + 腾讯云国际站 EdgeOne 免费 CDN 加速 + Cloudflare DNS 灰云 CNAME + 自动免费 HTTPS」** 一体化幂等流程，解决 `*.workers.dev` 国内无法直连、Cloudflare 免费版国内延迟偏高、以及多平台重复手工点控制台的问题。

## 一、架构链路与核心优势

```text
用户（国内 30–80ms 秒开 / 海外全球加速）
  └─ HTTPS ─▶ 腾讯云国际站 EdgeOne 免费版（全球不含大陆区，免 ICP 备案）
                └─ HTTPS 回源（IP_DOMAIN 直连 + 自动改写 HostHeader，免建源站组）
                     └─ Cloudflare Workers（静态站 / 全栈 / API / D1 / R2 / KV）
                          ▲
                          │ Cloudflare Workers Builds 主动监听 main 分支拉取构建
                          └─ GitHub 仓库（0 个 CF 密钥、0 个 Actions 文件）
```

为什么采用「CF Workers Builds 主动拉取」而非 GitHub Actions 推送：
1. **GitHub 仓库绝对零密钥**：不需要往每个仓库写 `CLOUDFLARE_API_TOKEN` 或维护 `.github/workflows/*.yml`，密钥永不离开本机；后续轮换 Cloudflare Token 时，零仓库需要批量修改。
2. **免建 EdgeOne 源站组**：通过 `tccli teo CreateAccelerationDomain` 直接指定 `OriginType=IP_DOMAIN` + `HostHeader=<worker>.workers.dev` + `OriginProtocol=HTTPS`，比手动点控制台还少一步。
3. **国内直连快 + 后端能力强**：前端静态与全栈/D1/R2 能力留在 Cloudflare Workers，入口访问走 EdgeOne 亚太/香港优质线路，免备案且免费版单站点支持最多 200 个子域名。

---

## 二、零打扰浏览器自动化红线（强制遵守）

本技能的首次凭证配置、EdgeOne 站点开通或 GitHub App 仓库授权可能涉及网页控制台操作，必须严格遵守以下规范：

1. **严禁占用用户主力浏览器**：
   - **优先使用 Agent 内置独立浏览器**（如 Orca 内置独立标签页 `orca tab create`）或**独立的闲置浏览器/独立 Profile** 在后台静默操作。
   - **绝对禁止**直接接管用户正在使用的 Google Chrome 主窗口、抢占屏幕焦点或霸占键鼠，避免导致用户在协助期间无法正常操作电脑。
2. **人工边界清晰（不绕过任何安全校验）**：
   - 遇到账号登录、短信/MFA 二次验证、图形验证码、Cloudflare Turnstile 等人机校验时，**必须立即暂停并提示用户**在该独立浏览器标签页内自行完成；
   - 用户完成登录或验证后，剩余的填表、勾选最小权限、提取 ID/密钥并写入本机 `chmod 600` 配置文件的操作，均在独立浏览器后台静默完成，**绝不在终端或聊天记录中打印明文密钥**。

---

## 三、首次使用前置引导（无 EdgeOne / 无站点必看）

在执行首次初始化前，先核查用户是否已具备以下前提；若缺失则按如下路径引导（优先用内置/独立浏览器打开对应页面，不打扰用户主力浏览器）：

### 1. 域名与 Cloudflare 前提
- 域名 NS 已托管在 Cloudflare，且本机已安装并登录 `gh`（GitHub CLI）、`wrangler`（`npm i -g wrangler`）、`tccli`（`pip3 install tccli`）、`jq`、`curl`、`dig`。
- Cloudflare 后台已通过「Workers & Pages → Connect to Git」安装并授权过一次 **Cloudflare Workers and Pages** GitHub App（建议授权 `All repositories`，若仅授权指定仓库也没关系，本技能支持自动检测并补授）。

### 2. 腾讯云国际站 EdgeOne 开户与免费 4 站点自动领取（核心）
- **若用户还没有腾讯云 EdgeOne 国际站账号**：
  - 建议先注册 **腾讯云国际站（Tencent Cloud International）** 账号（区别于国内站：国际站免费版支持「全球可用区（不含中国大陆）」，**无需中国大陆 ICP 备案**即可使用香港/日本/新加坡亚太优质回国节点）。
- **若用户尚无 EdgeOne 站点（自动化领取流程）**：
  1. 使用 **Agent 内置独立浏览器或独立的闲置浏览器** 后台打开 **`https://edgeone.ai/zh/get-free-plan`**（或首页 `https://edgeone.ai/`），**绝不占用用户主力 Chrome**；
  2. 引导用户在该独立浏览器标签页完成账号登录（及可能出现的人机/图形验证）；
  3. 用户确认登录后，由 Agent 在该独立浏览器后台**自动化完成免费 4 个站点套餐（Free Plan）的领取与开通**；
  4. 随后自动在 EdgeOne 控制台添加用户主域名站点并提取 **`ZoneId`**（形如 `zone-xxxxxxxxxxxx`）：
     - **服务区域**：选择 `全球可用区（不含中国大陆）`（免备案）；
     - **接入方式**：选择 **`CNAME 接入`**（域名 NS 仍保留在 Cloudflare，互不冲突）；
     - 若过程中弹出登录态过期、MFA 或图形验证码，立即暂停交由用户在该独立标签内手工通过后再继续自动执行。

---

## 四、最小权限凭证配置（仅存本机 `chmod 600`）

所有凭证统一保存在 `~/.config/auto-web-deploy/env`（模板见 `templates/env.example`），创建目录与文件后必须强制执行 `chmod 700 ~/.config/auto-web-deploy && chmod 600 ~/.config/auto-web-deploy/env`。**严禁将真实凭证写入代码仓库、Skill 文件或长期记忆。**

| 平台 | 创建位置（建议在独立浏览器打开） | 最小权限要求 | 填入变量 |
| :--- | :--- | :--- | :--- |
| **Cloudflare** | `https://dash.cloudflare.com/profile/api-tokens`（创建**用户级**自定义令牌，底板可选「编辑 Cloudflare Workers」） | Account：`Workers Scripts: Edit`、`Workers Builds Configuration: Edit`；Zone（仅限定目标主域名）：`Zone: Read`、`DNS: Edit`、`Workers Routes: Edit` | `CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_ZONE_ID`、`CLOUDFLARE_ZONE_NAME`、`CLOUDFLARE_WORKERS_SUBDOMAIN` |
| **腾讯云国际站 EdgeOne** | `https://console.tencentcloud.com/cam/user`（新建自定义子用户，**仅勾选「编程访问」**，禁控制台登录） | 仅绑定一条预设策略：**`QcloudTEOFullAccess`**（绝不用主账号全局密钥） | `TENCENTCLOUD_SECRET_ID`、`TENCENTCLOUD_SECRET_KEY`、`EDGEONE_ZONE_ID`、`EDGEONE_ENDPOINT=teo.intl.tencentcloudapi.com`、`EDGEONE_REGION=ap-singapore` |

> **小技巧**：拿到 `CLOUDFLARE_API_TOKEN` 后，可直接通过 Cloudflare API（`GET /client/v4/accounts` 和 `GET /client/v4/zones?name=<domain>`）自动拉取 `CLOUDFLARE_ACCOUNT_ID` 和 `CLOUDFLARE_ZONE_ID`，无需手工翻页面复制。

---

## 五、标准执行流程

> 记 `SKILL_DIR` 为本技能所在目录（例如 `~/.orca/bots/bot/skills/auto-web-deploy` 或 `~/.claude/skills/auto-web-deploy`）。

### 1. 连通性自检（首次或排障必跑）
```bash
bash "$SKILL_DIR/scripts/check-auth.sh"
```
确认本地 CLI（`gh/wrangler/tccli/jq/curl/dig`）、GitHub 登录态、Cloudflare Token/Zone/DNS/Workers API、腾讯云国际站 EdgeOne `DescribeZones` 全部 `[OK]`。

### 2. 一句话全自动上站
```bash
bash "$SKILL_DIR/scripts/deploy-site.sh" \
  --dir /path/to/project \
  --name my-site \
  --subdomain my-site
```
常用可选参数：
- `--dist ./dist`：显式指定静态产物目录（未指定时自动探测 `dist` / `public` / `.`；当目录为 `.` 时自动生成 `.assetsignore` 拦截 `.git`、`.github`、`.env*`、`wrangler.jsonc` 等敏感文件，防止被当作静态资源暴露）
- `--main src/index.ts`：Worker 代码入口（纯 API 或全栈 Worker 时指定）
- `--build-cmd "pnpm run build"`：显式指定 CF Workers Builds 构建命令（未指定时自动根据 `package.json` 及 `pnpm-lock.yaml` 推断）
- `--visibility public`：GitHub 公开仓库（默认 `private`）
- `--skip-github`：仅重跑本地 CF Worker + EdgeOne + DNS 时跳过 GitHub 与 Builds 绑定
- `--direct-cf`：极少数特殊场景跳过 EdgeOne，直接绑定 Cloudflare Custom Domain

### 3. 自动判断并补授 GitHub App 仓库权限（无需人工操心）
- `deploy-site.sh` 会直接调用 `PUT /accounts/{id}/builds/repos/connections` 尝试连接新仓库：
  - 若用户的 Cloudflare GitHub App 已授权 **All repositories** → API 直接成功，**全程无需打开任何浏览器**；
  - 若仅授权了 **Only select repositories** → 脚本会立即报错退出码 `2` 并输出 `GITHUB_APP_AUTH_REQUIRED`。此时 Agent 自动使用 **内置/独立浏览器** 打开 `https://github.com/settings/installations` → 进入 `Cloudflare Workers and Pages` → `Configure` → 勾选新仓库保存（未登录则提示用户在该独立浏览器登一次），随后幂等重跑 `deploy-site.sh` 即可完成绑定与上线。

### 4. CDN 缓存策略与部署后必做提示（重要）
每次部署完成后，**必须主动向用户提示 CDN 缓存更新与刷新注意事项**：
- **动态 API / 鉴权页面（Basic Auth / SSR）**：必须在 Worker 响应头返回 `Cache-Control: private, no-store` 与 `Vary: Authorization`，避免 EdgeOne 节点误缓存动态响应或绕过鉴权；
- **带内容 Hash 的 JS/CSS 与 `max-age=0` HTML**：发版后自动生效，一般无需手动刷新 CDN；
- **同名替换的非 Hash 静态资源（图片、视频、PDF、在 `_headers` 配置了长 `max-age` 的静态文件）**：
  - **最佳实践**：优先**更换文件名**（如 `hero-v2.mp4`）或**加版本号参数**（如 `/media/hero.mp4?v=2`），可同时绕过 EdgeOne 边缘节点与老用户浏览器本地缓存；
  - **同名覆盖兜底**：发版后执行一键刷新脚本（底层调用 `tccli teo CreatePurgeTask`），并提醒用户老访客浏览器本地缓存仍可能受原 `max-age` 约束：
    ```bash
    # 整站刷新
    bash "$SKILL_DIR/scripts/purge-cache.sh" --host my-site.example.com
    # 按目录前缀刷新
    bash "$SKILL_DIR/scripts/purge-cache.sh" --prefix https://my-site.example.com/media/
    # 按精确 URL 刷新
    bash "$SKILL_DIR/scripts/purge-cache.sh" --url https://my-site.example.com/media/hero.mp4
    ```

### 5. 一键下线与资源清理（高危操作红线）
执行下线清理前，**必须先向用户列出将被删除的 EdgeOne 加速域名、Cloudflare DNS 记录与 Cloudflare Worker 名称，获得明确确认后再加 `--yes` 执行**：
```bash
bash "$SKILL_DIR/scripts/destroy-site.sh" \
  --name my-site \
  --subdomain my-site \
  --yes
```
- 默认保留 GitHub 仓库；仅当用户明确要求彻底删除仓库时，才追加 `--delete-github`。

---

## 六、上线验收标准
每次部署完成后必须输出以下实测证据：
1. `dig +short @1.1.1.1 <fqdn>` 返回 EdgeOne CNAME（`*.eo.dnse4.com`）与边缘节点 IP；
2. `curl -sSI https://<fqdn>` 返回 `HTTP/2 200`（且响应头含 `eo-log-uuid` 及 `server: cloudflare`，HTTPS 证书有效）；
3. 若静态目录为 `.`，抽查 `curl -sS -o /dev/null -w '%{http_code}' https://<fqdn>/.git/HEAD` 必须返回 **`404`**；
4. 确认目标 GitHub 仓库 `gh secret list` 为空（零密钥）、且 Cloudflare Workers Builds 触发器已成功绑定目标分支；
5. **向用户明确提示 CDN 缓存更新与刷新方式**（带 Hash 自动生效；同名覆盖长缓存静态文件建议改文件名/加 `?v=`，或执行 `scripts/purge-cache.sh` 刷新 EdgeOne 边缘缓存）。
