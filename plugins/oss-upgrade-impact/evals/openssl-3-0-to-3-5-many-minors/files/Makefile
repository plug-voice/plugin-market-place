CC      ?= gcc
CFLAGS  += -std=c11 -O2 -Wall -Wextra -Werror $(shell pkg-config --cflags openssl)
LDLIBS  += $(shell pkg-config --libs openssl)

OBJS = src/csr.o src/unwrap.o src/tls_diag.o src/bio_tap.o

devprov.a: $(OBJS)
	$(AR) rcs $@ $^

clean:
	rm -f $(OBJS) devprov.a
