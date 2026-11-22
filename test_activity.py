"""Test the activity function."""
import sys
sys.path.insert(0, '/HERMES/indian-instagram-virtual-girlfriend-profile/backend')

from app.services.activity import activity
from app.db import get_engine, session_scope

engine = get_engine()
with session_scope() as session:
    try:
        result = activity(session, limit=10)
        print(f"✓ activity() returned {len(result)} items")
        if result:
            print("\nFirst 3 activity items:")
            for item in result[:3]:
                print(f"  - {item['action']} by {item['actor']}: {item.get('persona', 'N/A')}")
    except Exception as e:
        print(f"✗ activity() failed: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
