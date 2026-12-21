"""GPU-side code: model adapters, device detection and (later) the worker loop.

Nothing in this package may import a model framework (torch, MuseTalk, ...) at module
import time. Heavy imports happen inside the adapter that needs them.
"""

__version__ = "0.1.0"
