#!/data/data/com.termux/files/usr/bin/python3
import json, time, subprocess, datetime, os
OUT = os.path.expanduser("~/telemetry.jsonl")
GPS_EVERY = 10  # cycles (10 min at 60s interval)
def sh(c, t=10):
    try: return subprocess.check_output(c, shell=True, timeout=t, stderr=subprocess.DEVNULL).decode().strip()
    except Exception: return ""
def jsh(c, t=15):
    try: return json.loads(sh(c, t) or "{}")
    except Exception: return {}
def proc(p,i=0):
    try: return open(p).read().split()[i]
    except Exception: return ""
def sensor(name):
    d = jsh(f"termux-sensor -s {name} -n 1")
    for k, v in d.items():
        if k.upper() == name.upper():
            return v.get("values")
    return None
cycle = 0
def snapshot():
    global cycle
    cycle += 1
    bat = jsh("termux-battery-status")
    wifi = jsh("termux-wifi-connectioninfo")
    net_ip = ""
    try:
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 53)); net_ip = sock.getsockname()[0]; sock.close()
    except Exception: pass
    if wifi.get("ssid"):
        net_type = "wifi"
    elif net_ip and not net_ip.startswith("127."):
        net_type = "mobile"
    else:
        net_type = "none"
    tel = jsh("termux-telephony-deviceinfo", t=15)
    s = {
      "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
      "dev":"honor-naa-lx2",
      "batt_pct": bat.get("percentage"),
      "batt_temp_c": bat.get("temperature"),
      "batt_status": bat.get("status"),
      "wifi_ssid": wifi.get("ssid"),
      "wifi_ip": wifi.get("ip"),
      "wifi_rssi": wifi.get("rssi"),
      "net_type": net_type,
      "net_ip": net_ip,
      "data_state": tel.get("data_state"),
      "tel_operator": tel.get("network_operator_name"),
      "sim_operator": tel.get("sim_operator_name"),
      "mem_avail_mb": sh("grep MemAvailable /proc/meminfo | grep -oP '\\d+' | awk '{print int($1/1024)}'"),
      "storage_free": sh("df -h /data | tail -1 | awk '{print $4}'"),
      "accel": sensor("accelerometer"),
      "light_lux": (sensor("light") or [None])[0],
      "orientation": (sensor("device_orientation") or [None])[0],
    }
    if cycle % GPS_EVERY == 1:
        loc = jsh("termux-location -p gps -r once", t=30)
        if loc:
            s["gps"] = {"lat": loc.get("latitude"), "lon": loc.get("longitude"),
                        "alt": loc.get("altitude"), "acc": loc.get("accuracy")}
    return s
while True:
    try:
        s = snapshot()
        with open(OUT,"a") as f: f.write(json.dumps(s)+"\n")
        with open(os.path.expanduser("~/status.json"),"w") as f: json.dump(s,f)
        print(json.dumps(s), flush=True)
    except Exception as e:
        print("err", e, flush=True)
    time.sleep(60)
