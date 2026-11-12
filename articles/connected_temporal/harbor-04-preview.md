# HarborSync 2.0-rc1 preview: credential profile proposal

Fictional source document created for local retrieval experiments. All organizations, products, people and events in this document are synthetic.

Published: 2026-07-04T15:00:00+07:00
Time zone: Asia/Bangkok (UTC+07:00).

## Preview branch only

HarborSync 2.0-rc1 became available for preview testing at 2026-07-04T15:00:00+07:00. Preview builds use HARBOR_CREDENTIAL_PROFILE instead of HARBOR_API_KEY. The new variable selects a named credential profile, separating deployment secrets from the client invocation.

This change applies to the 2.0 preview branch. Stable 1.4.0 continues to use HARBOR_API_KEY. The preview team is not issuing a stable deprecation notice and is not publishing stable 1.4.1 through this release channel.

The candidate is offered for evaluation, not a general production rollout. Its publication does not prove that a stable ERR-401 hotfix has shipped or that an organization has upgraded any deployment. Preview authentication changes and stable upload-retry fixes are separate changes with separate release histories.

An earlier preview design discussion considered accepting both variables, but that proposal was not implemented in 2.0-rc1. Administrators must distinguish a design option from the behavior of the published release candidate.
