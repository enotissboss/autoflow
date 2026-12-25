# Образ стенда приёмки: боевой образ + код из рабочей копии (code/) + CA мок-сервера в certifi.
FROM allautomize-backend:latest
COPY code/allautimize /app/allautimize
COPY code/migrations /app/migrations
COPY certs/ca.crt /tmp/stand-ca.crt
RUN cat /tmp/stand-ca.crt >> "$(python -c 'import certifi; print(certifi.where())')"
