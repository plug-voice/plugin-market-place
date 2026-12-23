CC     ?= gcc
CFLAGS += -std=c99 -O2 -Wall -Wextra $(shell pkg-config --cflags openssl)
LDLIBS += $(shell pkg-config --libs openssl)

libfieldlink.a: src/link.o
	$(AR) rcs $@ $^

clean:
	rm -f src/*.o libfieldlink.a
