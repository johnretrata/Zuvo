import os
import sys
import tempfile
from pathlib import Path

os.environ["BAIXADOR_DADOS"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]

import pytest
from servidor import Site


@pytest.fixture
def site():
    s = Site()
    yield s
    s.fechar()
