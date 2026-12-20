# The trade IDE service (the research graph is its first view): the product at the commit it was built from, Dolt, the built page and the chat service.
# The `service` target runs the compose project's other two product services, each with its own command: the
# Dolt service of the research ledger (`ledger service run`) and the paper daemon, which reaches Docker only
# through the project's restricted API proxy (docs/plans/paper-compose-deployment.zh.md,
# docs/plans/ledger-compose-service.zh.md). The `docker-api` target is that proxy, on its own.
# CI builds all three (.github/workflows/ide-image.yml); the context is the repository root with
# its shallow .git, since the product reads its own revision with `git rev-parse HEAD`.
ARG TARGETARCH

# One static binary and nothing else in the container that holds the engine's socket. Its tests run here.
FROM golang:1.27.3-alpine@sha256:fa3d596898d9f126af7c01d14ee7597bab3f39cccf392ef36b69fe77cd681f18 AS docker-api-build
WORKDIR /src
COPY deploy/docker-api/ ./
RUN go vet ./... && go test ./... && CGO_ENABLED=0 go build -trimpath -ldflags='-s -w' -o /docker-api .

FROM scratch AS docker-api
COPY --from=docker-api-build /docker-api /docker-api
EXPOSE 2375
LABEL org.opencontainers.image.title="Trade Docker API proxy"
ENTRYPOINT ["/docker-api"]

FROM scratch AS dolt-arm64
ADD --checksum=sha256:5498898fdb4b93ce69deb9e32fb9e0fbaceb734657e6013afc0e914ae9c10afe \
    https://github.com/dolthub/dolt/releases/download/v2.7.2/dolt-linux-arm64.tar.gz /dolt.tar.gz
FROM scratch AS dolt-amd64
ADD --checksum=sha256:72825a65d96bf0a0967ec408ad43bc21afc9b1c899b84cb84344a35f567fb11f \
    https://github.com/dolthub/dolt/releases/download/v2.7.2/dolt-linux-amd64.tar.gz /dolt.tar.gz
FROM dolt-${TARGETARCH} AS dolt-download

FROM node:24-slim@sha256:55fb5f5a527ea2c5c4a95f963e48ef90aa38c7b346054fdc8ee9957a2b55d205 AS web
WORKDIR /web
# The required ide-web check already ran tsc, the rules check and the web tests on this source.
COPY ide/web/ ./
RUN npm ci --no-audit --no-fund && npx vite build

# The chat service's production dependencies; it runs on the same Node, which strips types itself.
FROM node:24-slim@sha256:55fb5f5a527ea2c5c4a95f963e48ef90aa38c7b346054fdc8ee9957a2b55d205 AS agent
WORKDIR /agent
COPY ide/agent/package.json ide/agent/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund

FROM ghcr.io/astral-sh/uv:0.12.1@sha256:cf4eedcaa81655197f625739489effcbe71b61ceb1506f332c3facae5deceded AS uv
FROM docker:29.1.3-cli@sha256:4fa0ee1f3a7e4354c4ea34558b6d4ee32859baf4973d4c8ccc8e7fe3dd730c04 AS docker

# pyproject.toml and uv.lock with the project's own version set to 0: a release changes only that version, so the
# dependency layer installed from these stays the same image layer across releases (issue 5176).
FROM python:3.14-slim@sha256:f85c5697265c178cc6887276c55fe16cf3d14ca35c3df6a5eab3b360534a55d2 AS lock
WORKDIR /lock
COPY pyproject.toml uv.lock ./
RUN python3 -c 'import tomllib; v = tomllib.load(open("pyproject.toml", "rb"))["project"]["version"]; edits = {"pyproject.toml": "\nversion = \"%s\"\n", "uv.lock": "\nversion = \"%s\"\nsource = { editable = \".\" }\n"}; texts = {name: open(name).read() for name in edits}; assert all(texts[name].count(edit % v) == 1 for name, edit in edits.items()), v; [open(name, "w").write(texts[name].replace(edit % v, edit % 0)) for name, edit in edits.items()]'

# The product at this commit, with Dolt: what both targets share.
FROM python:3.14-slim@sha256:f85c5697265c178cc6887276c55fe16cf3d14ca35c3df6a5eab3b360534a55d2 AS product

