"""API package — one router per domain, all mounted under /api (docs/APP_INTEGRATION_PLAN.md §3)."""

from .core import router as core_router
from .library import router as library_router
from .management import router as management_router
from .audit import router as audit_router
from .blender import router as blender_router

__all__ = ["core_router", "library_router", "management_router", "audit_router", "blender_router"]
