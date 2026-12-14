# Headless browser that opens a running project and takes the screenshots for the report. See app/pipeline/apprun.py.
# It shares the network of the project's container, so it can reach nothing but that project and the page-library proxy.
FROM node:22-slim
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright NODE_PATH=/usr/local/lib/node_modules
RUN npm install -g playwright@1 && npx playwright install --with-deps chromium && chmod -R a+rx /ms-playwright \
    && rm -rf /var/lib/apt/lists/* /root/.npm
COPY shoot.js /opt/shoot.js
USER node
WORKDIR /tmp
