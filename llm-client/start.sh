#!/bin/bash
set -eu

stop_services() {
    # stop remaining background services
    for pid in $(jobs -pr); do
        kill "$pid" 2>/dev/null || true
    done
    wait
}

trap stop_services EXIT
trap 'exit 0' TERM INT

ollama serve &
ollama_pid=$!

# wait for ollama's api
until ollama list >/dev/null 2>&1; do
    # detect an early exit
    kill -0 "$ollama_pid"
    sleep 1
done

ollama create "$CHEF_MODEL" -f Modelfile
flask --app server run --host=0.0.0.0 --port=5002 &

# exit with either service
wait -n
