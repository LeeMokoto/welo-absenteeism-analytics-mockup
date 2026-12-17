"""Run the capacity prototype end to end.

    python -m capacity --config configs/capacity_garment.yaml
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from .adapters import ADAPTERS
from .compute import CapacityParams
from .validate import run


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    cfg = yaml.safe_load(Path(args.config).read_text())

    df = ADAPTERS[cfg["source"]["adapter"]](cfg["source"]["path"])
    params = CapacityParams(**cfg.get("params", {}))
    cap, report = run(df, params, seed=cfg.get("random_seed", 7))
    report["run_name"] = cfg["run_name"]

    series = Path(cfg["output"]["series_csv"])
    series.parent.mkdir(parents=True, exist_ok=True)
    cap.to_csv(series, index=False)
    rep = Path(cfg["output"]["report_json"])
    rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text(json.dumps(report, indent=2))

    f = report["forecast"]
    print(f"{report['rows']} crew-days, {report['crews']} crews, {report['days']} days")
    print(f"mean capacity ratio {report['mean_capacity_ratio']}")
    for dept, n in report["calibration"]["by_department"].items():
        print(f"fatigue slope {dept}: applied={n['applied']} ({n['reason']})")
    print(f"holdout MAE baseline {f['baseline_mae']}, health drivers {f['health_drivers_mae']} "
          f"({f['health_drivers_mae_change_pct']}%), all drivers {f['all_drivers_mae']} "
          f"({f['all_drivers_mae_change_pct']}%)")
    print(f"wrote {series} and {rep}")


if __name__ == "__main__":
    main()
