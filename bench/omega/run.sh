#!/bin/sh
# Side-by-side benchmark harness comparing Fire (firec) and pure seeded Omega (omc).
# Supports macOS ARM64 (a64macos), Linux AArch64 (default ELF64), and Linux x86-64 (x86linux).
#
# Usage:
#   sh bench/omega/run.sh [path/to/omc]
#
# Optional environment variables:
#   OMC=/path/to/omc          Omega seeded compiler binary (overrides $1 / PATH lookup)
#   FIREC=/path/to/firec      Fire compiler binary (defaults to .fire-build/firec)
#   ROUNDS=9                  Timed rounds per workload (default 9, odd for clean median)
#   WORDS=/path/to/words.txt  Pre-cached levenshtein-words.txt (otherwise fetched + SHA-256 verified)
set -eu

cd "$(dirname "$0")/../.."
S="bench/omega"
W=".fire-build/omega"
mkdir -p "$W"

OMC="${OMC:-${1:-$(command -v omc || true)}}"
if [ -z "$OMC" ] || [ ! -x "$OMC" ]; then
  echo "error: pass path to seeded omc binary (e.g. sh bench/omega/run.sh /path/to/omc-macos)" >&2
  exit 2
fi

FIREC="${FIREC:-.fire-build/firec}"
if [ ! -x "$FIREC" ]; then
  sh bootstrap/build.sh --seed
fi

ROUNDS="${ROUNDS:-9}"
OS="$(uname -s)"
ARCH="$(uname -m)"
TARGET_HDR=""
case "$OS-$ARCH" in
  Darwin-arm64)  TARGET_HDR="target a64macos" ;;
  Linux-aarch64) TARGET_HDR="" ;;
  Linux-x86_64)  TARGET_HDR="target x86linux" ;;
  *)
    echo "error: unsupported host $OS-$ARCH (supported: Darwin-arm64, Linux-aarch64, Linux-x86_64)" >&2
    exit 1
    ;;
esac

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

compile_om() {
  src="$1"
  out="$2"
  if [ -n "$TARGET_HDR" ]; then
    { printf '%s\n' "$TARGET_HDR"; cat "$src"; } | "$OMC" > "$out"
  else
    "$OMC" < "$src" > "$out"
  fi
  chmod 755 "$out"
}

compile_fire() {
  src="$1"
  out="$2"
  "$FIREC" < "$src" > "$out.o"
  if nm -u "$out.o" 2>/dev/null | grep -q gmp; then
    FIRE_LINK_GMP=1 FIRE_PROFILE=release /bin/sh bootstrap/link.sh build "$out.o" "$out" >/dev/null 2>&1 || \
      cc "$out.o" -L/opt/homebrew/lib -L/usr/local/lib -lgmp -o "$out"
  else
    FIRE_PROFILE=release /bin/sh bootstrap/link.sh build "$out.o" "$out" >/dev/null
  fi
  chmod 755 "$out"
}

median_ms_from_ns_file() {
  sort -n "$1" | awk '
    { a[NR] = $1 }
    END {
      if (NR == 0) { print "NaN"; exit }
      mid = int((NR + 1) / 2)
      printf "%.2f", a[mid] / 1e6
    }'
}

time_wall() {
  bin="$1"
  want="$2"
  perl -MTime::HiRes=clock_gettime,CLOCK_MONOTONIC -e '
    my ($bin, $want, $rounds) = @ARGV;
    my $out = `$bin`;
    die "exec failed for $bin\n" if $? != 0;
    my @toks = split /\s+/, $out;
    my $got = $toks[-1] // "";
    die "FAIL parity for $bin: got=$got expected=$want\n" if $got ne $want;
    my @t;
    for (1..$rounds) {
      my $t0 = clock_gettime(CLOCK_MONOTONIC);
      $out = `$bin`;
      my $t1 = clock_gettime(CLOCK_MONOTONIC);
      die "exec failed for $bin\n" if $? != 0;
      @toks = split /\s+/, $out;
      $got = $toks[-1] // "";
      die "FAIL parity for $bin: got=$got expected=$want\n" if $got ne $want;
      push @t, ($t1 - $t0) * 1000.0;
    }
    @t = sort { $a <=> $b } @t;
    printf "%.2f", $t[int(@t/2)];
  ' "$bin" "$want" "$ROUNDS"
}

