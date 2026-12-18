"""Launch Undertow on the loopback interface only (http://127.0.0.1:8097)."""

import os
import secrets
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
from tscope import analysis, sources  # noqa: E402

JOBS = {}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory="static"))


@app.middleware("http")
async def local(request: Request, call_next):
    h = request.headers
    if h.get("sec-fetch-site") in {"cross-site", "same-site"} or (
        "origin" in h and h["origin"] != "http://" + h["host"]
    ):
        return PlainTextResponse("Only same-origin requests are accepted.", 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
    )
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    return r


def job(fn):
    jid = secrets.token_urlsafe(8)
    JOBS[jid] = {"state": "running", "log": [], "started": time.time()}

    def log(m):
        JOBS[jid]["log"].append(m)

    def go():
        try:
            JOBS[jid]["result"] = fn(log)
            JOBS[jid]["state"] = "done"
        except Exception as e:
            JOBS[jid]["state"] = "error"
            JOBS[jid]["error"] = str(e)[:400]

    threading.Thread(target=go, daemon=True).start()
    return jid


class Req(BaseModel):
    mode: str  # niche | channel | csv
    query: str = ""
    days: int = 90
    pages: int = 2
    region: str = ""
    shorts: str = "any"  # any | short | long
    limit: int = 100
    tz: float = 0
    thumbs: bool = True
    csv: str = ""
    platform: str = "auto"


def run(r: Req, log):
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    channel = None
    if r.mode == "csv":
        if not r.csv.strip():
            raise ValueError("Paste or choose a CSV export first.")
        meta, vs = sources.import_csv(r.csv, r.platform)
        log(f"imported {len(vs)} rows")
    elif r.mode == "channel":
        if key:
            api = sources.YouTubeAPI(key)
            log("resolving channel")
            channel, vs = api.channel(r.query.strip(), min(max(r.limit, 10), 500))
            log(f"{len(vs)} uploads, {api.units} API units")
        else:
            cid = r.query.strip()
            if not cid.startswith("UC"):
                raise ValueError(
                    "Without YOUTUBE_API_KEY only a UC… channel id works (RSS, newest 15 videos)."
                )
            channel, vs = sources.youtube_rss(cid)
            log(f"RSS fallback: {len(vs)} videos (no likes, comments or durations)")
    else:
        if not key:
            raise ValueError(
                "Niche search needs YOUTUBE_API_KEY in the environment (free from Google Cloud). Channel ids and CSV imports work without it."
            )
        api = sources.YouTubeAPI(key)
        log("searching")
        vs = api.search(
            r.query.strip(),
            days=r.days,
            pages=max(1, min(r.pages, 5)),
            region=r.region or None,
            shorts={"short": True, "long": False}.get(r.shorts),
        )
        log(f"{len(vs)} videos, {api.units} API units")
    if len(vs) < 3:
        raise ValueError("Fewer than 3 videos found; widen the window or check the query.")
    log("analysing" + (" + thumbnails" if r.thumbs else ""))
    rep = analysis.analyse(vs, tz_hours=r.tz, thumbs=r.thumbs, channel=channel)
    rep["source"] = {
        "mode": r.mode,
        "query": r.query,
        "days": r.days,
        "generated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
    }
    return rep


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "pages" / "index.html").read_text(encoding="utf-8")


@app.get("/api/status")
def status():
    return {"youtube_key": bool(os.environ.get("YOUTUBE_API_KEY", "").strip())}


@app.post("/api/analyse")
def analyse(r: Req):
    if len(r.csv) > 20_000_000:
        raise HTTPException(413, "CSV too large")
    return {"job": job(lambda log: run(r, log))}


@app.get("/api/job/{jid}")
def get_job(jid: str):
    j = JOBS.get(jid)
    if not j:
        raise HTTPException(404, "unknown job")
    return j


if __name__ == "__main__":
    print("Undertow → http://127.0.0.1:8097")
    uvicorn.run(
        app, host="127.0.0.1", port=int(os.environ.get("TSCOPE_PORT", "8097")), log_level="warning"
    )
