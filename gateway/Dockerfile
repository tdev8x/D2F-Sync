FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production HOME=/tmp
COPY package.json ./
RUN npm install --omit=dev && npm cache clean --force
COPY server.js ./
ENV HOST=0.0.0.0 PORT=1900
EXPOSE 1900
USER node
CMD ["node", "server.js"]
