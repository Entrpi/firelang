#!/bin/sh
# Assemble only the requested macOS arm64 or Linux (x64/arm64) Fire utilities.
set -eu
export LC_ALL=C
root=$1
scratch=$2
imports=$3
target=${4-}
host=$(uname -sm)
if [ -z "$target" ]; then
    case $host in
        'Darwin arm64') target=macos-arm64 ;;
        'Linux x86_64') target=linux-x64 ;;
        'Linux aarch64') target=linux-arm64 ;;
        *) echo 'tool runtime requires Apple Silicon or Linux (x64/arm64)' >&2; exit 1 ;;
    esac
fi
compiler=$root/.fire-build/firec
src=$root/examples/tools
runtime=$root/runtime/tools
work=$(mktemp -d "$scratch/tools.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

# Exclude agent cJSON helpers so tools need only the target C library.
sed '/^-- Use cJSON/,$d' "$root/harness/base.fire" > "$work/base.fire"

case $target in
    macos-arm64)
        os_sys=$runtime/sys_darwin.fire
        du_bulk=$runtime/du_bulk_darwin.fire
        target_flag= ;;
    linux-x64|linux-arm64)
        os_sys=$runtime/sys_linux.fire
        du_bulk=$runtime/du_bulk_linux.fire
        target_flag=--$target
        arch=x86_64
        if [ "$target" = linux-arm64 ]; then arch=aarch64; fi ;;
    *) echo "unsupported tool target: $target" >&2; exit 1 ;;
esac

compile_c() {
    csrc=$1
    cobj=$2
    if [ "$target" = macos-arm64 ]; then
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -O3 -c "$csrc" -o "$cobj"
    elif [ "$host" = "Linux $arch" ]; then
        "${CC:-cc}" -std=c11 -O3 -fPIC -Wall -Wextra -Werror -pthread -c "$csrc" -o "$cobj"
    else
        zig cc -target "${FIRE_TOOLS_ZIG_TRIPLE:-$arch-linux-gnu}" -std=c11 -O3 -fPIC -g0 -Wall -Wextra -Werror -pthread -c "$csrc" -o "$cobj"
    fi
}

if [ "$target" != macos-arm64 ]; then
    compile_c "$runtime/linux_sys.c" "$work/linux_sys.o"
fi

tree_source() {
    sed 's/if eq(name, "\.") || eq(name, "\.\.") then/if rtByte(name) = 46 then/' "$src/tree.fire" > "$work/tree.fire"
    grep -q 'if rtByte(name) = 46 then treeRead' "$work/tree.fire"
}
bulk_source() {
    sed -e 's/partial def duHidden(name: u64) : bool := false/partial def duHidden(name: u64) : bool := rtByte(name) = 46/' \
        -e "s/sys_fire_parallel/sys_fire_$1_apply/g" "$src/du_scan.fire" > "$work/du-$1.fire"
    grep -q 'partial def duHidden(name: u64) : bool := rtByte(name) = 46' "$work/du-$1.fire"
}

fault_source() {
    case $1 in
        lines|column|size|names|jcount|jsum) echo "$runtime/library.fire" ;;
        *) echo "$src/fault.fire" ;;
    esac
}

worker() {
    op=$1
    shift
    cat "$work/base.fire" "$os_sys" "$(fault_source "$op")" "$@" > "$work/worker.fire"
    "$compiler" ${target_flag:+"$target_flag"} --system "fire_${op}_worker" < "$work/worker.fire" > "$work/$op-worker.o"
    if [ "$target" = macos-arm64 ]; then
        sed -e "s/_fire_parallel/_fire_${op}_apply/g" -e "s/_fire_worker/_fire_${op}_worker/g" \
            "$src/parallel.s" > "$work/$op.s"
        /usr/bin/xcrun --sdk macosx clang -arch arm64 -c "$work/$op.s" -o "$work/$op-apply.o"
    else
        cat > "$work/$op-apply.c" <<EOF
#include <stdint.h>
extern void fire_parallel_run(uint64_t count, void *ctx, void (*worker)(void *, uint64_t));
extern void fire_${op}_worker(void *ctx, uint64_t index);
void fire_${op}_apply(uint64_t count, void *ctx) {
    fire_parallel_run(count, ctx, fire_${op}_worker);
}
EOF
        compile_c "$work/$op-apply.c" "$work/$op-apply.o"
    fi
}

norm_imports=$(printf '%s\n' "$imports" | awk 'NF {print $NF}')
for op in count sum find bytes select lines column size names jcount jsum; do
    case "
$norm_imports
" in
        *"
_fire_tools_$op
"*|*"
fire_tools_$op
"*) ;;
        *) continue ;;
    esac
    source=$work/$op.fire
    cat "$work/base.fire" "$os_sys" "$(fault_source "$op")" > "$source"
    case $op in lines|column|size|names|jcount|jsum) ;; *) cat "$runtime/common.fire" >> "$source" ;; esac
    case $op in
        count|lines)
            sed -e '/^partial def fgFile(/,$d' -e "s/sys_fire_parallel/sys_fire_${op}_apply/g" \
                "$src/fgrep.fire" >> "$source"
            worker "$op" "$src/grep_worker.fire"
            if [ "$target" = macos-arm64 ] && [ ! -f "$work/search.o" ]; then
                /usr/bin/xcrun --sdk macosx clang -arch arm64 -c "$src/search.s" -o "$work/search.o"
            fi ;;
        sum|column)
            sed -e '/^partial def run(/,$d' "$src/fawk.fire" >> "$source"
            grep -q 'let released := sys_free(p)' "$source" ;;
        find)
            tree_source
            cat "$work/tree.fire" >> "$source"
            sed '/^partial def main(/,$d' "$src/ffd.fire" >> "$source" ;;
        names)
            tree_source
            cat "$work/tree.fire" >> "$source" ;;
        bytes|size)
            tree_source
            bulk_source "$op"
            cat "$work/tree.fire" "$work/du-$op.fire" "$du_bulk" >> "$source"
            worker "$op" "$work/tree.fire" "$work/du-$op.fire" "$du_bulk" "$src/du_worker.fire" ;;
        select|jcount|jsum)
            sed '/^partial def cli(/,$d' "$src/fjq.fire" >> "$source"
            grep -q '^partial def documentFd(' "$source" ;;
    esac
    cat "$runtime/$op.fire" >> "$source"
    "$compiler" ${target_flag:+"$target_flag"} --system "fire_tools_$op" < "$source" > "$work/$op.o"
done
if [ "$target" = macos-arm64 ]; then
    /usr/bin/xcrun --sdk macosx libtool -static -o "$work/tools.a" "$work"/*.o
elif [ "$host" = "Linux $arch" ]; then
    ar rcs "$work/tools.a" "$work"/*.o
else
    zig ar rcs "$work/tools.a" "$work"/*.o
fi
mv -f "$work/tools.a" "$scratch/tools.a"
