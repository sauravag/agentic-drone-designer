# syntax=docker/dockerfile:1.7
# ISR-Forge headless toolchain: Python 3.11 + OpenVSP/VSPAERO + ArduPilot SITL + JSBSim.
# Every C++ dependency is built from source so the image works on amd64 and arm64 (Apple Silicon)
# and the OpenVSP Python bindings match the Python 3.11 interpreter.

ARG OPENVSP_TAG=OpenVSP_3.56.0
ARG ARDUPILOT_TAG=Plane-4.7.2
ARG JSBSIM_TAG=v1.3.3
# AVL (Athena Vortex Lattice, Drela and Youngren, MIT; GNU GPL v2 or later), pinned by version and by the SHA-256 of
# the source tarball as downloaded on 2026-12-28 (Last-Modified 3 Sep 2025).
ARG AVL_VERSION=3.52
ARG AVL_SHA256=0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b
# GPL v2 section 1: the licence's full text ships beside AVL (its tarball holds only a 941-byte notice). Taken from the
# base image's Ubuntu 22.04 `base-files` package (/usr/share/common-licenses/GPL-2, the FSF's text), pinned by SHA-256.
ARG GPL2_SHA256=8177f97513213526df2cf6184d8ff986c675afb514d4e68a404010521b880643

# ---------------------------------------------------------------- base ---
# The base pinned by digest (review 13p-b, M3): the multi-arch index of ubuntu:22.04 read 2026-12-29, whose arm64
# image's first layer (sha256:a087c017...) is the one isr-forge:lock-13p was built on. python3.11 comes from the
# deadsnakes PPA, which keeps only its newest build of each minor release, so its patch release cannot be pinned here
# (an apt pin would fail the build once the PPA moves); the lock and tests/test_pinned_environment.py pin the packages.
FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f AS base
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends software-properties-common ca-certificates gnupg \
 && add-apt-repository -y ppa:deadsnakes/ppa \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      python3.11 python3.11-dev python3.11-venv \
      git cmake build-essential pkg-config curl \
      libgl1-mesa-glx libglu1-mesa xvfb \
 && rm -rf /var/lib/apt/lists/*
RUN python3.11 -m venv /opt/venv
# UTF-8 locale: CMake's archive extractor fails on UTF-8 filenames in OpenVSP's bundled zips otherwise.
ENV PATH=/opt/venv/bin:$PATH \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
# Ubuntu 22.04 ships CMake 3.22; OpenVSP 3.56 needs >= 3.24. The PyPI wheel lands in the venv,
# which is first on PATH, so it shadows the apt cmake for every later stage.
# Every pip install is constrained by the lock of the image's own packages (requirements.lock; ruling 2026-12-28), so a
# rebuild cannot pick newer versions. pip, wheel and setuptools are the installer's own and stay unpinned.
COPY requirements.lock /etc/isr-forge/requirements.lock
ENV PIP_CONSTRAINT=/etc/isr-forge/requirements.lock
RUN pip install --no-cache-dir --upgrade pip wheel setuptools "cmake>=3.28,<4"

# ------------------------------------------------------ OpenVSP (source) ---
FROM base AS openvsp-build
ARG OPENVSP_TAG
ARG DEBIAN_FRONTEND=noninteractive
# FLTK is built from OpenVSP's bundled source: 3.56 links `fltk::gl`, which Ubuntu 22.04's FLTK 1.3
# does not export. The X11/GL headers below are what the bundled FLTK needs.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libxml2-dev libcpptest-dev libjpeg-dev libglm-dev libeigen3-dev libcminpack-dev libglew-dev \
      libx11-dev libxext-dev libxft-dev libxinerama-dev libxcursor-dev libxrender-dev libxfixes-dev \
      libgl1-mesa-dev libglu1-mesa-dev swig unzip \
 && rm -rf /var/lib/apt/lists/*
# NumPy must be importable at configure time or OpenVSP silently skips the Python API. The same pin as pyproject.toml
# (tests/test_pinned_environment.py), so the build cannot drift from it.
RUN pip install --no-cache-dir "numpy==2.4.6"
# Bundled static libs (FLTK etc.) get linked into the Python API's shared objects; on aarch64 that
# fails with R_AARCH64_ADR_PREL_PG_HI21 relocation errors unless they are position-independent.
ENV CFLAGS="-fPIC" CXXFLAGS="-fPIC"
RUN git clone --depth 1 --branch ${OPENVSP_TAG} https://github.com/OpenVSP/OpenVSP.git /src/OpenVSP
WORKDIR /build/libs
RUN cmake -DCMAKE_BUILD_TYPE=Release \
      -DVSP_USE_SYSTEM_CPPTEST=true -DVSP_USE_SYSTEM_LIBXML2=true -DVSP_USE_SYSTEM_FLTK=false \
      -DVSP_USE_SYSTEM_GLM=true -DVSP_USE_SYSTEM_GLEW=true -DVSP_USE_SYSTEM_CMINPACK=true \
      -DVSP_USE_SYSTEM_EIGEN=false -DVSP_USE_SYSTEM_LIBIGES=false -DVSP_USE_SYSTEM_EXPRPARSE=false \
      /src/OpenVSP/Libraries \
 && make -j"$(nproc)"
WORKDIR /build/vsp
RUN cmake -DCMAKE_BUILD_TYPE=Release -DVSP_LIBRARY_PATH=/build/libs \
      -DPYTHON_EXECUTABLE=/opt/venv/bin/python -DPython3_EXECUTABLE=/opt/venv/bin/python \
      /src/OpenVSP/src \
 && make -j"$(nproc)" \
 && make package \
 && mkdir -p /opt/openvsp \
 && unzip -q OpenVSP-*.zip -d /tmp/pkg \
 && cp -r /tmp/pkg/OpenVSP-*/* /opt/openvsp/

