# Conditional image recognition implementation plan

Goal: use doubao-seed-2-0-mini-260428 only for validated images; keep text models unchanged. This implements the design accepted in the conversation.

- [x] Add failing tests for image-only provider invocation, safe failures, cache reuse, and Threads preview metadata.
- [x] Add an Agicto image reader reusing existing image validation and CDN download protections; disable thinking, bound output, cache extracted text only.
- [x] Connect uploaded images, Threads bot images, and public Threads preview images; expose accurate engine and preview limitations and update consent.
- [x] Run backend tests, frontend build and relevant browser checks; inspect all recent changes for secrets and errors.
- [ ] Commit the requested recent changes and push the current branch; verify the remote commit.
