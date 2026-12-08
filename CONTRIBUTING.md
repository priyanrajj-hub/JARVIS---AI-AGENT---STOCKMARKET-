# Contributing to J.A.R.V.I.S. AI Stock Market Terminal

Thanks for contributing! Please keep the codebase clean, honest about model limitations, and secure by default.

## Local Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
cd frontend && npm ci && npm run build && cd ..
```

## Pre-Commit & CI Quality Gates

Install pre-commit hooks:
```bash
pip install pre-commit
pre-commit install
```

Before opening a Pull Request, verify all local checks pass:
```bash
ruff check backend/ tests/
mypy backend/
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -p pytest_cov -v --cov=backend --cov-fail-under=70 tests/
cd frontend && npm run lint && npm run build
```

## Guidelines
- Never commit `.env`, `.db` files, or API/broker credentials (use `.env.example` placeholders only).
- Any new prediction/trading signal must report out-of-sample metrics and transaction costs cleanly without overstated marketing labels.
- Keep route handlers thin (`backend/routers/`), shared business logic in `backend/services.py`, and schemas strictly validated with Pydantic.
