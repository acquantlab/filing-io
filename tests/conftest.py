"""Every test runs with its own data directory, no AI key and no accounts service; `signed_in` stands in for Supabase."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["FILINGIO_DATA_DIR"] = tempfile.mkdtemp(prefix="filingio-test-")
os.environ["FILINGIO_SECRET"] = "test-secret"
for var in ("OPENROUTER_API_KEY", "SUPABASE_URL", "SUPABASE_ANON_KEY", "FILINGIO_ADMIN_IDS", "FILINGIO_HOSTS"):
    os.environ.pop(var, None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402


@pytest.fixture
def signed_in(monkeypatch, tmp_path):
    """Bearer tokens "user:<id>" and "admin:<id>" are accepted as that user; usage counts go to a fresh database."""
    import auth
    import usage

    def verify(token):
        kind, _, uid = token.partition(":")
        if kind in ("user", "admin", "pro") and uid:
            return auth.User(id=uid, email=f"{uid}@example.com", plan="pro" if kind == "pro" else "free", admin=kind == "admin")
        return None
    monkeypatch.setattr(auth, "verify", verify)
    monkeypatch.setattr(usage, "DB", tmp_path / "usage.db")
    return lambda uid="alice", kind="user": {"Authorization": f"Bearer {kind}:{uid}"}


@pytest.fixture(autouse=True)
def fresh_ip_limits(monkeypatch):
    """The per-IP limits start from zero in every test (all test requests come from the same address)."""
    import usage
    monkeypatch.setattr(usage.limiter, "_hits", {})
