# Settlepoint container image.
#
# Runtime dependencies are pinned in requirements-runtime.lock and the
# wheel is built with the pinned toolchain in requirements-build.lock
# (no floating versions). The final image carries Python, those locked
# runtime dependencies and the application wheel, and the container runs
# as a non-root user with the database on a volume at /data.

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
COPY requirements-runtime.lock /tmp/requirements-runtime.lock
RUN python -m pip install --no-cache-dir -r /tmp/requirements-runtime.lock \
    && python -m pip install --no-cache-dir --no-deps /wheels/*.whl \
    && rm -rf /wheels /tmp/requirements-runtime.lock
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
