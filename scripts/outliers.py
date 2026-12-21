#!/usr/bin/env python3
"""DuckTrader outlier finder (YouTube). Free, stdlib only, no API key.

  python3 scripts/outliers.py discover            # search niche keywords -> candidate channels (data/candidates.json)
  python3 scripts/outliers.py report              # watchlist -> outlier report (reports/YYYY-MM-DD.md + latest.md)

Outlier multiple = video views / that channel's median views (over its latest ~15 uploads, from the
channel's public RSS feed). Default bar: >=5x, >=25,000 views, uploaded in the last 14 days.
Raw data is saved to data/history/ and reused: a channel is only re-fetched if today's snapshot lacks it.
"""
import argparse, datetime as dt, json, os, re, statistics, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
NS = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/", "y": "http://www.youtube.com/xml/schemas/2015"}
KEYWORDS = ["options trading", "stock market today", "vix", "covered calls", "cash secured puts", "swing trading",
            "pokemon card investing", "sports card investing", "psa grading", "pokemon card market"]
MIN_MULT, MIN_VIEWS, MAX_DAYS = 5.0, 25000, 14


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")


def runs(o):
    return (o or {}).get("simpleText") or "".join(r.get("text", "") for r in (o or {}).get("runs", []))


def discover(per_query=20):
    found = {}
    for q in KEYWORDS:
        for sp in ("EgIIAw%3D%3D", "EgIQAQ%253D%253D"):  # this week, channels... (channel filter may vary)
            try:
                html = get("https://www.youtube.com/results?search_query=" + urllib.parse.quote(q) + "&sp=" + sp + "&hl=en&gl=US")
            except Exception as e:
                print("search fail", q, e, file=sys.stderr); continue
            m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
            if not m:
                continue
            def walk(o):
                if isinstance(o, dict):
                    if "videoRenderer" in o:
                        v = o["videoRenderer"]
                        own = (v.get("ownerText") or {}).get("runs", [{}])[0]
                        cid = (own.get("navigationEndpoint") or {}).get("browseEndpoint", {}).get("browseId")
                        if cid:
                            c = found.setdefault(cid, {"channel_id": cid, "name": own.get("text"), "queries": []})
                            if q not in c["queries"]: c["queries"].append(q)
                        return
                    for x in o.values(): walk(x)
                elif isinstance(o, list):
                    for x in o: walk(x)
            walk(json.loads(m.group(1)))
            time.sleep(1)
    out = sorted(found.values(), key=lambda c: -len(c["queries"]))
    json.dump(out, open(os.path.join(ROOT, "data/candidates.json"), "w"), indent=1)
    for c in out[:60]:
        print(c["channel_id"], c["name"], "|", ", ".join(c["queries"]))


def feed(cid):
    x = ET.fromstring(get("https://www.youtube.com/feeds/videos.xml?channel_id=" + cid))
    vids = []
    for e in x.findall("a:entry", NS):
        st = e.find("m:group/m:community/m:statistics", NS)
        vids.append({"id": e.find("y:videoId", NS).text, "title": e.find("a:title", NS).text,
                     "published": e.find("a:published", NS).text,
                     "views": int(st.get("views")) if st is not None else 0})
    return {"name": x.find("a:title", NS).text, "videos": vids}


def report(args):
    today = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    snap_path = os.path.join(ROOT, "data/history", today.strftime("%Y-%m-%d") + ".json")
    snap = json.load(open(snap_path)) if os.path.exists(snap_path) else {}
    wl = [l.split("#")[0].strip() for l in open(os.path.join(ROOT, "watchlist.txt")) if l.split("#")[0].strip()]
    rows = []
    for line in wl:
        cid = line.split()[0]
        if cid not in snap:            # reuse saved data, only fetch what is missing today
            try:
                snap[cid] = feed(cid); time.sleep(0.5)
            except Exception as e:
                print("feed fail", cid, e, file=sys.stderr); continue
        ch = snap[cid]; vs = ch["videos"]
        if len(vs) < 5: continue
        med = statistics.median(v["views"] for v in vs) or 1
        for v in vs:
            age = (today - dt.datetime.strptime(v["published"][:19], "%Y-%m-%dT%H:%M:%S")).total_seconds() / 86400
            mult = v["views"] / med
            if mult >= args.mult and v["views"] >= args.views and age <= args.days:
                rows.append({"channel": ch["name"], "title": v["title"], "link": "https://youtu.be/" + v["id"],
                             "views": v["views"], "median": int(med), "multiple": round(mult, 1), "age_days": round(age, 1),
                             "views_per_day": int(v["views"] / max(age, 0.5))})
    json.dump(snap, open(snap_path, "w"))
    rows.sort(key=lambda r: -r["multiple"])
    md = ["# Outlier report " + today.strftime("%Y-%m-%d"),
          f"Bar: >={args.mult}x channel median, >={args.views:,} views, last {args.days} days. Channels checked: {len(wl)}.", "",
          "| Channel | Title | Views | Channel median | Multiple | Age (d) | Views/day | Link |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['channel']} | {r['title'][:70]} | {r['views']:,} | {r['median']:,} | {r['multiple']}x | {r['age_days']} | {r['views_per_day']:,} | {r['link']} |")
    if not rows: md.append("| (none today) | | | | | | | |")
    txt = "\n".join(md) + "\n"
    open(os.path.join(ROOT, "reports", today.strftime("%Y-%m-%d") + ".md"), "w").write(txt)
    open(os.path.join(ROOT, "reports/latest.md"), "w").write(txt)
    json.dump(rows, open(os.path.join(ROOT, "reports/latest.json"), "w"), indent=1)
    print(txt)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["discover", "report"])
    ap.add_argument("--mult", type=float, default=MIN_MULT)
    ap.add_argument("--views", type=int, default=MIN_VIEWS)
    ap.add_argument("--days", type=int, default=MAX_DAYS)
    a = ap.parse_args()
    discover() if a.cmd == "discover" else report(a)
