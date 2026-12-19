#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${AUTO_WEB_DEPLOY_ENV:-$HOME/.config/auto-web-deploy/env}"

usage() {
  cat <<'EOF'
Usage:
  deploy-site.sh --dir <project_dir> --name <worker_and_repo_name> --subdomain <sub_or_fqdn> [options]

架构（CF Workers Builds 主动拉取 · GitHub 零密钥）：
  本地/GitHub 推代码 -> Cloudflare Workers Builds 主动拉取构建部署 -> EdgeOne 加速域名 -> CF 灰云 CNAME + 自动免费 HTTPS

Options:
  --dir <path>           本地项目目录（必填）
  --name <name>          GitHub 仓库名 & Cloudflare Worker 名（小写字母/数字/短横线，必填）
  --subdomain <sub|fqdn> 子域名（如 demo）或完整域名（如 demo.example.com）（必填）
  --dist <rel_dir>       静态资源目录（默认自动检测 dist/build/out/public，静态项目默认 .）
  --main <rel_file>      Worker 入口文件（如 src/index.ts，若提供则按 Worker 代码模式）
  --build-cmd <cmd>      显式指定 CF Workers Builds 构建命令（默认自动探测 pnpm/npm run build 或空）
  --visibility <mode>    GitHub 仓库可见性: private（默认）| public
  --skip-github          跳过 GitHub 建库、推送与 Workers Builds 绑定（仅执行本地 CF Deploy + EdgeOne + DNS）
  --direct-cf            跳过 EdgeOne，直接绑定 Cloudflare Custom Domain（极简备选）
  --force-config         强制覆盖已有 wrangler.jsonc
  -h, --help             显示帮助
EOF
}

PROJECT_DIR=""
SITE_NAME=""
SUBDOMAIN=""
ASSETS_DIR=""
WORKER_MAIN=""
BUILD_CMD=""
BUILD_CMD_SET=0
GH_VISIBILITY="private"
SKIP_GITHUB=0
DIRECT_CF=0
FORCE_CONFIG=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir) PROJECT_DIR="$2"; shift 2 ;;
    --name) SITE_NAME="$2"; shift 2 ;;
    --subdomain) SUBDOMAIN="$2"; shift 2 ;;
    --dist) ASSETS_DIR="$2"; shift 2 ;;
    --main) WORKER_MAIN="$2"; shift 2 ;;
    --build-cmd) BUILD_CMD="$2"; BUILD_CMD_SET=1; shift 2 ;;
    --visibility) GH_VISIBILITY="$2"; shift 2 ;;
    --skip-github) SKIP_GITHUB=1; shift ;;
    --direct-cf) DIRECT_CF=1; shift ;;
    --force-config) FORCE_CONFIG=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[ERROR] 未知参数: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ -z "$PROJECT_DIR" || -z "$SITE_NAME" || -z "$SUBDOMAIN" ]]; then
  echo "[ERROR] 缺少必填参数 --dir / --name / --subdomain" >&2
  usage
  exit 1
fi

if [[ ! -d "$PROJECT_DIR" ]]; then
  echo "[ERROR] 项目目录不存在: $PROJECT_DIR" >&2
  exit 1
fi

if [[ ! "$SITE_NAME" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]]; then
  echo "[ERROR] --name 仅允许小写字母、数字和短横线: $SITE_NAME" >&2
  exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[ERROR] 缺少凭证文件: $ENV_FILE" >&2
  exit 1
fi

# shellcheck disable=SC1090
source "$ENV_FILE"

export CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID

# 计算完整域名 FQDN
if [[ "$SUBDOMAIN" == *".$CLOUDFLARE_ZONE_NAME" ]]; then
  FQDN="$SUBDOMAIN"
elif [[ "$SUBDOMAIN" == "$CLOUDFLARE_ZONE_NAME" ]]; then
  FQDN="$CLOUDFLARE_ZONE_NAME"
