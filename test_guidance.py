"""Verify the guidance function works at runtime."""
import sys
sys.path.insert(0, '/HERMES/indian-instagram-virtual-girlfriend-profile/backend')

from app.services.coach import guidance
from app.db import get_engine, session_scope

engine = get_engine()
with session_scope() as session:
    try:
        result = guidance(session)
        print(f"✓ guidance() returned {len(result)} items")
        if result:
            print("\nFirst 3 guidance items:")
            for item in result[:3]:
                print(f"  - {item['title']}: {item['level']} (scope: {item['scope']})")
    except Exception as e:
        print(f"✗ guidance() failed: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
