FROM node:24.15.0-bookworm-slim
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
COPY package*.json ./
RUN npm ci --no-audit --no-fund && chown node:node /app
COPY --chown=node:node . .
USER node
CMD ["npm", "run", "dev"]
