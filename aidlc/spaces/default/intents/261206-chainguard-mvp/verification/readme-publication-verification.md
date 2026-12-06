# Professional README publication verification

Verified on 2026-12-06 UTC.

Documentation now includes a custom green/gold SVG banner, live entry links, recorded-test badges,
fictional-demo product screenshot, Threads initial-use and follow-up examples, API credential setup,
architecture and sequence diagrams, quickstart, deployment details, privacy and trust boundaries.
Historical test badges explicitly reference verification version 53e06d5; they do not claim live CI
or third-party certification. Earlier contradictory Threads implementation statements were removed.

Checks performed:
- GitHub authenticated Markdown API accepted README as GFM.
- Both Mermaid blocks parsed and rendered with Mermaid 11 in Chromium; banner and screenshot inspected.
- Local Markdown/HTML asset links exist; all six Shields badge image requests returned HTTP 200.
- Product image captured from the public website with its built-in fictional demo. No Threads post sent.
- Synthetic documentation receipt generated with a fresh temporary signing key; private key removed.
  Only the public key and signed synthetic report are published.
- `python -m scripts.verify_demo_receipt`: PASS.
- Changing amount, truncating events, or substituting the claimed public key: rejected.
- Malformed reports return FAIL without traceback. Verifier lint and diff whitespace checks passed.

This work does not publish credentials, runtime databases, private keys, or unrelated working-tree
feature changes. Existing application test counts are linked to their recorded verification rather
than rerun or reinterpreted as new documentation checks.
