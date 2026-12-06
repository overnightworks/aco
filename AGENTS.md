# aco

## Commands

- `uv sync --locked --group dev`: install the Python dependencies; run it before any Python command below.
- `PYTEST_XDIST_AUTO_NUM_WORKERS=4 uv run --locked pytest -n 4 <test paths or -k selection>`: run selected Python tests.
- `uv lock --check`, `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked pyright src tests scripts`, `uv run --locked vulture src scripts/vulture_whitelist.py --min-confidence 60`: the static checks of CI's `check` job.
- `pnpm --dir frontend install --frozen-lockfile`: install the frontend dependencies.
- `pnpm --dir frontend check`, `pnpm --dir frontend lint`, `pnpm --dir frontend knip`: the static checks of CI's `frontend` job; run the install first.
- `pnpm --dir frontend test <test paths>`: run selected frontend tests.
- `pnpm --dir frontend build`: build the board into `src/aco/board/static/`; run the install first.
- `quality check`: runs the gate's rules locally at the release `.github/workflows/ci.yml` pins; needs an installed quality that runs as the pinned release.
- `quality check --fix`: lowers or records the entries in `quality/baseline.toml`.

## Rules

- A change under `frontend/` commits the rebuilt `src/aco/board/static/` in the same change; CI's step "Assets fresh" fails on any difference.
- Only `quality check --fix` writes `quality/baseline.toml`, except a raise the operator ruled, which is a hand edit declared in `quality/config.toml`'s `[[gate.loosened]]`.
- In a worktree that uses the main checkout's shared virtualenv, run Python tests with `PYTHONPATH=src` from the worktree root: its editable install points at the main checkout.

## Owners

- overnightworks/marketplace owns the contract and the atelier skills and workflows that drive aco, the `aco` skill among them.
- overnightworks/quality owns the gate and its rules.
- A change wished for in either goes to that repository's board, not into aco.
- The operator grants aco's head the confirmation of aco's printed wording, because aco's readers are agents. Spec sections whose sentences a head decided, exact printed wordings included, open with `Decided by the head.`; sentences the operator ruled stay under `Ruled by the operator.`; reserved kinds (access, data risk, money, secrets, deletion, irreversible) stay his and get cards.

## Documents

- `README.md`: read to install aco and run one lane.
- `docs/VISION.md`: read when judging whether a change fits what aco is for.
- `docs/ARCHITECTURE.md`: read when a change moves a part, a boundary or a dependency direction.
- `docs/specs/`: read when changing what a command does, prints, refuses or returns; each file is named by its command or contract.
