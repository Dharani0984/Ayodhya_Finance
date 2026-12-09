# Policy master service boundary

Phase 1 policy routes live in the gateway-compatible API and own the LOS `policy_master` table. Draft changes create new versions; only a separate approver can activate a version. Effective policy reads include approved rows whose effective dates cover the requested date. See the root README for endpoint details.
