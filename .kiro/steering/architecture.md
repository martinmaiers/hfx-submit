---
inclusion: always
---

# Architectural principles

Full detail: `docs/architecture.md`, `docs/state-machine.md`, `docs/adr/`.

1. Orchestrate, do not reimplement. Validation, QC and Zenodo logic belong to HFX-tools. If the
   function you need is missing, open an hfx-tools issue.
2. API first. UI, CLI and MCP use the same service layer. Put business logic in `services`
   modules, not in views or serializers.
3. Do not permanently store large frequency datasets. Reference or stream them.
4. Never accept individual-level genetic data.
5. Humans authorize licensing and publication. Agent tokens cannot complete the authorization
   transition. Enforce this in the service layer.
6. Every state change goes through the transition service and writes an audit event in the same
   transaction.
7. System steps are idempotent and resumable.
8. R1 reference data publication does not depend on HFX Submit.
