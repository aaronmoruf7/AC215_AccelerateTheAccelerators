from datetime import datetime, timedelta, timezone

import pytest

from interviewer.configuration import Configuration
from interviewer.controller import InterviewController
from interviewer.providers import create_provider
from interviewer.retrieval import RetrievalService
from interviewer.storage import create_store


class Clock:
    def __init__(self):
        self.value = datetime(2026, 10, 18, 12, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += timedelta(seconds=seconds)


@pytest.fixture
def controller(tmp_path):
    url = f"sqlite:///{tmp_path}/test.sqlite"
    retrieval = RetrievalService(url)
    retrieval.ingest_cards()
    return InterviewController(
        create_store(url), retrieval, Configuration(), create_provider, clock=Clock()
    )
