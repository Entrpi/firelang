// fire_parallel(count, context) synchronously calls a Fire library entry
// with (context, index). Let dispatch choose the worker queue and width.
.text
.p2align 2
.globl _fire_parallel
_fire_parallel:
    mov  x2, x1
    mov  x1, xzr
    adr  x3, Lworker
    b    _dispatch_apply_f
Lworker:
    // rtSetRoot in Fire uses the callee-saved x28. Workers have separate
    // roots, including when dispatch services a task on the caller thread.
    stp  x28, x30, [sp, #-16]!
    mov  x28, xzr
    bl   _fire_worker
    ldp  x28, x30, [sp], #16
    ret
