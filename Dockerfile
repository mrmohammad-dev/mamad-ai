FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MAMAD_DATA=/data
WORKDIR /app
COPY pyproject.toml README.md ./
COPY mamad_ai ./mamad_ai
RUN --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi && \
    python -m pip install --no-cache-dir . && \
    useradd --uid 10001 --create-home mamad && mkdir -p /data && chown mamad /data
USER mamad
WORKDIR /home/mamad
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=4s --retries=3 CMD ["python","-c","import urllib.request;urllib.request.urlopen('http://127.0.0.1:3000/health',timeout=2)"]
CMD ["python","-m","mamad_ai","--host","0.0.0.0"]
