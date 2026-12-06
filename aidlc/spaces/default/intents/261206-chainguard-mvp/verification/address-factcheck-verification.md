# Address discovery and fact-check synthesis verification

Verified 2026-12-06 UTC.

- Python suite: 92 passed. Includes Chinese adjacency, uppercase hex prefix, explorer paths,
  deduplication, six addresses independent of lookup cap, TRON/BTC checksums, BIP350 valid and
  invalid vectors, case-sensitive Base58, Solana candidates, crosschain case opening, no wrong-
  chain provider call, all-address retention, final summary, fact schema/access errors, shared
  cooldown and missing/malformed/low-confidence evidence behavior.
- Public Playwright suite: eight passed against HTTPS. New test uses mocked completed fact
  evidence to verify provider verdict, source link, non-probability score label, unsupported
  address and final synthesis. This is UI-contract verification, not a live vTaiwan success.
- Live GoPlus test: recognized four formats in a synthetic public-demo text, queried one EVM
  address successfully, retained three unsupported-chain records, and generated a 354-character
  Threads reply containing the final summary. No live public reply was manually posted.
- Legitimate official access tests: health200, unpaid official API402, demo403 with actual
  Origin https://panoviz.xyz. Production FactChecker remains disabled pending authorization.
- Authorized upstream request: https://github.com/g0v/fact-check-api/issues/46 . Open with no
  replies at verification time. Payment/signatures were not supplied and Origin was not spoofed.
- Independent review found malformed fact evidence metadata could be accepted. Regression
  tests reproduced the issue; strict boolean validation and low-confidence normalization fixed
  it. Reviewer rechecked parser, BTC validation, crosschain handoff, synthesis and UI with no
  further important findings.
- Lint, JS syntax and diff whitespace checks pass. Both production services active.

Remaining external dependency: official access authorization. This deployment provides address
handling and synthesis now; it does not claim completed external fact-checks while access is
unavailable. Supported text-format discovery does not guarantee all possible chain formats,
OCR of images, truncated addresses, account ownership or transfer safety.
