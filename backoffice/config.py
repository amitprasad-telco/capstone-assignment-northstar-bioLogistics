"""Back-office settings: where the snapshot lives and which day it represents."""
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data" / "client_data"
EXPORTS_DIR = DATA_DIR / "structured_exports"
POLICIES_DIR = DATA_DIR / "policies_and_sops"
INBOX_DIR = DATA_DIR / "incoming_tickets"
# The HR cover rota is not in the client export; it is seeded from MEMO-2026-11 (who covers whom, and until when).
ROTA_PATH = Path(__file__).resolve().parent / "data" / "rota" / "staff_cover.csv"

# Every export is a point-in-time snapshot taken on this day (00_DATA_HANDOVER_NOTE.txt).
SNAPSHOT_DATE = "2026-12-01"
DEFAULT_CLOCK = datetime(2026, 12, 1, 16, 0, tzinfo=timezone.utc)
