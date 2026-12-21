# ducktrader-reel-lab
Free outlier finder for the DuckTrader niche (options, macro, Pokémon and sports cards), inspired by the
"find outliers, break down why, remake in your style" method.

- `watchlist.txt` : YouTube channel ids to watch (edit to add or remove)
- `python3 scripts/outliers.py discover` : search niche keywords, list candidate channels (`data/candidates.json`)
- `python3 scripts/outliers.py report` : outlier report in `reports/latest.md`
- Outlier multiple = views / channel median (latest ~15 uploads, from the public RSS feed). Bar: 5x, 25k views, 14 days.
- Data saved daily in `data/history/` and reused. Runs daily on GitHub Actions at 06:30 SGT.
- Nothing is posted from here. Picks go to Tan for approval first.

Limits: RSS only gives each channel's latest ~15 videos, so very high-volume channels are judged on a short window.
