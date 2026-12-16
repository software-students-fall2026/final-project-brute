# Final Project

An exercise to put to practice software development teamwork, subsystem communication, containers, deployment, and CI/CD pipelines. See [instructions](./instructions.md) for details.


## Environment Configuration

Flask requires SECRET_KEY to maintain authenticated player sessions.

### Local Development

1. Copy .env.example to .env.
2. Generate a secure secret using the Python secrets module.
3. Set SECRET_KEY in .env to your generated secret.
4. Run docker compose up --build.

### DigitalOcean Deployment

Configure SECRET_KEY in /opt/brute/.env on the server.
Keep the same secret across deployments.

Never commit the actual .env file to GitHub.
