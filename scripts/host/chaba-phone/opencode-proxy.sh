#!/data/data/com.termux/files/usr/bin/sh
pkill -x socat 2>/dev/null
nohup socat TCP-LISTEN:4096,bind=127.0.0.1,fork,reuseaddr EXEC:"ssh -q -oBatchMode=yes tony@100.72.146.39 ssh -q -oBatchMode=yes tony@100.123.163.11 nc 100.123.163.11 4096" >/dev/null 2>&1 &
echo opencode-proxy-started
