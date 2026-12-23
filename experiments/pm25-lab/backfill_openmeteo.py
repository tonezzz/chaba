import json, time, urllib.request, csv, os
from datetime import date

API="https://air-quality-api.open-meteo.com/v1/air-quality"
CITIES={"bkk":(13.7563,100.5018),"cnx":(18.7883,98.9853),"kk":(16.4322,102.8236)}
OUT=os.path.expanduser("~/CascadeProjects/chaba/experiments/pm25-lab/data")
START=date(2015,1,1)

def fetch(lat,lon,d0,d1):
    url=(f"{API}?latitude={lat}&longitude={lon}"
         f"&hourly=pm2_5,pm10,us_aqi"
         f"&start_date={d0}&end_date={d1}&timezone=Asia%2FBangkok")
    for a in range(4):
        try:
            with urllib.request.urlopen(url,timeout=60) as r:
                return json.load(r)["hourly"]
        except Exception as e:
            time.sleep(3*(a+1))
    return None

for slug,(lat,lon) in CITIES.items():
    path=f"{OUT}/pm25-{slug}-history.csv"
    rows=[]
    y=START.year
    while date(y,12,31) < date.today():
        h=fetch(lat,lon,f"{y}-01-01",f"{y}-12-31")
        if h:
            t,pm25,pm10,aqi=h["time"],h["pm2_5"],h["pm10"],h["us_aqi"]
            for i in range(len(t)):
                rows.append((t[i],pm25[i],pm10[i],aqi[i]))
        print(slug,y,len(rows) if h else "FAIL",flush=True)
        y+=1
        time.sleep(0.5)
    # dedupe + sort
    rows=sorted(set(rows))
    with open(path,"w",newline="") as f:
        w=csv.writer(f); w.writerows(rows)
    print("WROTE",path,len(rows))
