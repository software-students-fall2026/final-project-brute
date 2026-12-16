[![Backend CI](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/backend.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/backend.yml)
[![Web App CI](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/web-app.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/web-app.yml)
[![Deploy to DigitalOcean](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/deploy.yml)

# Hotseat

Hotseat is a multiplayer party game about how well you know your friends. The host creates a game and shares a six-digit PIN. In each round, the player in the hotseat secretly answers a question about themselves. The other players have 30 seconds to guess their answer and earn 100 points for a correct guess. The hotseat rotates between players, and the highest score wins after ten rounds.

**[Play Hotseat online](http://192.241.250.226/)**

## Team Members

- [Asritha Pannem](https://github.com/scanfasri)
- [Krishiv Seth](https://github.com/krishivseth)
- [Nishika Gorla](https://github.com/nishikagorla)
- [Nihal Sundari](https://github.com/NISUN05)

## Requirements

- Git
- Docker Desktop on macOS or Windows, or Docker Engine with the Compose plugin on Linux
- Python 3 to generate a local session key. Use Python 3.14 to match CI when running tests locally.

## Running the Application

1. Clone the repository.

   ```bash
   git clone https://github.com/software-students-fall2026/final-project-brute.git
   cd final-project-brute
   ```

2. Start Docker. Copy `.env.example` to `.env` in the repository root, next to `compose.yaml`. On macOS or Linux, run `cp .env.example .env`. In Windows PowerShell, run `Copy-Item .env.example .env`.

3. Generate a local session key. On Windows, use `python` in place of `python3`.

   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```

   In `.env`, replace `replace-with-generated-secret` with the output. For local testing and evaluation, generate your own `SECRET_KEY`.

4. Build and start all three containers.

   ```bash
   docker compose up --build
   ```

5. Open [Hotseat locally](http://localhost:5000), create a game, and share the PIN. To test multiplayer on one computer, use separate browser profiles or two different browsers. Join with the PIN, then start the game as the host.

To stop the application, press `Ctrl+C` and run `docker compose down` from the repository root. Saved game data stays in the MongoDB volume.

## Docker Containers

| Service | Purpose | Docker Hub image |
| --- | --- | --- |
| `web-app` | Serves the game screens with Flask and sends player actions to the backend | [brute-web-app](https://hub.docker.com/r/nihalsundari06/brute-web-app) |
| `backend` | Runs the Flask API for rooms, questions, round timers, answers, and scoring | [brute-backend](https://hub.docker.com/r/nihalsundari06/brute-backend) |
| `mongodb` | Stores rooms, questions, and game state | [mongo:8](https://hub.docker.com/_/mongo) |

## Environment Variables

| Variable | Purpose | Local Docker setup |
| --- | --- | --- |
| `SECRET_KEY` | Signs Flask session cookies | Required in `.env`. Generate it in step 3. |
| `BACKEND_URL` | Address of the backend API | Compose sets it to `http://backend:8000`. |
| `MONGO_URI` | MongoDB connection string | Compose defaults to `mongodb://mongodb:27017/`. |
| `MONGO_DATABASE` | MongoDB database name | The backend defaults to `hotseat`. |

[`.env.example`](./.env.example) contains a dummy value. Git ignores `.env`.

## MongoDB Setup

Docker Compose starts MongoDB and stores its data in the `mongodb_data` volume. The backend seeds the question bank when a game starts, so no starter data import is required.

## Running Tests

Run each block from the repository root in a separate terminal. The commands below use a separate Python environment for each subsystem. In Windows PowerShell, replace `source .venv/bin/activate` with `.\.venv\Scripts\Activate.ps1`.

**Backend**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest tests --cov=app
```

**Web app**

```bash
cd web-app
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt -r ../backend/requirements.txt
python -m pytest tests --cov=app --cov=backend_client
```

The integration tests require running services. For the backend tests, point `TEST_MONGO_URI` and `MONGO_URI` to the same disposable MongoDB instance. For the web app end-to-end test, point `TEST_BACKEND_URL` and `BACKEND_URL` to a running test backend. GitHub Actions starts these services and enforces an 80% coverage threshold for each custom subsystem.

## CI/CD

The [backend](./.github/workflows/backend.yml) and [web app](./.github/workflows/web-app.yml) workflows run Black, Pylint, tests, and Docker builds on pull requests into `main` and pushes to `main`. Successful builds on `main` publish the images to Docker Hub. The [deployment workflow](./.github/workflows/deploy.yml) waits for both images for that commit, deploys them to DigitalOcean, and checks `/health`.

To configure deployment, set the repository variables `DOCKERHUB_USERNAME` and `DEPLOY_HOST` and the secrets `DOCKERHUB_TOKEN`, `DEPLOY_SSH_KEY`, and `DEPLOY_KNOWN_HOSTS`. The Droplet needs Docker Compose, a `deploy` user with access to Docker and `/opt/brute`, and `/opt/brute/.env` with its own generated `SECRET_KEY`. The production Compose file binds the web app to `127.0.0.1:5000`, and Nginx serves it publicly.
