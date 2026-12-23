CC     ?= gcc
CFLAGS += -std=c99 -O2 -Wall -Wextra $(shell pkg-config --cflags zlib)
LDLIBS += $(shell pkg-config --libs zlib)

liblogpack.a: src/logpack.o src/stream.o
	$(AR) rcs $@ $^

clean:
	rm -f src/*.o liblogpack.a
