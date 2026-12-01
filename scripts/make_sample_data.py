"""Write the small sample dataset committed under data/sample (seed 42, 2,000 transactions)."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fintech_platform.config import load_config  # noqa: E402
from fintech_platform.data_generation.generator import generate_raw_data  # noqa: E402

out = ROOT / "data" / "sample"
shutil.rmtree(out, ignore_errors=True)
cfg = load_config(overrides={"generation": {"n_customers": 400, "n_merchants": 60, "n_transactions": 2000, "days": 30,
                                            "patterns": {"high_value_txns": 8, "repeated_bursts": 4,
                                                         "failed_payment_bursts": 4, "abnormal_refund_customers": 4}}})
m = generate_raw_data(cfg, out)
print(f"Sample written to {out}: {m['row_counts']}")
