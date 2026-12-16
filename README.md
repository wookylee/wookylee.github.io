# wookylee.github.io

Research notes, macro reads, company coverage and a model portfolio from a buy-side investor in global technology and semiconductors.

Writing lives in Google Drive. GitHub Actions pulls it every hour, recomputes the numbers from public prices, rebuilds the site and publishes it on GitHub Pages.

```
Google Drive: wookylee-site ──(service account, read only)──▶ GitHub Actions ──▶ GitHub Pages
  Macro · Companies · Notes · Pages                sync_drive.py → portfolio.py → market.py → astro build
  Coverage · Positions · Settings
```

| Path | What it does |
| --- | --- |
| `scripts/sync_drive.py` | Turns the Drive folders and sheets into site content |
| `scripts/portfolio.py` | Model portfolio: NAV, year-to-date curves, per-position results, the wafer map |
| `scripts/market.py` | Macro dashboard, price stats for every covered company, the volatility regime read |
| `scripts/prices.py` | Shared price fetching: Yahoo Finance first, Stooq as a fallback |
| `src/` | The Astro site: pages, components, styles |
| `src/content/`, `src/data/` | Default content used before Drive is connected. Deploys replace it with Drive content without committing it |
| `.github/workflows/deploy.yml` | Builds and deploys on push to `main`, hourly, and on demand |

How to write and publish is in the `README` document inside the Drive folder.

## One-time setup

1. **Pages source**: Settings → Pages → Build and deployment → Source: `GitHub Actions`.
2. **Service account**: in a Google Cloud project, enable the Google Drive API, create a service account and download a JSON key. Share the Drive folder `wookylee-site` with the service account's email as a Viewer.
3. **Secret**: Settings → Secrets and variables → Actions → New repository secret, named `GOOGLE_CREDENTIALS`, with the whole key file as the value.

Until steps 2 and 3 are done, the site builds from the default content in this repo. Never commit the key file.

## Run it locally

```bash
npm install
pip install -r scripts/requirements.txt
python scripts/portfolio.py --demo   # synthetic data for a preview; deploys recompute from real prices
python scripts/market.py --demo
npm run dev
```

## Good to know

- The repo and the site are public. Search engines are asked not to index it, but anyone with the address can read it. Team book data (sizes, P&L, live positions) and meeting notes stay out.
- If prices cannot be fetched, the last deployed data is reused and the footer says so.
- GitHub pauses scheduled runs in public repos after 60 days without a commit. If that happens, re-enable the workflow in the Actions tab.
