#!/bin/sh
# Pack data/ into the CI data asset: .github/data-asset/build.sh <data dir> <name>
# Writes <name>.tar.gz and <name>.tar.gz.sha256. The same files give the same archive (sorted,
# fixed owner and time, gzip without a name or time), so its sha256 can be checked on a rebuild.
set -eu
data=$1 name=$2
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/$name"
for f in skills.parquet texts.parquet labels.parquet occupations.parquet occupation_skill_relations.parquet \
         embeddinggemma_en_labels_desc_e4d6efad9018.npy embeddinggemma_en_names_ffda2e52f1f3.npy; do
  cp "$data/$f" "$tmp/$name/"
done
cp "$here/README.md" "$tmp/$name/"
(cd "$tmp/$name" && sha256sum -- *.parquet *.npy README.md > SHA256SUMS)
tar -C "$tmp" --sort=name --owner=0 --group=0 --numeric-owner --mtime='2026-12-05 00:00Z' \
    -cf - "$name" | gzip -n -6 > "$name.tar.gz"
sha256sum "$name.tar.gz" > "$name.tar.gz.sha256"
cat "$name.tar.gz.sha256"
