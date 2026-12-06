# Third-Party Notices

This project incorporates and adapts clean-room Python domain logic and SKILL
helpers derived from open-source third-party software.

---

## Arcadia-1/virtuoso-bridge-lite

- **Repository**: <https://github.com/Arcadia-1/virtuoso-bridge-lite>
- **License**: MIT License

Copyright (c) 2025 Arcadia-1 contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

### Adapted Modules and Major Changes

The following modules in `src/virtuoso_agent_bridge/` adapt pure Python domain
logic, parsers, and SKILL operation builders from `Arcadia-1/virtuoso-bridge-lite`,
cleanly rewritten to use Python >= 3.10 standard library only (zero third-party
dependencies such as PyYAML, Pydantic, Markdownify, or legacy SSH/TCP bridges)
and integrated with `eda-bridge-runtime`:

- `skill/codec.py` & `skill/ops.py` (adapted from `virtuoso/skill_output.py`,
  `virtuoso/response.py`, `virtuoso/ops.py`; extended with modal-free
  `dbReopen("r")` / `dbRefreshCellView` revert and branch lifecycle helpers)
- `domains/schematic/` (`ops.py`, `reader.py`, `params.py`, `netlist.py`,
  `cdf_param_filters.json` — scrubbed to contain generic `analogLib`/`basic`
  libraries only, with local `run_owned_process` netlisting)
- `domains/layout/` (`ops.py`, `reader.py`, `xstream.py`, `streamout.py` —
  refactored to use local `run_owned_process` instead of remote SSH/Docker)
- `domains/symbol/` (`ops.py`, `reader.py`, `generator.py`)
- `domains/library/` (`management.py`, `category.py`)
- `domains/maestro/` (`ops.py`, `lifecycle.py`, `writer.py`, `waveform_viewer.py`,
  `snapshot_filter.json`, `reader/_parse_sdb.py`, `reader/_skill.py`,
  `reader/_parse_skill.py`, `reader/session.py`, `reader/bundle.py`,
  `reader/runs.py`, `reader/snapshot.py` — replaced YAML/Pydantic/SSH/X11 hacks
  with pure stdlib XML/JSON/Path helpers)
- `spectre/parsers.py` & `spectre/runner.py` (replaced Pydantic models with
  `dataclasses`, executing `spectre`/`ocean` cleanly via
  `eda_bridge_runtime.kernel.run_owned_process` with `os.killpg` tree cancellation)
- `docs_backend.py` (adapted from `skill_finder/` and `docs_search.py`,
  indexed via SQLite and converted with `eda_bridge_runtime.kernel.html_to_markdown`)
- `host/x11_dialogs.py` (adapted from `resources/x11_dismiss_dialog.py`,
  strictly refactored to Python 3 opt-in read/safe diagnostic checks disabled by
  default)
