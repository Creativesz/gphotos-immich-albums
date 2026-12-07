import logging
import os
from pathlib import Path

import uvicorn

from . import account, service, web


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.umask(0o077)
    data = os.environ.get("DATA_DIR", "/data")
    login = account.Account(data)
    # Installations from before the setup page keep their password, as user "admin".
    password = os.environ.get("ADMIN_PASSWORD", "")
    if len(password) >= account.MIN_PASSWORD:
        login.create("admin", password)
    runner = service.Runner(data, os.environ)
    app = web.create_app(runner, login, static=Path(__file__).parent.parent / "static")
    if not login.exists():
        logging.warning("No account yet: open the web page now and finish the setup. Until then anyone who "
                        "can reach the page can create it.")
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8095")),
                log_level="warning")


if __name__ == "__main__":
    main()