else
  FQDN="${SUBDOMAIN}.${CLOUDFLARE_ZONE_NAME}"
fi

WORKER_HOST="${SITE_NAME}.${CLOUDFLARE_WORKERS_SUBDOMAIN}.workers.dev"

# 封装腾讯云国际站 TEO CLI
teo_cli() {
  tccli teo "$@" \
    --secretId "$TENCENTCLOUD_SECRET_ID" \
    --secretKey "$TENCENTCLOUD_SECRET_KEY" \
    --endpoint "$EDGEONE_ENDPOINT" \
    --region "$EDGEONE_REGION"
}

# 封装 Cloudflare DNS Upsert（支持 CNAME / TXT）
cf_dns_upsert() {
  local rec_type="$1"
  local rec_name="$2"
  local rec_content="$3"
  local rec_proxied="${4:-false}"

  if [[ "$rec_name" != *"$CLOUDFLARE_ZONE_NAME" ]]; then
    rec_name="${rec_name}.${CLOUDFLARE_ZONE_NAME}"
  fi
  rec_name="${rec_name%.}"

  local existing_json existing_id payload resp
  existing_json="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
    "https://api.cloudflare.com/client/v4/zones/$CLOUDFLARE_ZONE_ID/dns_records?type=${rec_type}&name=${rec_name}")"
  existing_id="$(echo "$existing_json" | jq -r '.result[0].id // empty')"

  payload="$(jq -n \
    --arg type "$rec_type" \
    --arg name "$rec_name" \
    --arg content "$rec_content" \
    --argjson proxied "$rec_proxied" \
    '{type:$type, name:$name, content:$content, ttl:1, proxied:$proxied}')"

  if [[ -n "$existing_id" ]]; then
    resp="$(curl -sS -X PUT \
      -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
      -H "Content-Type: application/json" \
      --data "$payload" \
      "https://api.cloudflare.com/client/v4/zones/$CLOUDFLARE_ZONE_ID/dns_records/$existing_id")"
    echo "[DNS] 更新 $rec_type $rec_name -> $rec_content (proxied=$rec_proxied)"
  else
    resp="$(curl -sS -X POST \
      -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
      -H "Content-Type: application/json" \
      --data "$payload" \
      "https://api.cloudflare.com/client/v4/zones/$CLOUDFLARE_ZONE_ID/dns_records")"
    echo "[DNS] 新增 $rec_type $rec_name -> $rec_content (proxied=$rec_proxied)"
  fi

  if ! echo "$resp" | jq -e '.success == true' >/dev/null 2>&1; then
    echo "[ERROR] Cloudflare DNS 写入失败: $(echo "$resp" | jq -c '.errors // .')" >&2
    exit 1
  fi
}

echo "=========================================="
echo " 项目目录 : $PROJECT_DIR"
echo " 项目名称 : $SITE_NAME"
echo " 目标域名 : https://${FQDN}"
echo " 回源地址 : https://${WORKER_HOST}"
echo " 持续部署 : Cloudflare Workers Builds 主动拉取 GitHub（GitHub 零密钥）"
echo " 加速模式 : $( [[ "$DIRECT_CF" -eq 1 ]] && echo '纯 Cloudflare Custom Domain' || echo 'Cloudflare Workers + EdgeOne CDN' )"
echo "=========================================="

cd "$PROJECT_DIR"

# 自动探测静态构建目录与构建命令
HAS_BUILD_SCRIPT=0
if [[ -f package.json ]] && jq -e '.scripts.build != null' package.json >/dev/null 2>&1; then
  HAS_BUILD_SCRIPT=1
fi

if [[ "$BUILD_CMD_SET" -eq 0 ]]; then
  if [[ "$HAS_BUILD_SCRIPT" -eq 1 ]]; then
    if [[ -f pnpm-lock.yaml ]]; then
      BUILD_CMD="pnpm run build"
    else
      BUILD_CMD="npm run build"
    fi
  else
    BUILD_CMD=""
  fi
