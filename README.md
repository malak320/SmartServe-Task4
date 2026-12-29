# SmartServe AI — Task 4

## Project Overview

SmartServe AI is a multi-channel customer support assistant
built on the previous Task 2 and Task 3 projects.

The system uses FastAPI, Gemini, SQLite and a RAG knowledge
base to provide customer support through a web chat widget
and a Telegram bot integration.

## Main Features

- Unified Backend API
- Embeddable web chat widget
- Gemini AI Agent and RAG knowledge base
- Conversation history and automatic summarization
- Telegram webhook integration
- Appointment confirmation controls
- Human handoff and staff dashboard
- Source citations and tool calling
- Rate limiting and error handling

## System Architecture

```mermaid
flowchart TD
    W[Web Chat Widget] --> A[FastAPI Backend]
    T[Telegram Bot] --> A
    A --> AI[Gemini AI Agent]
    AI --> R[RAG Knowledge Base]
    AI --> B[Business Tools]
    A --> DB[(SQLite Database)]
    A --> H[Human Handoff]
    H --> D[Staff Dashboard]
    D --> A
```

## Installation

Create a Python virtual environment:

```bash
python -m venv .venv
```

Activate the environment and install dependencies:

```bash
pip install -r requirements.txt
```

Copy .env.example to .env and configure the required keys.

Start the server:

```bash
python -m uvicorn backend:app --port 8000
```

## Local URLs

- Website: http://127.0.0.1:8000/website
- Dashboard: http://127.0.0.1:8000/dashboard
- API Documentation: http://127.0.0.1:8000/docs

The staff dashboard uses username `staff` and the password
configured in the environment variables.

## API Endpoints

| Method | Endpoint |
|---|---|
| POST | /api/chat |
| GET | /api/conversations |
| GET | /api/conversations/{id} |
| POST | /api/conversations/{id}/reply |
| POST | /api/conversations/{id}/release |
| POST | /webhooks/telegram |
| GET | /health |

## Testing

```bash
python test_rate.py
python test_telegram.py
```

The Telegram test uses simulated Telegram requests.

## Deployment

Build command:

```bash
pip install -r requirements.txt
```

Start command:

```bash
uvicorn backend:app --host 0.0.0.0 --port $PORT
```

Configure the environment variables on the hosting platform.

The Telegram webhook can be registered through the protected
POST /api/telegram/register endpoint after deployment.

SQLite provides persistent local storage. Hosted deployments
require persistent storage to retain data across redeployments.

## Security

API keys and credentials must be stored in environment variables.
The .env file and local database files are excluded from GitHub.

This project uses training and demonstration data.