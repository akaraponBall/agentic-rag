# HarborSync 2.0-rc2 preview: profile cache rollback

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-07-12T12:00:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Preview candidate follow-up

HarborSync 2.0-rc2 was published at 2026-07-12T11:00:00+07:00. It rolls back the credential-profile cache introduced in 2.0-rc1 because profile refresh could retain an expired token. It does not roll back the HARBOR_CREDENTIAL_PROFILE configuration interface itself.

Preview administrators should install rc2 and continue to select a credential profile with HARBOR_CREDENTIAL_PROFILE. The rc1 profile-cache defect is not the stable 1.4.0 partially acknowledged upload defect described in the July 2 ERR-401 advisory. Similar authentication terminology does not make the two defects equivalent.

Stable 1.4.1 remains the recommended stable patch and continues using HARBOR_API_KEY. No stable binary was replaced or rolled back by this preview release. The July 8 stable support schedule is unchanged.

The rollback is limited to one implementation optimization in a preview branch. It must not be described as a cancellation of all credential-profile work, an extension of stable support, or evidence that the stable hotfix has been withdrawn.
