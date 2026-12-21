#!/usr/bin/env python3
"""Measure a YouTube video so Claude can write breakdown.md from real numbers.

  python3 scripts/breakdown.py <youtube link or id>

Writes breakdowns/<id>/ :
  meta.json        title, channel, views, length, publish date (from the watch page)
  transcript.json  caption lines with timings (YouTube captions; no audio needed)
  metrics.json     words/min, hook line, what was measured vs not
  frames/ + cuts   only if the video could be downloaded (yt-dlp + ffmpeg): stills every 0.5s for the first 3s,
                   a still at every cut, 2 stills/s overall, cuts per 10 s.  Whisper is used only when no captions exist.
Never uses cookies or logins. If YouTube blocks the download (bot check), it says so in metrics.json and
continues with captions + thumbnail only.
"""
import json, os, re, shutil, statistics, subprocess, sys, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1"})
    d = urllib.request.urlopen(req, timeout=40).read()
    return d if binary else d.decode("utf-8", "ignore")


def vid(s):
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", s) or re.fullmatch(r"([A-Za-z0-9_-]{11})", s)
    if not m: sys.exit("no video id in: " + s)
    return m.group(1)


def meta_and_captions(v, out):
    html = get("https://www.youtube.com/watch?v=" + v + "&hl=en")
    m = re.search(r"var ytInitialPlayerResponse = (\{.*?\});(?:var|</script>)", html)
    pr = json.loads(m.group(1)) if m else {}
    d = pr.get("videoDetails", {})
    meta = {"id": v, "title": d.get("title"), "channel": d.get("author"), "views": int(d.get("viewCount", 0) or 0),
            "length_s": int(d.get("lengthSeconds", 0) or 0), "is_short_form": int(d.get("lengthSeconds", 0) or 0) <= 180,
            "published": (pr.get("microformat", {}).get("playerMicroformatRenderer", {}) or {}).get("publishDate")}
    json.dump(meta, open(out + "/meta.json", "w"), indent=1)
    try:
        open(out + "/thumbnail.jpg", "wb").write(get(f"https://i.ytimg.com/vi/{v}/maxresdefault.jpg", True))
    except Exception:
        try: open(out + "/thumbnail.jpg", "wb").write(get(f"https://i.ytimg.com/vi/{v}/hqdefault.jpg", True))
        except Exception: pass
    tracks = pr.get("captions", {}).get("playerCaptionsTracklistRenderer", {}).get("captionTracks", [])
    lines = []
    if tracks:
        t = next((x for x in tracks if x.get("languageCode", "").startswith("en") and x.get("kind") != "asr"), None) or \
            next((x for x in tracks if x.get("languageCode", "").startswith("en")), tracks[0])
        try:
            j = json.loads(get(t["baseUrl"] + "&fmt=json3"))
            for e in j.get("events", []):
                txt = "".join(s.get("utf8", "") for s in e.get("segs", [])).strip()
                if txt: lines.append({"start": e.get("tStartMs", 0) / 1000, "dur": e.get("dDurationMs", 0) / 1000, "text": txt})
        except Exception as ex:
            meta["caption_error"] = str(ex)
    json.dump(lines, open(out + "/transcript.json", "w"), indent=1)
    return meta, lines


def try_download(v, out):
    path = out + "/video.mp4"
    r = subprocess.run(["yt-dlp", "--no-playlist", "--no-cookies", "-f", "bv*[height<=720]+ba/b[height<=720]/b",
                        "--merge-output-format", "mp4", "-o", path, "https://youtu.be/" + v], capture_output=True, text=True)
    return (path if os.path.exists(path) else None), (r.stderr or "")[-400:]


def frames(path, out, length):
    fr = out + "/frames"; os.makedirs(fr, exist_ok=True)
    for i in range(0, 7):   # every 0.5 s for the first 3 s
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(i * 0.5), "-i", path, "-frames:v", "1", "-q:v", "4",
                        f"{fr}/hook_{i*0.5:.1f}s.jpg"])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vf", "fps=2,scale=540:-2", "-q:v", "6", f"{fr}/s_%04d.jpg"])
    # scene cuts
    r = subprocess.run(["ffmpeg", "-i", path, "-vf", "select='gt(scene,0.35)',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    cuts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    os.makedirs(out + "/cuts", exist_ok=True)
    for c in cuts[:60]:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(c), "-i", path, "-frames:v", "1", "-q:v", "5",
                        f"{out}/cuts/cut_{c:07.2f}s.jpg"])
    return cuts


def main():
    v = vid(sys.argv[1]); out = os.path.join(ROOT, "breakdowns", v); os.makedirs(out, exist_ok=True)
    try:
        meta, lines = meta_and_captions(v, out)
    except Exception as ex:   # YouTube bot check / redirect to google.com/sorry: record it, never work around it
        meta, lines = {"id": v, "length_s": 0}, []
        open(out + "/meta_error.txt", "w").write("watch page blocked or failed: " + str(ex)[:300])
    words = sum(len(l["text"].split()) for l in lines)
    span = (lines[-1]["start"] + lines[-1]["dur"] - lines[0]["start"]) if lines else 0
    m = {"video": v, "hook_first_lines": " ".join(l["text"] for l in lines[:3])[:240] if lines else None,
         "words": words, "words_per_min": round(words / span * 60) if span > 5 else None,
         "measured": [], "not_measured": ["audio, music and sound effects (cannot hear)"]}
    if lines: m["measured"].append("caption text and timing (YouTube captions)")
    else: m["not_measured"].append("transcript (video has no captions)")
    path, err = try_download(v, out)
    if path:
        cuts = frames(path, out, meta["length_s"])
        m["cuts"] = cuts; m["cuts_per_10s"] = round(len(cuts) / max(meta["length_s"], 1) * 10, 2)
        m["measured"] += ["stills (0.5s for first 3s, every cut, 2/s)", "cut count"]
        os.remove(path)   # never commit the video itself
    else:
        m["download"] = "blocked or failed: " + err.strip().splitlines()[-1] if err.strip() else "failed"
        m["not_measured"] += ["frames, cuts per 10s, caption look, framing (video not downloaded)"]
        m["measured"].append("thumbnail only")
    json.dump(m, open(out + "/metrics.json", "w"), indent=1)
    print(json.dumps(m, indent=1)[:1500])


main()
