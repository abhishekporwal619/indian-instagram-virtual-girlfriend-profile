"""Weight sweep: how strongly does IP-Adapter hold the anchor face?

Renders the same pose from one anchor at several adapter weights and scores each result
against the anchor. Answers "is the weak similarity a weight problem or a pipeline problem?".
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.consistency import InsightFaceEmbedder  # noqa: E402
from app.services.image_client import ImageClient  # noqa: E402

ANCHOR = ROOT / "assets/personas/zoya-khan/reference/front.png"


def main() -> int:
    emb = InsightFaceEmbedder()
    anchor_vec = emb.embed(str(ANCHOR))
    client = ImageClient()
    out_dir = ROOT / "assets" / "_probe"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"anchor: {ANCHOR.name} ({ANCHOR.stat().st_size} bytes)")
    for w in (0.7, 1.0, 1.3):
        dest = out_dir / f"w{str(w).replace('.', '_')}.png"
        data = client.generate(
            "three-quarter portrait, soft window light, even studio backdrop",
            "nsfw, blurry", seed=4242, width=512, height=512,
            identity_mode="ip_adapter", reference_path=ANCHOR, ip_weight=w)
        dest.write_bytes(data)
        v = emb.embed(str(dest))
        cos = sum(a * b for a, b in zip(anchor_vec, v))
        print(f"  weight {w:<4} -> cosine vs anchor {cos:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
