#!/usr/bin/env python3
"""Fetch op:list content=1 once, snapshot to scratch JSON."""
import json, sys, urllib.request
API = "https://idc03.taila0626a.ts.net:10000/lesson"
req = urllib.request.Request(API, data=json.dumps({"op":"list","content":1}).encode(),
                             headers={"Content-Type":"application/json"})
d = json.load(urllib.request.urlopen(req, timeout=300))
lessons = d.get("lessons", [])
print("lessons:", len(lessons), "| message:", d.get("message"), "| source:", d.get("source"))
with open(".dispatch-scratch/lessons-snapshot.json","w") as f:
    json.dump(lessons, f, ensure_ascii=False)
# sanity: content presence + sizes
n_content = sum(1 for l in lessons if isinstance(l.get("content"), str) and l["content"])
print("with content:", n_content)
