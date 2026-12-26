"""Everything test_agent_loop.py asks of our own loop, asked again of the same agents in a closed room."""
import os

import pytest

from devil_flow import agent_room as room
from devil_flow.errors import StepError
from test_agent_loop import *  # noqa: F401,F403
from test_agent_loop import model as _model


@pytest.fixture(scope="module", autouse=True)
def _a_room_can_be_built():
    try:
        room.try_to_break_out()
    except StepError as e:
        if os.environ.get("DEVIL_ROOM_MUST"):
            raise
        pytest.skip(e.message)


@pytest.fixture
def model(_model, monkeypatch):
    monkeypatch.delenv("DEVIL_AGENT_RUNNER")  # a room is what runs when nothing else is said
    return _model
