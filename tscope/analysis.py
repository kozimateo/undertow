"""Turn a list of videos into a niche / channel analysis: performance, trend line, outliers, titles, thumbnails,
descriptions, length, posting times and concrete tips."""

import base64
import math
import re
import statistics as stx
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import numpy as np

STOP = {
    "a",
    "an",
    "the",
    "of",
    "to",
    "in",
    "on",
    "for",
    "and",
    "or",
    "with",
    "is",
    "are",
    "was",
    "were",
    "be",
    "by",
    "at",
    "from",
    "this",
    "that",
    "it",
    "its",
    "i",
    "you",
    "your",
    "my",
    "we",
    "our",
    "they",
    "their",
    "how",
    "why",
    "what",
    "when",
    "who",
    "will",
    "can",
    "do",
    "does",
    "did",
    "not",
    "no",
    "vs",
    "vs.",
    "&",
}
POWER = re.compile(
    r"\b(secret|truth|never|nobody|everyone|biggest|worst|best|insane|crazy|shocking|exposed|why|how|finally|actually|"
    r"real|only|first|last|banned|hidden|dark|lost|mistake|ultimate|i tried|tested|vs)\b",
    re.I,
)
EMOJI = re.compile("[\U0001f300-\U0001faff\u2600-\u27bf]")


