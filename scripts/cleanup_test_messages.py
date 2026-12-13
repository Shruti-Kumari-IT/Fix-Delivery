"""Remove the automated QA messages left in the support chat during testing (run once)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
os.chdir(Path(__file__).resolve().parent.parent / "backend")
from app.database import SessionLocal  # noqa: E402
from app.models import SupportMessage  # noqa: E402

db = SessionLocal()
rows = db.query(SupportMessage).filter(SupportMessage.body.like("Automated project check%") |
                                       SupportMessage.body.like("Automated check reply%")).all()
for r in rows:
    db.delete(r)
db.commit()
print(f"Removed {len(rows)} automated test message(s) from the support chat.")
