# Hotseat

[![Backend CI](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/backend.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/backend.yml)
[![Web app CI](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/web-app.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/web-app.yml)
[![Deploy to DigitalOcean](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/software-students-fall2026/final-project-brute/actions/workflows/deploy.yml)

Hotseat is a multiplayer party game you play in the browser. One player creates a game and shares a six-digit PIN, and everyone else joins with that PIN from their own phone or laptop. Each round puts one player in the hotseat with a multiple-choice question about themselves, like their favorite food or their dream vacation. The hotseat player picks their real answer in secret while everyone else has 30 seconds to guess what they picked, and every correct guess is worth 100 points. The hotseat rotates between players, and after ten rounds the player with the most points wins.

## Subsystems

The project runs as three containers that Docker Compose starts together.

| Subsystem | What it does | Container image |
| --- | --- | --- |
| `web-app` | Flask app on port 5000 that serves the game screens and talks to the backend over HTTP | [nihalsundari06/brute-web-app](https://hub.docker.com/r/nihalsundari06/brute-web-app) |
| `backend` | Flask API on port 8000 that manages rooms, players, rounds, the question bank and scoring | [nihalsundari06/brute-backend](https://hub.docker.com/r/nihalsundari06/brute-backend) |
| `mongodb` | MongoDB 8 database that stores rooms and questions | [mongo:8](https://hub.docker.com/_/mongo) (official image) |

## Team

- [Asritha Pannem](https://github.com/scanfasri)
- [Krishiv Seth](https://github.com/krishivseth)
- [Nishika Gorla](https://github.com/nishikagorla)
- [NISUN05](https://github.com/NISUN05)

## Run the game locally with Docker

These steps work on macOS, Windows and Linux.

### 1. Install the prerequisites

- [Git](https://git-scm.com/downloads)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) on macOS or Windows, or Docker Engine with the Compose plugin on Linux
- Python 3, only to generate the secret key in step 3

### 2. Clone the repository

```bash
git clone https://github.com/software-students-fall2026/final-project-brute.git
cd final-project-brute
```

### 3. Create the `.env` file

The web app signs each player's session cookie with `SECRET_KEY`, and Docker Compose refuses to start without one. Copy the example file.

```bash
# macOS and Linux
cp .env.example .env
```

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

Generate a random secret.

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

On Windows, run the same command with `python` in place of `python3`. Open `.env` and replace the placeholder with the value you generated, so the file looks like this.

```
SECRET_KEY=3f9a1c...your generated value...
```

### 4. Start the containers

```bash
docker compose up --build
```

The first build downloads the base images and takes a few minutes.

### 5. Play

Open [http://localhost:5000](http://localhost:5000), host a game and share the PIN. To test a multiplayer game on one computer, open extra private or incognito windows, since each window needs its own session to join as a separate player.

### 6. Stop

Press `Ctrl+C`, then run this.

```bash
docker compose down
```

To also wipe the database, run `docker compose down -v`.

## Environment variables

| Variable | Used by | Required | Default | Purpose |
| --- | --- | --- | --- | --- |
| `SECRET_KEY` | web-app | Yes | None | Signs the session cookie that keeps each player in their game. Set it in `.env`. |
| `BACKEND_URL` | web-app | No | `http://localhost:8000` | Where the web app finds the backend. Docker Compose sets it to `http://backend:8000`. |
| `MONGO_URI` | backend | No | `mongodb://localhost:27017/` | MongoDB connection string. Docker Compose sets it to `mongodb://mongodb:27017/`. |
| `MONGO_DATABASE` | backend | No | `hotseat` | Database name. |

`.env` is the only secret file, and Git ignores it. The repository includes [`.env.example`](./.env.example) with a dummy value to copy from.

## Starter data

You do not need to import anything. The backend seeds the ten questions in [`backend/questions.py`](./backend/questions.py) into the `questions` collection when a game starts, and the seed skips questions that already exist, so restarting never duplicates them. To change the question bank, edit `DEFAULT_QUESTIONS` in that file and rebuild with `docker compose up --build`.

## Run without Docker

This setup is for working on one subsystem at a time. It needs Python 3.12 or newer and a MongoDB server running on `localhost:27017`.

Start the backend in one terminal.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
flask --app app run --port 8000
```

Start the web app in a second terminal.

```bash
cd web-app
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export SECRET_KEY=dev-secret     # PowerShell: $env:SECRET_KEY="dev-secret"
flask --app app run --port 5000
```

## Tests

Each subsystem has its own tests, and CI fails a pull request if coverage drops below 80 percent.

```bash
cd backend
pip install -r requirements-dev.txt
pytest --cov=app
```

```bash
cd web-app
pip install -r requirements-dev.txt -r ../backend/requirements.txt
pytest --cov=app --cov=backend_client
```

Two groups of tests skip unless you point them at real services. The backend's MongoDB tests run when `TEST_MONGO_URI` and `MONGO_URI` both point at the same throwaway database. The web app's end-to-end tests run when `TEST_BACKEND_URL` and `BACKEND_URL` both point at a running backend.

## CI/CD

Every pull request into `main` and every push to `main` runs the [Backend CI](./.github/workflows/backend.yml) and [Web app CI](./.github/workflows/web-app.yml) workflows. Each one checks formatting with Black, lints with Pylint, runs the tests against a MongoDB service container and builds the Docker image. On pushes to `main` they also publish the images to Docker Hub, tagged `latest` and with the commit SHA.

After both images are published, [Deploy to DigitalOcean](./.github/workflows/deploy.yml) copies `compose.deploy.yaml` to `/opt/brute` on the droplet, pulls the new images, restarts the containers and checks `/health`. The workflow needs these repository settings.

| Setting | Type | Value |
| --- | --- | --- |
| `DOCKERHUB_USERNAME` | Variable | Docker Hub account that owns the images |
| `DOCKERHUB_TOKEN` | Secret | Docker Hub access token |
| `DEPLOY_HOST` | Variable | Droplet IP address or hostname |
| `DEPLOY_SSH_KEY` | Secret | Private key for the `deploy` user on the droplet |
| `DEPLOY_KNOWN_HOSTS` | Secret | The droplet's SSH host key line |

The droplet also needs its own `/opt/brute/.env` with a `SECRET_KEY`. Keep that value the same across deployments so players stay signed in to their games.
