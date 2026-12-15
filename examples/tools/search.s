// ARM64 Darwin, leaf. Count lines containing a literal of 1 to 4 bytes.
// Input x0 bytes, x1 size, x2 pattern, x3 width. Patterns cannot contain LF.
// The last vector may start at size - width but never reads past the input.
.text
.p2align 4
.globl _fire_count_lines

// Convert 64 byte flags (each 00 or ff) to a 64-bit position mask.
// Pairwise sums gather each group of eight distinct powers of two.
.macro pack
    and v4.16b, v4.16b, v16.16b
    and v5.16b, v5.16b, v16.16b
    and v6.16b, v6.16b, v16.16b
    and v7.16b, v7.16b, v16.16b
    addp v4.16b, v4.16b, v5.16b
    addp v6.16b, v6.16b, v7.16b
    addp v4.16b, v4.16b, v6.16b
    addp v4.16b, v4.16b, v4.16b
    fmov $0, d4
.endm

// All four loads are guarded by the number of remaining start positions.
.macro refine
    ldur q24, [x0, $0]
    ldur q25, [x0, $0 + 16]
    ldur q26, [x0, $1]
    ldur q27, [x0, $1 + 16]
    cmeq v24.16b, v24.16b, $2
    cmeq v25.16b, v25.16b, $2
    cmeq v26.16b, v26.16b, $2
    cmeq v27.16b, v27.16b, $2
    and v4.16b, v4.16b, v24.16b
    and v5.16b, v5.16b, v25.16b
    and v6.16b, v6.16b, v26.16b
    and v7.16b, v7.16b, v27.16b
.endm

.macro scan
    cmp xzr, xzr
    .p2align 4
Lloop$0:
    ldp q0, q1, [x0]
    ldp q2, q3, [x0, #32]
    cmeq v4.16b, v0.16b, v17.16b
    cmeq v5.16b, v1.16b, v17.16b
    cmeq v6.16b, v2.16b, v17.16b
    cmeq v7.16b, v3.16b, v17.16b
    pack x6
    cmeq v4.16b, v0.16b, v18.16b
    cmeq v5.16b, v1.16b, v18.16b
    cmeq v6.16b, v2.16b, v18.16b
    cmeq v7.16b, v3.16b, v18.16b
    .if $0 >= 2
    refine 1, 33, v19.16b
    .endif
    .if $0 >= 3
    refine 2, 34, v20.16b
    .endif
    .if $0 >= 4
    refine 3, 35, v21.16b
    .endif
    pack x7
    // In LF - match each hit starts a borrow that the next LF clears.
    // Only the first hit before a LF has its result bit set. Preserve
    // the carry flag across groups so this also works across 64-byte cuts.
    sbcs x6, x6, x7
    and x6, x6, x7
    fmov d4, x6
    cnt v4.8b, v4.8b
    addv b4, v4.8b
    umov w6, v4.b[0]
    add x4, x4, x6
    add x0, x0, #64
    sub x5, x5, #1
    cbnz x5, Lloop$0
    cset w5, cc
    b Ltail
.endm

_fire_count_lines:
    mov x4, #0
    subs x1, x1, x3
    b.lo Ldone
    add x1, x1, #1
    lsr x5, x1, #6
    and x1, x1, #63
    cbz x5, Ltail
    ldr d16, Lbits
    dup v16.2d, v16.d[0]
    movi v17.16b, #10
    ld1r {v18.16b}, [x2]
    cmp x3, #1
    b.eq Lone
    add x6, x2, #1
    ld1r {v19.16b}, [x6], #1
    cmp x3, #2
    b.eq Ltwo
    ld1r {v20.16b}, [x6], #1
    cmp x3, #3
    b.eq Lthree
    ld1r {v21.16b}, [x6]
    scan 4
Lthree:
    scan 3
Ltwo:
    scan 2
Lone:
    scan 1

Ltail:
    cbz x1, Ldone
    ldrb w6, [x0]
    cmp w6, #10
    csel w5, wzr, w5, eq
    cbnz x5, Lnext
    mov x7, #0
Ltest:
    ldrb w8, [x2, x7]
    ldrb w9, [x0, x7]
    cmp w8, w9
    b.ne Lnext
    add x7, x7, #1
    cmp x7, x3
    b.ne Ltest
    add x4, x4, #1
    mov w5, #1
Lnext:
    add x0, x0, #1
    subs x1, x1, #1
    b.ne Ltail
Ldone:
    mov x0, x4
    ret
.p2align 3
Lbits:
    .quad 0x8040201008040201