def _dt(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def enrich(vs, now=None):
    """Add derived metrics (age, views per day, engagement) to each video."""
    now = now or datetime.now(UTC)
    for v in vs:
        d = _dt(v.get("published"))
        v["age_days"] = max((now - d).total_seconds() / 86400, 0.25) if d else None
        v["vpd"] = v["views"] / v["age_days"] if v["age_days"] else None
        eng = (
            (v.get("likes") or 0)
            + 3 * (v.get("comments") or 0)
            + 4 * (v.get("shares") or 0)
            + 4 * (v.get("saves") or 0)
        )
        v["engagement"] = round(eng / v["views"] * 100, 2) if v["views"] else None
        v["fmt"] = "short" if (v.get("duration_s") or 999) <= 60 else "long"
        v["subs_ratio"] = round(v["views"] / v["subs"], 2) if v.get("subs") else None
    return vs


def performance(vs):
    """Return overall performance figures and the breakout videos."""
    views = [v["views"] for v in vs]
    vpd = [v["vpd"] for v in vs if v["vpd"]]
    med = stx.median(views) if views else 0
    for v in vs:
        v["outlier"] = round(v["views"] / med, 1) if med else None
    return {
        "videos": len(vs),
        "total_views": int(sum(views)),
        "median_views": int(med),
        "mean_views": int(sum(views) / max(len(views), 1)),
        "median_vpd": int(stx.median(vpd)) if vpd else None,
        "median_engagement": round(
            stx.median([v["engagement"] for v in vs if v["engagement"] is not None]), 2
        )
        if any(v["engagement"] is not None for v in vs)
        else None,
        "channels": len({v["channel_id"] for v in vs}),
        "share_top10_channels": round(
            sum(
                sorted(
                    Counter(
                        {
                            c: sum(x["views"] for x in vs if x["channel_id"] == c)
                            for c in {v["channel_id"] for v in vs}
                        }
                    ).values(),
                    reverse=True,
                )[:10]
            )
            / max(sum(views), 1),
            2,
        ),
    }


def trend(vs, weeks=12):
    """Weekly supply (uploads) vs demand (views/day of those uploads): rising, hot, saturated, cooling."""
    now = datetime.now(UTC)
    buckets = defaultdict(list)
    for v in vs:
        d = _dt(v.get("published"))
        if not d:
            continue
        w = int((now - d).days // 7)
        if w < weeks:
            buckets[w].append(v)
    line = []
    for w in range(weeks - 1, -1, -1):
        b = buckets.get(w, [])
        line.append(
            {
                "week": -w,
                "uploads": len(b),
                "median_vpd": int(stx.median([x["vpd"] for x in b])) if b else 0,
                "views": int(sum(x["views"] for x in b)),
            }
        )
    pts = [(p["week"], math.log10(p["median_vpd"] + 1)) for p in line if p["uploads"]]
    slope = (
        float(np.polyfit([a for a, _ in pts], [b for _, b in pts], 1)[0]) if len(pts) >= 3 else 0.0
    )
    up = [p["uploads"] for p in line]
    supply = float(np.polyfit(range(len(up)), up, 1)[0]) if len(up) >= 3 else 0.0
    recent = sum(p["median_vpd"] for p in line[-3:]) / 3
    older = sum(p["median_vpd"] for p in line[:-3]) / max(len(line) - 3, 1)
    if slope > 0.04 and supply <= 0.5:
        verdict = "HOT: demand rising faster than new uploads"
    elif slope > 0.04:
        verdict = "RISING: more views per new video, more creators joining"
    elif slope < -0.04 and supply > 0.3:
        verdict = "SATURATING: more uploads, fewer views each"
    elif slope < -0.04:
        verdict = "COOLING: views per new video falling"
    else:
        verdict = "STEADY: stable demand"
    return {
        "line": line,
        "demand_slope": round(slope, 3),
        "supply_slope": round(supply, 2),
        "recent_vs_older": round(recent / older, 2) if older else None,
        "verdict": verdict,
    }


def titles(vs, top_share=0.2):
    """Compare title patterns of the top videos against the rest."""
    vs2 = sorted(vs, key=lambda v: -(v["vpd"] or 0))
    k = max(int(len(vs2) * top_share), 3)
    top, rest = vs2[:k], vs2[k:]

    def feats(v):
        t = v["title"]
        return {
            "chars": len(t),
            "words": len(t.split()),
            "number": bool(re.search(r"\d", t)),
            "question": "?" in t,
            "caps_word": bool(re.search(r"\b[A-Z]{3,}\b", t)),
            "power": bool(POWER.search(t)),
            "emoji": bool(EMOJI.search(t)),
            "colon": ":" in t or "|" in t or "-" in t,
            "you": "you" in t.lower().split(),
            "first_person": bool(re.search(r"\b(i|i'm|my|we)\b", t.lower())),
        }

    def rate(group, key):
        return round(sum(1 for v in group if feats(v)[key]) / max(len(group), 1) * 100)

    cmp = [
        {"feature": n, "winners": rate(top, k2), "others": rate(rest, k2)}
        for n, k2 in (
            ("include a number", "number"),
            ("ask a question", "question"),
            ("use an ALL-CAPS word", "caps_word"),
            ("use a power word", "power"),
            ("use an emoji", "emoji"),
            ("use a two-part title (: | -)", "colon"),
            ("talk to 'you'", "you"),
            ("use first person (I / my / we)", "first_person"),
        )
    ]
    grams = Counter()
    for v in top:
        w = [x for x in re.findall(r"[a-z0-9']+", v["title"].lower()) if x not in STOP]
        grams.update(w)
        grams.update(" ".join(w[i : i + 2]) for i in range(len(w) - 1))
    return {
        "winner_len": int(stx.median([len(v["title"]) for v in top])),
        "others_len": int(stx.median([len(v["title"]) for v in rest])) if rest else None,
        "features": cmp,
        "top_words": [w for w, _ in grams.most_common(25)],
        "examples": [v["title"] for v in top[:8]],
    }


def descriptions(vs):
    """Summarise description length, links, hashtags, chapters and calls to action."""

    def f(v):
        d = v.get("description") or ""
        return {
            "chars": len(d),
            "links": len(re.findall(r"https?://", d)),
            "hashtags": len(re.findall(r"#\w+", d)),
            "chapters": len(re.findall(r"^\s*\d{1,2}:\d{2}", d, re.M)) >= 3,
            "cta": bool(re.search(r"subscribe|follow|link in|join|newsletter|patreon", d, re.I)),
        }

    fs = [f(v) for v in vs if v.get("description") is not None]
    if not fs or not any(v.get("description") for v in vs):
        return None
    tags = Counter(t.lower() for v in vs for t in v.get("tags", []))
    hs = Counter(h.lower() for v in vs for h in re.findall(r"#\w+", v.get("description") or ""))
    return {
        "median_chars": int(stx.median([x["chars"] for x in fs])),
        "with_chapters": round(sum(x["chapters"] for x in fs) / len(fs) * 100),
        "with_links": round(sum(1 for x in fs if x["links"]) / len(fs) * 100),
        "with_cta": round(sum(x["cta"] for x in fs) / len(fs) * 100),
        "median_hashtags": int(stx.median([x["hashtags"] for x in fs])),
        "top_tags": [t for t, _ in tags.most_common(20)],
        "top_hashtags": [h for h, _ in hs.most_common(15)],
    }


def lengths(vs):
    """Find the video lengths that perform best."""
    by = defaultdict(list)
    for v in vs:
        d = v.get("duration_s")
        if d is None:
            continue
        b = (
            "<1 min"
            if d <= 60
            else "1-4 min"
            if d <= 240
            else "4-8 min"
            if d <= 480
            else "8-15 min"
            if d <= 900
            else "15-30 min"
            if d <= 1800
            else "30+ min"
        )
        by[b].append(v["vpd"] or 0)
    order = ["<1 min", "1-4 min", "4-8 min", "8-15 min", "15-30 min", "30+ min"]
    return [
        {"bucket": b, "videos": len(by[b]), "median_vpd": int(stx.median(by[b]))}
        for b in order
        if by.get(b)
    ]


def timing(vs, tz_hours=0):
    """Median performance by weekday x hour (viewer time zone) and the best slots."""
    grid = defaultdict(list)
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    med = stx.median([v["vpd"] for v in vs if v["vpd"]]) if any(v["vpd"] for v in vs) else 1
    for v in vs:
        d = _dt(v.get("published"))
        if not d or not v["vpd"]:
            continue
        d = d + timedelta(hours=tz_hours)
        grid[(d.weekday(), d.hour // 3 * 3)].append(v["vpd"] / med)
    cells = [
        {"day": days[k[0]], "hour": k[1], "n": len(x), "score": round(stx.median(x), 2)}
        for k, x in grid.items()
    ]
    best = sorted([c for c in cells if c["n"] >= 2], key=lambda c: -c["score"])[:5]
    byday = defaultdict(list)
    for c in cells:
        byday[c["day"]].append(c["score"])
    return {
        "tz_hours": tz_hours,
        "cells": cells,
        "best": best,
        "uploads_by_day": {d: sum(c["n"] for c in cells if c["day"] == d) for d in days},
    }


def _thumb(v):
    try:
        import cv2

        b = urllib.request.urlopen(
            urllib.request.Request(v["thumb"], headers={"User-Agent": "Undertow/1.0"}), timeout=10
        ).read()
        img = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)
        h, w = img.shape[:2]
        img = (
            img[int(h * 0.125) : int(h * 0.875)] if abs(w / h - 4 / 3) < 0.05 else img
        )  # hqdefault letterbox
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(img, (64, 36)).reshape(-1, 3).astype(np.float32)
        from sklearn.cluster import KMeans

        km = KMeans(3, n_init=2, random_state=0).fit(small)
        cnt = np.bincount(km.labels_)
        pal = [
            "#{:02x}{:02x}{:02x}".format(*tuple(int(c) for c in km.cluster_centers_[i][::-1]))
            for i in np.argsort(-cnt)
        ]
        text_words = 0
        try:
            import pytesseract

            d = pytesseract.image_to_data(
                cv2.cvtColor(img, cv2.COLOR_BGR2RGB),
                output_type=pytesseract.Output.DICT,
                config="--psm 11",
            )
            text_words = sum(
                1
                for t, c in zip(d["text"], d["conf"], strict=False)
                if len(t.strip()) >= 2 and float(c) > 70
            )
        except Exception:
            pass
        edges = cv2.Canny(g, 80, 160).mean() / 255
        ok, jb = cv2.imencode(".jpg", cv2.resize(img, (240, 135)), [cv2.IMWRITE_JPEG_QUALITY, 72])
        return {
            "id": v["id"],
            "brightness": round(float(g.mean()) / 2.55),
            "contrast": round(float(g.std()) / 2.55),
            "saturation": round(float(hsv[..., 1].mean()) / 2.55),
            "palette": pal,
            "text_words": text_words,
            "busy": round(float(edges) * 100, 1),
            "img": "data:image/jpeg;base64," + base64.b64encode(jb.tobytes()).decode(),
        }
    except Exception:
        return None


def thumbnails(vs, n=30):
    """Compare thumbnail colour, contrast and on-image text of top versus bottom videos."""
    cand = [v for v in sorted(vs, key=lambda v: -(v["vpd"] or 0)) if v.get("thumb")]
    pick = cand[: n // 2] + cand[-(n // 2) :] if len(cand) > n else cand
    with ThreadPoolExecutor(8) as ex:
        res = [r for r in ex.map(_thumb, pick) if r]
    if not res:
        return None
    rank = {v["id"]: i for i, v in enumerate(cand)}
    half = len(cand) / 2
    win = [r for r in res if rank[r["id"]] < half]
    lose = [r for r in res if rank[r["id"]] >= half]

    def m(g, k):
        return round(stx.median([x[k] for x in g]), 1) if g else None

    return {
        "items": sorted(res, key=lambda r: rank[r["id"]]),
        "compare": [
            {"feature": f, "winners": m(win, k), "others": m(lose, k)}
            for f, k in (
                ("brightness", "brightness"),
                ("contrast", "contrast"),
                ("saturation", "saturation"),
                ("words of text", "text_words"),
                ("visual clutter", "busy"),
            )
        ],
    }


def tips(rep):
    """Turn the report into a short list of recommendations."""
    T = []
    p = rep.get("performance") or {}
    tl = rep.get("titles")
    th = rep.get("thumbs")
    ln = rep.get("lengths") or []
    tm = rep.get("timing")
    tr = rep.get("trend")
    if tr and p.get("videos", 0) < 30:
        T.append(
            f"Small sample ({p.get('videos')} videos): treat the trend and patterns below as hints, not proof."
        )
    if tr:
        T.append(
            f"Status: {tr['verdict']}."
            + (
                f" New videos in the last 3 weeks earn {tr['recent_vs_older']}x the views/day of older ones."
                if tr.get("recent_vs_older")
                else ""
            )
        )
    if ln:
        b = max(ln, key=lambda x: x["median_vpd"])
        T.append(
            f"Length: {b['bucket']} videos earn the most views per day (median {b['median_vpd']:,})."
        )
    if tl:
        for f in tl["features"]:
            if f["winners"] - f["others"] >= 15:
                T.append(
                    f"Titles: winners {f['feature']} far more often ({f['winners']}% vs {f['others']}%). Use it."
                )
            elif f["others"] - f["winners"] >= 15:
                T.append(
                    f"Titles: winners rarely {f['feature']} ({f['winners']}% of winners vs {f['others']}% of the rest)."
                )
        T.append(
            f"Title length: winners use ~{tl['winner_len']} characters"
            + (f" vs {tl['others_len']} for the rest." if tl.get("others_len") else ".")
        )
    if th:
        for c in th["compare"]:
            if (
                c["winners"] is not None
                and c["others"] is not None
                and abs(c["winners"] - c["others"]) >= max(6, 0.2 * max(c["others"], 1))
            ):
                T.append(
                    f"Thumbnails: winners have {'more' if c['winners'] > c['others'] else 'less'} {c['feature']} ({c['winners']} vs {c['others']})."
                )
    if tm and tm["best"]:
        s = ", ".join(f"{b['day']} {b['hour']:02d}-{b['hour'] + 3:02d}h" for b in tm["best"][:3])
        T.append(
            f"Posting: best-performing slots (your time zone): {s}. Treat as a test plan, not a rule; audiences shift."
        )
    if p.get("channels", 0) < 10:
        pass
    elif p.get("share_top10_channels", 0) > 0.7:
        T.append(
            "Concentration: the top 10 channels take most of the views; win with a clearly different angle or format, not a copy."
        )
    elif p.get("share_top10_channels") is not None:
        T.append(
            "Open niche: views are spread across many channels, so newcomers can break through."
        )
    return T


def analyse(vs, tz_hours=0, thumbs=True, channel=None):
    """Run the full niche or channel analysis on a list of videos."""
    vs = enrich([dict(v) for v in vs])
    rep = {
        "performance": performance(vs),
        "trend": trend(vs),
        "titles": titles(vs) if len(vs) >= 6 else None,
        "descriptions": descriptions(vs),
        "lengths": lengths(vs),
        "timing": timing(vs, tz_hours),
        "thumbs": thumbnails(vs) if thumbs else None,
        "channel": channel,
    }
    rep["formats"] = {
        f: {
            "videos": sum(1 for v in vs if v["fmt"] == f),
            "median_vpd": int(
                stx.median([v["vpd"] for v in vs if v["fmt"] == f and v["vpd"]] or [0])
            ),
        }
        for f in ("short", "long")
    }
    rep["outliers"] = [
        {
            "title": v["title"],
            "channel": v["channel"],
            "url": v.get("url"),
            "views": v["views"],
            "vpd": int(v["vpd"] or 0),
            "outlier": v["outlier"],
            "subs_ratio": v.get("subs_ratio"),
            "published": v.get("published"),
            "duration_s": v.get("duration_s"),
        }
        for v in sorted(
            vs,
            key=lambda v: (
                -(
                    (v["subs_ratio"] or 0)
                    if any(x.get("subs_ratio") for x in vs)
                    else (v["outlier"] or 0)
                )
            ),
        )[:15]
    ]
    rep["top"] = [
        {
            "title": v["title"],
            "channel": v["channel"],
            "url": v.get("url"),
            "views": v["views"],
            "vpd": int(v["vpd"] or 0),
            "engagement": v["engagement"],
            "published": v.get("published"),
            "duration_s": v.get("duration_s"),
        }
        for v in sorted(vs, key=lambda v: -(v["vpd"] or 0))[:25]
    ]
    rep["tips"] = tips(rep)
    return rep
