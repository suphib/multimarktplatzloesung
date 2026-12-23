FROM python:3.13-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATEN=/data TZ=Europe/Berlin
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10004 --no-create-home --shell /usr/sbin/nologin helfer
COPY *.py ./
COPY schrift ./schrift
COPY static ./static
COPY vorlagen ./vorlagen
USER 10004:101
CMD ["gunicorn", "wsgi:app", "--preload", "--bind", "unix:/run/helfer/web.sock", "--umask", "007", "--workers", "2", "--threads", "4", "--worker-tmp-dir", "/tmp", "--timeout", "90", "--error-logfile", "-"]
