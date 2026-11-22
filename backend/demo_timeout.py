import httpx
print('httpx version:', httpx.__version__)
from fastapi import FastAPI
from fastapi.testclient import TestClient
import time, threading, asyncio

app = FastAPI()
@app.get('/slow')
async def slow_async():
    await asyncio.sleep(30)
    return {'ok': True}

client = TestClient(app)

# 1. timeout= kwarg on ASGITransport client.get
print('=== Test 1: timeout=2.0 on client.get ===')
start = time.perf_counter()
try:
    r = client.get('/slow', timeout=2.0)
    print('timeout= returned:', r.status_code, 'in', round(time.perf_counter()-start, 2), 's')
except Exception as e:
    print('timeout= raised:', type(e).__name__, 'in', round(time.perf_counter()-start, 2), 's')

# 2. thread + join guard
def guarded(client, url, timeout):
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
        raise TimeoutError(f'did not return within {timeout}s')
    if 'e' in res:
        raise res['e']
    return res['r']

print('\n=== Test 2: thread+join guard ===')
start = time.perf_counter()
try:
    r = guarded(client, '/slow', 2.0)
    print('guard returned:', r.status_code, 'in', round(time.perf_counter()-start, 2), 's')
except Exception as e:
    print('guard raised:', type(e).__name__, 'in', round(time.perf_counter()-start, 2), 's')
