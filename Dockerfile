# Build tools and dependency caches never enter the final stage.
FROM node:22.23.5-bookworm-slim AS node
FROM python:3.12.16-slim-bookworm AS deps
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
WORKDIR /app
RUN apt-get -o Acquire::Retries=0 update && apt-get install -y --no-install-recommends build-essential pkg-config default-libmysqlclient-dev unixodbc tdsodbc && apt-get clean
COPY requirements.lock requirements.lock
RUN python -m venv .venv && .venv/bin/pip install --no-cache-dir --retries 0 --timeout 150 -r requirements.lock
COPY web/package.json web/package-lock.json web/
RUN npm ci --prefix web --legacy-peer-deps --no-audit --no-fund --fetch-retries=0

FROM deps AS python-runtime
USER root
WORKDIR /app
COPY scripts/package_runtime.py scripts/
RUN python scripts/package_runtime.py

FROM deps AS build
USER root
WORKDIR /app
COPY --chown=1000:1000 . .
RUN chmod +x scripts/python scripts/*.sh tests/*.sh
RUN npm run styles --prefix web && NEXT_TELEMETRY_DISABLED=1 npm run build --prefix web
RUN ./scripts/python scripts/package_source.py && ./scripts/python scripts/check_release.py \
 && node scripts/package_web.cjs \
 && python -m zipfile -e artifacts/wren-context-source.zip /runtime/src \
 && rm /runtime/src/SOURCE-MANIFEST.json

FROM python:3.12.16-slim-bookworm AS runtime
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
 && apt-get -o Acquire::Retries=0 -o APT::Update::Error-Mode=any update \
 && apt-get -o Acquire::Retries=0 install -y --no-install-recommends libmariadb3 unixodbc tdsodbc libstdc++6 ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=python-runtime /runtime/node /usr/local/bin/node
COPY --from=python-runtime /runtime/.venv/ .venv/
COPY --from=build --chown=1000:1000 /runtime/web/ web/
# Only ship the reviewed source inventory, even when the checkout has extra files.
COPY --from=build --chown=1000:1000 /runtime/src/ ./
COPY --from=build --chown=1000:1000 /app/artifacts/wren-context-source.zip artifacts/
USER 1000:1000
RUN chmod +x scripts/python scripts/*.sh tests/*.sh && ./scripts/python scripts/check_release.py
CMD ["./scripts/python", "scripts/container.py"]
