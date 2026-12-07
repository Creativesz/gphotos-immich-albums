import logging
import os
import sys
from pathlib import Path

import uvicorn

from . import service, web


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.umask(0o077)
    password = os.environ.get("ADMIN_PASSWORD", "")
    if len(password) < 12:
        sys.exit("Set ADMIN_PASSWORD (at least 12 characters) in .env")
    runner = service.Runner(os.environ.get("DATA_DIR", "/data"), os.environ)
    app = web.create_app(runner, password, static=Path(__file__).parent.parent / "static")
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8095")),
                log_level="warning")


if __name__ == "__main__":
    main()
