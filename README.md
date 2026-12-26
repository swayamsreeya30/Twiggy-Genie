
# Twiggy Genie - Food Ordering System

## Overview
Twiggy Genie is an AI-powered food discovery and ordering application. It helps users find restaurants and dishes based on their city, dietary preferences, allergies, ratings, and budget.

The project provides REST APIs using FastAPI and food-ordering tools through MCP.

## Features
- Restaurant discovery and filtering.
- Menu browsing with dietary and allergen checks.
- Add dishes to cart and view cart.
- Preview orders before confirmation.
- Place, track, and cancel orders.
- Bearer-token authentication.
- MCP tools for restaurant discovery and ordering.
- Bulk-order handling and order amount validation.

## Tech Stack
- Python
- FastAPI
- SQLAlchemy
- SQLite
- Model Context Protocol (MCP)
- Pytest

## Installation
1. Create a virtual environment:
   `python -m venv .venv`
2. Activate it on Windows:
   `.venv\Scripts\Activate.ps1`
3. Install dependencies:
   `pip install -r requirements.txt`

## Run Backend
`uvicorn backend.main:app --reload`

API: http://127.0.0.1:8000  
API documentation: http://127.0.0.1:8000/docs

## Run MCP Server
Open another terminal and run:

`python -m mcp_server.server`

MCP endpoint: http://127.0.0.1:8001/mcp

## Authentication
Create an evaluation token using `POST /api/eval/token`.

Example request:

```json
{
  "diet": "veg",
  "allergens": [],
  "city": "Bengaluru",
  "budget": 500
}
```

Use the returned token as a Bearer token for protected endpoints.

## Testing
Run the automated tests:

`python -m pytest tests/ -v`

Evaluation results: **40/40 intents passed (100%).**

## Order Safety
- Orders require preview and explicit confirmation.
- The maximum permitted order amount is INR 2000.
- Dietary preferences and allergen restrictions are checked.

## Dataset
Restaurant and dish data are provided in the `dataset/` directory.
