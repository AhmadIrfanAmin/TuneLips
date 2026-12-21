"""Contracts shared by the backend and GPU workers.

Both sides depend only on these models, never on each other's code. A breaking change
needs a new contract version module (``worker_v2``) and is not made to ``worker_v1``.
"""

from lipsync_contracts.worker_v1 import CONTRACT_VERSION

__all__ = ["CONTRACT_VERSION"]
