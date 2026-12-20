# Accounts & platform sign-in (updated 2026-12-17)

Platform app keys and per-channel OAuth connections are managed directly on the admin **Accounts** page (`/accounts`) in the dashboard (`backend/worker/accounts.py`). Never store tokens or client secrets in git or the Obsidian vault.

## Channel lineup & naming ideas

Check that each name is free on YouTube, TikTok and Instagram, and run a quick trademark search before committing. Each channel has its own brand palette, Blender style, editorial angle, and Kokoro voice:

| Channel | Focus | First choice | Handle | Style / Voice |
|---|---|---|---|---|
| CH01 | Applied AI and technology | **Signal & Circuit** | @signalandcircuit | `blender-3d` / `am_adam` |
| CH02 | Business and financial education | **Ledger Lore** | @ledgerlore | `flat-2d` / `bm_george` |
| CH03 | Science and engineering | **Scale of Things** | @scaleofthings | `stick-figure` / `am_michael` |
| CH04 | History and documentaries | **Gears of the Past** | @gearsofthepast | `vox-explainer` / `bm_lewis` |
| CH05 | Human behaviour / psychology | *(configured in niches UI)* | *(TBD)* | `vox-explainer` / `af_heart` |
| CH06 | AI news, leading tools & human psychology | **Ask Agy: AI & The Mind** | @askagyai *(TBD)* | `dialogue-3d` (`agy_antigravity`) / `am_michael` (Host) + `bf_emma` (Agy) |

Keep the same handle on every platform per channel.

## Connecting YouTube (live; audit needed for public uploads)

1. **Google Cloud project** (`fphouse-publisher`):
   - Enable **YouTube Data API v3** and **YouTube Analytics API**. Also enable **YouTube Reporting API** for the thumbnail tests of episodes.
   - OAuth consent screen: keep status **In production** (or refresh tokens expire every 7 days).
   - Credentials → **OAuth client ID → Web application**, adding the redirect URI shown on `/accounts` (`https://fphouse.solcredio.net/api/accounts/callback`).
   - Save the client ID and secret on `/accounts` (stored in emeruth `secrets/apps/youtube.json`, `chmod 600`; legacy `.env` `YOUTUBE_CLIENT_ID`/`SECRET` also works).
   - Submit the **YouTube API Services audit** (Phase 0 top priority). Until it passes, API uploads are forced private.
2. **Connect each channel** on `/accounts` → Add account → **Connect** (completes OAuth in the browser and writes `secrets/youtube-<channel>-<id>.json`). The CLI helper `scripts/youtube_auth.py` remains available as a fallback.
3. Ensure remaining channels (e.g., CH04, CH05, and CH06 Ask Agy) have connected YouTube accounts enabled.

## TikTok, Instagram, and Facebook (adapters built for TikTok & Instagram)

| Platform | Code status | Account setup | Approval needed for public publishing |
|---|---|---|---|
| **TikTok** | **Built** (`TikTok` adapter + `/accounts` OAuth) | One TikTok account per channel; save app keys on `/accounts` with Login Kit + Content Posting API (`user.info.basic`, `video.publish`) | TikTok Content Posting API audit (until approved, posts are forced `SELF_ONLY` and max 5 users/24 h) |
| **Instagram** | **Built** (`Instagram` adapter + `/accounts` OAuth, resumable upload via `rupload.facebook.com`) | Instagram **professional** account per channel; save Meta Instagram Login app keys on `/accounts` (`instagram_business_basic`, `instagram_business_content_publish`) | Meta app review. Instagram has no private posts: account privacy must be explicitly set to `public` before publishing |
| **Facebook** | **Stubbed** (`NotYetApproved`, Phase 13) | One Facebook Page per channel | Meta app review for the Reels Publishing API |

## Where secrets live

- Platform app keys: emeruth `~/compose/fphouse/secrets/apps/<platform>.json` (`chmod 600`).
- Per-account OAuth tokens: emeruth `~/compose/fphouse/secrets/<credential_ref>.json` (`chmod 600`), mounted into the worker.
- Legacy/optional env keys: emeruth `~/compose/fphouse/.env` (`chmod 600`).
- Never in git, never in the Obsidian vault. Keep a backup copy of credentials in your password manager.
