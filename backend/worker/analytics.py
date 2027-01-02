"""Phase 7: analytics collection, performance scoring and portfolio classification.

collect:   one snapshot per publication per age bucket (24h/48h/7d/28d), platform-native metric names
           (never mixed across platforms). YouTube: Data API statistics (real time) + Analytics API (48-72 h lag).
           Revenue is YouTube's *estimate* (needs the monetary scope + YPP); actual earnings go in `revenue`.
score:     percentile within the same channel and bucket (views, avg % viewed, engagement, subs per 1k views).
portfolio: GROW / OPTIMIZE / PAUSE per channel with a minimum sample; reasons recorded in channel_reviews.
           Auto-pause only for budget; retirement always needs a human.
Nothing here invents numbers: no data -> no score, and the dashboard says so.
"""
import json, statistics, urllib.error, urllib.parse, urllib.request
from datetime import date, timedelta

from psycopg.types.json import Jsonb

from production import db


# ---------- pure functions (unit-tested) ----------

def derive(m):
    """Add engagement and subscriber conversion to raw YouTube metrics."""
    v = m.get("views") or 0
    out = dict(m)
    out["engagement"] = round((m.get("likes", 0) + m.get("comments", 0) + m.get("shares", 0)) / v, 4) if v else None
    out["subs_per_1k"] = round(m.get("subscribersGained", 0) / v * 1000, 2) if v else None
    out["avg_view_pct"] = m.get("averageViewPercentage")
    return out


def hook_retention(curve, at=0.1):
    """Share still watching a tenth of the way in (about 6 s of a Short), 0..1; None without a curve. Pure."""
    return min(curve, key=lambda p: abs(p[0] - at))[1] if curve else None


def from_shorts(rows):
    """rows: [[traffic source, views, minutes]] -> what came from links in the Shorts player. Pure."""
    mine = [r for r in rows if r[0] == "SHORTS_CONTENT_LINKS"]
    return {"views": sum(r[1] for r in mine), "minutes": sum(r[2] for r in mine)}


def percentile(value, peers):
    """Share of peers strictly below + half of ties, 0..100. Single peer -> 50."""
    vals = [p for p in peers if p is not None]
    if value is None or not vals:
        return None
    below = sum(1 for p in vals if p < value)
    ties = sum(1 for p in vals if p == value)
    return round(100 * (below + 0.5 * ties) / len(vals), 1)


def perf_score(m, peers, weights):
    """Weighted percentile score of one video against same-channel, same-bucket peers (including itself)."""
    parts, total = 0.0, 0.0
    for k, w in weights.items():
        p = percentile(m.get(k), [x.get(k) for x in peers])
        if p is not None:
            parts += w * p
            total += w
    return round(parts / total, 1) if total else None


def classify(ch, portfolio_median_views, cfg):
    """ch: {n, median_views, trend, median_avg_view_pct, over_budget}. Returns (class, reasons)."""
    if ch.get("over_budget"):
        return "PAUSE", ["monthly production budget exceeded"]
    if ch["n"] < cfg["min_sample"]:
        return "INSUFFICIENT_DATA", [f"{ch['n']} videos with 7-day data; need {cfg['min_sample']} before judging"]
    g, p = cfg["grow"], cfg["pause"]
    reasons = []
    if ch["trend"] is not None and ch["trend"] >= g["min_trend"] and (ch["median_avg_view_pct"] or 0) >= g["min_avg_view_pct"]:
        return "GROW", [f"views trending up x{ch['trend']:.2f}", f"viewers watch {ch['median_avg_view_pct']:.0f}% on average"]
    weak_views = portfolio_median_views and ch["median_views"] < p["max_views_vs_portfolio"] * portfolio_median_views
    if (ch["trend"] is not None and ch["trend"] <= p["max_trend"]) and weak_views and (ch["median_avg_view_pct"] or 0) <= p["max_avg_view_pct"]:
        return "PAUSE", ["views falling", "far below the portfolio median", "low retention"]
    if ch["trend"] is not None:
        reasons.append(f"views trend x{ch['trend']:.2f}")
    reasons.append("some demand; test hooks, formats and topics before deciding")
    return "OPTIMIZE", reasons


