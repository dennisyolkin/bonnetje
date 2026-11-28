import pytest

from bonnetje.service import Bonnetje


@pytest.fixture
def svc(tmp_path):
    return Bonnetje(tmp_path)
