CC      ?= gcc
CFLAGS  += -std=c11 -O2 -Wall -Wextra -Werror $(shell pkg-config --cflags openssl)
LDLIBS  += $(shell pkg-config --libs openssl)

OBJS = src/smime_verify.o src/fingerprint.o src/session_cache.o

libmailgate.a: $(OBJS)
	$(AR) rcs $@ $^

clean:
	rm -f $(OBJS) libmailgate.a
