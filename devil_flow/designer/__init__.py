"""The Designer: a brief in plain words becomes a checked design.."""
from .checks import Finding, check_design
from .studio import KINDS, Studio

__all__ = ["KINDS", "Finding", "Studio", "check_design"]
