# Accounts needed for publishing (Phase 6)

Nothing here is created yet. Check that each name is free on YouTube, TikTok and Instagram, and run a quick trademark search before you commit to it. The suggestions are original names chosen to fit each niche; they don't reference any existing creator or brand.

## Channel names (pick one per channel)

| Channel | First choice | Handle | Alternatives |
|---|---|---|---|
| CH01 Applied AI and technology | **Signal & Circuit** | @signalandcircuit | Practical Machines, Byte Explained |
| CH02 Business and financial education | **Ledger Lore** | @ledgerlore | How Money Moves, Margin Notes |
| CH03 Science and engineering | **Scale of Things** | @scaleofthings | Curious Orbit, Built & Observed |
| CH04 History and documentaries | **Gears of the Past** | @gearsofthepast | Forgotten Engines, Long Ago, Explained |

Keep the same handle on every platform per channel. Each channel's colours are already set in the render brand palette (CH01 blue, CH02 green/gold, CH03 purple/pink, CH04 amber).

## What to create, in order

1. **One Google account for the business**, for example `fphouse.media@gmail.com` or an address on your domain. Turn on 2-step verification; the YouTube Partner Program requires it.
2. **Four YouTube channels as brand accounts** under that Google account (YouTube → Settings → Add or manage channels), named as above.
3. **Google Cloud project** `fphouse-publisher`:
   - Enable **YouTube Data API v3** and **YouTube Analytics API**.
   - OAuth consent screen: app name **FPHouse Publisher**, user type External, add yourself as a test user.
   - Credentials → **OAuth client ID → Desktop app**. Put the client ID and secret in emeruth's `.env` as `YOUTUBE_CLIENT_ID` / `YOUTUBE_CLIENT_SECRET`.
   - Submit the **YouTube API Services audit** early. Until it passes, every API upload is forced to private.
4. **Authorize each channel once** on your Mac:
   ```
   YOUTUBE_CLIENT_ID=... YOUTUBE_CLIENT_SECRET=... python3 scripts/youtube_auth.py CH03
   scp secrets/youtube-CH03.json emeruth:compose/fphouse/secrets/
   ```
   Then tell me, and I'll enable that channel's YouTube account in the database.

## Later platforms (adapters exist, switched off)

| Platform | Account | Approval needed |
|---|---|---|
| TikTok | One TikTok account per channel (same handle) | TikTok for Developers app with `video.publish`, then the Content Posting API audit (until then posts are private-only, max 5 users) |
| Instagram | Instagram **professional** account per channel, linked to a Facebook Page | Meta app review for `instagram_business_content_publish` |
| Facebook | One Facebook Page per channel | Meta app review for the Reels Publishing API |

## Where secrets live

- `YOUTUBE_CLIENT_ID` / `YOUTUBE_CLIENT_SECRET`: emeruth `~/compose/fphouse/.env` (chmod 600).
- Per-channel refresh tokens: emeruth `~/compose/fphouse/secrets/youtube-CHxx.json` (chmod 600), mounted read-only into the worker.
- Never in git, never in the Obsidian vault. Keep a copy in your password manager.
