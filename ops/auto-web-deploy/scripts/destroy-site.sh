#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${AUTO_WEB_DEPLOY_ENV:-$HOME/.config/auto-web-deploy/env}"

usage() {
  cat <<'EOF'
Usage:
  destroy-site.sh --name <worker_name> --subdomain <sub_or_fqdn> --yes [--delete-github]

说明（高危清理脚本，必须显式传 --yes 才执行）：
  1. 停用并删除 EdgeOne 加速域名
  2. 删除 Cloudflare DNS 中该域名的 CNAME 及关联的 EdgeOne 证书验证记录
  3. 删除 Cloudflare Worker（wrangler delete）
  4. 默认保留 GitHub 仓库；仅当显式传入 --delete-github 时才删除仓库
EOF
}

SITE_NAME=""
SUBDOMAIN=""
CONFIRMED=0
DELETE_GITHUB=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --name) SITE_NAME="$2"; shift 2 ;;
    --subdomain) SUBDOMAIN="$2"; shift 2 ;;
    --yes) CONFIRMED=1; shift ;;
    --delete-github) DELETE_GITHUB=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[ERROR] 未知参数: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ -z "$SITE_NAME" || -z "$SUBDOMAIN" ]]; then
  usage; exit 1
fi

if [[ "$CONFIRMED" -ne 1 ]]; then
  echo "[ABORT] 破坏性操作：必须确认影响范围后显式传入 --yes 才可执行！" >&2
  exit 1
fi

# shellcheck disable=SC1090
source "$ENV_FILE"
export CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID

if [[ "$SUBDOMAIN" == *".$CLOUDFLARE_ZONE_NAME" ]]; then
  FQDN="$SUBDOMAIN"
else
  FQDN="${SUBDOMAIN}.${CLOUDFLARE_ZONE_NAME}"
fi

teo_cli() {
  tccli teo "$@" \
    --secretId "$TENCENTCLOUD_SECRET_ID" \
    --secretKey "$TENCENTCLOUD_SECRET_KEY" \
    --endpoint "$EDGEONE_ENDPOINT" \
    --region "$EDGEONE_REGION"
}

echo "=== 1. 清理 EdgeOne 加速域名: $FQDN ==="
EO_CHECK="$(teo_cli DescribeAccelerationDomains \
  --ZoneId "$EDGEONE_ZONE_ID" \
  --Filters "[{\"Name\":\"domain-name\",\"Values\":[\"$FQDN\"]}]")"
if echo "$EO_CHECK" | jq -e '.TotalCount > 0' >/dev/null 2>&1; then
  teo_cli ModifyAccelerationDomainStatuses \
    --ZoneId "$EDGEONE_ZONE_ID" \
    --DomainNames "[\"$FQDN\"]" \
    --Status "offline" \
    --Force true >/dev/null || true
  sleep 2
  teo_cli DeleteAccelerationDomains \
    --ZoneId "$EDGEONE_ZONE_ID" \
    --DomainNames "[\"$FQDN\"]" \
    --Force true >/dev/null
  echo "[OK] EdgeOne 加速域名已删除: $FQDN"
else
  echo "[SKIP] EdgeOne 未找到域名: $FQDN"
fi

echo "=== 2. 清理 Cloudflare DNS 记录: $FQDN 及关联验证记录 ==="
RECORDS="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/zones/$CLOUDFLARE_ZONE_ID/dns_records?per_page=100")"

echo "$RECORDS" | jq -r --arg fqdn "$FQDN" '
  .result[]
  | select(.name == $fqdn or (.name | endswith("." + $fqdn)))
  | "\(.id)\t\(.type)\t\(.name)"
' | while IFS=$'\t' read -r rid rtype rname; do
  [[ -z "$rid" ]] && continue
  curl -sS -X DELETE \
    -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
    "https://api.cloudflare.com/client/v4/zones/$CLOUDFLARE_ZONE_ID/dns_records/$rid" >/dev/null
  echo "[OK] 删除 DNS 记录: $rtype $rname ($rid)"
done

echo "=== 3. 删除 Cloudflare Worker: $SITE_NAME ==="
wrangler delete --name "$SITE_NAME" --force || echo "[WARN] Worker 可能已不存在"

if [[ "$DELETE_GITHUB" -eq 1 ]]; then
  echo "=== 4. 删除 GitHub 仓库 ==="
  GH_OWNER="$(gh api user -q .login)"
  gh repo delete "${GH_OWNER}/${SITE_NAME}" --yes
  echo "[OK] 已删除 GitHub 仓库: ${GH_OWNER}/${SITE_NAME}"
else
  echo "=== 4. GitHub 仓库已保留（如需删除请显式加 --delete-github） ==="
fi

echo "=== 下线清理完成 ==="
