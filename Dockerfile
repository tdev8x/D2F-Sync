FROM rclone/rclone:1.76.0 AS upstream
FROM alpine:3.23
RUN apk add --no-cache python3 py3-cryptography py3-yaml ca-certificates tzdata postgresql-client mariadb-client redis
COPY --from=upstream /usr/local/bin/rclone /usr/local/bin/rclone
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
COPY app/ .
CMD ["python3","web.py"]
