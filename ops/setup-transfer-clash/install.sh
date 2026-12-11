#!/usr/bin/env bash
# 通用 Skill 安装脚本
# 将当前目录部署到 ~/.claude/skills/<目录名>/（自动排除本地 IDE/系统/缓存文件）

set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_NAME="$(basename "$SRC")"
DST="${HOME}/.claude/skills/${SKILL_NAME}"

mkdir -p "$DST"
if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete \
        --exclude='.DS_Store' \
        --exclude='.idea' \
        --exclude='__pycache__' \
        --exclude='*.pyc' \
        --exclude='config.conf' \
        "$SRC"/ "$DST"/
else
    cp -r "$SRC"/. "$DST"/
    rm -rf "$DST/.idea" "$DST/.DS_Store" "$DST/scripts/.DS_Store" "$DST/scripts/__pycache__" "$DST/scripts/config.conf"
fi

echo "✅ ${SKILL_NAME} installed to ${DST}"
