# Jackpot discovery

1. Copy these files (including .github) to your repository's main branch.
2. Add Actions secrets BRAVE_API_KEY and APIFOOTBALL_KEY. Check that your plans cover current dates and 6 runs a day.
3. Run "Discover jackpots" from the Actions tab.
4. Turn on GitHub Pages. In index.html set DATA_URL to the raw.githubusercontent.com address of data/jackpots.json (bot commits may not rebuild Pages).
5. Deploy worker.js to Cloudflare. GITHUB_TOKEN: fine-grained, this repository only, Actions read and write. Use a long random SEARCH_KEY. Put the Worker address in WORKER_URL.

## Official feed
The default address is an unconfirmed guess. Open the SportPesa Kenya jackpot page, look in the browser's Network tab for the jackpot request, and set the Actions variable SPORTPESA_FEED. Check SportPesa's terms first.

## Manual or CSV entry
Add import/mega-2027-01-02.csv with the header in import/TEMPLATE.txt and 17 rows (13 for midweek), in coupon order. Kickoff format: 2027-01-02T17:00:00+03:00. This also backfills past editions.

## Predictions
Add predictor.py with predict(fixtures) returning one pick per fixture, such as "1" or "1X". Picks are saved once, only before the first kickoff, when all kickoff times are known.

## Predictions for any match
python predictor.py (next 8 days), python predictor.py "Arsenal" "Fulham" (one match), python predictor.py backtest. Tests: python test_app.py.
