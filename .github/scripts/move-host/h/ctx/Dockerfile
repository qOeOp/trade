ARG BASE
FROM $BASE
USER 0
ARG VER
RUN sed -i "s/^version = \".*\"/version = \"$VER\"/" /opt/trade/pyproject.toml
ARG REV
LABEL org.opencontainers.image.revision=$REV
LABEL org.opencontainers.image.source=https://github.com/qOeOp/trade
