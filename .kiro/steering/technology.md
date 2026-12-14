---
inclusion: always
---

# Technology choices

- Python 3.13 (supports >=3.12), managed with uv. Commit `uv.lock`.
- Django 5.2 LTS, Django REST Framework, HTMX through django-htmx. No JavaScript build step.
- PostgreSQL 16 in production and CI. SQLite is allowed for quick local runs only.
- Lint and format with ruff. Test with pytest and pytest-django.
- Integrations sit behind adapter interfaces in `integrations` so tests use fakes. Tests never
  call Zenodo, GitHub or ORCID.
- Prefer boring, small dependencies. A new dependency needs a reason in the PR.
- Deployment target: one AWS Lightsail instance. Do not add services such as Redis or Kubernetes
  without an ADR.
