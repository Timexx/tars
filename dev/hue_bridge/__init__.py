"""A simulated Philips Hue bridge (CLIP API v2) for demo homes, tests and screenshots."""

from .server import BRIDGE, create_app

__all__ = ["BRIDGE", "create_app"]
