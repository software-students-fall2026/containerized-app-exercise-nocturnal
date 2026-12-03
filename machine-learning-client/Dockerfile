FROM python:3.14-slim AS python
WORKDIR /app
# yolo uses opencv
RUN apt-get update && apt-get install -y --no-install-recommends libxcb1 libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

FROM python AS weights
# clip needs git
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -c requirements.txt ultralytics pillow torch torchvision flask pymongo clip
COPY prepare.py groceries.json ./
# download yolo and set labels
RUN python -c "from prepare import prepare_model; prepare_model()"

FROM python
COPY --from=weights /usr/local/lib/ /usr/local/lib/
COPY --from=weights /app/kitchen-world.pt .
COPY model.py server.py ./
EXPOSE 5000
CMD ["python", "-m", "flask", "--app", "server:create_app", "run", "--host=0.0.0.0"]
