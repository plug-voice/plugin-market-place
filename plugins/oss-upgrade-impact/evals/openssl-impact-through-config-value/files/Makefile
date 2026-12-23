CC      ?= gcc
CFLAGS  += -std=c11 -O2 -Wall -Wextra $(shell pkg-config --cflags openssl)
LDLIBS  += $(shell pkg-config --libs openssl)

libtagger.a: src/config.o src/digest.o src/asset.o
	$(AR) rcs $@ $^

clean:
	rm -f src/*.o libtagger.a
