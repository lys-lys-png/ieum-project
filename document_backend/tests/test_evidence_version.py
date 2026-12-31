import os
from unittest.mock import Mock

from scripts.check_evidence_version import check
from tests.test_api import setup
from worker.demo import DOC, seed


def test_read_only_version_check(setup):
    root, _ = setup
    url = os.environ["DATABASE_URL"]
    encoder = Mock()
    encoder.passage.return_value = [1.] + [0.] * 383
    assert not check(url, DOC, 1)["valid"]
    seed(url, root, encoder)
    assert check(url, DOC, 1) == {"valid": True, "chunks": 2, "reason": "OK"}
    assert check(url, DOC, 2)["reason"] == "DOCUMENT_NOT_CURRENT_READY"
