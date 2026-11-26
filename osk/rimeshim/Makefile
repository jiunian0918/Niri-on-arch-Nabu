CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra -std=c11
CFLAGS += -I/usr/include/json-c
LDLIBS := -lrime -ljson-c

all: rimeshim

rimeshim: rimeshim.c
	$(CC) $(CFLAGS) -o $@ $< $(LDLIBS)

clean:
	rm -f rimeshim

.PHONY: all clean
