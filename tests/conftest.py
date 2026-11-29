import pytest

from aquaguard.detector import train_model


@pytest.fixture(scope="session")
def model():
    """One trained model shared across the test session (training takes a moment)."""
    return train_model()
