CC ?= gcc
PKGS := wayland-client xkbcommon json-c
CFLAGS ?= -O2 -Wall -Wextra
CFLAGS += -std=c11 $(shell pkg-config --cflags $(PKGS))
LIBS := $(shell pkg-config --libs $(PKGS))

SCANNER ?= wayland-scanner
PROTO_DIR := protocol

GEN_H := $(PROTO_DIR)/input-method-unstable-v2-client-protocol.h \
         $(PROTO_DIR)/virtual-keyboard-unstable-v1-client-protocol.h
GEN_C := $(PROTO_DIR)/input-method-unstable-v2-protocol.c \
         $(PROTO_DIR)/virtual-keyboard-unstable-v1-protocol.c

all: imbridge

$(PROTO_DIR)/%-client-protocol.h: $(PROTO_DIR)/%.xml
	$(SCANNER) client-header $< $@

$(PROTO_DIR)/%-protocol.c: $(PROTO_DIR)/%.xml
	$(SCANNER) private-code $< $@

imbridge: imbridge.c $(GEN_H) $(GEN_C)
	$(CC) $(CFLAGS) -I$(PROTO_DIR) -o $@ imbridge.c $(GEN_C) $(LIBS)

install: imbridge
	install -Dm755 imbridge $(DESTDIR)$(PREFIX)/bin/imbridge

clean:
	rm -f imbridge $(GEN_H) $(GEN_C)

.PHONY: all install clean
