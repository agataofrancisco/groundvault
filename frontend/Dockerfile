# NÃO TESTADO LOCALMENTE (sem Docker nesta máquina). Validar com `docker build` antes de usar.
FROM node:24-alpine AS build
# O Next grava os rewrites no build: BACKEND_URL tem de ser passado aqui, não só em execução.
ARG BACKEND_URL=http://backend:8000
ENV BACKEND_URL=${BACKEND_URL}
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN NEXT_TELEMETRY_DISABLED=1 npm run build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build /app/.next ./.next
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/package.json ./package.json
COPY --from=build /app/next.config.mjs ./next.config.mjs
EXPOSE 13000
CMD ["npm", "run", "start"]
