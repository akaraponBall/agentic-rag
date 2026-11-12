# Northstar Transit: payment adapter 3.8.2 closes the retry defect

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-08-15T10:00:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Permanent follow-up to the August 3 outage

Payment adapter version 3.8.2 was deployed to Northstar Transit's Eastern Loop mobile ticketing production service at 2026-08-14T22:00:00+07:00. It adds an idempotency check before retrying a charge whose acknowledgement was delayed. The check uses the original purchase identifier, so a timeout does not create a second settlement instruction.

This deployment addresses the retry defect confirmed in the August 7 settlement audit of the August 3 incident. It is distinct from the emergency disabling of retries that restored purchases at 11:40 on August 3. Retry processing was re-enabled after the version 3.8.2 deployment passed its production checks.

The release notice does not revise the audit's 900-passenger impact total. It also does not report the final settlement status of the forty refunds still pending in that audit. A code deployment is not evidence that every customer reimbursement has completed.

The change is limited to the mobile payment adapter. It does not replace station card-reader hardware, modify train schedules or establish a remedy for a separate incident.
