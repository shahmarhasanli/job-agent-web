"""The API for development, with its database:  uv run python -m scripts.serve"""

import uvicorn

from scripts import database

if __name__ == "__main__":
    database.start()
    uvicorn.run("app.main:app", host="127.0.0.1", port=8010)
