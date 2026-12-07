#!/usr/bin/env bash
# Download the KuaiRec dataset (CC BY-SA 4.0, https://kuairec.com) into data/raw/kuairec.
set -euo pipefail
cd "$(dirname "$0")/.."
DEST=data/raw
URL="https://zenodo.org/records/18164998/files/KuaiRec.zip?download=1"

if [ -f "$DEST/kuairec/data/big_matrix.csv" ]; then
  echo "KuaiRec already present in $DEST/kuairec"
  exit 0
fi
mkdir -p "$DEST"
echo "downloading KuaiRec (432 MB)"
curl -fL --retry 3 -o "$DEST/KuaiRec.zip" "$URL"
unzip -q -o "$DEST/KuaiRec.zip" -d "$DEST"
mv "$DEST/KuaiRec 2.0" "$DEST/kuairec"
rm "$DEST/KuaiRec.zip"
ls -lh "$DEST/kuairec/data"