# ------------------------------------------------ ArduPilot SITL (source) ---
FROM base AS ardupilot-build
ARG ARDUPILOT_TAG
# ArduPilot's build tools: empy and future pinned here (not in the runtime, so not in the lock: review 13p-b, M3;
# future 1.0.0 is its last release), lxml, pexpect and pymavlink by the lock (PIP_CONSTRAINT).
RUN pip install --no-cache-dir "empy==3.3.4" "future==1.0.0" lxml pexpect pymavlink
RUN git clone --depth 1 --branch ${ARDUPILOT_TAG} --recurse-submodules --shallow-submodules \
      https://github.com/ArduPilot/ardupilot.git /src/ardupilot
WORKDIR /src/ardupilot
RUN ./waf configure --board sitl && ./waf plane

# ------------------------------------------------------- JSBSim (source) ---
FROM base AS jsbsim-build
ARG JSBSIM_TAG
RUN git clone --depth 1 --branch ${JSBSIM_TAG} https://github.com/JSBSim-Team/jsbsim.git /src/jsbsim
WORKDIR /build/jsbsim
RUN cmake -DCMAKE_BUILD_TYPE=Release -DBUILD_PYTHON_MODULE=OFF -DBUILD_DOCS=OFF /src/jsbsim \
 && make -j"$(nproc)" JSBSim

# ---------------------------------------------------------- AVL (source) ---
# Built from the unmodified source with plotting stubbed out (docker/avl/Xwin2_null.c replaces the plot library's X11
# back-end through the make variable WSRC; no X11 is needed). Make targets as AVL's README and the study's build.
FROM base AS avl-build
ARG AVL_VERSION
ARG AVL_SHA256
ARG GPL2_SHA256
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends gfortran && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN curl -fsSL -o avl.tgz "https://web.mit.edu/drela/Public/web/avl/avl${AVL_VERSION}.tgz" \
 && echo "${AVL_SHA256}  avl.tgz" | sha256sum -c - \
 && mkdir avl && tar xzf avl.tgz -C avl --strip-components=1
COPY docker/avl/Xwin2_null.c /src/xnull/Xwin2.c
RUN cd /src/avl/plotlib && cp config.make.gfortranDP config.make && make -f Makefile.all lib WSRC=/src/xnull INCDIR= \
 && cd /src/avl/eispack && make -f Makefile.gfortran \
 && cd /src/avl/bin && make -f Makefile.gfortranDP avl PLTLIB= \
 && mkdir -p /opt/avl/runs /opt/avl/source \
 && cp /src/avl/bin/avl /opt/avl/avl \
 && cp /src/avl/src/gpl.txt /opt/avl/AVL-GPL-NOTICE.txt \
 && echo "${GPL2_SHA256}  /usr/share/common-licenses/GPL-2" | sha256sum -c - \
 && cp /usr/share/common-licenses/GPL-2 /opt/avl/COPYING-GPL-2.txt \
 && cp /src/avl/plotlib/GPL-library /opt/avl/COPYING-PLOTLIB-LGPL.txt \
 && cp /src/avl/runs/plane.avl /src/avl/runs/plane.mass /src/avl/runs/plane.run /src/avl/runs/plane.eig /opt/avl/runs/ \
 && cp /src/avl.tgz "/opt/avl/source/avl${AVL_VERSION}.tgz" && cp /src/xnull/Xwin2.c /opt/avl/source/Xwin2_null.c

# --------------------------------------------------------------- runtime ---
# The new web UI's static files. Built on the machine's own architecture (the output is the same on any), and only the
# result is copied: the runtime image has no Node.
FROM --platform=$BUILDPLATFORM node:22.24.0-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS web-build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

