# HarborSync stable advisory: repeated ERR-401 can duplicate uploads

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-07-02T14:30:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Advisory for stable 1.4.0

HarborSync maintainers confirmed at 2026-07-02T14:00:00+07:00 that stable 1.4.0 can duplicate an uploaded object when ERR-401 follows a partially acknowledged write. The three automatic retries described in the July 1 release note can repeat an operation that the destination has already accepted.

The temporary workaround is to disable automatic retries on ERR-401 and verify the destination before resubmitting the transfer. This workaround does not change the HARBOR_API_KEY variable or require migration to preview 2.0.

Maintainers have proposed an idempotency guard for stable 1.4.1. No stable 1.4.1 package has been published as of this advisory. A proposed fix must not be reported as shipped on July 2. The affected version identified by this notice is stable 1.4.0; the notice does not establish that every earlier 1.x release is affected.

The issue is an application retry defect. This advisory does not attribute it to Northstar Transit or to any outage in a different product sharing retry terminology.
