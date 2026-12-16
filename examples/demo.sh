#!/usr/bin/env bash
# Run the vendor-bills flow on a few test bills, approve one payment, and print its audit record.
# Needs the Reader demo (DEVIL_READER_DIR) and tesseract. Run from the repository root:  bash examples/demo.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
READER="${DEVIL_READER_DIR:-/mnt/project-files/reader-demo}"
WORK="$(mktemp -d)"
cd "$WORK"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
export DEVIL_FLOW_DB="sqlite:///$WORK/demo.db"
# The master key encrypts secrets and signs approval links. Keep the same key for the life of a database.
export DEVIL_FLOW_MASTER_KEY="${DEVIL_FLOW_MASTER_KEY:-$(python -m devil_flow keygen)}"

python - "$ROOT/examples/kaveri_config.json" "$READER" > config.json <<'EOF'
import json, sys
cfg = json.load(open(sys.argv[1]))
cfg["reader_dir"] = sys.argv[2]
cfg["reader_config"] = sys.argv[2] + "/config/client.json"
print(json.dumps(cfg))
EOF

python -m devil_flow init
python -m devil_flow publish "$ROOT/flows/vendor_bills.json" --by demo
python -m devil_flow start vendor_bills --tenant kaveri --config config.json \
  --files "$READER/testset/out/bills/BILL-00[1-5]*"
python -m devil_flow work | tee work.txt

echo; echo "== approving the first payment request =="
APPROVE=$(grep -m1 "approve: python" work.txt | sed 's/.*approve: //')
$APPROVE --note "checked against the paper bill"
python -m devil_flow work

echo; echo "== cases =="
python -m devil_flow cases
CASE=$(python -m devil_flow cases --status completed --limit 1 | awk '{print $1}')
echo; echo "== audit record of $CASE =="
python -m devil_flow verify "$CASE"
python -m devil_flow audit "$CASE" --out audit.md
head -60 audit.md
echo; echo "Files are in $WORK (Tally XML in tally_out/)"
