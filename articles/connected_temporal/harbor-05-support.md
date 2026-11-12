# HarborSync stable support clarification and end-of-support schedule

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-07-08T13:00:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Clarification after the preview announcement

Following questions about the July 4 HarborSync 2.0-rc1 credential-profile announcement, maintainers confirm that HARBOR_API_KEY remains supported on stable 1.x. The preview release did not remove that setting from stable 1.4.0 or the July 5 stable 1.4.1 hotfix.

Stable 1.x is scheduled to receive support through 2026-12-31T23:59:59+07:00. Ending support after that date does not mean the existing binaries automatically stop accepting API keys. No earlier removal date for the stable environment variable is announced here.

Customers remaining on stable should still install 1.4.1 to address the ERR-401 duplicate-upload defect. This support policy does not supersede that security and reliability recommendation. Preview users should use the configuration documented for their installed 2.0 candidate.

The branch distinction is essential: the July 4 preview note and this stable clarification describe different supported interfaces, not contradictory measurements of one installed build. This document does not establish the eventual general-availability date of version 2.0.
