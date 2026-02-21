import pytest

from testing import TestAcquire


@pytest.fixture
def acquire():
  """Fresh TestAcquire for each test."""
  return TestAcquire()
