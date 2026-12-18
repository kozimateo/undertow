"""Undertow from the terminal.

python cli.py niche "faceless documentary" --days 60
python cli.py channel @somechannel --limit 200
python cli.py csv tiktok_export.csv --platform tiktok
"""

import argparse
import json
import os
import sys

from tscope import analysis, sources


def main():
    """Command-line entry point."""
    p = argparse.ArgumentParser(description="Undertow")
    p.add_argument("mode", choices=["niche", "channel", "csv"])
    p.add_argument("target", help="search query, @handle / channel id, or CSV path")
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--pages", type=int, default=2)
    p.add_argument("--region", default=None)
    p.add_argument("--shorts", choices=["any", "short", "long"], default="any")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--tz", type=float, default=0, help="viewer time zone offset in hours")
    p.add_argument("--platform", default="auto")
    p.add_argument("--no-thumbs", action="store_true")
    p.add_argument("--json", metavar="FILE")
    a = p.parse_args()
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    channel = None
    if a.mode == "csv":
        with open(a.target, encoding="utf-8-sig") as fh:
            _, vs = sources.import_csv(fh.read(), a.platform)
    elif a.mode == "channel" and not key:
        channel, vs = sources.youtube_rss(a.target)
    else:
        if not key:
            sys.exit("Set YOUTUBE_API_KEY for niche search.")
        api = sources.YouTubeAPI(key)
        if a.mode == "channel":
            channel, vs = api.channel(a.target, a.limit)
        else:
            vs = api.search(
                a.target,
                days=a.days,
                pages=a.pages,
                region=a.region,
                shorts={"short": True, "long": False}.get(a.shorts),
            )
    rep = analysis.analyse(vs, tz_hours=a.tz, thumbs=not a.no_thumbs, channel=channel)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=1, default=str)
        print("saved", a.json)
    pf = rep["performance"]
    print(
        f"\n{pf['videos']} videos · {pf['channels']} channels · median {pf['median_views']:,} views · median {pf['median_vpd'] or 0:,} views/day"
    )
    print("Trend:", rep["trend"]["verdict"])
    print("\nTop by views/day:")
    for v in rep["top"][:10]:
        print(f"  {v['vpd']:>9,}/d  {v['views']:>11,}  {v['title'][:70]}  ({v['channel']})")
    print("\nTips:")
    for t in rep["tips"]:
        print("  -", t)


if __name__ == "__main__":
    main()
