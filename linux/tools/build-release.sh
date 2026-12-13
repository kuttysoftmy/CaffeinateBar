#!/bin/sh
# Build the Linux release tarball on any systemd machine (used on dedi).
#
#   ./tools/build-release.sh [output.tar.gz]
#
# Runs the unit tests and a live self-test (takes/releases an inhibitor
# lock), then packages the app as CaffeinateBar-<version>-linux.tar.gz.
set -eu

cd "$(dirname -- "$0")/.."
VERSION=${VERSION:-1.0.0}
OUT=${1:-../CaffeinateBar-$VERSION-linux.tar.gz}

echo "== py_compile (python3) =="
python3 -m py_compile caffeinate_bar.py caffeinate_core.py linux_awake.py startup.py

echo "== unit tests =="
python3 -m unittest discover -s tests -v

echo "== self-test (real inhibitor lock) =="
python3 caffeinate_bar.py --self-test

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT INT TERM
DEST="$STAGE/CaffeinateBar-$VERSION-linux"
mkdir -p "$DEST/tests" "$DEST/tools"
cp caffeinate_bar.py caffeinate_core.py linux_awake.py startup.py "$DEST/"
cp install.sh run.sh README.md "$DEST/"
cp -R assets "$DEST/"
cp tests/test_linux.py "$DEST/tests/"
cp tools/build-release.sh "$DEST/tools/"
chmod +x "$DEST/install.sh" "$DEST/run.sh" "$DEST/tools/build-release.sh"
find "$DEST" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true

tar -czf "$OUT" -C "$STAGE" "CaffeinateBar-$VERSION-linux"
echo "built $OUT"
sha256sum "$OUT" 2>/dev/null || python3 -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest(), sys.argv[1])" "$OUT"
