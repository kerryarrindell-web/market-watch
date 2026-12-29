# Market watch

A phone-first page that tracks five markets. It shows no holdings, balances or buy/sell signals.

| Market | Yahoo code | ISIN | Notes |
|---|---|---|---|
| Vanguard FTSE All-World (VWRP) | `VWRP.L` | IE00BK5BQT80 | LSE, GBP |
| Vanguard S&P 500 (VUAG) | `VUAG.L` | IE00BFMXXD54 | LSE, GBP, accumulating |
| iShares Physical Gold (SGLN) | `SGLN.L` | IE00B4ND3602 | LSE, quoted in pence, converted to £ |
| HSBC FTSE All-World Index C Acc | `0P00013P6I.L` | GB00BMJJJF91 | Daily-priced fund, checked against FT |
| BlackRock MyMap 8 Select ESG S Acc (Monzo Adventurous) | `0P0001ONUK.L` | GB00BN090N06 | Daily-priced fund, checked against FT |

## Stage 1: data feed (done)

`feed/fetch.py` writes `public/data/prices.json`. It is free and needs no API key:

- **Yahoo Finance**, read with the open-source `yfinance` library, supplies every price and 6 months of daily history. The data is for personal, non-commercial use.
- **Financial Times** fund pages give an independent check on the two funds. FT shows 2 decimal places, so the check allows a difference of ±£0.006.
- **No missing price is ever estimated or filled in.** If a download fails, the last saved real prices are kept with their real dates and an old-price warning is raised. If nothing has been saved, the market shows "no data".

The JSON contains:

- `header`: the simple (unweighted) average of each market's latest move, plus up and down counts
- `totals`: today, week and month changes, all measured between the same dates for all five
- `charts.1M` / `charts.3M`: each market's % change from a shared start date (0%)
- `warnings`: old prices, weekly falls of 5% or more, sources disagreeing, no data
- `notes`: where the markets overlap (VWRP/HSBC, and VUAG with both)

Run these from this folder:

```bash
pip install -r feed/requirements.txt
python3 feed/fetch.py
python3 -m pytest -q tests
```

## Stage 2: screens (done)

`public/index.html`, `styles.css` and `app.js` take their look from the `investments.html` prototype (near-black and champagne gold, serif figures, green/red, light/dark switch). Every figure comes from `data/prices.json`.

- **Header:** the date, the unweighted average of today's moves, up and down counts, and when prices were last checked, with a Refresh button. The page also reloads the feed every 5 minutes while open.
- **Tiles:** each opens in place to show a 1M or 3M price chart you can slide across, the week and month change, the range, the ISIN and the FT check.
- **Comparison chart:** opens as a ranked bar chart with a one-line summary. Each bar is the change over a week, 1 month or 3 months, measured between the same dates for all five. "Over time" switches to lines rebased to 0% over 1M or 3M; tap a name to highlight its line. HSBC is dashed in VWRP's colour because they track the same index. A gap of more than 5 days is drawn as a break.
- **Warnings:** prices with no new update, weekly falls of 5% or more, Yahoo and FT disagreeing, and a feed that has stopped updating.
- **Reduced motion:** animations and the count-up are switched off when the phone asks for reduced motion.

`public/data/commentary.json` holds the text you edit by hand: the weekly "why", what's coming up, the market drivers and the bank forecasts. Every entry carries its date and source links, and forecasts are labelled as opinions.

Preview it locally with `python3 -m http.server -d public 8000`.

## My portfolio (personal, saved only on the phone)

`public/portfolio.js` adds a "My portfolio" section showing the total value, the gain on money put in, today's change, and a card for each account (Monzo and Trading 212). A card opens to show its holdings, target split, plan and next payment date.

- **Total** rolls up when the app opens, and gains and today's change carry ▲/▼ arrows.
- **Graph:** value against money put in over 1 or 3 months, plotted only on days all your funds have a real price. Before your last update it's worked back from your plans at each day's real price, and labelled as approximate.
- **Value** is units × the feed's latest real price. You enter the units and the amount you put in.
- **Your figures are kept off the site.** They're saved in the browser's localStorage on your phone and are never in this repo or sent anywhere. A setup code (the same data as base64 text) loads them in one paste, and **Update** edits them.
- **Trading 212 syncs itself** (see below). Monzo stays manual.
- **Scheduled buys are estimated, as you asked**, for manual accounts only. Each buy due since the last update is split by target weight and added at the feed's real price for that day, or the latest real price if that day's isn't out yet. These buys are labelled "estimated" until you enter real units with **Update**, which replaces them. An estimated buy only counts towards a day's change once it was held at the start of that change.
- **The value chart ends on the total shown above it.** Earlier points are only days when every fund you hold has a real price. If the total is newer than that, it is added as the last point, and the note under the chart names any fund still on an older price.

## Trading 212 sync (encrypted to your phone)

