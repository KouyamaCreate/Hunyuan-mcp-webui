# Legacy schema compatibility

The existing `schemas/job_request.schema.json` and
`schemas/job_result.schema.json` files describe the pre-MCP
`texture-worker/v1` contract and are intentionally kept during migration.
`texture_worker.contract.migrate_legacy_request()` adapts legacy requests to
canonical MCP v1. New results are emitted only in canonical v1 format.
