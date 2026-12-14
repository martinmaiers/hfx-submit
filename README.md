# HFX Submit

HFX Submit is an open-source, SIP-operated web application and API that guides researchers and AI
agents through preparing, validating, archiving and publishing immunogenetic frequency datasets
in the [HFX](https://github.com/societyforimmunepolymorphism/hfx) format.

Status: foundation phase. See the planning project:
<https://github.com/orgs/societyforimmunepolymorphism/projects/1>

## Ecosystem

- **HFX** defines the data exchange standard.
- **HFX-tools** implements validation, QC and Zenodo publication. HFX Submit calls it and does not reimplement it.
- **HFX Submit** (this repository) orchestrates the submission workflow.
- **PHYCUS** provides public dataset discovery.
- **Zenodo** provides permanent storage and DOIs.
- **SIP** provides governance and curation.

## Scope limits

HFX Submit does not permanently store large frequency datasets and does not accept
individual-level genetic data.

## Development

Requires [uv](https://docs.astral.sh/uv/) and, for production-like runs, PostgreSQL.

```bash
make install
cp .env.example .env     # then export the variables, or use your shell tooling
make check               # ruff + pytest
```

Tests use SQLite unless `DATABASE_URL` points to PostgreSQL. CI runs against PostgreSQL 16.

Contribution workflow and project conventions are in `.kiro/steering/`.

## License

Apache-2.0. See `LICENSE`.
