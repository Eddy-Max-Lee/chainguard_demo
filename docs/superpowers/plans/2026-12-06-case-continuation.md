# Threads case continuation

Goal: Continue a Threads risk check on the website without re-entering the post.

Design: Store an immutable snapshot of the original public post, analysis, wallet results,
retrieval timestamps and outstanding questions for seven days in a separate SQLite database.
Use a random 256-bit bearer case identifier in the URL fragment; store its hash in SQLite.
The website imports a snapshot into the visitor's private one-hour session through POST.
Reopening the same case retains that visitor's chat. Other visitors never receive private chat.
Public-case data and private-session retention must be described separately.
The original chain is unconfirmed even if the provider was queried on BNB Chain.
Threads plain text includes a context-specific CTA and the case URL. Preserve the 500-character limit.

Implementation and verification:
- [x] Add expiry, unguessable-ID and restart persistence tests, then implement handoff storage.
- [x] Test bot snapshot generation before publishing and durable case link storage; implement it.
- [x] Test case import, expired/invalid cases, chat context, and visitor isolation; implement API.
- [x] Restore original post, results, next steps and opening message in the website.
- [x] Test browser continuation, reopen, expired link and clear flows.
- [x] Configure a restricted shared directory for bot and public services; deploy and verify.
- [x] Run relevant regression checks, scan the diff and push the reviewed implementation.

No private conversations are stored in case snapshots. No snapshot listing endpoint.
Case URLs do not carry original text, wallet addresses, or chat messages.
No automatic duplicate public reply for an already published mention.

Verification: 62 Python tests, six public Playwright tests, real HTTPS case/chat/reload/isolation/mobile checks, lint and independent read-only review passed. See the intent verification record.
