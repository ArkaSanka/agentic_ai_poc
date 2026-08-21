FROM node:22-slim AS builder
WORKDIR /app/copilotkit_runtime

COPY copilotkit_runtime/package.json copilotkit_runtime/package-lock.json* ./
RUN npm install

COPY copilotkit_runtime/ ./
RUN npx tsc

FROM node:22-slim
WORKDIR /app/copilotkit_runtime
RUN groupadd -r appuser && useradd -r -g appuser appuser

COPY copilotkit_runtime/package.json copilotkit_runtime/package-lock.json* ./
RUN npm install --omit=dev

COPY --from=builder /app/copilotkit_runtime/dist ./dist
RUN chown -R appuser:appuser /app

USER appuser
EXPOSE 3001
CMD ["node", "--import", "./dist/instrumentation.js", "dist/server.js"]
