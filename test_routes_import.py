"""Test that routes are properly mounted."""
import sys
sys.path.insert(0, '/HERMES/indian-instagram-virtual-girlfriend-profile/backend')

from app.main import app

# Check if /api routes are registered by listing all routes with their prefix
all_routes = [(getattr(r, 'path', 'INLINE'), getattr(r, 'name', 'unnamed')) for r in app.routes]
api_routes = [path for path, name in all_routes if '/api' in path or path == 'INLINE']
print(f"Number of /api routes: {len(api_routes)}")
print("\nRegistered /api routes:")
for route in sorted(set(api_routes)):
    print(f"  {route}")

# Try importing the routes module
try:
    from app.api import routes
    print("\n✓ routes.py imports successfully")
except Exception as e:
    print(f"\n✗ routes.py import failed: {e}")

# Try importing models
try:
    from app import models
    print("✓ models.py imports successfully")
except Exception as e:
    print(f"✗ models.py import failed: {e}")

# Try importing services
try:
    from app import services
    print("✓ services module imports successfully")
except Exception as e:
    print(f"✗ services import failed: {e}")
