[![ML-Client-CI](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/ci.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/ci.yml)
[![Web-App-CI](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/web-app.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/web-app.yml)
[![LLM-Client-CI](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/llm-client.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/llm-client.yml)
[![Lint-free](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/lint.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/lint.yml)

# Dubious Fridge Chef

Upload a photo of your fridge and have a machine learning client detect ingredients and an LLM client write a dubious recipe using those ingredients. 

## Task Board

[Project task board](https://github.com/orgs/software-students-fall2026/projects/111)

## Team

- [Christina Lin](https://github.com/christinalin06)
- [Daniel Zhang](https://github.com/danielzhang04)
- [Jason Wang](https://github.com/TirpitzS128)
- [Rishi Ajoykumar](https://github.com/ajoykumarrishi)
- [Matthew Chen](https://github.com/23matthewc)

## Run (Requires Docker Desktop)

```bash
git clone https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal.git
cd containerized-app-exercise-nocturnal
```

Before starting the app, create a `.env` file in the project root and add a secret key. Generate one in PowerShell with:

```powershell
py -c "import secrets; print(secrets.token_hex(32))"
```

Copy the output into `.env`:

```
SECRET_KEY=paste-generated-key-here
```

Then run

```bash
docker compose up --build
```

Open [http://localhost:5000](http://localhost:5000). Stop with `Ctrl+C`, then `docker compose down`.

## Environment variables and starter data

All required variables are set in `docker-compose.yml`. No starter data. 

## Secret configuration files

If port 5000 is taken, run `cp env.example .env` on Mac/Linux or `copy env.example .env` on Windows, restart, and open [http://localhost:8000](http://localhost:8000).