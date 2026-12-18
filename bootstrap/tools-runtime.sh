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
        -e "s/sys_fire_parallel/sys_fire_$1_apply/g" "$src/du_scan.fire" > "$work/du-$1.fire"
    grep -q 'if rtByte(name) = 46 then acc' "$work/du-$1.fire"
}

# The #eval printers keep the CLI failure reports (examples/tools/fault.fire).
# The Files.* entries return [value, error] pairs and record errors instead
# (library.fire), including on their worker threads.
fault_source() {
    case $1 in
        lines|column|size|names|jcount|jsum) echo "$runtime/library.fire" ;;
        *) echo "$src/fault.fire" ;;
    esac
}

# Give each worker pair private entry points. Map dispatch can coexist with
# both parallel counters in the same program.
worker() {
    op=$1
    shift
    cat "$work/base.fire" "$(fault_source "$op")" "$@" > "$work/worker.fire"
    "$compiler" --system "fire_${op}_worker" < "$work/worker.fire" > "$work/$op-worker.o"
    sed -e "s/_fire_parallel/_fire_${op}_apply/g" -e "s/_fire_worker/_fire_${op}_worker/g" \
        "$src/parallel.s" > "$work/$op.s"
    /usr/bin/xcrun --sdk macosx clang -arch arm64 -c "$work/$op.s" -o "$work/$op-apply.o"
}

for op in count sum find bytes select lines column size names jcount jsum; do
    case "
$imports
" in
        *"
_fire_tools_$op
"*) ;;
        *) continue ;;
    esac
    source=$work/$op.fire
    cat "$work/base.fire" "$(fault_source "$op")" > "$source"
    case $op in lines|column|size|names|jcount|jsum) ;; *) cat "$runtime/common.fire" >> "$source" ;; esac
    case $op in
        count|lines)
            sed -e '/^partial def fgFile(/,$d' -e "s/sys_fire_parallel/sys_fire_${op}_apply/g" \
                "$src/fgrep.fire" >> "$source"
            worker "$op" "$src/grep_worker.fire"
            # One copy of the vector line counter serves both entries.
            if [ ! -f "$work/search.o" ]; then
                /usr/bin/xcrun --sdk macosx clang -arch arm64 -c "$src/search.s" -o "$work/search.o"
            fi ;;
        sum|column)
            # The scanner releases its own (possibly grown) input buffer.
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
            cat "$work/tree.fire" "$work/du-$op.fire" >> "$source"
            worker "$op" "$work/tree.fire" "$work/du-$op.fire" "$src/du_worker.fire" ;;
        select|jcount|jsum)
            # Keep the CLI's strict RFC 8259 parser, arena, selector and
            # compact projection, without the cli/main wrapper.
            sed '/^partial def cli(/,$d' "$src/fjq.fire" >> "$source"
            grep -q '^partial def documentFd(' "$source" ;;
    esac
    cat "$runtime/$op.fire" >> "$source"
    "$compiler" --system "fire_tools_$op" < "$source" > "$work/$op.o"
done
/usr/bin/xcrun --sdk macosx libtool -static -o "$work/tools.a" "$work"/*.o
mv -f "$work/tools.a" "$scratch/tools.a"
