FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/core services/core
COPY apps/workspace apps/workspace
COPY agents/catalogue.json agents/catalogue.json
RUN useradd --create-home aadhi
USER aadhi
EXPOSE 8000
CMD ["uvicorn","services.core.main:app","--host","0.0.0.0","--port","8000"]
