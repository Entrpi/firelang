#!/bin/sh
# Publishable archive of the same allowlisted kit as ./firec code package.
set -eu
export LC_ALL=C TZ=UTC COPYFILE_DISABLE=1
umask 022
[ "$#" = 1 ] && [ -n "$1" ] || { echo 'usage: tools/package_executables.sh NEW_DIRECTORY' >&2; exit 2; }
case $1 in /*) out=$1 ;; *) out=$PWD/$1 ;; esac
[ ! -e "$out" ] && [ ! -L "$out" ] || { echo 'Choose a new directory.' >&2; exit 2; }
cd "$(dirname "$0")/.."
[ "$(uname -sm)" = 'Darwin arm64' ] || { echo 'Requires an Apple Silicon Mac.' >&2; exit 1; }
version=$(cat VERSION)
case $version in ''|*[!0-9.]*) echo 'Expected a numeric release in VERSION.' >&2; exit 1 ;; esac
name=fire-executables-$version-macos-arm64
mkdir -p "$(dirname "$out")"
work=$(mktemp -d "$(dirname "$out")/.fire-executables.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
./firec code package "$work/$name" >/dev/null

# Archive only listed files, including the hidden compiler, with stable metadata.
cd "$work"
mkdir release
set -- "$name/SHA256SUMS"
while read -r _ path; do
    set -- "$@" "$name/${path#./}"
done < "$name/SHA256SUMS"
touch -t 200001010000 "$@"
/usr/bin/tar --format=ustar --uid 0 --gid 0 --uname root --gname root -cf archive.tar "$@"
/usr/bin/gzip -nc archive.tar > "release/$name.tar.gz"
(cd release && /usr/bin/shasum -a 256 "$name.tar.gz" > SHA256SUMS && /usr/bin/shasum -a 256 -c SHA256SUMS)
cd /
[ ! -e "$out" ] && [ ! -L "$out" ] || exit 2
mv "$work/release" "$out"
echo "Packaged Fire executables in $out/$name.tar.gz"
