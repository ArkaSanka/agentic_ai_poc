FROM node:22-slim AS builder
WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install

COPY frontend/ ./
RUN npx next build

FROM node:22-slim
WORKDIR /app/frontend
RUN groupadd -r appuser && useradd -r -g appuser appuser

COPY --from=builder /app/frontend ./
RUN chown -R appuser:appuser /app

USER appuser
EXPOSE 3000
CMD ["npx", "next", "start", "-p", "3000"]
