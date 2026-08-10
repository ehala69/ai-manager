# AI Manager

AI-assisted sales manager MVP for wholesale workflows. It combines a Telegram bot, an operator dashboard, catalog-grounded answers, lead management, follow-up reminders, and optional Google Sheets synchronization.

## Stack

- FastAPI, PostgreSQL, Redis, and Alembic
- Next.js and TypeScript dashboard (`managerai`)
- Telegram Bot API
- OpenRouter for AI-assisted responses
- Docker Compose

## Run locally

1. Copy `.env.example` to `.env` and `backend/.env.example` to `backend/.env`.
2. Set only the integrations you want to use. Google Sheets and Telegram are optional for local development.
3. Start the stack:

```bash
docker compose up --build
```

## Configuration

Do not commit `.env` files, service-account JSON, databases, or customer data. Use `GOOGLE_SERVICE_ACCOUNT_JSON` to provide Google credentials securely at runtime.

## Portfolio note

This repository contains application code and demo-oriented configuration only. External keys, production data, and internal project notes are intentionally excluded.
