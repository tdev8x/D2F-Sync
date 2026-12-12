FROM rclone/rclone:1.76.0 AS upstream
FROM alpine:3.23
LABEL org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.source="https://github.com/tdev8x/D2F-Sync"
RUN apk add --no-cache python3 py3-cryptography py3-yaml ca-certificates tzdata postgresql-client mariadb-client redis
RUN apk add --no-cache 7zip
COPY --from=upstream /usr/local/bin/rclone /usr/local/bin/rclone
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
COPY LICENSE THIRD_PARTY_NOTICES.md /usr/share/doc/d2f-sync/
COPY app/ .
CMD ["python3","web.py"]
