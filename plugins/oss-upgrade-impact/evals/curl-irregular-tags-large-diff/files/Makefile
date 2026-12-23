CC      = gcc
CFLAGS  = -std=c11 -O2 -Wall -Wextra -Werror $(shell pkg-config --cflags libcurl)
LDLIBS  = $(shell pkg-config --libs libcurl)

OBJS = src/main.o src/fetch.o src/pool.o src/h3probe.o

mirrorsync: $(OBJS)
	$(CC) -o $@ $(OBJS) $(LDLIBS)

clean:
	rm -f $(OBJS) mirrorsync

.PHONY: clean
