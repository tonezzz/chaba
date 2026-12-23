#!/data/data/com.termux/files/usr/bin/sh
# Deploy compose-enabled phoneapp.py on chaba-phone (run on the phone via idc03 jump).
set -e
cd "$HOME"
cp phoneapp.py "phoneapp.py.bak-compose-$(date +%Y%m%d-%H%M%S)"
printf 'ACESTEP_API_KEY=%s\n' "$1" > acestep.env.tmp
mv acestep.env.tmp acestep.env
chmod 600 acestep.env
mv phoneapp.py.new phoneapp.py
chmod 755 phoneapp.py
/data/data/com.termux/files/usr/bin/python3 - <<'PY'
import ast
ast.parse(open("phoneapp.py").read())
print("ast ok")
PY
pkill -f '^python3 .*phoneapp\.py' 2>/dev/null || true
sleep 6
pgrep -fl phoneapp.py | head -3
