FROM node:22.23.5-bookworm-slim AS node
FROM python:3.12.16-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
WORKDIR /app
RUN apt-get -o Acquire::Retries=0 update && apt-get install -y --no-install-recommends build-essential pkg-config default-libmysqlclient-dev unixodbc tdsodbc && apt-get clean
COPY requirements.lock requirements.lock
RUN python -m venv .venv && .venv/bin/pip install --retries 0 -r requirements.lock
COPY web/package.json web/package-lock.json web/
RUN npm ci --prefix web --legacy-peer-deps --no-audit --no-fund --fetch-retries=0
COPY --chown=1000:1000 . .
RUN chmod +x scripts/python scripts/*.sh tests/*.sh
RUN npm run styles --prefix web && NEXT_TELEMETRY_DISABLED=1 npm run build --prefix web
RUN ./scripts/python scripts/package_source.py && ./scripts/python scripts/check_release.py
USER 1000:1000
CMD ["./scripts/python", "scripts/container.py"]
