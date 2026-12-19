#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${AUTO_WEB_DEPLOY_ENV:-$HOME/.config/auto-web-deploy/env}"

usage() {
  cat <<'EOF'
Usage:
  purge-cache.sh --host <sub_or_fqdn>
  purge-cache.sh --prefix <https://domain/path/>
  purge-cache.sh --url <https://domain/file1> [--url <https://domain/file2> ...]

说明：调用腾讯云国际站 EdgeOne API (CreatePurgeTask) 一键刷新边缘节点缓存。
  --host <sub|fqdn>   整站刷新指定域名（如 demo 或 demo.example.com）
  --prefix <url>      按目录前缀刷新（可重复传入）
  --url <url>         按单文件 URL 精确刷新（可重复传入）
  -h, --help          显示帮助
EOF
}

PURGE_TYPE=""
TARGETS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) PURGE_TYPE="purge_host"; TARGETS+=("$2"); shift 2 ;;
    --prefix) PURGE_TYPE="purge_prefix"; TARGETS+=("$2"); shift 2 ;;
    --url) PURGE_TYPE="purge_url"; TARGETS+=("$2"); shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[ERROR] 未知参数: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ -z "$PURGE_TYPE" || "${#TARGETS[@]}" -eq 0 ]]; then
  echo "[ERROR] 请指定 --host / --prefix / --url 之一" >&2
  usage
  exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[ERROR] 缺少凭证文件: $ENV_FILE" >&2
  exit 1
fi

# shellcheck disable=SC1090
source "$ENV_FILE"

NORM_TARGETS=()
for t in "${TARGETS[@]}"; do
  if [[ "$PURGE_TYPE" == "purge_host" ]]; then
    if [[ "$t" == *".$CLOUDFLARE_ZONE_NAME" || "$t" == "$CLOUDFLARE_ZONE_NAME" ]]; then
      NORM_TARGETS+=("$t")
    else
      NORM_TARGETS+=("${t}.${CLOUDFLARE_ZONE_NAME}")
    fi
  else
    NORM_TARGETS+=("$t")
  fi
done

TARGETS_JSON="$(printf '%s\n' "${NORM_TARGETS[@]}" | jq -R . | jq -s .)"

echo "=== 刷新 EdgeOne CDN 缓存 (Type=${PURGE_TYPE}) ==="
echo "Targets: ${TARGETS_JSON}"

OUT="$(tccli teo CreatePurgeTask \
  --secretId "$TENCENTCLOUD_SECRET_ID" \
  --secretKey "$TENCENTCLOUD_SECRET_KEY" \
  --endpoint "$EDGEONE_ENDPOINT" \
  --region "$EDGEONE_REGION" \
  --ZoneId "$EDGEONE_ZONE_ID" \
  --Type "$PURGE_TYPE" \
  --Targets "$TARGETS_JSON")"

echo "$OUT" | jq '{JobId, FailedList, RequestId}'
echo "[TIP] CDN 刷新仅清理 EdgeOne 边缘节点；若文件曾设置长 max-age，老用户浏览器本地缓存需强刷，建议重要大文件更新优先改文件名或加 ?v=版本号。"
