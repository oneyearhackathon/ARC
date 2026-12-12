FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "websockets==17.4" "mcp==1.30.0"
COPY groundseg ./groundseg
COPY data ./data
COPY spacerace-docs ./spacerace-docs
COPY deploy ./deploy
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "python deploy/server.py & exec python -m groundseg run"]