fi

if [[ -z "$WORKER_MAIN" && -z "$ASSETS_DIR" ]]; then
  if [[ "$HAS_BUILD_SCRIPT" -eq 1 ]]; then
    ASSETS_DIR="./dist"
  elif [[ -d "./dist" ]]; then
    ASSETS_DIR="./dist"
  elif [[ -d "./public" ]]; then
    ASSETS_DIR="./public"
  else
    ASSETS_DIR="."
  fi
fi

# 1. 生成 wrangler.jsonc / .gitignore / .assetsignore（不生成任何 GitHub Actions 文件）
if [[ ! -f wrangler.jsonc && ! -f wrangler.toml ]] || [[ "$FORCE_CONFIG" -eq 1 ]]; then
  COMPAT_DATE="$(date +%Y-%m-%d)"
  echo "[STEP 1] 生成 wrangler.jsonc ..."
  if [[ "$DIRECT_CF" -eq 1 ]]; then
    ROUTES_BLOCK=",
  \"routes\": [
    { \"pattern\": \"${FQDN}\", \"custom_domain\": true }
  ]"
  else
    ROUTES_BLOCK=""
  fi

  if [[ -n "$WORKER_MAIN" && -n "$ASSETS_DIR" ]]; then
    cat > wrangler.jsonc <<EOF
{
  "name": "${SITE_NAME}",
  "compatibility_date": "${COMPAT_DATE}",
  "workers_dev": true,
  "main": "${WORKER_MAIN}",
  "assets": {
    "directory": "${ASSETS_DIR}"
  }${ROUTES_BLOCK}
}
EOF
  elif [[ -n "$WORKER_MAIN" ]]; then
    cat > wrangler.jsonc <<EOF
{
  "name": "${SITE_NAME}",
  "compatibility_date": "${COMPAT_DATE}",
  "workers_dev": true,
  "main": "${WORKER_MAIN}"${ROUTES_BLOCK}
}
EOF
  else
    cat > wrangler.jsonc <<EOF
{
  "name": "${SITE_NAME}",
  "compatibility_date": "${COMPAT_DATE}",
  "workers_dev": true,
  "assets": {
    "directory": "${ASSETS_DIR}"
  }${ROUTES_BLOCK}
}
EOF
  fi
else
  echo "[STEP 1] 保留现有 wrangler 配置文件"
fi

if [[ ! -f .gitignore ]]; then
  cat > .gitignore <<'EOF'
node_modules/
.wrangler/
.env
.env.*
.DS_Store
EOF
fi

if [[ "$ASSETS_DIR" == "." && ! -f .assetsignore ]]; then
  cat > .assetsignore <<'EOF'
