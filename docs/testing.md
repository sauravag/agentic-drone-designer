# Running the tests fast

## On the host

```sh
export PROP_TABLE_CACHE_DIR=<repo>/.cache/prop_tables
PY=<repo>/.venv/bin/python
$PY -m pytest -q -p no:cacheprovider -n 4 --dist loadfile <files>                 # day to day
```

- **`-n 4`**: four worker processes (pytest-xdist, in the `dev` extra of pyproject.toml). The Mac has 16 cores and
  up to nine lanes test on it at once: use 3-4 each then, 6 only when the machine is otherwise quiet.
- **`--dist loadfile`**: every file runs whole on one worker, so its module fixtures (sized designs, kits) are built
  once and the round-pod files keep their module-wide switch. Do not use the default `--dist load`.
- Test ids with spaces or brackets go in a file, one per line, passed as `@ids.txt`.
- The slowest file bounds a run: `tests/test_pod_switch.py` closes g1 on its kit (g1_vtail too until Task 13g retired it; about 30 min cold with both).

## The closure cache (off by default)

The cache is **off unless `ISR_FORGE_TEST_BUILD_CACHE=1`**: it showed no gain on the files measured (table below), because
nearly every closure in them runs under a test's patch and is closed live. The real speed-up is
`-n 3 --dist loadfile`, about 2x on the two heavy pairs (1,183 s to 552 s; 1,247 s to 570 s). With the opt-in
the notes below apply, and `--cold-builds` (close everything afresh, store the results) means something; without it
no digest is taken, no guard is installed and no summary line is printed.

| files (serial unless said) | cold | warm | warm `-n 3` |
|---|---|---|---|
| test_payload_mount + test_drag_correction_agent | 1,183 s | 1,279 s | 552 s |
| test_wing_gust_cases + test_tail_gust_cases | 1,247 s | 1,169 s | 570 s |
| test_flat_balance + test_wing_joint (never reach the closure) | 71 s | 72 s | 68 s |

`tests/build_cache.py` stores each as-built closure (`closure.size_as_built`, 100-1,200 s each) in
`.cache/test-builds/` (git-ignored; `ISR_FORGE_TEST_BUILD_CACHE_DIR` moves it) and reads it back while the code and
inputs are the same. Its key holds the content of every file under `src/` and `data/` and of `pyproject.toml`, the
Python and package versions, the closure's inputs (the catalogue by its rows), the app's environment variables and
its loggers' levels. It is neither read nor written while a test has patched anything in `src` (bar the round-pod
switch, which is in the key), nor after a test clears the closure cache in its own body. A run ends with
`closure cache: N read, N stored, N closed live under a patch`; a run that lost the cache says so apart, at the end
of that line (`OFF from the moment src/ or data/ changed: N closed live ...`) or instead of it (`OFF for this run (app code was
imported before the digest ...)`). `.DS_Store` and sqlite `-journal`/`-wal`/`-shm` files are not watched.

- **Editing src/ during a run is safe:** the digest is taken as conftest loads, before any app module, and taken again
  before every read and write; once it differs, that session reads and stores nothing more.
- **What the guard does not see:** a patch made when a test module is imported (the snapshot is taken at the end of
  collection, so it becomes the baseline); a change two levels down (an item inside a dict's value), inside an app
  module's own `*_CACHE` memo or an `lru_cache`, or in a module outside `src`, `os` and `tempfile`; an app object
  that is not a module global or class attribute. A search of tests/ (2026-12-25) finds none of these; keep it so.
- **On:** `ISR_FORGE_TEST_BUILD_CACHE=1` (any other value, or none: off).
- **Cold:** `--cold-builds` (with the cache on) closes everything afresh and stores the results.
- Any edit under `src/` or `data/` makes every stored closure miss. A closure takes about 17 KB, a full suite's about
  0.7 MB per version of the code; clear the folder when it grows (`rm -rf .cache/test-builds`). A crashed write's
  `.tmp` files are removed after an hour.
- **Measured (2026-12-25, serial, a fresh store, `--cold-builds` then a warm run, then warm under
  `-n 3 --dist loadfile`):** `tests/test_payload_mount.py` + `tests/test_drag_correction_agent.py`: cold 1,183 s (0 read,
  1 stored, 4 closed live under a patch), warm 1,279 s (1 read, 1 stored, 3 live), warm `-n 3` 552 s (2 read, 0 stored,
  3 live). `tests/test_wing_gust_cases.py` + `tests/test_tail_gust_cases.py`: cold 1,247 s, warm 1,169 s (1 read, 1 stored,
  5 live), `-n 3` 570 s. **The warm run does not beat the cold one on these files:** nearly every closure in them runs
  inside a test that patches the agent graph (`critic.evaluate_gates`, `nodes.build_aero_cad`, `nodes.size_as_built`;
  `test_drag_correction_agent.py`: 2 closures in `test_a_parasite_gap_is_booked...`, 1 in
  `test_a_correction_that_makes_sizing_diverge...`), and a closure under a patch is closed live by design. `tests/test_flat_balance.py`
  + `tests/test_wing_joint.py` never reach `size_as_built`: the cache does nothing there (no summary line), 67-72 s every way.
  What was `-n` time was parallelism (about 2x on 3 workers), not the cache.
- Before 2026-12-25 the cache barely ran at all: it tripped its own patch guard (`_logger_levels` called `getLogger` on
  parent names, re-parenting the app's loggers; the first write of a process created `tempfile._name_sequence`), so only
  the first closure of a process reached the disk. Fixed; the earlier "580 s to 143 s" figure and "saves little under
  `-n`" explanation are withdrawn. Under `-n` the controller prints one line summed over the workers.
- Kits and sizings are not stored: within a run each file builds them once, and a kit holds CAD solids.

## In Docker

The image gets pytest-xdist when it is next built (the `dev` extra lists it). Until then, install it at the start of
the run, as the plan's `DOCKER` command installs fastapi and httpx:

`--init` puts a small init process at PID 1 to reap orphaned processes. Without it pytest is PID 1, never reaps
the workers of a pool whose parent was killed, and `tests/test_worker_pool.py`'s orphan test sees their zombies
as alive.

```sh
docker run --rm --init --user root -v "$PWD":/app -w /app isr-forge:latest sh -c \
  'pip install -q --root-user-action=ignore "pytest-xdist>=3.6" "fastapi>=0.115" "httpx>=0.27" && \
   runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider -n 4 --dist loadfile <files>'
```

## UI tests on a busy machine

`tests/test_ui.py`, `tests/test_ui_requirements.py` and `tests/test_fabrication_ui.py` give Streamlit's `AppTest`
fixed limits (60-600 s) for whole design runs, and a loaded machine can pass them. Those limits are hang guards, not
speed requirements. Run those files in a pass of their own, without `-n`, when other lanes are testing.
