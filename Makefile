CC ?= cc
CFLAGS ?= -O2 -DNMOS6502

harness: harness.c fake6502.c fake6502.h
	$(CC) $(CFLAGS) -o harness harness.c fake6502.c

clean:
	rm -f harness