def trend(views_in_order):
    """Median of the last 5 vs the 5 before (needs 10)."""
    if len(views_in_order) < 10:
        return None
    prior, recent = statistics.median(views_in_order[-10:-5]), statistics.median(views_in_order[-5:])
    return round(recent / prior, 2) if prior else None


# ---------- YouTube collection ----------

def retention_curve(video_id, published, headers):
    """[[share of the video elapsed, share of viewers watching]]; [] when YouTube has too few views to report one."""
    q = {"ids": "channel==MINE", "startDate": published.isoformat(), "endDate": date.today().isoformat(), "filters": f"video=={video_id}",
         "dimensions": "elapsedVideoTimeRatio", "metrics": "audienceWatchRatio"}
    r = json.loads(urllib.request.urlopen(urllib.request.Request(
        "https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(q), headers=headers), timeout=30).read())
    return r.get("rows") or []


def backfill_retention(c, limit=20):
    """Snapshots taken before curves were collected, or before YouTube had one."""
    from publishing import YouTube
    rows = c.execute("SELECT ms.publication_id, pu.external_video_id, pa.credential_ref, pu.published_at::date FROM metrics_snapshots ms "
                     "JOIN publications pu ON pu.id=ms.publication_id JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
                     "WHERE pa.platform='youtube' AND ms.age_bucket='7d' AND ms.metrics->>'hook_retention' IS NULL "
                     "ORDER BY random() LIMIT %s", (limit,)).fetchall()   # random: videos without a curve must not starve the rest
    for pub, video, cred, day in rows:
        try:
            curve = retention_curve(video, day, {"Authorization": f"Bearer {YouTube().token({'credential_ref': cred})}"})
        except Exception:
            continue   # an expired sign-in or an outage: the next portfolio run retries
        if curve:
            c.execute("UPDATE metrics_snapshots SET metrics = metrics || %s WHERE publication_id=%s AND age_bucket='7d'",
                      (Jsonb({"retention": curve, "hook_retention": hook_retention(curve)}), pub))
    weights = c.execute("SELECT value FROM settings WHERE key='analytics'").fetchone()[0]["score_weights"]
    for ch, fmt in c.execute("SELECT DISTINCT p.channel_id, p.format FROM productions p JOIN publications pu ON pu.production_id=p.id").fetchall():
        rescore(c, c.execute("SELECT ms.publication_id, ms.metrics FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id "
                             "JOIN platform_accounts pa ON pa.id=pu.platform_account_id JOIN productions p ON p.id=pu.production_id "
                             "WHERE pa.channel_id=%s AND pa.platform='youtube' AND ms.age_bucket='7d' AND p.format=%s", (ch, fmt)).fetchall(), "7d", weights)


def youtube_metrics(pub_ext_id, published, bucket_days, account, long=False):
    from publishing import YouTube
    yt = YouTube()
    tok = yt.token(account)
    H = {"Authorization": f"Bearer {tok}"}
    stats = json.loads(urllib.request.urlopen(urllib.request.Request(
        f"https://www.googleapis.com/youtube/v3/videos?part=statistics&id={pub_ext_id}", headers=H), timeout=30).read())
    s = stats["items"][0]["statistics"] if stats.get("items") else {}
    m = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)), "comments": int(s.get("commentCount", 0))}
    end = min(published + timedelta(days=bucket_days), date.today())
    q = {"ids": "channel==MINE", "startDate": published.isoformat(), "endDate": end.isoformat(), "filters": f"video=={pub_ext_id}",
         "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained"}
    try:
        r = json.loads(urllib.request.urlopen(urllib.request.Request(
            "https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(q), headers=H), timeout=30).read())
        if r.get("rows"):
            m.update({h["name"]: v for h, v in zip(r["columnHeaders"], r["rows"][0])})
    except urllib.error.HTTPError:
        m["analytics_note"] = "Analytics API not available yet (data lags 48-72 h)"
    if long:  # viewers our Shorts sent over: the "related video" link in the Shorts player
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request("https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(
                {**q, "dimensions": "insightTrafficSourceType", "metrics": "views,estimatedMinutesWatched"}), headers=H), timeout=30).read())
            if r.get("rows"):
                m["from_shorts"] = from_shorts(r["rows"])
        except urllib.error.HTTPError:
            pass
    try:
        curve = retention_curve(pub_ext_id, published, H)
        if curve:
            m["retention"], m["hook_retention"] = curve, hook_retention(curve)
    except urllib.error.HTTPError:
        pass
    try:  # estimated revenue: only with the monetary scope and an eligible (YPP) channel
        q["metrics"] = "estimatedRevenue"
        r = json.loads(urllib.request.urlopen(urllib.request.Request(
            "https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(q), headers=H), timeout=30).read())
        if r.get("rows"):
            m["estimatedRevenue"] = r["rows"][0][0]
    except urllib.error.HTTPError:
        pass
    return derive(m)


def collect(payload):
    pub_id, bucket = payload["publication_id"], payload["bucket"]
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='analytics'").fetchone()[0]
        ext, platform, cred, published, ch, fmt = c.execute(
            "SELECT pu.external_video_id, pa.platform, pa.credential_ref, pu.published_at::date, pa.channel_id, p.format FROM publications pu "
            "JOIN platform_accounts pa ON pa.id=pu.platform_account_id JOIN productions p ON p.id=pu.production_id WHERE pu.id=%s", (pub_id,)).fetchone()
        if platform != "youtube":
            return {"skipped": f"no analytics adapter for {platform}"}
        from publishing import NotConfigured
        try:
            m = youtube_metrics(ext, published, cfg["buckets"][bucket], {"credential_ref": cred}, fmt == "long-16x9")
        except NotConfigured as e:
            return {"skipped": str(e)}  # the feeder asks again later; the watchdog alerts
        c.execute("INSERT INTO metrics_snapshots (publication_id, age_bucket, metrics) VALUES (%s,%s,%s) "
                  "ON CONFLICT (publication_id, age_bucket) DO UPDATE SET metrics=EXCLUDED.metrics, collected_at=now()",
                  (pub_id, bucket, Jsonb(m)))
        peers = c.execute("SELECT ms.publication_id, ms.metrics FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id "
                          "JOIN platform_accounts pa ON pa.id=pu.platform_account_id JOIN productions p ON p.id=pu.production_id "
                          "WHERE pa.channel_id=%s AND pa.platform='youtube' AND ms.age_bucket=%s AND p.format=%s",  # Shorts and long videos are never ranked together
                          (ch, bucket, fmt)).fetchall()
        rescore(c, peers, bucket, cfg["score_weights"])
        return {"publication_id": pub_id, "bucket": bucket, "views": m.get("views")}


def rescore(c, peers, bucket, weights):
    """Rescore a whole cohort, [(publication_id, metrics)]: percentiles shift as videos arrive."""
    for pid_, met in peers:
        c.execute("UPDATE metrics_snapshots SET score=%s WHERE publication_id=%s AND age_bucket=%s",
                  (perf_score(met, [p[1] for p in peers], weights), pid_, bucket))


# ---------- QA learns from the audience ----------

def _script_specificity(meta):
    """Read stored specificity from the winning attempt, or compute it from the script text for older script_revision artifacts."""
    from production import specificity
    val = (meta.get("attempts") or [{}])[-1].get("specificity")
    return val if val is not None else specificity(meta.get("text", ""))


def calibrate_from_audience(c, ch):
    import re
    from learning import DEFAULT_QA, from_audience
    acfg = c.execute("SELECT value FROM settings WHERE key='analytics'").fetchone()[0]
    rows = c.execute(
        "SELECT ms.score, a.meta FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id JOIN platform_accounts pa ON pa.id=pu.platform_account_id "
        "JOIN productions p ON p.id=pu.production_id AND p.source='auto' AND p.format='short-9x16' AND p.parent_id IS NULL "
        "JOIN LATERAL (SELECT meta FROM artifacts WHERE production_id=pu.production_id AND kind='script' ORDER BY version DESC LIMIT 1) a ON true "
        "WHERE pa.channel_id=%s AND pa.platform='youtube' AND ms.age_bucket='7d' AND ms.score IS NOT NULL ORDER BY ms.score DESC", (ch,)).fetchall()
    if len(rows) < acfg["min_videos_for_learning"]:
        return None
    feats = [{"specificity": _script_specificity(m), "words": m.get("words", 0),
              "hook_words": len(re.split(r"(?<=[.!?])\s", m.get("text", ""), maxsplit=1)[0].split())} for _, m in rows]
    third = max(2, len(feats) // 3)
    strat = c.execute("SELECT strategy FROM channels WHERE id=%s", (ch,)).fetchone()[0]
    before = strat.get("qa") or dict(DEFAULT_QA)
    after = from_audience(before, feats[:third], feats[-third:])
    if after and after != strat.get("qa"):
        c.execute("UPDATE channels SET strategy = jsonb_set(strategy, '{qa}', %s) WHERE id=%s", (Jsonb(after), ch))
        c.execute("INSERT INTO events (actor, entity, entity_id, action, detail) VALUES ('qa-calibrator','channel',%s,'qa_calibrated',%s)",
                  (ch, Jsonb({"before": before, "after": after, "source": "audience (7-day scores)"})))
    return after


# ---------- portfolio ----------

def portfolio(payload):
    with db() as c:
        cfg = c.execute("SELECT value FROM settings WHERE key='portfolio'").fetchone()[0]
        chans = c.execute("SELECT id, status, monthly_budget_usd FROM channels WHERE status <> 'retired'").fetchall()
        backfill_retention(c)
        rows = {}
        for ch, status, budget in chans:
            snaps = c.execute("SELECT ms.metrics FROM metrics_snapshots ms JOIN publications pu ON pu.id=ms.publication_id "
                              "JOIN platform_accounts pa ON pa.id=pu.platform_account_id JOIN productions p ON p.id=pu.production_id "
                              "WHERE pa.channel_id=%s AND pa.platform='youtube' AND ms.age_bucket='7d' AND p.format='short-9x16' ORDER BY pu.published_at", (ch,)).fetchall()
            views = [s[0].get("views", 0) for s in snaps]
            avp = [s[0].get("avg_view_pct") for s in snaps if s[0].get("avg_view_pct") is not None]
            spent = float(c.execute("SELECT coalesce(sum(cost_usd),0) FROM productions WHERE channel_id=%s AND created_at > date_trunc('month', now())", (ch,)).fetchone()[0])
            rows[ch] = {"n": len(snaps), "median_views": statistics.median(views) if views else 0, "trend": trend(views),
                        "median_avg_view_pct": statistics.median(avp) if avp else None, "spent_month_usd": round(spent, 4),
                        "over_budget": bool(budget and float(budget) > 0 and spent > float(budget)), "status": status}
        med = statistics.median([r["median_views"] for r in rows.values() if r["n"]] or [0])
        out = {}
        for ch, st in rows.items():
            cls, reasons = classify(st, med, cfg)
            action = None
            if cls == "PAUSE" and st["over_budget"] and cfg.get("auto_pause_on_budget") and st["status"] == "active":
                c.execute("UPDATE channels SET status='paused', pause_reason=%s WHERE id=%s", ("; ".join(reasons), ch))
                action = "auto_paused_budget"
            c.execute("INSERT INTO channel_reviews (channel_id, class, stats, reasons, action) VALUES (%s,%s,%s,%s,%s)",
                      (ch, cls, Jsonb(st), reasons, action))
            calibrate_from_audience(c, ch)
            out[ch] = {"class": cls, "reasons": reasons, "action": action}
        return out