ARG TARGETARCH
# ssh reaches the remote execution host's trade-exec account (shared/exec_ssh.py): the IDE and Paper send through it;
# libnss-wrapper names the service's TRADE_UID for it, which has no passwd entry here.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates procps openssh-client libnss-wrapper \
    && rm -rf /var/lib/apt/lists/*
# The archive is mounted, not copied: a copied one stays in the image as its own layer after the extraction.
RUN --mount=type=bind,from=dolt-download,source=/dolt.tar.gz,target=/tmp/dolt.tar.gz \
    tar -xzf /tmp/dolt.tar.gz -C /tmp && mv /tmp/dolt-linux-${TARGETARCH}/bin/dolt /usr/local/bin/dolt \
    && rm -rf /tmp/dolt-linux-${TARGETARCH} && dolt version | grep -q 'dolt version 2.7.2'

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/trade
COPY --from=lock /lock/pyproject.toml /lock/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache --no-install-project
# Each product command the services start is a new process, and none may write bytecode where it runs (the base
# image ships none): compile the interpreter's library and the environment once, here, before the product sources
# so a source change leaves this layer alone; the second compileall below compiles only what it finds uncompiled.
RUN python -m compileall -q -j 0 "$(python -c 'import sysconfig; print(sysconfig.get_paths()["stdlib"])')" /opt/trade/.venv
COPY . ./
RUN uv sync --frozen --no-dev --no-cache && git rev-parse HEAD
RUN python -m compileall -q -j 0 /opt/trade
# The services run as the host user, not the owner of /opt/trade: git reads the revision there only when it is
# a safe directory.
# TRADE_CODE: the code is this image, not a checkout (runtime/pairing.py): research runs on the paired runtime.
ENV PATH="/opt/trade/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_NO_SYNC=1 \
    GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0=/opt/trade TRADE_CODE=image

# The ledger service and the paper daemon; compose names each one's command, environment and the host paths
# at their own place. The Dolt data lives in a volume mounted at /var/lib/trade-dolt, and the service files ledger
# writes at every start (the readers', Paper's and mcp's) in volumes at /var/lib/trade-readers,
# /var/lib/trade-controllers and /var/lib/trade-researchers, which the service's user (the host user's uid, unknown
# here) must be able to fill: a named volume takes its first owner and mode from the directory here.
FROM product AS service
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
# The MCP service's own packages (pyproject.toml's mcp group): only this image carries them.
RUN uv sync --frozen --no-dev --group mcp --no-cache --compile-bytecode
RUN mkdir -p /var/lib/trade-dolt /var/lib/trade-readers /var/lib/trade-controllers /var/lib/trade-researchers \
    && chmod 1777 /var/lib/trade-dolt /var/lib/trade-readers /var/lib/trade-controllers /var/lib/trade-researchers
EXPOSE 8767 13330
LABEL org.opencontainers.image.title="Trade services"
# The replay runtime this build pairs with (docs/plans/product-distribution-20261208.zh.md section 7): a main build in
# CI writes the `trade-runtime@sha256:` reference .github/scripts/replay-pair.py decided before it; empty, as in every
# other build, means none, and no research may run from an image without one. Last, so it changes no other layer.
ARG TRADE_REPLAY_RUNTIME=
RUN mkdir -p /etc/trade && printf '%s' "$TRADE_REPLAY_RUNTIME" > /etc/trade/replay-runtime

# The entry image (docs/plans/product-distribution-20261208.zh.md, section 4.2): the MCP server the Agent starts
# per session with `docker run -i --rm`. Small and quick to start: the MCP group's packages, entry/ and the setup
# container's deploy code and Docker CLI (below), no research code. Its tool list and version come from the service image of the same build, so they always match.
FROM service AS entry-tools
RUN mkdir /tmp/entry && python -m mcp_service.listing > /tmp/entry/tools.json \
    && python -c 'from shared.version import product_version; print(product_version())' > /tmp/entry/VERSION

FROM python:3.14-slim@sha256:f85c5697265c178cc6887276c55fe16cf3d14ca35c3df6a5eab3b360534a55d2 AS entry
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/trade-entry
COPY --from=lock /lock/pyproject.toml /lock/uv.lock ./
RUN uv sync --frozen --no-dev --only-group mcp --no-install-project --no-cache --compile-bytecode \
    && rm /usr/local/bin/uv
COPY entry/ entry/
COPY --from=entry-tools /tmp/entry/tools.json /tmp/entry/VERSION entry/
# The setup container runs this image too (deploy/setup.py, §4.2): this version's deploy code and compose.yaml, the
# Docker CLI and its compose plugin. The release it installs (deploy/setup.py RELEASE) is added when the version is
# released, since its images' digests are known only once they are built.
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
COPY deploy/*.py deploy/compose.yaml deploy/
RUN python -m compileall -q entry deploy
ENV PATH="/opt/trade-entry/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
LABEL org.opencontainers.image.title="Trade entry"
ENTRYPOINT ["python", "-m", "entry"]

# The IDE service (the default target).
FROM product AS ide
COPY --from=web /web/dist ide/web/dist/
COPY --from=agent /usr/local/bin/node /usr/local/bin/node
COPY --from=agent /agent/node_modules ide/agent/node_modules/
# The page was built from exactly these sources; record their digest as the renderer does.
RUN python3 -c "import sys; sys.path.insert(0, 'ide'); from research_graph import render as r; \
(r.PAGE.parent / r.BUILT_FROM).write_text(r.digest(r.sources()) + '\n'); r.built_page()"
COPY deploy/entrypoint.sh /usr/local/bin/trade-ide-entrypoint

# The profiles are compose configs here. The chat service's agents and threads live in /data/agent, the volume
# the workstation's compose.yaml mounts there.
ENV TRADE_LEDGER_HOME=/run/trade/ledgers
EXPOSE 8765
LABEL org.opencontainers.image.title="Trade IDE"
ENTRYPOINT ["trade-ide-entrypoint"]
