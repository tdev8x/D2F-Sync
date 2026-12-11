FROM node:22-alpine
LABEL org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.source="https://github.com/tdev8x/D2F-Sync"
WORKDIR /app
ENV NODE_ENV=production HOME=/tmp
COPY package.json ./
RUN npm install --omit=dev && npm cache clean --force
COPY server.js ./
ENV HOST=0.0.0.0 PORT=1900
EXPOSE 1900
USER node
CMD ["node", "server.js"]
