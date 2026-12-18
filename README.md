# Undertow

Read a niche before you film. Pick a YouTube niche or a channel, or import your TikTok / Instagram / YouTube Studio export, and Undertow measures what is working and why: the trend line, the outliers, the titles, the thumbnails, the lengths, the description habits and the posting times. It ends with a plan in plain language.

![Undertow cover](docs/cover.jpg)

![Running Undertow interface](docs/interface.webp)

## What it reads

| Area | What you get |
|---|---|
| Overview | videos, channels, median views, median views per day, engagement (likes + comments + shares + saves), total views |
| Trend line | 12 weeks of supply (uploads) vs demand (median views/day of those uploads) and a verdict: hot, rising, steady, saturating or cooling |
| Top videos | ranked by views per day, so a 3-day-old hit beats a 3-year-old classic |
| Outliers | videos that beat their own channel's size (views ÷ subscribers): ideas that travel without a big channel |
| Titles | winners (top 20% by views/day) vs the rest: numbers, questions, caps, power words, emoji, two-part titles, "you", first person, length, recurring words |
| Thumbnails | brightness, contrast, saturation, amount of text (OCR), visual clutter and palette, winners vs the rest |
| Length + format | views per day by length bucket and Shorts vs long-form |
| Descriptions | length, chapters, links, calls to action, hashtags, most-used tags |
| Posting times | weekday × 3-hour heat map in your audience's time zone, scored against the set's median |
| Plan | concrete tips built from the numbers above, with a warning when the sample is small |

## Sources

- **YouTube niche search** and **channel deep-dive** (up to 500 uploads): YouTube Data API v3. Set `YOUTUBE_API_KEY` (free in Google Cloud, 10,000 units per day; a 100-video niche search costs about 200 units).
- **No key:** a channel's `UC…` id still works through YouTube's public RSS feed (newest 15 videos, views only).
- **TikTok, Instagram Reels, Facebook, YouTube Studio:** import the CSV export from your own analytics. Columns are matched by name (title, date, views, likes, comments, shares, saves, duration), including `12.3K`, `1.2M`, `0:45` and `%` values.

## Run locally

Python 3.12 and [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) (for thumbnail text) on your PATH.

```sh
python -m pip install -r requirements.txt
export YOUTUBE_API_KEY=...   # optional
python run.py
```

Open [127.0.0.1:8097](http://127.0.0.1:8097/). The server only listens on loopback and keeps nothing on disk; download the report as JSON.

### Command line

```sh
python cli.py niche "faceless history documentary" --days 90 --tz 2
python cli.py channel @somechannel --limit 300 --json report.json
python cli.py csv tiktok_export.csv --platform tiktok
```

## Limits

- Public data has no watch time, retention or click-through rate; those live in each creator's own analytics, which is why CSV import exists.
- Views per day favours recent uploads. Compare like with like (the same window and format).
- Posting-time scores need several uploads per slot; treat them as a test plan.
- TikTok and Instagram do not offer a public niche search API, so those platforms are analysed from your exports.

Use the data for research. Respect each platform's terms and never republish other creators' videos or thumbnails.

[AGPL-3.0](LICENSE)
