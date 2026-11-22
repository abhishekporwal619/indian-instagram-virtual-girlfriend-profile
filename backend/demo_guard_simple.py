"""
Demonstrate the timeout guard with a simulated blocking endpoint.

This script:
1. Creates a FastAPI app with a blocking /slow endpoint.
2. Shows that TestClient ignores timeout= (hangs).
3. Shows that _get_with_timeout (thread + join) enforces bounded failure.

Run from: C:/HERMES/indian-instagram-virtual-girlfriend-profile/backend
"""
import sys
sys.path.insert(0, '.')

from fastapi import FastAPI
from fastapi.testclient import TestClient
import threading
import time
import asyncio

app = FastAPI()

@app.get("/slow")
async def slow():
    """Block for 5 seconds to simulate a regression."""
    await asyncio.sleep(5)
    return {"status": "done"}

client = TestClient(app)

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

# Demonstrate TestClient ignores timeout=
print("=== Test 1: TestClient ignores timeout= ===")
print("Calling client.get('/slow', timeout=2.0) ...")
print("(This will hang for ~5 seconds because ASGITransport ignores timeout=)")
print()

start = time.perf_counter()
try:
    r = client.get("/slow", timeout=2.0)  # This hangs
    elapsed = time.perf_counter() - start
    print(f"UNEXPECTED: Returned after {elapsed:.3f}s: {r.json()}")
except Exception as e:
    elapsed = time.perf_counter() - start
    print(f"Exception after {elapsed:.3f}s: {type(e).__name__}: {e}")

print()
print("=== Test 2: _get_with_timeout enforces bounded failure ===")
print("Calling _get_with_timeout(client, '/slow', 2.0) ...")
print("(This will raise TimeoutError in ~2 seconds)")
print()

start = time.perf_counter()
try:
    r = _get_with_timeout(client, "/slow", 2.0)
    elapsed = time.perf_counter() - start
    print(f"UNEXPECTED: Returned after {elapsed:.3f}s: {r.json()}")
except TimeoutError as e:
    elapsed = time.perf_counter() - start
    print(f"SUCCESS: TimeoutError raised after {elapsed:.3f}s")
    print(f"Message: {e}")
    if elapsed < 2.5:
        print("✓ Guard works: bounded failure in acceptable time")
    else:
        print("✗ Guard failed: took too long")
except Exception as e:
    elapsed = time.perf_counter() - start
    print(f"ERROR: Unexpected exception {type(e).__name__}: {e}")

print()
print("=== Demo complete ===")