`feed/t212.py` runs on every workflow run, including manual runs and runs where no price update is due. The file is rewritten, committed and published only when the holdings change: it carries `fp`, an HMAC-SHA256 of the figures keyed with `T212_API_SECRET`, and a sync with the same `fp` leaves it untouched. So "Synced from Trading 212 at [time]" is when the figures last changed. It calls the official Trading 212 Public API (`GET /api/v0/equity/positions`, HTTP Basic with a **read-only** key and secret) and keeps, for VWRP (`VWRPl_EQ`) and SGLN (`SGLNl_EQ`) only, the `quantity` and `walletImpact.totalCost` (amount invested, in £). A value the API doesn't give is "no data", never estimated.

- **Only your phone can read it.** The figures are encrypted to your phone's sync key (ECDH P-256, HKDF-SHA256, AES-256-GCM) and saved as `public/data/t212.enc.json`. That file is public, but it's unreadable without the private half of the key, which lives only in your phone's browser and in your setup code. The feed can't read the file back, and no figures are printed to the public workflow log.
- **In My portfolio**, the Trading 212 card uses the synced units and amount put in, shows "Synced from Trading 212 at [time]", and adds no estimated buys. Its "Next payment" is the first plan date after the sync date, because that day's buy is already in the synced figures. If the sync isn't set up or can't be read, the card falls back to your manual figures.
- **If a sync fails**, the previous file is kept, the card warns "Latest sync failed", and GitHub emails the owner.

**One-time setup:**
1. In the app: **Update → Trading 212 sync → Set up sync**, then **Copy sync key**.
2. In Trading 212: **Settings → API**, create a key with read access to your portfolio only (no order permissions). Copy the key and its secret.
3. In GitHub (repo → Settings → Secrets and variables → Actions), add `T212_API_KEY`, `T212_API_SECRET` and `T212_SYNC_PUBLIC_KEY` (the sync key from step 1).
4. Wait for the next price update, or run the workflow by hand. On another phone, load your setup code: it carries the sync key.

## How prices are chosen (`feed/closes.py`, `feed/calendar_uk.py`)

Nothing is estimated or filled in. A missing day is "no data".

- **What counts as a close:** an ETF price is that day's close only if it was captured after the market closed. That's 16:30, or 12:30 on Christmas Eve and New Year's Eve, plus 20 minutes for the closing auction and data delay. Earlier prices are shown as "Today, live" and never kept as a close. Daily-priced funds have one price a day, so any capture is final.
- **Published closes win:** a published close (Yahoo, then FT) always beats a saved one. If it differs, the published figure is used and the difference is logged: `CORRECTION` lines in the workflow log and `corrections` in prices.json.
- **When Yahoo leaves a day blank:** use FT's published close for that day. If FT has none or can't be reached, keep our saved close if it was a proper close. Otherwise the day stays a gap. This is what happened on 1 Dec 2026: Yahoo blanked Mon 30 Nov for VWRP, VUAG and SGLN after we had saved it.
- **If FT can't be reached:** the update carries on with a warning.
- **Out-of-date warnings use UK trading days:** England & Wales bank holidays with substitutes, plus extra one-offs in `EXTRA_HOLIDAYS`.
  - **ETFs:** expected to have today's price from 08:45, otherwise the previous trading day's.
  - **Funds:** expected to have the previous trading day's price.
- **"Today" means today:** the app says "Today" only for moves that end today. Otherwise it names the day, for example "Latest change (to Mon 30 Nov)".

## Automatic updates

| File | Script | When (London time; `.github/workflows/market-watch.yml` + `feed/schedule.py`) |
|---|---|---|
| `prices.json` | `feed/fetch.py` | Hourly 08:00–17:00 Mon–Fri, 19:00 Mon–Fri, 09:00 Sat |
| `commentary.json` | `feed/briefing.py` | 19:00 Mon–Fri |
| `holdings.json` | `feed/holdings.py` | 09:00 Mon–Sat |
| `t212.enc.json` | `feed/t212.py` | Checked on every run (timer, manual or push) once its 3 secrets are set; committed and published only when the holdings change |
| `status.json` | `feed/status.py` | After each update: when it was tried, whether it worked, and when it last succeeded |

**Timing:**
- GitHub's cron runs on UTC and is often late or skipped, so the workflow is started both by GitHub's timer and by an outside timer (see "Reliable timing" below).
- `feed/schedule.py` checks the London clock and runs only what is due for the latest timetable slot. Late triggers catch up, and duplicate triggers do nothing.
- The app warns when an expected update (on the same timetable) hasn't arrived within 40 minutes.

## Private hosting (Cloudflare Pages + Access): not in use

Switched off: the Cloudflare steps only run if the Cloudflare secrets below exist, and they are not set. The app is published on GitHub Pages.

The workflow publishes a private copy to Cloudflare Pages. Two locks protect it:

