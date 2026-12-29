#!/bin/sh
# Rebuild only in the consuming runner. The producer sends its digest,
# including on a stale pin, never the executable.
set -eu
[ "$#" -gt 0 ] || exit 1
CARGO_TARGET_DIR=$(mktemp -d)
export CARGO_TARGET_DIR
for part do
    case "$part" in
        dialog) expected=$DIALOG ;;
        winpad) expected=$WINPAD ;;
        guard) expected=$GUARD ;;
        bar) expected=$BAR ;;
        ear) expected=$EAR ;;
        *) exit 1 ;;
    esac
    [ "${#expected}" = 64 ] || exit 1
    sh "test/${part}_build.sh"
    bin=$CARGO_TARGET_DIR/x86_64-unknown-linux-gnu/release/spark-$part
    mkdir "$part-build"
    out=$part-build/spark-$part
    install -m 755 "$bin" "$out"
    # A container action runs as root even for a host job.
    chown --reference=test/ci_builds.sh "$out"
    got=$(sha256sum "$out")
    [ "${got%% *}" = "$expected" ] || { echo "runner rebuild mismatch for $part"; exit 1; }
done
