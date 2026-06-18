# Contributing to cocoagent

## Local setup

We use **uv** (preferred) for env + dependency management, with **pip** as a fallback.

### uv path (recommended)

```bash
# 1. Clone
git clone https://github.com/Jeremy-Demlow/cocoagent.git
cd cocoagent

# 2. Create venv + install deps
uv venv --python 3.11
source .venv/bin/activate
uv pip install -e .
uv pip install "nbdev>=3" jupyterlab pre-commit ipykernel

# 3. Register Jupyter kernel for this project
python -m ipykernel install --user \
    --name "cocoagent" \
    --display-name "cocoagent (3.11)"

# 4. Install nbdev hooks (clean notebooks on commit, fix merge conflicts)
nbdev-install-hooks

# 5. Install pre-commit (nbdev-clean + secret scanning)
pre-commit install
```

### pip fallback (if uv is not available)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .
pip install "nbdev>=3" jupyterlab pre-commit ipykernel
python -m ipykernel install --user --name "cocoagent" --display-name "cocoagent (3.11)"
nbdev-install-hooks
pre-commit install
```

## Using the kernel

In JupyterLab, select **Kernel → Change Kernel → `cocoagent (3.11)`**.
This ensures notebooks run inside the project's `.venv/`.

## Daily workflow

1. Edit a notebook in JupyterLab.
2. Run `nbdev-prepare` (export + test + clean + readme).
3. `git add -A && git commit -m "..."`.
4. `git push`.

## Adding a new module

1. Create `NN_modulename.ipynb` (next two-digit prefix).
2. First code cell: `#| default_exp modulename`.
3. Mark exported cells with `#| export`.
4. Add tests with `fastcore.test`.
5. Run `nbdev-export`.

## Running tests

```
nbdev-test                  # parallel
nbdev-test --n_workers 0    # serial (use on Python 3.13)
```

## Previewing docs

```
nbdev-preview               # http://localhost:3000
```

## Releasing

```
nbdev-bump-version
nbdev-pypi
nbdev-release-gh
```

## Code of conduct

Be kind. Assume good intent. Default to clarity.

See [`AGENTS.md`](AGENTS.md) for the full project rules — they apply to humans
and AI agents alike.
