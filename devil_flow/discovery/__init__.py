"""Discovery: staff interviews -> company map -> ranked problem list -> the owner's choice for the Architect.

Three agents: the Interviewer (interviewer.py), the Mapper (mapper.py) and the Diagnoser (diagnoser.py).
Start at service.Discovery. Try it with ``python -m devil_flow.discovery demo``.
"""
from .service import Discovery, NotAllowed, Viewer

__all__ = ["Discovery", "Viewer", "NotAllowed"]
