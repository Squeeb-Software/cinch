# In C23, glibc gives strtol a new name that only exists since 2.38. The old one does the same for
# everything but "0b" numbers. Passing calls on to it lets Cinch run on glibc 2.36 (Debian 12).
    .text
    .globl __isoc23_strtol
    .hidden __isoc23_strtol
    .type __isoc23_strtol, @function
__isoc23_strtol:
    jmp *strtol@GOTPCREL(%rip)
    .size __isoc23_strtol, . - __isoc23_strtol
    .section .note.GNU-stack, "", @progbits
