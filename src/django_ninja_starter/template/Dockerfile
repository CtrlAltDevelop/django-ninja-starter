# Holds code and dependencies only. Every setting and secret arrives at run time.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml README.md manage.py ./
COPY src ./src
# Editable, so the settings keep resolving paths from /app.
RUN pip install -e '.[all,postgres]' \
    && useradd --system --uid 10001 app \
    && mkdir media && chown app media

USER app
EXPOSE 8000
CMD ["uvicorn", "config.asgi:application", "--app-dir", "src", "--host", "0.0.0.0", "--port", "8000"]
