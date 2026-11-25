#!/bin/bash
cd -- "$(dirname -- "$0")" || exit 1
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
if ! command -v node >/dev/null 2>&1; then
  echo "Node.js belum ditemukan. Pasang Node.js 24 lalu klik launcher ini kembali."
  exit 1
fi
exec node scripts/run-local.mjs