time_self_monons() {
  bin="$1"
  arg="$2"
  want="$3"
  out="$W/self.out"
  if [ -n "$arg" ]; then
    "$bin" "$arg" > "$out"
  else
    "$bin" > "$out"
  fi
  got="$(head -n 1 "$out" | tr -d '[:space:]')"
  if [ "$got" != "$want" ]; then
    echo "FAIL parity for $bin: got=$got expected=$want" >&2
    exit 1
  fi
  tail -n +2 "$out" > "$W/times.ns"
  median_ms_from_ns_file "$W/times.ns"
}

printf 'Host: %s %s\n' "$OS" "$ARCH"
printf 'Fire: %s (sha256 %s)\n' "$FIREC" "$(sha256_file "$FIREC")"
printf 'Omega: %s (sha256 %s)\n' "$OMC" "$(sha256_file "$OMC")"
printf 'Rounds: %s (median)\n\n' "$ROUNDS"

# Fetch or locate Ben Dicken's levenshtein-words.txt (72 words, 2,556 pairs)
WORDS="${WORDS:-}"
if [ -z "$WORDS" ]; then
  if [ -f ".fire-build/levenshtein/levenshtein-words.txt" ]; then
    WORDS=".fire-build/levenshtein/levenshtein-words.txt"
  else
    WORDS="$W/levenshtein-words.txt"
    if [ ! -f "$WORDS" ]; then
      curl -fsS --max-time 30 -o "$WORDS" \
        "https://raw.githubusercontent.com/bddicken/languages/48fce55eef1aab3d88cbc969ae0824d6fca31fcc/levenshtein/levenshtein-words.txt"
    fi
  fi
fi
WANT_WSHA="d56994d755a1c7f7e89a6a35994c58b448ea664e822fb8c81b30d7a7a34967cb"
GOT_WSHA="$(sha256_file "$WORDS")"
if [ "$GOT_WSHA" != "$WANT_WSHA" ]; then
  echo "error: levenshtein-words.txt sha256 mismatch: $GOT_WSHA != $WANT_WSHA" >&2
  exit 1
fi

printf '%-36s | %-12s | %-10s | %-10s\n' "Workload" "Checksum" "Fire (ms)" "Omega (ms)"
printf '%-36s-+-%-12s-+-%-10s-+-%-10s\n' "------------------------------------" "------------" "----------" "----------"

# W1: isqrt (20M)
compile_fire "$S/w1_isqrt.fire" "$W/w1_fire"
compile_om   "$S/w1_isqrt.om" "$W/w1_om_bin"
compile_om   "$S/w1_isqrt_clz.om" "$W/w1_om_clz"
compile_om   "$S/w1_isqrt_fsqrt.om" "$W/w1_om_fsqrt"
f1="$(time_wall "$W/w1_fire" "854373294")"
o1b="$(time_wall "$W/w1_om_bin" "854373294")"
o1c="$(time_wall "$W/w1_om_clz" "854373294")"
o1f="$(time_wall "$W/w1_om_fsqrt" "854373294")"
printf '%-36s | %-12s | %-10s | %-10s\n' "W1 isqrt (20M, binary search)" "854373294" "$f1" "$o1b"
printf '%-36s | %-12s | %-10s | %-10s\n' "W1 isqrt (20M, clz Newton)" "854373294" "$f1" "$o1c"
printf '%-36s | %-12s | %-10s | %-10s\n' "W1 isqrt (20M, fsqrt+int guard)" "854373294" "$f1" "$o1f"

