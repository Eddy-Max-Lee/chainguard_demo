# Threads public follow-up conversation

Problem: each mention currently analyzes only root_post and discards the latest user question.

Design: persist author, question and immediate replied-to reference on mention jobs. Use published
jobs for the same root and author within seven days as bounded public history. Reuse a live case
snapshot for follow-ups; analyze the original plus additions when new addresses/URLs or an explicit
refresh request appears. First-time direct questions also go through the support chat after initial
analysis. Distinguish analysis requests, legal questions and emotional support. Do not assume legal
jurisdiction in Threads; ask when unknown. Store only public turns in follow-up handoffs and import
them separately from private website messages. Repeated imports keep private session continuity.

Implementation: failing tests first; migrate job columns safely, preserve publication dedup and
uncertain-state protections; order mentions by source timestamp and defer later same-conversation
jobs until earlier pending work publishes. Include a context-specific continuation link and keep
Threads replies within 500 characters. No replay of historical published mentions.

Verify: focused and complete Python tests, lint, live read-only API checks and production dry-run
response generation with no new public message; website import and privacy regression checks.
Review the diff and deploy worker/public service; push code without secrets or runtime data.
