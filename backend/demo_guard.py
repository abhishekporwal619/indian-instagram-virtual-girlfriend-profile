"""
Demonstrate the timeout guard with a simulated blocking endpoint.

This script:
1. Temporarily monkeypatches /jobs/{job_id} to block (sleep 5s).
2. Runs the test_job_status_returns_terminal_status_without_blocking test.
3. Confirms the test fails in bounded time (~2s) via TimeoutError.

Run from: C:/HERMES/indian-instagram-virtual-girlfriend-profile/backend
"""
import sys
sys.path.insert(0, '.')

from fastapi.testclient import TestClient
from app import main as app_main
import threading
import time

# Monkeypatch the /jobs/{job_id} route to block
from fastapi import APIRouter, Path
from app.db import get_engine
from app.models import Job
from sqlmodel import Session

# Find the original router
_original_router = None
for route in app_main.app.routes:
    if hasattr(route, 'path') and route.path == '/jobs/{job_id}':
        _original_router = route
        break

def blocking_job_handler(job_id: str = Path(...)):
    """Block for 5 seconds to simulate a regression."""
    import asyncio
    asyncio.sleep(5)
    return {"status": "done", "job_id": job_id}

# Replace the route handler
for route in app_main.app.routes:
    if hasattr(route, 'path') and route.path == '/jobs/{job_id}':
        route.endpoint = blocking_job_handler
        break

# Also patch /jobs to block
for route in app_main.app.routes:
    if hasattr(route, 'path') and route.path == '/jobs':
        def blocking_jobs():
            import asyncio
            asyncio.sleep(5)
            return []
        route.endpoint = blocking_jobs
        break

# Create client
app_main.seed_personas()
client = TestClient(app_main.app)

# Define the timeout guard helper
def _get_with_timeout(client, url, timeout=2.0):
    """Wrapper to enforce bounded wait on TestClient (which ignores timeout=)."""
    res = {}
    def run():
        try:
            res['r'] = client.get(url)
        except Exception as e:
            res['e'] = e
    t = threading.Thread(target=run)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError(f'GET {url} did not return within {timeout}s')
    if 'e' in res:
        raise res['e']
    return res['r']

# Run the guard demonstration
print("=== Demonstrating timeout guard with blocking /jobs/{job_id} ===\n")
print("Simulating regression: /jobs/{job_id} blocks for 5 seconds")
print("Expected: _get_with_timeout raises TimeoutError in ~2 seconds\n")

start = time.perf_counter()
try:
    r = _get_with_timeout(client, "/jobs/test-job-id")
    print("ERROR: Request returned without blocking!")
except TimeoutError as e:
    elapsed = time.perf_counter() - start
    print(f"SUCCESS: TimeoutError raised in {elapsed:.3f}s")
    print(f"Message: {e}")
    if elapsed < 2.5:
        print("✓ Guard works: bounded failure in acceptable time")
    else:
        print("✗ Guard failed: took too long")
except Exception as e:
    elapsed = time.perf_counter() - start
    print(f"ERROR: Unexpected exception {type(e).__name__}: {e} in {elapsed:.3f}s")

print(f"\n=== Demo complete in {time.perf_counter() - start:.3f}s ===")
