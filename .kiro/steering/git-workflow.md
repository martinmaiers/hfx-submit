---
inclusion: always
---

# Git fork workflow

Source: the maintainer's fork method (`admin/HOWTO/README.git.fork.method.md`),
applied to the SIP repositories with `main` as the default branch.

- `origin` is the personal fork `martinmaiers/<repo>`. `upstream` is the
  canonical repository (see the repository map in `project-management.md`).
  For PHYCUS, `sip` is the SIP collaboration fork.
- Never push to `upstream`. Push feature branches to `origin` only.
- Keep local `main` in sync: `git checkout main && git pull upstream main &&
  git push origin main`.
- Work on a feature branch: `git checkout -b <issue>-<slug>`.
- Merge `upstream/main` into the branch before committing or opening the PR.
- Push with `git push origin <branch>`, then open the PR from the fork to the
  canonical repository.
- After the upstream merge, delete the remote and local feature branch.
- Do not rewrite shared history, and never force-push to `main`.
