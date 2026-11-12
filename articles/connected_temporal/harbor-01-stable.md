# HarborSync 1.4.0 stable: resumable transfers and configuration

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-07-01T09:00:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Stable branch release

HarborSync version 1.4.0 became available on the stable 1.x branch at 2026-07-01T09:00:00+07:00. This release adds resumable file transfers. Stable clients authenticate with the HARBOR_API_KEY configuration variable. The server continues to accept the stable branch's existing token format.

Stable 1.4.0 retries a transfer after an HTTP 401 response up to three times. At release time this behavior is intended to recover from a transient token refresh. The release note contains no claim that every 401 error is transient and no evidence that a retry is safe after a partially acknowledged write.

The preview 2.0 development branch is a separate release line. Nothing in this stable release notice changes the preview authentication contract. There is no announcement here that HARBOR_API_KEY has been removed from supported stable clients.

Administrators should record the installed branch and version before interpreting later advisories. A statement about a preview build does not automatically amend the stable configuration interface.
