"""Optional offline person counting on one authorized or synthetic still image.

The service does not import this package. Pillow and ONNX Runtime are loaded
only when a count is requested; see requirements-vision.txt and the README.
No faces, biometrics, tracking, crops or image storage.
"""
from .counter import PersonCounter, VisionCount

__all__ = ["PersonCounter", "VisionCount"]
