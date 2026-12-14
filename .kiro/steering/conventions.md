---
inclusion: always
---

# Development conventions

- Follow `git-workflow.md` and `project-management.md`. Every PR closes or links an issue.
- Run `make check` before pushing. CI runs ruff, `manage.py check` and pytest on PostgreSQL.
- Write a test with each behavior change. State machine changes need a test for every allowed and
  forbidden transition.
- Significant decisions get an ADR in `docs/adr/` (next number, status Proposed until merged).
- Documentation is plain Markdown in `docs/`. Keep it short and specific.
- Commit messages: `type: summary` (feat, fix, docs, test, chore).
- Settings come from environment variables. Never commit `.env` or secrets.
- Do not provision AWS resources or register production OAuth applications without explicit SIP approval.
