#!/bin/sh
# Assemble only the requested Darwin arm64 Fire utilities. All source in
# the system profile comes from the checkout. Programs supply data at run time.
set -eu
export LC_ALL=C
root=$1
scratch=$2
imports=$3
compiler=$root/.fire-build/firec
src=$root/examples/tools
runtime=$root/runtime/tools
work=$(mktemp -d "$scratch/tools.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

# The system profile exports one function per object. Exclude the agent
# and its JSON helpers so non-JSON programs need only the system library.
sed '/^-- Use cJSON/,$d' "$root/harness/base.fire" > "$work/base.fire"

# Use the standalone walkers with pinned parents. Skip hidden entries on
# both the readdir and getattrlistbulk paths, including worker threads.
tree_source() {
    sed 's/if eq(name, "\.") || eq(name, "\.\.") then/if rtByte(name) = 46 then/' "$src/tree.fire" > "$work/tree.fire"
    grep -q 'if rtByte(name) = 46 then treeRead' "$work/tree.fire"
}
bulk_source() {
    sed -e 's/let next := if file then/let next := if rtByte(name) = 46 then acc else if file then/' \
        -e 's/sys_fire_parallel/sys_fire_bytes_apply/g' "$src/du_scan.fire" > "$work/du.fire"
    grep -q 'if rtByte(name) = 46 then acc' "$work/du.fire"
}

# Give each worker pair private entry points. Map dispatch can coexist with
# both parallel counters in the same program.
worker() {
    op=$1
    shift
    cat "$work/base.fire" "$@" > "$work/worker.fire"
    "$compiler" --system "fire_${op}_worker" < "$work/worker.fire" > "$work/$op-worker.o"
    sed -e "s/_fire_parallel/_fire_${op}_apply/g" -e "s/_fire_worker/_fire_${op}_worker/g" \
        "$src/parallel.s" > "$work/$op.s"
    /usr/bin/xcrun --sdk macosx clang -arch arm64 -c "$work/$op.s" -o "$work/$op-apply.o"
}

for op in count sum find bytes select; do
    case "
$imports
" in
        *"
_fire_tools_$op
"*) ;;
        *) continue ;;
    esac
    source=$work/$op.fire
    cat "$work/base.fire" "$runtime/common.fire" > "$source"
    case $op in
        count)
            sed -e '/^partial def fgFile(/,$d' -e 's/sys_fire_parallel/sys_fire_count_apply/g' \
                "$src/fgrep.fire" >> "$source"
            worker count "$src/grep_worker.fire"
            /usr/bin/xcrun --sdk macosx clang -arch arm64 -c "$src/search.s" -o "$work/search.o" ;;
        sum)
            # The scanner can realloc the input buffer. Release its final
            # pointer on EOF instead of relying on CLI process teardown.
            sed -e '/^partial def run(/,$d' \
                -e 's/if got = 0 then ptr(rtRoot(), 0)/if got = 0 then (let released := sys_free(p); ptr(rtRoot(), 0))/' \
                "$src/fawk.fire" >> "$source"
            grep -q 'let released := sys_free(p)' "$source" ;;
        find)
            tree_source
            cat "$work/tree.fire" >> "$source"
            sed '/^partial def main(/,$d' "$src/ffd.fire" >> "$source" ;;
        bytes)
            tree_source
            bulk_source
            cat "$work/tree.fire" "$work/du.fire" >> "$source"
            worker bytes "$work/tree.fire" "$work/du.fire" "$src/du_worker.fire" ;;
        select)
            # Keep the CLI's validation and compact projection, but pass
            # an already pinned descriptor. The adapter owns its lifetime.
            sed -e '/^partial def cli(/,$d' -e 's/^partial def document(path:/partial def document(fd:/' \
                -e '/^  let stdin :=/,/^  if fd >=/d' -e '/^  let close := if stdin then/d' \
                "$src/fjq.fire" >> "$source"
            grep -q '^partial def document(fd:' "$source" ;;
    esac
    cat "$runtime/$op.fire" >> "$source"
    "$compiler" --system "fire_tools_$op" < "$source" > "$work/$op.o"
done
/usr/bin/xcrun --sdk macosx libtool -static -o "$work/tools.a" "$work"/*.o
mv -f "$work/tools.a" "$scratch/tools.a"
