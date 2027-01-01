.syntax unified
.cpu arm7tdmi
.arm
.text
.global _start
_start:
    mrs r0, cpsr
    orr r0, r0, #0xc0
    msr cpsr_c, r0
    ldr r1, =0xe01fc040
    mov r0, #1
    str r0, [r1]
    ldr r1, =0xe000c000
    mov r5, #3
again:
    mov r2, #0
nextbyte:
    ldrb r3, [r2], #1
waittx:
    ldrb r4, [r1, #0x14]
    tst r4, #0x20
    beq waittx
    strb r3, [r1]
    cmp r2, #128
    blo nextbyte
    subs r5, r5, #1
    bne again
done:
    b done
.ltorg
