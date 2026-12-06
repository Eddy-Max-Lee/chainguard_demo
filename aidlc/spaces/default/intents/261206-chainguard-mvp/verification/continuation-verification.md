# Threads-to-website continuation verification

Verified on 2026-12-06 UTC.

- `python -m pytest -q`: 62 passed. Includes durable snapshot expiry, hashed identifiers, shared-file creation, pre-publication case creation, bot deduplication, case import without reanalysis, invalid and expired IDs, session isolation, reopening without chat reset, full model context, and contextual fallback.
- `python -m ruff check sentinel tests`: passed.
- `node --check public_site/app.js` and `git diff --check`: passed.
- Full public Playwright suite: six passed against the HTTPS deployment. Includes original check/support flows, continuation import, expired link, clearing and mobile layout.
- Live case generated from the already verified public test post: original text and flagged wallet results restored; contextual chat returned known wallet risks. Both a model response and a correctly labeled non-AI fallback were observed. Reopening retained the visitor's messages; a fresh browser received only the public opening. Mobile had no horizontal overflow. The live case screenshot is in ignored local tooling storage, not Git.
- Both service identities were independently verified to read and write the separate shared store. Directory mode 2770, database 0660. Both systemd services active after deployment.
- Read-only independent code review: no important security or correctness issues found.

Published mentions were not replayed or automatically given duplicate replies. The earlier demonstration mention received a separately generated continuation link for the user. Future replies create the case before publishing the link.

Privacy: no original text, address, or conversation in URLs; fragment carries a random case identifier. Import uses same-origin POST with request guards and per-IP limits. Snapshots expire after seven days and are not a live lookup; private website chat stays in the visitor's one-hour session and never enters the shared snapshot. Case snapshot data is accessible to anyone holding that case link.
