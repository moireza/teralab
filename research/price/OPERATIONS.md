# Daily release operations

Run the Norway Power Observatory publisher daily at **19.15 Europe/Oslo**. The incumbent experiment keeps its original training period and four model specifications. Outcomes are optional per attempt and only accepted from the complete licensed NO2 clearing curve. Weather and imbalance jobs are isolated from price failures.

The primary entry point is `python3 scripts/update_forecasts.py --model-python <python-with-pinned-price-runtime> --audit-origin scheduled`. The script runs independent provider jobs and keeps any successful writes if another stage fails. A partial run returns status 1, but its compiled pages and public run receipt should still be deployed if the build verifies. An evening run issues the delivery date two dates ahead, before its next-day auction. If the writer runs again before noon the following morning, it only retries the same eligible release. The CLI rejects backdated releases and duplicate execution preserves the original bytes. Each outcome carries the exact forecast hash.

## Deployment through Sites

1. Open the current public Site’s own checkout from its linked Git source using the standard Site workflow and a fresh native source credential. Pull the most recent committed revision. Use the pinned price environment listed in `PRICE-RESEARCH.md`, reusing compatible cached installs when available. Install the separate challenger requirements from `research/challenger/requirements.txt`. For routine work, use a legally authorized weather API configured with `WEATHER_API_BASE` if required by the provider.
2. Run the daily command. Validate generated HTML, every data path and data integrity with `python3 scripts/verify_site.py`. Rebuild the downloadable source and public Git mirror using `python3 scripts/package_release.py`. The prior bundle is the parent of the new public release, preserving the publication history.
3. Package and push via the Site source workflow, save the version and deploy to the current public audience. Confirm the deployment succeeded and independently read `/data/live-scorecard.json` from the production URL. Check its most recent run timestamp and that the issued forecast and its SHA-256 match the published file. If validation fails, preserve the last successful publication and report the blocker. Keep provider credentials out of build output and reports.
4. If an input is delayed, retry once while the auction gate remains open when the runner supports it. Otherwise keep the partial receipt. Never reconstruct a missed issue retroactively or swap a forecast after release.

The standalone GitHub Actions workflow also updates a repository when an operator enables it. It does not publish to the Sites deployment unless the linked Site task performs its own release. Use a compatible commercial endpoint or self-hosted weather archive for commercial traffic, under the provider’s terms.

## Leaderboard and market comparison

The rolling leaderboard compares each model on the same 90-calendar-day window of scored forward deliveries. Accuracy is measured in EUR/MWh. A win requires lower absolute error than the previous cleared delivery-day mean frozen with the forecast. Losses and ties stay visible and ties count in the win-rate denominator. A featured model requires 30 matched settled delivery days and is ranked by MAE. This descriptive ranking is distinct from a hypothesis about executable futures mispricing. An actual comparison against a market quote requires a timestamped bid and ask, the same instrument and delivery profile, and documented execution assumptions.
