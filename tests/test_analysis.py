from datetime import UTC, datetime, timedelta

from tscope import analysis, sources


def vids(n=40):
    now = datetime.now(UTC)
    out = []
    for i in range(n):
        d = now - timedelta(days=i * 2, hours=i % 24)
        hot = i % 5 == 0
        out.append(
            {
                "id": f"v{i}",
                "platform": "youtube",
                "url": f"https://www.youtube.com/watch?v=v{i}",
                "title": ("Why nobody talks about " if hot else "Video ") + str(i),
                "description": "Chapters\n0:00 intro\n1:00 part\n2:00 end\n#history",
                "tags": ["history"],
                "channel": f"c{i % 8}",
                "channel_id": f"c{i % 8}",
                "subs": 10000,
                "published": d.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "duration_s": 600 if hot else 45,
                "views": (200000 if hot else 5000) + i * 10,
                "likes": 1000,
                "comments": 50,
                "thumb": None,
            }
        )
    return out


def test_report_shape_and_winners():
    r = analysis.analyse(vids(), tz_hours=2, thumbs=False)
    assert r["performance"]["videos"] == 40 and r["trend"]["verdict"]
    assert r["top"][0]["title"].startswith("Why nobody")
    assert any(f["feature"] == "ask a question" for f in r["titles"]["features"])
    assert r["descriptions"]["with_chapters"] == 100 and r["tips"]


def test_csv_import_numbers():
    meta, vs = sources.import_csv(
        "Video title,Date,Views,Likes,Duration\nHello,2026-11-02,12.3K,1.1K,0:45\n", "tiktok"
    )
    assert vs[0]["views"] == 12300 and vs[0]["likes"] == 1100 and vs[0]["duration_s"] == 45