# W2: ilog10 (10M)
compile_fire "$S/w2_ilog10.fire" "$W/w2_fire"
compile_om   "$S/w2_ilog10.om" "$W/w2_om_bsearch"
compile_om   "$S/w2_ilog10_clz.om" "$W/w2_om_clz"
f2="$(time_wall "$W/w2_fire" "108340083")"
o2b="$(time_wall "$W/w2_om_bsearch" "108340083")"
o2c="$(time_wall "$W/w2_om_clz" "108340083")"
printf '%-36s | %-12s | %-10s | %-10s\n' "W2 ilog10 (10M, bsearch)" "108340083" "$f2" "$o2b"
printf '%-36s | %-12s | %-10s | %-10s\n' "W2 ilog10 (10M, clz+LUT+CSEL)" "108340083" "$f2" "$o2c"

# W3: N-Queens N=9
compile_fire "$S/w3_queens9.fire" "$W/w3_fire"
compile_om   "$S/w3_queens9.om" "$W/w3_om"
f3="$(time_wall "$W/w3_fire" "352")"
o3="$(time_wall "$W/w3_om" "352")"
printf '%-36s | %-12s | %-10s | %-10s\n' "W3 N-Queens N=9" "352" "$f3" "$o3"

# W4: Stride-4 loop (20M)
compile_fire "$S/w4_stride.fire" "$W/w4_fire"
compile_om   "$S/w4_stride.om" "$W/w4_om"
f4="$(time_wall "$W/w4_fire" "875517672")"
o4="$(time_wall "$W/w4_om" "875517672")"
printf '%-36s | %-12s | %-10s | %-10s\n' "W4 stride-4 loop (20M)" "875517672" "$f4" "$o4"

# W5: Modexp (1M)
compile_fire "$S/w5_modexp.fire" "$W/w5_fire"
compile_om   "$S/w5_modexp.om" "$W/w5_om"
f5="$(time_wall "$W/w5_fire" "371891436")"
o5="$(time_wall "$W/w5_om" "371891436")"
printf '%-36s | %-12s | %-10s | %-10s\n' "W5 modexp (1M)" "371891436" "$f5" "$o5"

# W6: Levenshtein (72 words, 2,556 pairs, internal monons)
compile_om "$S/w6_lev.om" "$W/w6_om_scalar"
compile_om "$S/w6_lev_myers.om" "$W/w6_om_myers"
o6s="$(time_self_monons "$W/w6_om_scalar" "$WORDS" "554324")"
o6m="$(time_self_monons "$W/w6_om_myers" "$WORDS" "554324")"
printf '%-36s | %-12s | %-10s | %-10s\n' "W6 Levenshtein (3-row scalar DP)" "554324" "see lev.py" "$o6s"
printf '%-36s | %-12s | %-10s | %-10s\n' "W6 Levenshtein (64-bit Myers)" "554324" "see lev.py" "$o6m"

# W7: Adler-32 (64 MiB/pass, 1000 x 64 KiB, internal monons)
compile_om "$S/w7_adler.om" "$W/w7_om_byte"
compile_om "$S/w7_adler_u8.om" "$W/w7_om_u8"
compile_om "$S/w7_adler_neon.om" "$W/w7_om_neon"
o7b="$(time_self_monons "$W/w7_om_byte" "" "1295265896")"
o7u="$(time_self_monons "$W/w7_om_u8" "" "1295265896")"
o7n="$(time_self_monons "$W/w7_om_neon" "" "1295265896")"
printf '%-36s | %-12s | %-10s | %-10s\n' "W7 Adler-32 (byte loop)" "1295265896" "see adler" "$o7b"
printf '%-36s | %-12s | %-10s | %-10s\n' "W7 Adler-32 (8-byte scalar unroll)" "1295265896" "see adler" "$o7u"
printf '%-36s | %-12s | %-10s | %-10s\n' "W7 Adler-32 (128-bit SIMD 32B/iter)" "1295265896" "see adler" "$o7n"

printf '\nAll parity checks PASSED.\n'
