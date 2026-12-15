FROM node:24-slim AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY index.html src.jsx style.css Lab.jsx Analytics.jsx Compare.jsx Guard.jsx Rag.jsx Debug.jsx metrics.mjs lab.css ./
RUN npm run build
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]>=3.2,<4" "redis>=5,<9"
COPY access.py server.py playground.py guard.py .
COPY --from=build /app/dist dist
USER 1000
CMD ["python","-m","uvicorn","server:app","--host","0.0.0.0","--port","8765"]

