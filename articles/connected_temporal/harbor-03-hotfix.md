# HarborSync 1.4.1 stable: shipped idempotent ERR-401 handling

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-07-05T11:00:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Stable hotfix publication

HarborSync stable 1.4.1 was published at 2026-07-05T10:00:00+07:00. It adds a transfer-id idempotency guard to the ERR-401 retry path. This is the stable fix proposed, but not yet shipped, in the July 2 advisory concerning partially acknowledged uploads in stable 1.4.0.

Administrators on stable 1.4.0 should upgrade to stable 1.4.1. Until that upgrade is verified, the July 2 recommendation to disable ERR-401 automatic retries remains applicable. Installation of the patch, rather than the date of this notice alone, determines whether a particular deployment has the guard.

Stable 1.4.1 continues to use HARBOR_API_KEY and the stable token format. It does not adopt preview 2.0's credential configuration. The patch addresses duplicate uploads on a specific retry path; it does not guarantee that all transfer failures or authentication errors are eliminated.

The stable release and preview release records should be read by branch. A later preview announcement cannot be used as evidence that stable customers have lost their current configuration support.
