# Public Threads conversation verification

Verified on 2026-12-06 UTC.

- Full Python suite: 76 passed. Tests cover root+author isolation, persisted history after restart,
  latest-question legal routing, short jurisdiction answers preserving the legal topic, payment-status routing, direct first-question routing, emotion mode, jurisdiction supplied
  by user turns only, new evidence refresh, source timestamp ordering, pending-reply sequencing,
  500-character footer preservation, image-only roots, and new evidence priority under limits.
- Public website Playwright suite: seven passed against HTTPS. New public-turn import test checks
  that the user's public follow-up and bot answer appear with Threads source labels. Existing
  private-session isolation, expiry, clearing, support, desktop and mobile checks pass.
- Lint, JS syntax, and diff whitespace checks passed.
- Actual authenticated Mentions API and copied databases were used for a no-publish dry-run of
  the existing “我可以告他嗎?” mention. Two prior public turns were located, the actual latest
  question received jurisdiction-aware legal guidance, the reply fit 500 characters, and the live
  job remained published. A read-only GraphClient explicitly rejected publication calls.
- Independent review identified two evidence-priority gaps; reproducing tests failed before fixes
  and passed afterwards. Reviewer rechecked both fixes plus public-turn privacy: no further
  important issues found.
- Both production services restarted successfully and the public HTTPS health endpoint returned OK.

Original published replies were not replayed. Future mentions use the conversation path. Public
case snapshots may include public Threads turns; private website chat never enters the snapshot
store or Threads history. API model messages are normalized to role/content; UI source labels are
not sent as unsupported provider message fields.
