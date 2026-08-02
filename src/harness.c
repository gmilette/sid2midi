#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "fake6502.h"

static uint8_t mem[65536];
static uint8_t sid[0x19];
static uint32_t io_tick = 0;

uint8_t fake6502_mem_read(fake6502_context *c, uint16_t a) {
    if (a >= 0xD400 && a <= 0xD418) return sid[a - 0xD400];
    if (a >= 0xD000 && a <= 0xDFFF) return (uint8_t)(io_tick++);
    return mem[a];
}
void fake6502_mem_write(fake6502_context *c, uint16_t a, uint8_t v) {
    if (a >= 0xD400 && a <= 0xD418) { sid[a - 0xD400] = v; return; }
    mem[a] = v;
}

#define SENTINEL 0xFFFF
static void call_sub(fake6502_context *c, uint16_t addr, uint8_t a, long cap) {
    c->cpu.pc = addr; c->cpu.a = a; c->cpu.x = 0; c->cpu.y = 0; c->cpu.s = 0xFD;
    fake6502_push_16(c, SENTINEL - 1);
    long cyc = 0;
    while (c->cpu.pc != SENTINEL && cyc < cap) {
        c->emu.clockticks = 0;
        fake6502_step(c);
        cyc += c->emu.clockticks ? c->emu.clockticks : 1;
    }
}

int main(int argc, char **argv) {
    if (argc < 4) { fprintf(stderr, "usage: harness file.sid subtune frames\n"); return 2; }
    int subtune = atoi(argv[2]);
    int frames = atoi(argv[3]);

    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror("open"); return 1; }
    static uint8_t buf[70000];
    size_t n = fread(buf, 1, sizeof(buf), f); fclose(f);

    int dataOffset = (buf[6] << 8) | buf[7];
    int loadAddr = (buf[8] << 8) | buf[9];
    int initAddr = (buf[10] << 8) | buf[11];
    int playAddr = (buf[12] << 8) | buf[13];
    int dpos = dataOffset;
    if (loadAddr == 0) { loadAddr = buf[dataOffset] | (buf[dataOffset+1] << 8); dpos = dataOffset + 2; }

    memset(mem, 0, sizeof(mem));
    memset(sid, 0, sizeof(sid));
    memcpy(mem + loadAddr, buf + dpos, n - dpos);
    mem[0x01] = 0x37;

    fake6502_context ctx; memset(&ctx, 0, sizeof(ctx));
    fake6502_reset(&ctx);
    call_sub(&ctx, initAddr, (uint8_t)(subtune - 1), 5000000L);

    printf("# load=%04X init=%04X play=%04X frames=%d\n", loadAddr, initAddr, playAddr, frames);
    for (int fr = 0; fr < frames; fr++) {
        call_sub(&ctx, playAddr, 0, 2000000L);
        for (int i = 0; i < 0x19; i++) printf("%02X", sid[i]);
        printf("\n");
    }
    return 0;
}
