# Security Policy

## Local-First Trust Model

`virtuoso-agent-bridge` is designed to operate strictly on the local Cadence Linux host (and over the user's own authenticated SSH tunnel when paired with `eda-bridge-runtime`):

- Unix Domain Sockets (`~/.virtuoso-agent/sessions/<pid>.sock`), session registries (`<pid>.json`), and persisted `eda.context-ref/v1` snapshots (`~/.virtuoso-agent/contexts/<id>.json`) are created with `0o600` permissions inside `0o700` directories.
- Incoming socket connections are verified with Linux `SO_PEERCRED` UID checks (matching process owner or root) plus per-session random bearer tokens.
- Private PDKs, OpenAccess libraries, netlists, and local Cadence SKILL Finder documentation never leave the EDA host.
- Non-destructive X11 dialog dismissal is disabled by default (`allow_dialog_dismiss = false`) and requires explicit opt-in.

## Reporting a Vulnerability

Please report security issues privately through GitHub Security Advisories at:
https://github.com/cottman99/virtuoso-agent-bridge/security/advisories/new
