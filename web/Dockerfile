# 1단계: 빌드
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# 2단계: nginx 정적 서빙 + /api 프록시
FROM nginx:1.27-alpine
# 공식 이미지가 시작 시 /etc/nginx/templates/*.template 을 envsubst로 /etc/nginx/conf.d/ 에 풀어 준다.
# 치환 대상을 API_BASE_URL 하나로 제한해 $host, $uri 같은 nginx 변수를 보존한다.
ENV NGINX_ENVSUBST_FILTER=^API_BASE_URL$
# 기본값은 compose 기준. 실행 시 덮어쓴다. 형식: 경로·끝 슬래시 없이 scheme://host:port만.
ENV API_BASE_URL=http://api:8000
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
