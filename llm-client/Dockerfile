FROM ollama/ollama@sha256:7e8c7ba387b11b09dcce1eff1118b1ab433564ed263434a7730c209f2ee346f4 AS ollama
FROM python:3.12-slim

ENV CHEF_MODEL=dubious-chef
WORKDIR /app
COPY --from=ollama /usr/bin/ollama /usr/bin/ollama
COPY --from=ollama /usr/lib/ollama /usr/lib/ollama
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN sed -i 's/\r$//' start.sh Modelfile
EXPOSE 5002
CMD ["bash", "start.sh"]