FROM base AS runtime
ARG DEBIAN_FRONTEND=noninteractive
# Runtime (non -dev) counterparts of the libraries OpenVSP was compiled against.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libcminpack1 libxml2 libglew2.2 libjpeg8 libgomp1 libfontconfig1 \
      libx11-6 libxext6 libxft2 libxinerama1 libxcursor1 libxrender1 libxfixes3 libgl1 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=openvsp-build /opt/openvsp /opt/openvsp
COPY --from=ardupilot-build /src/ardupilot/build/sitl/bin/arduplane /usr/local/bin/arduplane
COPY --from=ardupilot-build /src/ardupilot/Tools/autotest /opt/ardupilot/Tools/autotest
COPY --from=jsbsim-build /build/jsbsim/src/JSBSim /usr/local/bin/JSBSim
ENV PATH=/opt/openvsp:$PATH \
    ARDUPILOT_HOME=/opt/ardupilot

# OpenVSP Python API (bindings compiled above against this exact interpreter). The local packages
# depend on each other by name, so they go in one pip call to resolve locally rather than from PyPI.
# CHARM / AvlPy / pyPMARC are unrelated solvers and are skipped.
RUN cd /opt/openvsp/python \
 && pip install --no-cache-dir ./vsp_airfoils ./utilities ./degen_geom ./openvsp_config ./openvsp

WORKDIR /app
COPY pyproject.toml ./
# Dependencies first, from pyproject.toml alone, with a persistent pip cache: editing src/ no longer
# invalidates this layer, and changing pyproject reuses already-downloaded wheels.
RUN --mount=type=cache,target=/root/.cache/pip \
    mkdir -p src && touch src/__init__.py \
 && pip install ".[physics,agent,dev,ui,report,api]" \
 && pip uninstall -y isr-forge && rm -rf src build ./*.egg-info
COPY src ./src
RUN pip install --no-cache-dir --no-deps . && rm -rf build ./*.egg-info
COPY tests ./tests
COPY data/airfoils ./data/airfoils
COPY data/prices ./data/prices
COPY .streamlit ./.streamlit
# Regenerate the catalog from source so the image never ships a stale or missing DB.
RUN python -m src.tools.database.seed_data

# Fail the build loudly if any native toolchain piece or shared library is missing.
RUN for bin in /opt/openvsp/vspaero /usr/local/bin/arduplane /usr/local/bin/JSBSim \
               $(find /opt/venv/lib -name '_vsp*.so'); do \
      if ldd "$bin" | grep "not found"; then echo "missing libs for $bin" && exit 1; fi; \
    done \
 && python -c "import openvsp, jsbsim, pymavlink, build123d, aerosandbox" \
 && command -v vspaero && command -v arduplane && command -v JSBSim

# Propeller CT/CP tables (spec 6.1): built once here so the first sizing run in a container starts warm. They live
# outside /app, so `docker run -v "$PWD":/app` and the compose volumes never shadow them, and the image's own source
# always matches its tables (a source mount with a different grid builds the missing ones on demand, in the
# container only).
ENV PROP_TABLE_CACHE_DIR=/opt/prop_tables
RUN python -m src.tools.propulsion.prop_tables --warm

# The new web UI's reference pictures (src/api/schema_payload.py).
COPY docs/images/references ./docs/images/references
# Outside /app, so mounting a checkout over /app does not hide it. src.api.server serves it at /.
COPY --from=web-build /web/dist /opt/isr-forge-web
ENV ISR_FORGE_WEB_DIR=/opt/isr-forge-web

# AVL: the binary, its licences, the source it was built from (the GPL's source offer) and its own `plane` sample, which
# the Docker test checks the build against. It needs only the Fortran runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgfortran5 && rm -rf /var/lib/apt/lists/*
COPY --from=avl-build /opt/avl /opt/avl
RUN ln -s /opt/avl/avl /usr/local/bin/avl \
 && if ldd /usr/local/bin/avl | grep "not found"; then echo "missing libs for avl" && exit 1; fi
ENV ISR_FORGE_AVL_SAMPLE_DIR=/opt/avl/runs

# One BLAS thread a process (Task 13r). The image's OpenBLAS starts a thread per host CPU whatever the container's CPU
# limit, and on the small solves of AeroSandbox's vortex lattice they wait on each other: a 4 x 4 lattice took
# 0.23-0.38 s here (1.0-1.1 s with --cpus 3) against 0.02 s with one thread, the same as on the Mac (12 x 12: 1.8-8 s
# against 0.6-0.8 s). The app's parallel work is its process pool (`src/tools/parallel.py`), not BLAS threads.
ENV OPENBLAS_NUM_THREADS=1

RUN useradd --create-home --uid 1000 forge && chown -R forge:forge /app "$PROP_TABLE_CACHE_DIR"
USER forge

# OpenVSP/VSPAERO run headless through the Python API, so no X server is needed. (xvfb-run is
# still installed for GUI tooling, but wrapping pytest in it hangs after the run completes.)
CMD ["pytest", "-q", "-p", "no:cacheprovider"]
