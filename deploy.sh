#!/usr/bin/env bash
set -euo pipefail

# 下载 docker-compose.yml 和 .env 后一键启动。
# 使用前请把 BASE_URL 改成你自己的仓库地址。
BASE_URL="https://raw.githubusercontent.com/your-account/free-image-openai/main"
INSTALL_DIR="${1:-free-image-openai}"

mkdir -p "$INSTALL_DIR"
cd "$INSTALL_DIR"

echo "正在下载 docker-compose.yml ..."
curl -fsSL -o docker-compose.yml "$BASE_URL/docker-compose.yml"

echo "正在下载 Dockerfile ..."
curl -fsSL -o Dockerfile "$BASE_URL/Dockerfile"

echo "正在下载 app 源码 ..."
mkdir -p app
APP_FILES=(config.py handle_text.py image_handler.py ratelimit.py server.py utils.py)
for file in "${APP_FILES[@]}"; do
  curl -fsSL -o "app/$file" "$BASE_URL/app/$file"
done

echo "正在下载 .env ..."
curl -fsSL -o .env "$BASE_URL/.env"

read -rp "请输入 API_KEY（直接回车则使用默认值）: " API_KEY_INPUT

if [[ -n "$API_KEY_INPUT" ]]; then
  awk -v key="$API_KEY_INPUT" '
    /^API_KEY=/ { print "API_KEY=" key; replaced=1; next }
    { print }
    END { if (!replaced) print "API_KEY=" key }
  ' .env > .env.tmp
  mv .env.tmp .env
fi

echo "正在启动服务 ..."
docker compose up -d --build
