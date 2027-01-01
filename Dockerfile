FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY server ./server
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
COPY --from=build /app/.venv /app/.venv
COPY web /app/web
COPY cli/food /usr/local/bin/food
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 FOOD_DIARY_DATA=/data FOOD_DIARY_WEB=/app/web
RUN mkdir /data && chown 1000:1000 /data
USER 1000:1000
VOLUME /data
EXPOSE 8084
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --start-interval=1s \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8084/healthz', timeout=4)"]
ENTRYPOINT ["food-diary"]
CMD ["serve", "--host", "0.0.0.0"]
