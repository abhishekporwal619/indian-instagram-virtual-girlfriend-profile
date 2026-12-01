"""API package — one router per domain, all mounted under /api (docs/APP_INTEGRATION_PLAN.md section 3)."""

from .audit import router as audit_router
from .blender import router as blender_router
from .browser import router as browser_router
from .core import router as core_router
from .library import router as library_router
from .management import router as management_router

__all__ = ["audit_router", "blender_router", "browser_router", "core_router", "library_router", "management_router"]
