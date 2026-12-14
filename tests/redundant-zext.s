# REQUIRES: system-linux
# RUN: llvm-mc -filetype=obj -triple x86_64-unknown-linux %s -o %t.o
# RUN: ld.lld %t.o -o %t.exe -q
# RUN: llvm-bolt %t.exe -o %t.off --relocs --no-threads
# RUN: llvm-bolt %t.exe -o %t.on --relocs --no-threads --eliminate-redundant-zext
# RUN: llvm-objdump -d --disassemble-symbols=positive,merge_good,merge_bad,unknown,partial,callee_result,variable_shift %t.off | FileCheck %s --check-prefix=OFF
# RUN: llvm-objdump -d --disassemble-symbols=positive,merge_good,merge_bad,unknown,partial,callee_result,variable_shift %t.on | FileCheck %s
# RUN: %t.exe
# RUN: %t.off
# RUN: %t.on
# OFF-LABEL: <positive>:
# OFF: movl %eax, %eax
# CHECK-LABEL: <positive>:
# CHECK: movl $0x1, %eax
# CHECK-NEXT: cmpl $0x1, %eax
# CHECK-NEXT: sete %dl
# CHECK-LABEL: <merge_good>:
# CHECK-NOT: movl %eax, %eax
# CHECK: retq
# CHECK-LABEL: <merge_bad>:
# CHECK: movl %eax, %eax
# CHECK-LABEL: <unknown>:
# CHECK: movl %eax, %eax
# CHECK-LABEL: <partial>:
# CHECK: movl %eax, %eax
# CHECK-LABEL: <callee_result>:
# CHECK: movl %eax, %eax
# CHECK-LABEL: <variable_shift>:
# CHECK: movl %eax, %eax
.text
.globl _start
.type _start,@function
_start:
  callq main
  movl %eax,%edi
  movl $60,%eax
  syscall
.size _start,.-_start
.globl positive
.type positive,@function
positive:
  movl $1,%eax
  cmpl $1,%eax
  movl %eax,%eax
  sete %dl
  retq
.size positive,.-positive
.globl merge_good
.type merge_good,@function
merge_good:
  testl %edi,%edi
  je .Lgoodleft
  movl $1,%eax
  jmp .Lgoodmerge
.Lgoodleft:
  movl $2,%eax
.Lgoodmerge:
  movl %eax,%eax
  retq
.size merge_good,.-merge_good
.globl merge_bad
.type merge_bad,@function
merge_bad:
  testl %edi,%edi
  je .Lbadleft
  movl $1,%eax
  jmp .Lbadmerge
.Lbadleft:
  movq %rsi,%rax
.Lbadmerge:
  movl %eax,%eax
  retq
.size merge_bad,.-merge_bad
.globl unknown
.type unknown,@function
unknown:
  movq %rdi,%rax
  movl %eax,%eax
  retq
.size unknown,.-unknown
.globl partial
.type partial,@function
partial:
  movq %rdi,%rax
  movb $2,%al
  movl %eax,%eax
  retq
.size partial,.-partial
.globl helper
.type helper,@function
helper:
  movabsq $0x1234567800000001,%rax
  retq
.size helper,.-helper
.globl callee_result
.type callee_result,@function
callee_result:
  subq $8,%rsp
  callq helper
  addq $8,%rsp
  movl %eax,%eax
  retq
.size callee_result,.-callee_result
.globl variable_shift
.type variable_shift,@function
variable_shift:
  movq %rdi,%rax
  movl %esi,%ecx
  shll %cl,%eax
  movl %eax,%eax
  retq
.size variable_shift,.-variable_shift
.globl main
.type main,@function
main:
  subq $8,%rsp
  callq positive
  cmpl $1,%eax
  jne .Lfail
  testb %dl,%dl
  je .Lfail
  movl $0,%edi
  callq merge_good
  cmpq $2,%rax
  jne .Lfail
  movl $1,%edi
  callq merge_good
  cmpq $1,%rax
  jne .Lfail
  movl $0,%edi
  movabsq $0x1234567800000001,%rsi
  callq merge_bad
  cmpq $1,%rax
  jne .Lfail
  movabsq $0x1234567800000001,%rdi
  callq unknown
  cmpq $1,%rax
  jne .Lfail
  movabsq $0x1234567800000001,%rdi
  callq partial
  cmpq $2,%rax
  jne .Lfail
  callq callee_result
  cmpq $1,%rax
  jne .Lfail
  movabsq $0x1234567800000001,%rdi
  xorl %esi,%esi
  callq variable_shift
  cmpq $1,%rax
  jne .Lfail
  movabsq $0x1234567800000001,%rdi
  movl $1,%esi
  callq variable_shift
  cmpq $2,%rax
  jne .Lfail
  xorl %eax,%eax
  addq $8,%rsp
  retq
.Lfail:
  movl $1,%eax
  addq $8,%rsp
  retq
.size main,.-main
.section .note.GNU-stack,"",@progbits
