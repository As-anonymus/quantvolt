"""Start the terminal: migrate the database, then serve the API and the built interface on one port."""
import logging
import os
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config as AlembicConfig


def main():
    logging.basicConfig(level=logging.INFO, format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}')
    logging.getLogger("httpx").setLevel(logging.WARNING)
    command.upgrade(AlembicConfig(Path(__file__).parents[1] / "alembic.ini"), "head")
    from .config import config
    if config.demo:
        from .demo import main as fill_demo
        fill_demo()
    uvicorn.run("qt.api:app", host=os.getenv("QT_HOST", "127.0.0.1"), port=int(os.getenv("QT_PORT", "8000")), log_config=None, access_log=False,
                timeout_graceful_shutdown=3)  # open browser tabs must not block Ctrl+C


if __name__ == "__main__":
    main()
