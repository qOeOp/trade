# The replay image: only what a replay executes. Research identifies runs by its digest, so CI rebuilds it only
# when one of these inputs changes (.github/workflows/runtime-image.yml) and a Paper or Live change leaves it alone.
FROM ghcr.io/astral-sh/uv:0.12.1@sha256:cf4eedcaa81655197f625739489effcbe71b61ceb1506f332c3facae5deceded AS uv
# pyproject.toml and uv.lock with the project's own version set to 0: a release changes only that version, so the
# dependency layer installed from these stays the same image layer across releases (issue 5176).
FROM python:3.14-slim@sha256:f85c5697265c178cc6887276c55fe16cf3d14ca35c3df6a5eab3b360534a55d2 AS lock
WORKDIR /lock
COPY pyproject.toml uv.lock ./
RUN python3 -c 'import tomllib; v = tomllib.load(open("pyproject.toml", "rb"))["project"]["version"]; edits = {"pyproject.toml": "\nversion = \"%s\"\n", "uv.lock": "\nversion = \"%s\"\nsource = { editable = \".\" }\n"}; texts = {name: open(name).read() for name in edits}; assert all(texts[name].count(edit % v) == 1 for name, edit in edits.items()), v; [open(name, "w").write(texts[name].replace(edit % v, edit % 0)) for name, edit in edits.items()]'
FROM python:3.14-slim@sha256:f85c5697265c178cc6887276c55fe16cf3d14ca35c3df6a5eab3b360534a55d2

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/trade
COPY --from=lock /lock/pyproject.toml /lock/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache --no-install-project
COPY pyproject.toml uv.lock ./
# The replay closure: the import closure of engine.run, engine.audit and engine.compare (engine/config.py
# RUNTIME_SOURCE_PATHS and AUDIT_PATH; tests/runtime/test_replay_closure.py keeps the lists equal).
COPY engine/__init__.py engine/audit.py engine/audit_prices.py engine/compare.py engine/config.py engine/fill.py engine/flow.py engine/held.py engine/history.py engine/index_klines.py engine/load.py engine/native_csv.py engine/order_rules.py engine/protection.py engine/recovery.py engine/report.py engine/run.py engine/settle_at.py engine/source_check.py engine/strategy.py engine/tracks.py engine/warmup.py ./engine/
# The image carries only the runtime package; this path entry makes it importable from any
# directory or script, as the host's editable project install does.
RUN echo /opt/trade > "$(/opt/trade/.venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')/trade-runtime.pth"
ENV PATH="/opt/trade/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONHASHSEED=0
LABEL org.opencontainers.image.title="Trade native replay runtime" trade.runtime.contract="replay-contract@v8"
CMD ["python", "-m", "engine.run", "--help"]
