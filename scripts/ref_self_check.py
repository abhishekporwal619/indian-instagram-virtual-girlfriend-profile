"""Diagnostic: how consistent are the canonical reference views among themselves?"""
import itertools
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.db import init_db  # noqa: E402
from app.main import seed_personas  # noqa: E402
from app.models import IdentityKit, Persona  # noqa: E402
from app.services.consistency import InsightFaceEmbedder  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from app.db import get_engine  # noqa: E402


def main() -> None:
    init_db()
    seed_personas()
    emb = InsightFaceEmbedder()
    with Session(get_engine()) as s:
        for p in s.exec(select(Persona)).all():
            kit = s.exec(
                select(IdentityKit).where(IdentityKit.persona_id == p.id,
                                          IdentityKit.status == "active")
            ).first()
            views = (kit.canonical_refs or {}).get("views", [])
            if not views:
                print(f"{p.slug}: no refs")
                continue
            vecs = []
            for v in views:
                path = ROOT / v
                if not path.exists():
                    print(f"  MISSING {v}")
                    continue
                vecs.append((Path(v).stem, emb.embed(str(path))))
            pairs = []
            for (na, va), (nb, vb) in itertools.combinations(vecs, 2):
                dot = sum(a * b for a, b in zip(va, vb))
                pairs.append((dot, na, nb))
            pairs.sort(reverse=True)
            best = pairs[0][0] if pairs else 0
            worst = pairs[-1][0] if pairs else 0
            mean = sum(x[0] for x in pairs) / len(pairs) if pairs else 0
            print(f"{p.slug}: {len(vecs)} views  ref-vs-ref  min={worst:.3f} "
                  f"mean={mean:.3f} max={best:.3f}")
            for d, na, nb in pairs[:3]:
                print(f"    {na} vs {nb}: {d:.3f}")


if __name__ == "__main__":
    main()
