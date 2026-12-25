# Running the tests fast

## On the host

```sh
export PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables
PY=/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python
$PY -m pytest -q -p no:cacheprovider -n 4 --dist loadfile <files>                 # day to day
$PY -m pytest -q -p no:cacheprovider -n 4 --dist loadfile --cold-builds <files>   # the final run of a task
```

- **`-n 4`**: four worker processes (pytest-xdist, in the `dev` extra of pyproject.toml). The Mac has 16 cores and
  up to nine lanes test on it at once: use 3-4 each then, 6 only when the machine is otherwise quiet.
- **`--dist loadfile`**: every file runs whole on one worker, so its module fixtures (sized designs, kits) are built
  once and the round-pod files keep their module-wide switch. Do not use the default `--dist load`.
- Test ids with spaces or brackets go in a file, one per line, passed as `@ids.txt`.
- The slowest file bounds a run: `tests/test_pod_switch.py` closes g1 and g1_vtail on their kits (about 30 min cold).

## The closure cache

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
- **Off:** `ISR_FORGE_TEST_BUILD_CACHE=0`.
- **Cold:** `--cold-builds` closes everything afresh and stores the results. Make the last run of every task cold.
- Any edit under `src/` or `data/` makes every stored closure miss. A closure takes about 17 KB, a full suite's about
  0.7 MB per version of the code; clear the folder when it grows (`rm -rf .cache/test-builds`). A crashed write's
  `.tmp` files are removed after an hour.
- Under `-n` it saves little yet: a worker that reads its first closure has not loaded the kit code a later fixture
  imports, and the guard then keeps the cache off for that worker (`closed live under a patch`). Serial runs gain
  (580 s to 143 s on two closure files). Importing `src.tools` whole at collection would cure it; left out, unverified.
- Kits and sizings are not stored: within a run each file builds them once, and a kit holds CAD solids.

## In Docker

The image gets pytest-xdist when it is next built (the `dev` extra lists it). Until then, install it at the start of
the run, as the plan's `DOCKER` command installs fastapi and httpx:

```sh
docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c \
  'pip install -q --root-user-action=ignore "pytest-xdist>=3.6" "fastapi>=0.115" "httpx>=0.27" && \
   runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider -n 4 --dist loadfile <files>'
```

## UI tests on a busy machine

`tests/test_ui.py`, `tests/test_ui_requirements.py` and `tests/test_fabrication_ui.py` give Streamlit's `AppTest`
fixed limits (60-600 s) for whole design runs, and a loaded machine can pass them. Those limits are hang guards, not
speed requirements. Run those files in a pass of their own, without `-n`, when other lanes are testing.
