"""The app as a test reaches it: this computer's address, with or without the token of this start."""
from fastapi.testclient import TestClient

import server

BASE = "http://127.0.0.1:8765"


def client(**kw) -> TestClient:
    """The page opened from the app's icon: the launcher's link left the token in a cookie."""
    return TestClient(server.app, base_url=BASE, cookies={server.TOKEN_COOKIE: server.TOKEN}, **kw)


def stranger(**kw) -> TestClient:
    """The same address without the token: another user of this computer, or a page opened some other way."""
    return TestClient(server.app, base_url=BASE, **kw)
