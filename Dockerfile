# Devil Flow engine: one small web service that also runs the worker.
# Laptop:  docker build -t devil-flow . && docker run -p 8080:8080 -e DEVIL_FLOW_MASTER_KEY=... -e DEVIL_FLOW_API_TOKEN=... devil-flow
FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml README.md constraints.txt ./
COPY devil_flow devil_flow
RUN pip install --no-cache-dir -c constraints.txt ".[postgres,ai]"
COPY flows flows
RUN useradd --create-home app && mkdir -p /data && chown app /data
USER app
ENV HOST=0.0.0.0 PORT=8080 PYTHONUNBUFFERED=1 DEVIL_FLOW_DB=sqlite:////data/devil_flow.db DEVIL_FLOW_FILES_DIR=/data/files
EXPOSE 8080
CMD ["python", "-m", "devil_flow", "serve", "--with-worker"]
