FROM ollama/ollama@sha256:7e8c7ba387b11b09dcce1eff1118b1ab433564ed263434a7730c209f2ee346f4 AS ollama
# smaller cpu-only image
RUN rm -rf /usr/lib/ollama/cuda* /usr/lib/ollama/rocm* /usr/lib/ollama/vulkan*

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -c requirements.txt flask pymongo jsonschema
COPY model.py server.py preparation.json ./

COPY --from=ollama /usr/bin/ollama /usr/bin/ollama
COPY --from=ollama /usr/lib/ollama /usr/lib/ollama
COPY start.sh Modelfile ./
RUN sed -i 's/\r$//' start.sh Modelfile
EXPOSE 5000
CMD ["bash", "start.sh"]