.git
.git/**
.github
.github/**
.wrangler
.wrangler/**
.gitignore
.assetsignore
wrangler.jsonc
wrangler.toml
.env
.env.*
node_modules
node_modules/**
.DS_Store
EOF
fi

# 2. GitHub 建库并推送代码（零 Secrets，零 workflow 文件）
GH_OWNER=""
GH_USER_ID=""
GH_REPO_ID=""
REPO_FULL=""

if [[ "$SKIP_GITHUB" -eq 0 ]]; then
  echo "[STEP 2] 初始化 Git 并创建/推送 GitHub 仓库（零密钥、零 Actions 文件）..."
  GH_OWNER="$(gh api user -q .login)"
  GH_USER_ID="$(gh api user -q .id)"
  REPO_FULL="${GH_OWNER}/${SITE_NAME}"

  if [[ ! -d .git ]]; then
    git init -b main
  else
    CURRENT_BRANCH="$(git symbolic-ref --short HEAD 2>/dev/null || echo main)"
    if [[ "$CURRENT_BRANCH" != "main" ]]; then
      git branch -M main
    fi
  fi

  git add -A
  if ! git diff --cached --quiet; then
    git commit -m "chore: setup Cloudflare Workers site for ${FQDN}"
  fi

  if gh repo view "$REPO_FULL" >/dev/null 2>&1; then
    echo "[GitHub] 仓库已存在: ${REPO_FULL}"
  else
    gh repo create "$REPO_FULL" "--${GH_VISIBILITY}"
  fi

  if ! git remote get-url origin >/dev/null 2>&1; then
    git remote add origin "git@github.com:${REPO_FULL}.git"
  fi
  git push -u origin main

  GH_REPO_ID="$(gh api "repos/${REPO_FULL}" -q .id)"
  echo "[GitHub] 推送完成: https://github.com/${REPO_FULL} (repo_id=${GH_REPO_ID})"
else
  echo "[STEP 2] 已按参数跳过 GitHub 步骤"
fi

# 3. 本地首次构建并发布到 Cloudflare Workers（确保 Worker 立即存在并拿到 script tag）
echo "[STEP 3] 执行本地首次部署到 Cloudflare Workers ..."
if [[ "$HAS_BUILD_SCRIPT" -eq 1 ]]; then
  if [[ -f pnpm-lock.yaml ]] && command -v pnpm >/dev/null 2>&1; then
    pnpm install --frozen-lockfile || pnpm install
    pnpm run build
  else
    if [[ -f package-lock.json ]]; then
      npm ci
    else
      npm install
    fi
    npm run build
  fi
fi

wrangler deploy
echo "[CF] Worker 首次部署完成: https://${WORKER_HOST}"

# 4. 绑定 Cloudflare Workers Builds（CF 主动监听 GitHub main 分支自动构建部署）
if [[ "$SKIP_GITHUB" -eq 0 ]]; then
  echo "[STEP 4] 绑定 Cloudflare Workers Builds（CF 主动监听 GitHub main 分支）..."

  SCRIPT_TAG="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
    "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/workers/scripts" \
    | jq -r --arg name "$SITE_NAME" '.result[] | select(.id == $name) | .tag // empty')"

  if [[ -z "$SCRIPT_TAG" ]]; then
    echo "[ERROR] 未能获取 Worker (${SITE_NAME}) 的 script tag" >&2
    exit 1
  fi

  BUILD_TOKEN_UUID="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
    "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/builds/tokens" \
    | jq -r '.result[0].build_token_uuid // empty')"

  if [[ -z "$BUILD_TOKEN_UUID" ]]; then
    echo "[ERROR] Cloudflare 账号中未找到可用的 Workers Builds 内部 build_token_uuid，请先在 CF 控制台连接一次 GitHub。" >&2
    exit 1
  fi

  CONN_RESP="$(curl -sS -X PUT \
    -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
    -H "Content-Type: application/json" \
    --data "$(jq -n \
      --arg acc_id "$GH_USER_ID" \
      --arg acc_name "$GH_OWNER" \
      --arg repo_id "$GH_REPO_ID" \
      --arg repo_name "$SITE_NAME" \
      '{provider_type:"github", provider_account_id:$acc_id, provider_account_name:$acc_name, repo_id:$repo_id, repo_name:$repo_name}')" \
    "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/builds/repos/connections")"

  if ! echo "$CONN_RESP" | jq -e '.success == true' >/dev/null 2>&1; then
    echo "[GITHUB_APP_AUTH_REQUIRED] Cloudflare Workers Builds 无法连接仓库 ${REPO_FULL}（可能是 Cloudflare GitHub App 仅授权了部分仓库）。" >&2
    echo "[DETAIL] $(echo "$CONN_RESP" | jq -c '.errors // .')" >&2
    echo "[ACTION] 请在 Orca 内置浏览器打开 https://github.com/settings/installations 为 Cloudflare Workers and Pages 授权仓库 ${SITE_NAME} 后重试。" >&2
    exit 2
  fi

  REPO_CONN_UUID="$(echo "$CONN_RESP" | jq -r '.result.repo_connection_uuid')"
  echo "[CF Builds] 仓库连接就绪: ${REPO_FULL} (${REPO_CONN_UUID})"

  EXISTING_TRIGGERS="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
    "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/builds/workers/$SCRIPT_TAG/triggers")"

  if echo "$EXISTING_TRIGGERS" | jq -e --arg rname "$SITE_NAME" '.result[]? | select(.repo_connection.repo_name == $rname and (.branch_includes | index("main")))' >/dev/null 2>&1; then
    echo "[CF Builds] main 分支自动构建触发器已存在（跳过创建）"
  else
    TRIG_RESP="$(curl -sS -X POST \
      -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
      -H "Content-Type: application/json" \
      --data "$(jq -n \
        --arg script_id "$SCRIPT_TAG" \
        --arg token_uuid "$BUILD_TOKEN_UUID" \
        --arg trig_name "$SITE_NAME" \
        --arg build_cmd "$BUILD_CMD" \
        --arg repo_conn "$REPO_CONN_UUID" \
        '{
          external_script_id: $script_id,
          build_token_uuid: $token_uuid,
          trigger_name: $trig_name,
          build_command: $build_cmd,
          deploy_command: "npx wrangler deploy",
          root_directory: "/",
          branch_includes: ["main"],
          branch_excludes: [],
          path_includes: ["*"],
          path_excludes: [],
          build_caching_enabled: true,
          repo_connection_uuid: $repo_conn
        }')" \
      "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/builds/triggers")"

    if ! echo "$TRIG_RESP" | jq -e '.success == true' >/dev/null 2>&1; then
      echo "[ERROR] 创建 CF Workers Builds 触发器失败: $(echo "$TRIG_RESP" | jq -c '.errors // .')" >&2
      exit 1
    fi
    TRIG_UUID="$(echo "$TRIG_RESP" | jq -r '.result.trigger_uuid')"
    echo "[CF Builds] 已创建 main 分支自动构建触发器: ${TRIG_UUID} (build_command='${BUILD_CMD}')"
  fi
fi

# 5. EdgeOne 加速域名 + CF DNS CNAME + 免费 SSL
if [[ "$DIRECT_CF" -eq 0 ]]; then
  echo "[STEP 5] 配置 EdgeOne 加速域名、CF DNS CNAME 与免费 SSL ..."
  EO_EXISTING="$(teo_cli DescribeAccelerationDomains \
    --ZoneId "$EDGEONE_ZONE_ID" \
    --Filters "[{\"Name\":\"domain-name\",\"Values\":[\"$FQDN\"]}]")"

  if echo "$EO_EXISTING" | jq -e '.TotalCount > 0' >/dev/null 2>&1; then
    echo "[EdgeOne] 加速域名已存在: ${FQDN}（跳过创建）"
  else
    ORIGIN_JSON="$(jq -n \
      --arg origin "$WORKER_HOST" \
      '{OriginType:"IP_DOMAIN", Origin:$origin, HostHeader:$origin}')"
    EO_CREATE="$(teo_cli CreateAccelerationDomain \
      --ZoneId "$EDGEONE_ZONE_ID" \
      --DomainName "$FQDN" \
      --OriginInfo "$ORIGIN_JSON" \
      --OriginProtocol "HTTPS" \
      --HttpsOriginPort 443 \
      --IPv6Status "follow")"
    echo "[EdgeOne] 已创建加速域名: ${FQDN} -> https://${WORKER_HOST}"

    VERIFY_SUB="$(echo "$EO_CREATE" | jq -r '.OwnershipVerification.DnsVerification.Subdomain // empty')"
    VERIFY_TYPE="$(echo "$EO_CREATE" | jq -r '.OwnershipVerification.DnsVerification.RecordType // empty')"
    VERIFY_VAL="$(echo "$EO_CREATE" | jq -r '.OwnershipVerification.DnsVerification.RecordValue // empty')"
    if [[ -n "$VERIFY_SUB" && -n "$VERIFY_TYPE" && -n "$VERIFY_VAL" ]]; then
      echo "[EdgeOne] 检测到域名归属权验证记录，自动写入 CF DNS..."
      cf_dns_upsert "$VERIFY_TYPE" "$VERIFY_SUB" "$VERIFY_VAL" false
      sleep 5
      teo_cli VerifyOwnership --Domain "$FQDN" >/dev/null || true
    fi
  fi

  EO_DOMAIN_INFO="$(teo_cli DescribeAccelerationDomains \
    --ZoneId "$EDGEONE_ZONE_ID" \
    --Filters "[{\"Name\":\"domain-name\",\"Values\":[\"$FQDN\"]}]")"
  EO_CNAME="$(echo "$EO_DOMAIN_INFO" | jq -r '.AccelerationDomains[0].Cname // empty')"
  if [[ -z "$EO_CNAME" ]]; then
    echo "[ERROR] 未能获取 EdgeOne 分配的 CNAME: $EO_DOMAIN_INFO" >&2
    exit 1
  fi
  echo "[EdgeOne] 分配的 CNAME: ${EO_CNAME}"

  # 写入 CF DNS CNAME（必须灰云 proxied=false，避免绕回 CF 免费线路）
  cf_dns_upsert "CNAME" "$FQDN" "$EO_CNAME" false

  # 启用 EdgeOne 自动免费 HTTPS 证书
  echo "[SSL] 触发 EdgeOne 免费 HTTPS 证书自动签发 (eofreecert)..."
  teo_cli ModifyHostsCertificate \
    --ZoneId "$EDGEONE_ZONE_ID" \
    --Hosts "[\"$FQDN\"]" \
    --Mode "eofreecert" >/dev/null || true
fi

# 6. 上线验证
echo ""
echo "[STEP 6] 端到端上线验证..."
EDGE_IP=""
HTTP_CODE="000"
for i in $(seq 1 30); do
  EDGE_IP="$(dig +short @1.1.1.1 "$FQDN" | grep -E '^[0-9]+\.' | head -n 1 || true)"
  if [[ -n "$EDGE_IP" ]]; then
    HTTP_CODE="$(curl -sS -o /dev/null -w '%{http_code}' --resolve "${FQDN}:443:${EDGE_IP}" --max-time 10 "https://${FQDN}" 2>/dev/null || true)"
    HTTP_CODE="${HTTP_CODE:-000}"
    if [[ "$HTTP_CODE" =~ ^(200|204|301|302|307|308)$ ]]; then
      break
    fi
  fi
  echo "[VERIFY] 等待 EdgeOne 节点与免费 HTTPS 证书全网生效 (IP=${EDGE_IP:-pending}, HTTP=${HTTP_CODE}, $((i * 5))s)..."
  sleep 5
done

echo "公网 DNS 解析 (@1.1.1.1):"
dig +short @1.1.1.1 "$FQDN" || true

echo ""
echo "=========================================="
echo " 部署完成汇总（CF Workers Builds 主动拉取 · GitHub 零密钥）"
echo " 访问地址 : https://${FQDN}"
echo " 验证状态 : HTTP ${HTTP_CODE}"
echo " Worker源 : https://${WORKER_HOST}"
echo " 后续发版 : 本地改代码后直接 git push origin main，Cloudflare 自动拉取构建部署"
echo " 缓存提示 : 带 Hash 的 JS/CSS 与 max-age=0 HTML 自动生效；若同名替换图片/视频等长缓存静态文件，建议改名或加 ?v=版本号，或执行 purge-cache.sh --host ${FQDN} 刷新 EdgeOne CDN"
echo "=========================================="
