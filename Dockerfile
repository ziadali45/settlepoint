# Settlepoint container image.
#
# The runtime has no third-party dependencies, so the final image carries
# only Python and the application wheel. The wheel is built with the
# pinned toolchain in requirements-build.lock (no floating versions),
# and the container runs as a non-root user with the database on a
# volume at /data.

FROM python:3.12-slim AS builder
WORKDIR /build
COPY requirements-build.lock ./
RUN python -m pip install --no-cache-dir -r requirements-build.lock
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python -m pip wheel --no-cache-dir --no-build-isolation --no-deps \
        --wheel-dir /wheels .

FROM python:3.12-slim
RUN groupadd --system settlepoint \
    && useradd --system --gid settlepoint --home-dir /data settlepoint \
    && mkdir -p /data \
    && chown settlepoint:settlepoint /data
COPY --from=builder /wheels /wheels
RUN python -m pip install --no-cache-dir --no-deps /wheels/*.whl \
    && rm -rf /wheels
ENV SETTLEPOINT_DB=/data/settlepoint.db \
    SETTLEPOINT_LOG_LEVEL=WARNING \
    SETTLEPOINT_LOG_FORMAT=json \
    PYTHONUNBUFFERED=1
VOLUME ["/data"]
USER settlepoint
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD ["settlepoint", "health"]
ENTRYPOINT ["settlepoint"]
CMD ["--help"]
