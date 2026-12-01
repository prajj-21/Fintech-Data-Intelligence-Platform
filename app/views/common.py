"""Shared helpers for views."""
from __future__ import annotations

import data_access as da
import theme


def header(title: str, subtitle: str) -> None:
    k = da.kpis()
    run = da.last_run()
    meta = [f"Period {str(k['period_start'])[:10]} to {str(k['period_end'])[:10]}"]
    if run:
        meta.append(f"Run {run['run_id']}")
    theme.page_header(title, subtitle, meta)
