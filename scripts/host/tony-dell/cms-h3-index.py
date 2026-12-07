import json, re, sys, time
from pathlib import Path

REPO = Path("/home/tony/CascadeProjects/chaba-h3-tony-dell")
pub = REPO / "public"
pages = []
for d in sorted(pub.iterdir()):
    if not d.is_dir() or d.name in {"status", "cms", "api", "apps",
                                    "assets", "data", "demos", "docs"}:
        continue
    for f in sorted(d.glob("*.html")):
        if f.name == "index.html":
            continue
        m = re.search(r"<title>(.*?)</title>", f.read_text(errors="replace"),
                      re.S)
        lang = ""
        mname = re.match(r"^(.*)\.([a-z]{2})$", f.stem)
        stem, lang = (mname.group(1), mname.group(2)) if mname else (f.stem, "en")
        pages.append({"tenant": d.name, "url": f"{d.name}/{f.name}",
                      "title": (m.group(1).strip() if m else stem),
                      "lang": lang})
out = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "pages": pages}
(pub / "cms" / "index.json").write_text(json.dumps(out, indent=1))
print(f"index: {len(pages)} pages")
