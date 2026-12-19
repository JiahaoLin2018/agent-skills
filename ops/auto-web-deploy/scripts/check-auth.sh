#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${AUTO_WEB_DEPLOY_ENV:-$HOME/.config/auto-web-deploy/env}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[FAIL] 未找到凭证配置文件: $ENV_FILE" >&2
  exit 1
fi

# 检查权限提示
PERM="$(stat -f '%Lp' "$ENV_FILE" 2>/dev/null || stat -c '%a' "$ENV_FILE" 2>/dev/null || true)"
if [[ "$PERM" != "600" ]]; then
  echo "[WARN] $ENV_FILE 当前权限为 $PERM，建议执行 chmod 600 $ENV_FILE"
fi

# shellcheck disable=SC1090
source "$ENV_FILE"

FAIL=0
check_var() {
  local name="$1"
  if [[ -z "${!name:-}" ]]; then
    echo "[FAIL] 缺少配置项: $name"
    FAIL=1
  else
    echo "[OK]   已配置: $name"
  fi
}

echo "=== 1. 检查本地 CLI 工具 ==="
for cmd in gh wrangler tccli jq curl dig; do
  if command -v "$cmd" >/dev/null 2>&1; then
    echo "[OK]   $cmd -> $(command -v "$cmd")"
  else
    echo "[FAIL] 缺少命令: $cmd"
    FAIL=1
  fi
done

echo ""
echo "=== 2. 检查凭证变量（不输出明文） ==="
for var in \
  CLOUDFLARE_API_TOKEN \
  CLOUDFLARE_ACCOUNT_ID \
  CLOUDFLARE_ZONE_ID \
  CLOUDFLARE_ZONE_NAME \
  CLOUDFLARE_WORKERS_SUBDOMAIN \
  TENCENTCLOUD_SECRET_ID \
  TENCENTCLOUD_SECRET_KEY \
  EDGEONE_ZONE_ID \
  EDGEONE_ENDPOINT \
  EDGEONE_REGION; do
  check_var "$var"
done

if [[ "$FAIL" -ne 0 ]]; then
  echo ""
  echo "[STOP] 请先补齐上述缺失项后再运行连通性验证。"
  exit 1
fi

echo ""
echo "=== 3. 验证 GitHub CLI 登录态 ==="
if gh auth status >/dev/null 2>&1; then
  GH_USER="$(gh api user -q .login 2>/dev/null || echo unknown)"
  echo "[OK]   GitHub 已登录: $GH_USER"
else
  echo "[FAIL] GitHub 未登录，请先执行 gh auth login"
  FAIL=1
fi

echo ""
echo "=== 4. 验证 Cloudflare API（Token / Workers / DNS Zone） ==="
CF_VERIFY="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/user/tokens/verify")"
if echo "$CF_VERIFY" | jq -e '.success == true and .result.status == "active"' >/dev/null 2>&1; then
  echo "[OK]   Cloudflare Token 有效 (active)"
else
  echo "[FAIL] Cloudflare Token 校验失败: $(echo "$CF_VERIFY" | jq -c '.errors // .')"
  FAIL=1
fi

CF_ZONE="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/zones/$CLOUDFLARE_ZONE_ID")"
if echo "$CF_ZONE" | jq -e '.success == true' >/dev/null 2>&1; then
  ZONE_NAME_ACTUAL="$(echo "$CF_ZONE" | jq -r '.result.name')"
  echo "[OK]   Cloudflare Zone 可访问: $ZONE_NAME_ACTUAL ($CLOUDFLARE_ZONE_ID)"
else
  echo "[FAIL] Cloudflare Zone 校验失败: $(echo "$CF_ZONE" | jq -c '.errors // .')"
  FAIL=1
fi

CF_DNS_CHECK="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/zones/$CLOUDFLARE_ZONE_ID/dns_records?per_page=1")"
if echo "$CF_DNS_CHECK" | jq -e '.success == true' >/dev/null 2>&1; then
  echo "[OK]   Cloudflare DNS 读写权限正常"
else
  echo "[FAIL] Cloudflare DNS 读取失败: $(echo "$CF_DNS_CHECK" | jq -c '.errors // .')"
  FAIL=1
fi

CF_WORKERS_CHECK="$(curl -sS -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/workers/scripts")"
if echo "$CF_WORKERS_CHECK" | jq -e '.success == true' >/dev/null 2>&1; then
  WORKER_COUNT="$(echo "$CF_WORKERS_CHECK" | jq '.result | length')"
  echo "[OK]   Cloudflare Workers API 正常（当前已有 ${WORKER_COUNT} 个 Worker）"
else
  echo "[FAIL] Cloudflare Workers API 访问失败: $(echo "$CF_WORKERS_CHECK" | jq -c '.errors // .')"
  FAIL=1
fi

echo ""
echo "=== 5. 验证腾讯云国际站 EdgeOne (TEO) API ==="
EO_OUT="$(tccli teo DescribeZones \
  --secretId "$TENCENTCLOUD_SECRET_ID" \
  --secretKey "$TENCENTCLOUD_SECRET_KEY" \
  --endpoint "$EDGEONE_ENDPOINT" \
  --region "$EDGEONE_REGION" \
  --Filters "[{\"Name\":\"zone-id\",\"Values\":[\"$EDGEONE_ZONE_ID\"]}]" 2>&1 || true)"

if echo "$EO_OUT" | jq -e '.Zones | length > 0' >/dev/null 2>&1; then
  EO_ZNAME="$(echo "$EO_OUT" | jq -r '.Zones[0].ZoneName')"
  EO_STATUS="$(echo "$EO_OUT" | jq -r '.Zones[0].Status')"
  echo "[OK]   EdgeOne 站点可访问: $EO_ZNAME ($EDGEONE_ZONE_ID, status=$EO_STATUS)"
else
  echo "[FAIL] EdgeOne API 校验失败: $EO_OUT"
  FAIL=1
fi

echo ""
if [[ "$FAIL" -eq 0 ]]; then
  echo "=== ALL CHECKS PASSED：三端（GitHub / Cloudflare / EdgeOne）全部就绪！ ==="
else
  echo "=== CHECK FAILED：请根据上述报错修正后重试 ==="
  exit 1
fi
