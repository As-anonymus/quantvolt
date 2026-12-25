import os
import tempfile

# Tests must never touch the user's real database.
os.environ["QT_DATA_DIR"] = tempfile.mkdtemp(prefix="qt-test-")
os.environ.pop("QT_DATABASE_URL", None)
os.environ["QT_BACKGROUND"] = "false"

import pytest

from qt.db import Base, engine


@pytest.fixture(autouse=True)
def fresh_db():
    import qt.models  # noqa: F401
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    from qt.quant import custom
    custom.load({})
