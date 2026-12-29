# Smart Deals Monitor - Step 1

## Architecture
Official sources -> retailer-specific adapters (NOT YET IMPLEMENTED) -> verification -> `config/verified_offers.json` -> Python `collector/build.py` -> `site/data/offers.json` -> GitHub Pages -> browser JavaScript/offline cache.

### Delivered
- `site/index.html`: family dashboard with location onboarding, offline rule-based assistant and remote JSON refresh.
- `collector/build.py`: validates curated offers and publishes JSON, rejecting malformed rows/duplicates, dropping expired offers.
- `.github/workflows/daily.yml`: daily 06:17 UTC build and Pages deployment (not yet automatic retailer retrieval).
- `site/sw.js`: offline cache of previously visited pages and data.

### Not yet implemented
- Retailer PDF/image scraping and OCR. No unverified prices are invented.
- Automatic geolocation/store matching: `area` is available but location filtering requires mapping of stores/regions.
- Family profile synchronization across devices. Profiles stay on each device.

## Test locally
`python collector/build.py`
`python -m http.server 8000 --directory site`
Visit http://localhost:8000 (the first load needs a connection). Do not use `file://` for remote JSON loading or service worker.

## Add a verified offer
Edit `config/verified_offers.json` as a JSON array:
```
[{"store":"Loja de exemplo","product":"Produto de exemplo","price":1.29,"unit":"unidade","expires":"2027-01-31","source_url":"https://example.org/verified-source","observed_at":"2026-12-29","area":"PT"}]
```
This is schema illustration only, not a real offer. The `source_url` must be the real official flyer link when publishing.

## Publish
1. Create a public GitHub repository and upload this folder, including `.github`.
2. In Settings > Pages choose Source: GitHub Actions.
3. Run the `Smart Deals - Validate and Publish` workflow manually, then visit the Pages URL.
4. Schedule is best effort; check Actions history for failures. Do not publish private family data to a public repository.

## Privacy / data integrity
Only public flyer offers belong in `config` and `site/data`. No addresses, names, receipts, loyalty credentials or precise locations. App stores family preferences locally. JSON should contain observed date, validity and official source URL. Failed validation prevents deployment rather than publishing bad data.

Visual in this file was generated with Microsoft Copilot. (Architecture visual is supplied separately in the conversation.)
