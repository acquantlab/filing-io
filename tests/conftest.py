"""Every test runs with its own home and data directory, and no AI: no key, no sign-in, no command-line AI found."""
import os
import sys
import tempfile
from pathlib import Path

home = tempfile.mkdtemp(prefix="filingio-test-")
os.environ["FILINGIO_HOME"] = home
os.environ["FILINGIO_DATA_DIR"] = os.path.join(home, "data")
os.environ["FILINGIO_SECRET"] = "test-secret"
for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENROUTER_API_KEY", "FILINGIO_SEC_UA"):
    os.environ.pop(var, None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_ai(monkeypatch):
    """No AI unless a test chooses one: settings start empty, no command-line AI or Claude sign-in is found."""
    from analyst import ai, config, settings
    monkeypatch.setattr(config, "SETTINGS_FILE", Path(tempfile.mkdtemp(prefix="filingio-settings-")) / "settings.json")
    monkeypatch.setattr(ai, "cli_path", lambda name: None)
    monkeypatch.setattr(ai, "_ant_signed_in", lambda: False)
    yield settings
