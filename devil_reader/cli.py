"""Read every bill in a folder.

python3 -m devil_reader.cli BILLS_DIR OUT_DIR [--engine rules|claude] [--config config/client.json]
Writes one JSON per bill, bills.csv (everything, with status) and tally_import.xml (only bills that passed).
"""
import argparse
import json
import os

from .reader import Reader, load_config
from .tally import write_csv, write_tally_xml


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bills")
    ap.add_argument("out")
    ap.add_argument("--engine", default="rules", choices=["rules", "claude"])
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "..", "config", "client.json"))
    a = ap.parse_args()
    cfg = load_config(a.config)
    reader = Reader(cfg, engine=a.engine)
    os.makedirs(os.path.join(a.out, "results"), exist_ok=True)
    results = []
    for name in sorted(os.listdir(a.bills)):
        if os.path.splitext(name)[1].lower() not in (".pdf", ".jpg", ".jpeg", ".png", ".webp"):
            continue
        r = reader.read(os.path.join(a.bills, name), bill_id=os.path.splitext(name)[0])
        results.append(r)
        with open(os.path.join(a.out, "results", r["bill_id"] + ".json"), "w") as fh:
            json.dump(r, fh, indent=2, ensure_ascii=False)
        print(f"{r['bill_id']}: {'NEEDS REVIEW - ' + '; '.join(r['human_reasons']) if r['needs_human'] else 'ready for Tally'}")
    write_csv(results, os.path.join(a.out, "bills.csv"))
    write_tally_xml([r for r in results if not r["needs_human"]], cfg["tally"], os.path.join(a.out, "tally_import.xml"))


if __name__ == "__main__":
    main()
