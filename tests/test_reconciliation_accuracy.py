"""End-to-end accuracy against the generator's ground truth."""
import pandas as pd


def test_reconciliation_matches_ground_truth_exactly(wh, truth):
    res = wh.execute("select transaction_id, recon_status from recon.reconciliation_results").df()
    m = truth["reconciliation"].merge(res, on="transaction_id", how="outer", indicator=True)
    assert (m["_merge"] == "both").all(), "universe differs from ground truth"
    wrong = m[m["expected_status"] != m["recon_status"]]
    assert wrong.empty, f"{len(wrong)} misclassified:\n{wrong.head()}"


def test_every_status_class_is_exercised(wh):
    got = set(wh.execute("select distinct recon_status from recon.reconciliation_results").df().recon_status)
    assert got == {"MATCHED", "AMOUNT_MISMATCH", "MISSING_IN_GATEWAY", "MISSING_IN_LEDGER", "MISSING_IN_BANK",
                   "DUPLICATE", "DELAYED_SETTLEMENT"}


def test_per_class_recall_and_precision(wh, truth):
    res = wh.execute("select transaction_id, recon_status from recon.reconciliation_results").df()
    m = truth["reconciliation"].merge(res, on="transaction_id")
    report = pd.crosstab(m.expected_status, m.recon_status)
    for status in report.index:
        assert report.loc[status, status] == report.loc[status].sum()  # recall 1.0
        assert report.loc[status, status] == report[status].sum()      # precision 1.0
