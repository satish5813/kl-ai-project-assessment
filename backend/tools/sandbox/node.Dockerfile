# Sandbox for a team's own JavaScript and TypeScript tests, and for starting web projects.
# See app/pipeline/sandbox.py and apprun.py. The official image already has the non-root user "node" (uid 1000).
FROM node:22-slim
ENV CI=true NO_COLOR=1 FORCE_COLOR=0 NPM_CONFIG_UPDATE_NOTIFIER=false NPM_CONFIG_FUND=false NPM_CONFIG_AUDIT=false
COPY serve.js /opt/serve.js
USER node
WORKDIR /work
