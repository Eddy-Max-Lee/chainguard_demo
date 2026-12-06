# Address discovery, external fact checking, and final synthesis

Keep the crypto/GoPlus flow. Replace EVM-only regex with shared text extraction for EVM,
TRON, Bitcoin and Solana-compatible candidates; recognize common extended hex/bech32 forms
as candidates without claiming network identity or wallet ownership. Chinese adjacency,
uppercase hex prefix, explorer URLs, duplicates, malformed candidates and >2 addresses must
not disappear. Detect every supported-format address; limit only live provider requests and
represent not-checked/unsupported/invalid candidates explicitly. Unknown formats cannot be
guaranteed discoverable and must not be described as universally supported.

Use check.vtaiwan.tw only through legitimate access. Experiments: health200, paid402,
demo403 with actual Origin https://panoviz.xyz. User selected an allowlist/formal integration
request. Official request submitted as g0v/fact-check-api#46. No payments or origin spoofing.
Build a bounded adapter for the allowed demo path with real Origin, cooldown respecting
60s minimum, timeouts, schema validation, evidence/source preservation and explicit failure
states. Keep requests disabled until integration is authorized/configured. A one-shot test
uses the official paid endpoint without payment when requested, and fails closed on402.

A final deterministic synthesis follows independent wallet, link, text and fact-check steps.
Unverified/unsupported is not safe, no evidence is not proof of truth, scores are not truth
probabilities, and fact checking does not prove wallet ownership or legality. Show sources,
uncertainty and final summary in the website and Threads; carry them into follow-up cases.

Verify failing tests before fixes, complete regression suite, mock provider states, legitimate
live access probe, browser display and chat/case continuity. Independent review then deploy,
scan secrets and push. Await external allowlist; report that unresolved dependency accurately.
