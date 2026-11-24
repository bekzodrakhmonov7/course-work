# The wiki's web client image: Next.js built as standalone output, served by its own small server.
#
#   docker build -t wiki-web frontend
#
# The API's address is built in, as browsers are to ask for it: the relative /api by default, which the reverse
# proxy passes to the API, so the image carries no domain. It holds no secret and no environment file.
#
# It runs as the user 1000 (the base image's `node`) and writes to one place only: /app/.next/cache. With a
# read-only file system, give it temporary space there.

FROM node:24.22.3-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS base
ENV NEXT_TELEMETRY_DISABLED=1


# The libraries, exactly as package-lock.json names them.
FROM base AS libraries
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci


FROM libraries AS build
COPY . .
ARG NEXT_PUBLIC_API_URL=/api
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
RUN npm run build


FROM base AS runtime
ENV NODE_ENV=production \
    HOSTNAME=0.0.0.0 \
    PORT=3000
WORKDIR /app
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
RUN install -d -o node -g node .next/cache

USER 1000:1000
EXPOSE 3000
CMD ["node", "server.js"]
