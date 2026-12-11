# CoinRadar public path

Production entry: `https://panoviz.xyz/coinradar/`.

`/coinradar` and the literal `/coinradar.` entry redirect to `/coinradar/` with query arguments preserved. The browser also retains URL fragments. `/coinradar/` serves the application directly; it does not redirect to `/chainguard/`.

The existing TLS server includes both files:

```nginx
include /etc/nginx/snippets/chainguard-locations.conf;
include /etc/nginx/snippets/coinradar-locations.conf;
```

Install `coinradar-locations.conf` as the second include and install the updated `chainguard-limits.conf` in `/etc/nginx/conf.d/`. The rate-limit map covers both prefixes with the same client-IP key. Keep the original Chainguard locations as they are.

Both prefixes use the existing public application on loopback port 8766. The new prefix rewrites Cookie Path `/chainguard/` to `/coinradar/`, preserving Secure, HttpOnly and SameSite. Each path has its own browser session; they share the backend and databases. This configuration does not broaden cookies to the apex site.

No backend or Threads worker restart is needed. No domain-wide redirect, DNS update, TLS change, OAuth-setting change or Threads reply-link change is involved. The original `/chainguard/`, homepage and existing callback paths are retained.

Regression check (requires Nginx):

```bash
.venv/bin/python -m pytest tests/test_coinradar_routes.py -q --basetemp=.tools/coinradar-route-tests
```

The test runs an isolated FastAPI application and isolated Nginx instance; it never uses the production database or provider credentials. Its temporary HTTP proxy supplies Secure cookies explicitly. Production verification additionally exercises actual HTTPS cookie handling in a real browser.

The installation script, pre-deployment configuration backups, endpoint hashes, process IDs and verification evidence are recorded under `aidlc/spaces/default/intents/261206-chainguard-mvp/releases/20261210-coinradar-path/`. The script validates Nginx and restores the previous configuration if deployment checks fail.
