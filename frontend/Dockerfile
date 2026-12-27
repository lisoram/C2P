# Build from the repository root:
#   docker build -f frontend/Dockerfile --build-arg NEXT_PUBLIC_API_URL=... --build-arg BACKEND_URL=... .
FROM node:22-slim AS build
WORKDIR /srv
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./

# Both are fixed when the site is built: after changing one, build again.
# NEXT_PUBLIC_API_URL: this site's own address. BACKEND_URL: where it passes /api on to.
ARG NEXT_PUBLIC_API_URL
ARG BACKEND_URL
RUN test -n "$NEXT_PUBLIC_API_URL" && test -n "$BACKEND_URL" \
    || { echo "Set NEXT_PUBLIC_API_URL and BACKEND_URL"; exit 1; }
RUN npm run build

FROM node:22-slim
WORKDIR /srv
ENV NODE_ENV=production HOSTNAME=0.0.0.0
COPY --from=build /srv/.next/standalone ./
COPY --from=build /srv/.next/static ./.next/static
COPY --from=build /srv/public ./public
USER node
CMD ["node", "server.js"]
