#!/usr/bin/env bash
# запуск бота на Linux / Mac / Raspberry Pi
cd "$(dirname "$0")"
if ! command -v node >/dev/null; then
  echo "нужен Node.js 22+: https://nodejs.org (или: curl -fsSL https://deb.nodesource.com/setup_22.x | sudo bash - && sudo apt install -y nodejs)"
  exit 1
fi
[ -d node_modules ] || npm install --omit=dev
exec npm start
