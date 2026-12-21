FROM python:3.11-slim-bookworm AS compiler
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY worker.cpp book.hpp ./
RUN g++ -O3 -std=c++17 -Wall -Wextra -static worker.cpp -o /matcher

FROM scratch AS node
COPY --from=compiler /matcher /matcher
USER 10001
ENTRYPOINT ["/matcher"]

FROM python:3.11-slim-bookworm AS gateway
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001 /data
COPY app.js options.js style.css index.html server.py native.py exchange.py tradecore.py pricing.py ./
USER 10001
ENTRYPOINT ["python","-B","server.py","--engine","cluster","--db","/data/simulation.sqlite3"]
