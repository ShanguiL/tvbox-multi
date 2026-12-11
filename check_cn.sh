#!/bin/sh
# 国内直连可达性自检：把当前产物里的所有源/直播地址，用「本机网络（无 VPN）」逐个探测，
# 产出 cn-reachable.json，供 collect.py 过滤掉国内打不开的源。
#
# 用法（推荐在真机上跑，模拟真实用户网络）：
#   sh check_cn.sh <产物目录>            # 默认当前目录
#   sh check_cn.sh /data/local/tmp      # 目录里放 tvbox-video.json / tvbox-live.json
#
# 输出：<产物目录>/cn-reachable.json
# 依赖：curl（Android 自带 /usr/bin/curl）、python3 或 awk（生成 JSON 用 python3）

DIR="${1:-.}"
VIDEO="$DIR/tvbox-video.json"
LIVE="$DIR/tvbox-live.json"
OUT="$DIR/cn-reachable.json"
TMP="/tmp/cn_probe_$$.txt"

if [ ! -f "$VIDEO" ]; then
  echo "缺少 $VIDEO"; exit 1
fi

# 抽地址
if command -v python3 >/dev/null 2>&1; then
  python3 - "$VIDEO" "$LIVE" > "$TMP" <<'PY'
import json, sys
urls = []
for f in sys.argv[1:]:
    try:
        d = json.load(open(f, encoding='utf-8'))
    except Exception:
        continue
    for s in d.get('sites', []) or []:
        if s.get('api'):
            urls.append(str(s['api']))
    for l in d.get('lives', []) or []:
        if l.get('url'):
            urls.append(str(l['url']))
for u in dict.fromkeys(urls):
    print(u)
PY
else
  grep -o '"api": *"[^"]*"' "$VIDEO" | sed 's/.*"api": *"//; s/"$//' > "$TMP"
  [ -f "$LIVE" ] && grep -o '"url": *"[^"]*"' "$LIVE" | sed 's/.*"url": *"//; s/"$//' >> "$TMP"
fi

: > "$TMP.res"
while IFS= read -r u; do
  [ -z "$u" ] && continue
  r=$(curl -s -o /dev/null --max-time 12 -w "%{http_code}|%{time_total}" \
      -H "User-Agent: Mozilla/5.0" "$u" 2>/dev/null)
  echo "$r|$u" >> "$TMP.res"
done < "$TMP"

if command -v python3 >/dev/null 2>&1; then
  python3 - "$TMP.res" "$OUT" <<'PY'
import json, sys, time
res = {}
for line in open(sys.argv[1], encoding='utf-8'):
    line = line.strip()
    if not line:
        continue
    parts = line.split('|')
    if len(parts) < 3:
        continue
    code, t, url = parts[0], parts[1], '|'.join(parts[2:])
    res[url] = {"code": int(code) if code.isdigit() else 0,
                "t": round(float(t), 2) if t.replace('.', '').isdigit() else None}
out = {"updated": time.strftime("%Y-%m-%d"), "method": "local-no-vpn", "results": res}
json.dump(out, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
ok = sum(1 for v in res.values() if v["code"] == 200)
print(f"探测 {len(res)} 条：可直连 {ok}，不可直连 {len(res)-ok} -> {sys.argv[2]}")
PY
else
  echo "无 python3，无法生成 JSON，请手工处理 $TMP.res"
  cp "$TMP.res" "$OUT.res"
fi
rm -f "$TMP" "$TMP.res"
