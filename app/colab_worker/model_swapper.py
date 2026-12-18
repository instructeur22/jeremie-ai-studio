"""Shim de compatibilité temporaire réexportant app.local_worker.model_swapper."""

from __future__ import annotations

from app.local_worker.model_swapper import (
    TORCH_AVAILABLE as TORCH_AVAILABLE,
)
from app.local_worker.model_swapper import (
    CUDAOutOfMemoryError as CUDAOutOfMemoryError,
)
from app.local_worker.model_swapper import (
    DefaultCudaBackend as DefaultCudaBackend,
)
from app.local_worker.model_swapper import (
    ModelSwapper as ModelSwapper,
)
from app.local_worker.model_swapper import (
    ModelSwapperError as ModelSwapperError,
)
from app.local_worker.model_swapper import (
    ModelSwapperOOMError as ModelSwapperOOMError,
)
from app.local_worker.model_swapper import (
    ModelSwapperState as ModelSwapperState,
)

__all__ = [
    "TORCH_AVAILABLE",
    "CUDAOutOfMemoryError",
    "ModelSwapperError",
    "ModelSwapperOOMError",
    "ModelSwapperState",
    "DefaultCudaBackend",
    "ModelSwapper",
]
