"""Data sources. Every video becomes one normalised dict:
   id, platform, url, title, description, tags, channel, channel_id, subs, published (UTC ISO), duration_s, views, likes, comments, thumb
YouTube Data API v3 (free key, official), YouTube RSS (no key, newest 15 per channel), and CSV exports from
YouTube Studio / TikTok Studio / Instagram Insights / Meta Business Suite for your own accounts."""

import csv
import io
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta

UA = {"User-Agent": "Undertow/1.0"}
API = "https://www.googleapis.com/youtube/v3/"


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def _iso_dur(s):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


class YouTubeAPI:
    """Minimal client for the YouTube Data API v3."""

    def __init__(self, key=None):
        self.key = key or os.environ.get("YOUTUBE_API_KEY")
        if not self.key:
            raise ValueError(
                "Add YOUTUBE_API_KEY to .env (free from Google Cloud Console → YouTube Data API v3)."
            )
        self.units = 0

    def call(self, ep, **p):
        p["key"] = self.key
        self.units += 100 if ep == "search" else 1
        try:
            return json.loads(_get(API + ep + "?" + urllib.parse.urlencode(p)))
        except urllib.error.HTTPError as e:
            msg = json.loads(e.read() or b"{}").get("error", {}).get("message", str(e))
            raise ValueError(f"YouTube API: {msg}") from None

    def search(self, q, days=60, pages=2, region=None, lang=None, shorts=None):
        after = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        ids, tok = [], None
        for _ in range(pages):
            p = {
                "part": "id",
                "q": q,
                "type": "video",
                "order": "viewCount",
                "maxResults": 50,
                "publishedAfter": after,
            }
            if region:
                p["regionCode"] = region
            if lang:
                p["relevanceLanguage"] = lang
            if shorts is True:
                p["videoDuration"] = "short"
            if shorts is False:
                p["videoDuration"] = "medium"
            if tok:
                p["pageToken"] = tok
            r = self.call("search", **p)
            ids += [i["id"]["videoId"] for i in r.get("items", []) if i["id"].get("videoId")]
            tok = r.get("nextPageToken")
            if not tok:
                break
        return self.videos(ids)

    def videos(self, ids):
        out = []
        for k in range(0, len(ids), 50):
            r = self.call(
                "videos", part="snippet,statistics,contentDetails", id=",".join(ids[k : k + 50])
            )
            for v in r.get("items", []):
                sn, st = v["snippet"], v.get("statistics", {})
                out.append(
                    {
                        "id": v["id"],
                        "platform": "youtube",
                        "url": f"https://www.youtube.com/watch?v={v['id']}",
                        "title": sn["title"],
                        "description": sn.get("description", ""),
                        "tags": sn.get("tags", []),
                        "channel": sn["channelTitle"],
                        "channel_id": sn["channelId"],
                        "published": sn["publishedAt"],
                        "duration_s": _iso_dur(v["contentDetails"].get("duration")),
                        "views": int(st.get("viewCount", 0)),
                        "likes": int(st.get("likeCount", 0)) if "likeCount" in st else None,
                        "comments": int(st.get("commentCount", 0))
                        if "commentCount" in st
                        else None,
                        "thumb": (
                            sn.get("thumbnails", {}).get("high")
                            or sn.get("thumbnails", {}).get("default", {})
                        ).get("url"),
                    }
                )
        chans = sorted({v["channel_id"] for v in out})
        subs = {}
        for k in range(0, len(chans), 50):
            r = self.call("channels", part="statistics,snippet", id=",".join(chans[k : k + 50]))
            for c in r.get("items", []):
                st = c.get("statistics", {})
                subs[c["id"]] = (
                    None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0))
                )
        for v in out:
            v["subs"] = subs.get(v["channel_id"])
        return out

    def resolve_channel(self, s):
        s = s.strip()
        m = re.search(r"(UC[\w-]{22})", s)
        if m:
            return m.group(1)
        h = re.search(r"@([\w.\-]+)", s)
        if h:
            r = self.call("channels", part="id", forHandle="@" + h.group(1))
            if r.get("items"):
                return r["items"][0]["id"]
        r = self.call("search", part="snippet", q=s, type="channel", maxResults=1)
        if r.get("items"):
            return r["items"][0]["snippet"]["channelId"]
        raise ValueError("Channel not found.")

    def channel(self, s, limit=200):
        cid = self.resolve_channel(s)
        c = self.call("channels", part="snippet,statistics,contentDetails", id=cid)["items"][0]
        up = c["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, tok = [], None
        while len(ids) < limit:
            p = {"part": "contentDetails", "playlistId": up, "maxResults": 50}
            if tok:
                p["pageToken"] = tok
            r = self.call("playlistItems", **p)
            ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
            tok = r.get("nextPageToken")
            if not tok:
                break
        st = c["statistics"]
        meta = {
            "id": cid,
            "title": c["snippet"]["title"],
            "created": c["snippet"]["publishedAt"],
            "country": c["snippet"].get("country"),
            "subs": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
            "views": int(st.get("viewCount", 0)),
            "videos": int(st.get("videoCount", 0)),
            "thumb": c["snippet"]["thumbnails"].get("default", {}).get("url"),
        }
        return meta, self.videos(ids[:limit])


def youtube_rss(channel_id):
    """no-key fallback: newest 15 uploads with view counts."""
    x = ET.fromstring(_get(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"))
    ns = {
        "a": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "m": "http://search.yahoo.com/mrss/",
    }
    title = x.findtext("a:title", namespaces=ns)
    out = []
    for e in x.findall("a:entry", ns):
        g = e.find("m:group", ns)
        vid = e.findtext("yt:videoId", namespaces=ns)
        stats = g.find("m:community/m:statistics", ns)
        rating = g.find("m:community/m:starRating", ns)
        link = e.find("a:link", ns).get("href")
        out.append(
            {
                "id": vid,
                "platform": "youtube",
                "url": link,
                "title": e.findtext("a:title", namespaces=ns),
                "description": g.findtext("m:description", namespaces=ns) or "",
                "tags": [],
                "channel": title,
                "channel_id": channel_id,
                "published": e.findtext("a:published", namespaces=ns),
                "duration_s": 60 if "/shorts/" in link else None,
                "views": int(stats.get("views", 0)) if stats is not None else 0,
                "likes": int(rating.get("count", 0)) if rating is not None else None,
                "comments": None,
                "thumb": g.find("m:thumbnail", ns).get("url"),
                "subs": None,
            }
        )
    return {"id": channel_id, "title": title}, out


# ---------------------------------------------------------------- CSV imports (your own analytics exports)
COLS = {
    "id": ["video", "content", "post id", "video id", "id"],
    "title": ["video title", "title", "description", "caption", "post"],
    "published": [
        "video publish time",
        "publish time",
        "post time",
        "date",
        "published",
        "time",
        "created",
    ],
    "views": ["views", "video views", "plays", "reach", "impressions"],
    "likes": ["likes", "reactions"],
    "comments": ["comments"],
    "shares": ["shares"],
    "saves": ["saves"],
    "duration_s": ["duration", "video duration", "length"],
    "watch_time_h": ["watch time (hours)", "total play time", "watch time"],
    "avg_view_s": ["average view duration", "average watch time"],
    "ctr": ["impressions click-through rate (%)", "ctr"],
    "new_followers": ["subscribers", "followers gained", "new followers", "follows"],
    "url": ["permalink", "link", "url"],
}


def _num(s):
    if s is None:
        return None
    s = str(s).strip().replace(",", "")
    if not s or s in ("--", "-"):
        return None
    m = re.match(r"^(\d+):(\d{2})(?::(\d{2}))?$", s)
    if m:
        a = [int(x) for x in m.groups() if x is not None]
        return a[0] * 60 + a[1] if len(a) == 2 else a[0] * 3600 + a[1] * 60 + a[2]
    s = s.rstrip("%")
    mult = 1
    if s[-1:].lower() in "km" and s[:-1].replace(".", "").isdigit():
        mult = 1000 if s[-1].lower() == "k" else 1_000_000
        s = s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def _date(s):
    for f in (
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%b %d, %Y",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%d",
    ):
        try:
            return (
                datetime.strptime(s.strip(), f).replace(tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            )
        except Exception:
            pass
    return None


def import_csv(text, platform="import"):
    """Import an analytics export from YouTube Studio, TikTok or Instagram."""
    rows = list(csv.reader(io.StringIO(text)))
    hdr_i = next(i for i, r in enumerate(rows) if sum(1 for c in r if c.strip()) >= 3)
    hdr = [h.strip().lower() for h in rows[hdr_i]]
    idx = {}
    for k, names in COLS.items():
        for n in names:
            j = next((i for i, h in enumerate(hdr) if h == n), None) or next(
                (i for i, h in enumerate(hdr) if n in h), None
            )
            if j is not None:
                idx[k] = j
                break
    out = []
    for r in rows[hdr_i + 1 :]:
        if not r or (r[0].strip().lower() in ("total", "totals")):
            continue

        def g(k, r=r):
            return r[idx[k]] if k in idx and idx[k] < len(r) else None

        v = {
            "platform": platform,
            "id": g("id") or str(len(out)),
            "title": g("title") or "",
            "description": "",
            "tags": [],
            "channel": "you",
            "channel_id": "you",
            "subs": None,
            "published": _date(g("published") or "") if g("published") else None,
            "url": g("url"),
            "thumb": None,
        }
        for k in (
            "views",
            "likes",
            "comments",
            "shares",
            "saves",
            "duration_s",
            "watch_time_h",
            "avg_view_s",
            "ctr",
            "new_followers",
        ):
            v[k] = _num(g(k))
        if v["views"] is not None:
            out.append(v)
    if not out:
        raise ValueError(
            "No rows with views found. Export the per-video table from your analytics page as CSV."
        )
    return {"columns": list(idx), "rows": len(out)}, out
