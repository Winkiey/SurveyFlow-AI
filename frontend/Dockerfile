FROM node:24-alpine AS build
WORKDIR /app
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ .
RUN npm run build
FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
RUN printf 'server{listen 3000;root /usr/share/nginx/html;location /{try_files $uri /index.html;}location /api/{proxy_pass http://backend:8000;proxy_set_header Host $host;}}\n' > /etc/nginx/conf.d/default.conf
EXPOSE 3000
CMD ["nginx","-g","daemon off;"]
