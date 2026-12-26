import pytest

from app import app
from store import store


@pytest.fixture
def client():
    store.reset()
    app.config["TESTING"] = True
    app.config["SECRET_KEY"] = "dev-secret"
    with app.test_client() as test_client:
        yield test_client
