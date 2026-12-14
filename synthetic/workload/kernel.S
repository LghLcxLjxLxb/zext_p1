.text
.globl kernel
.type kernel,@function
.p2align 6
kernel:
movq %rdi,%rcx
xorl %eax,%eax
xorl %edx,%edx
xorl %esi,%esi
xorl %edi,%edi
xorl %r8d,%r8d
xorl %r9d,%r9d
xorl %r10d,%r10d
xorl %r11d,%r11d
.p2align 5
.Lloop:
addl $1,%eax
movl %eax,%eax
addl $2,%edx
movl %edx,%edx
addl $3,%esi
movl %esi,%esi
addl $4,%edi
movl %edi,%edi
addl $5,%r8d
movl %r8d,%r8d
addl $6,%r9d
movl %r9d,%r9d
addl $7,%r10d
movl %r10d,%r10d
addl $8,%r11d
movl %r11d,%r11d
decq %rcx
jne .Lloop
addq %rdx,%rax
addq %rsi,%rax
addq %rdi,%rax
addq %r8,%rax
addq %r9,%rax
addq %r10,%rax
addq %r11,%rax
retq
.size kernel,.-kernel
.section .note.GNU-stack,"",@progbits
