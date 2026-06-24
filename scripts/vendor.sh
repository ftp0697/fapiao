#!/usr/bin/env bash
# 本地化前端依赖（无 CDN 运行时）：固定版本下载到 web/static/vendor/。
# 重新生成：bash scripts/vendor.sh
set -euo pipefail

MDIT=14.1.0
DOMPURIFY=3.1.7
KATEX=0.16.11
TEXMATH=1.0.0

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENDOR="$ROOT/src/exam_md/web/static/vendor"
mkdir -p "$VENDOR/katex/fonts"

dl() { curl -sSLf -o "$2" "$1"; echo "  ✓ $(basename "$2")"; }

echo "markdown-it@$MDIT"
dl "https://cdn.jsdelivr.net/npm/markdown-it@$MDIT/dist/markdown-it.min.js" "$VENDOR/markdown-it.min.js"

echo "dompurify@$DOMPURIFY"
dl "https://cdn.jsdelivr.net/npm/dompurify@$DOMPURIFY/dist/purify.min.js" "$VENDOR/purify.min.js"

echo "markdown-it-texmath@$TEXMATH"
dl "https://cdn.jsdelivr.net/npm/markdown-it-texmath@$TEXMATH/texmath.js" "$VENDOR/markdown-it-texmath.js"

echo "katex@$KATEX"
dl "https://cdn.jsdelivr.net/npm/katex@$KATEX/dist/katex.min.js" "$VENDOR/katex/katex.min.js"
dl "https://cdn.jsdelivr.net/npm/katex@$KATEX/dist/katex.min.css" "$VENDOR/katex/katex.min.css"

echo "katex fonts (woff2)"
FONTS=$(curl -sSLf "https://data.jsdelivr.com/v1/package/npm/katex@$KATEX/flat" \
  | python -c "import sys,json;[print(f['name']) for f in json.load(sys.stdin)['files'] if f['name'].startswith('/dist/fonts/') and f['name'].endswith('.woff2')]" \
  | tr -d '\r')
for f in $FONTS; do
  dl "https://cdn.jsdelivr.net/npm/katex@$KATEX$f" "$VENDOR/katex/fonts/$(basename "$f")"
done

echo "Done. Vendored into $VENDOR"
