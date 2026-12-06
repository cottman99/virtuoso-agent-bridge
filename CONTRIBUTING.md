# Contributing to Virtuoso Agent Bridge

Thank you for your interest in contributing to `virtuoso-agent-bridge`!

## Development Setup

```bash
git clone https://github.com/cottman99/virtuoso-agent-bridge.git
cd virtuoso-agent-bridge
python -m pip install -e ".[dev]"
```

## Code Quality & Boundaries

- **Zero third-party runtime dependencies**: Keep `pyproject.toml` `dependencies` limited strictly to `eda-bridge-runtime` (stdlib only for all runtime code and UDS sidecar scripts).
- **Python 3.9+ compatibility for sidecars**: `src/virtuoso_agent_bridge/skill_assets/*.py`, `src/virtuoso_agent_bridge/transport/unix_socket.py`, and `src/virtuoso_agent_bridge/clipboard.py` must run cleanly under system `/usr/bin/python3` (Python 3.9+) with `-I`.
- **Non-destructive SKILL hooks**: Never replace vendor popup menus destructively (`schRegisterPopUpMenu`), never overwrite user Maestro callbacks silently, and never auto-call `dbSave` inside `eda.live_patch`.
- **No private data**: Never commit internal hostnames, IP addresses, usernames, PDK names, or proprietary Cadence documentation excerpts.

## Checks Before Opening a PR

```bash
ruff check src tests
ruff format --check src tests
pytest
```
