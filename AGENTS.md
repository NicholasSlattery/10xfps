# 10xfps

To optimize a game, read and follow `skills/optimize-game/SKILL.md`. The CLI is `skills/optimize-game/scripts/fps.py`.

## Working on this repo
- Everything the skill needs stays inside `skills/optimize-game/`, so skill-only installs work. Standard library only.
- Tests: `python -m unittest discover tests`. Notes: `python skills/optimize-game/scripts/fps.py kb check`.
- Changed anything in `templates/`? `fps.py lab selftest` on a Windows desktop (about 5 minutes, small windows show up; `--only d3d11` while working on one part; `--only scene` presses keys, so hands off the PC). `templates/door/`, `replay12.cpp`, `door.py` or `search.py`? `fps.py lab selftest --only door` (about 5 minutes, not part of the full run). Never try new C code on a real game first.
- Notes state where a number comes from. Never write `evidence: measured` for something nobody measured with 3+ runs per side.
- New code that writes a file: it goes under `~/.10xfps`, and `storage.py` knows when it may be deleted.
- The rules on anti-cheat, vetting and undo are the product. Do not add a way around them.