1. **Cloudflare Access** on the production address **and** every preview or branch address (`*.<project>.pages.dev`). Only the emails in `ACCESS_ALLOWED_EMAILS` can get in. `tools/cloudflare_access.py ensure` sets this up **before** anything is published. If it fails, nothing is published.
2. **A password page** (`functions/_middleware.js`). This stays locked until `SITE_PASSWORD` and `SESSION_SECRET` are set in Cloudflare.

After each publish, `tools/cloudflare_access.py verify` requests the production address, the branch address and every listed deployment URL with no cookies. Any address that returns content instead of an Access sign-in or a refusal fails the run, and GitHub emails the owner.

**One-time setup:**
1. **Cloudflare Zero Trust:** open Zero Trust once and choose a team name (free plan).
2. **API token:** create one with **Account → Cloudflare Pages → Edit** and **Account → Access: Apps and Policies → Edit**.
3. **GitHub secrets** (repo → Settings → Secrets and variables → Actions): `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, and `ACCESS_ALLOWED_EMAILS` (your email).
4. **Password:** in Cloudflare → Workers & Pages → market-watch → Settings → Variables and secrets, add encrypted `SITE_PASSWORD` and `SESSION_SECRET` (32+ characters).
5. **Close the public copy:** after you've confirmed the private site works, turn off GitHub Pages and make this repo private.

## Reliable timing (outside timer)

GitHub's scheduled runs can be hours late, so a free cron service (cron-job.org) starts the workflow on time:

- **Address:** `POST https://api.github.com/repos/kerryarrindell-web/market-watch/actions/workflows/market-watch.yml/dispatches`
- **Headers:** `Authorization: Bearer <fine-grained token, this repo only, Actions: read and write>` and `Accept: application/vnd.github+json`
- **Body:** `{"ref":"main"}`
- **Schedules (Europe/London):** hourly 08:00–17:00 Mon–Fri; 19:00 Mon–Fri; 09:00 Sat. Turn on the service's failure emails.

**The briefing** is built only from real, dated, linked sources:
- **News and market drivers:** headlines from the BBC, Guardian and CNBC RSS feeds, quoted as published, from the last 7 days, grouped by topic.
- **Coming up:** the Federal Reserve's and Bank of England's own calendars.
- **Bank forecasts:** kept exactly as stored, dated, linked and labelled as opinions. The job never edits them.

Nothing is written or invented by the job.

**If something fails:**
- The previous file, or the previous section of the briefing, is kept and published, so the app never shows blanks.
- The app shows each section's "Updated" time, and warns when an update failed or a whole weekday has passed without one.
- The run is marked failed, so GitHub emails the owner.

No job stores or logs personal holdings in readable form; the Trading 212 sync is encrypted to your phone.

## Where my money is (look-through)

`feed/holdings.py` writes `public/data/holdings.json` once a day, using only each provider's official, dated data:

- **VWRP:** Vanguard UK's product page gives the country allocation and the top 10 holdings, each "As at" a date. Countries Vanguard doesn't list are shown as "Not itemised by the fund", not guessed.
- **SGLN:** a physical gold ETC, so its exposure is gold by definition.
- **MyMap 8:** BlackRock's and iShares' websites refuse automated downloads with HTTP 403, from this server and from GitHub's, and that block is not worked around. With the owner's agreement, MyMap 8 uses the **Financial Times' dated fund data (Morningstar)** instead, labelled as such: MyMap 8's region breakdown and its top 10 inner funds, then each inner fund's own dated top 10. Inner ETFs that FT lists without a link are found with FT's search, preferring the Acc share class. If FT fails too, MyMap 8 shows "no data".

`public/lookthrough.js` turns those weights into pounds using the fund values in My portfolio, so personal figures stay on the phone. It shows a region ring with a tappable legend, then the top 10 holdings across all funds, with £, % of the whole portfolio and the split by fund. Share classes are combined (for example Alphabet A and C). The section shows each source's date and how much of your money it covers, labels partial results, and warns when data is over 3 months old. If a download fails, the last saved copy is kept with its original date.

## Stage 3: install and offline use (done)

- **Install:** `manifest.webmanifest`, the icons and Apple's home-screen tags. In Safari, tap Share, then "Add to Home Screen". It opens full-screen like an app.
- **Offline:** `sw.js` always fetches fresh prices when online and saves a copy. Offline, it shows the last saved prices, labelled "Offline: showing the last saved prices". The prices themselves are never changed.

## Hosting

This folder is meant to be the root of its own public repo, because GitHub Pages is free only for public repos. `.github/workflows/market-watch.yml`:

1. Runs hourly 08:00–17:00 and at 19:00 on weekdays (London time), at 09:00 on Saturdays, and on every push to `main`.
2. Runs the tests, fetches prices and commits `public/data/prices.json`. If Yahoo is down, the last saved prices are still published.
3. Publishes `public/` to GitHub Pages.

The one-time setup is Settings → Pages → Source: **GitHub Actions**.
