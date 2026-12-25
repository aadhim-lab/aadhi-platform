FROM node:22-bookworm-slim AS workspace-build
WORKDIR /workspace
COPY apps/workspace/package.json apps/workspace/package-lock.json ./
RUN npm ci
COPY apps/workspace/*.jsx ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/core services/core
COPY apps/workspace apps/workspace
COPY --from=workspace-build /workspace/workspace-react.js /workspace/workspace-video.js apps/workspace/
COPY agents/catalogue.json agents/catalogue.json
RUN useradd --create-home aadhi && mkdir /app/data && chown aadhi:aadhi /app/data
USER aadhi
ENV AADHI_DB_PATH=/app/data/aadhi.db
EXPOSE 8000
CMD ["uvicorn","services.core.main:app","--host","0.0.0.0","--port","8000"]
