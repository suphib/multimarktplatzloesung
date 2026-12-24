# Brücke zum ChatGPT-Abo, nur für den eigenen Testbetrieb. Leer bis auf Codex: keine Kundendaten, keine Schlüssel anderer Dienste.
FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/* && npm install -g @openai/codex@0.177.1 && npm cache clean --force \
 && useradd --uid 10005 --gid 101 --home-dir /anmeldung --no-create-home --shell /usr/sbin/nologin abo 2>/dev/null || (groupadd -g 101 netz && useradd --uid 10005 --gid 101 --home-dir /anmeldung --no-create-home --shell /usr/sbin/nologin abo)
COPY bruecke.mjs /app/bruecke.mjs
ENV CODEX_HOME=/anmeldung HOME=/tmp
USER 10005:101
CMD ["node", "/app/bruecke.mjs"]
