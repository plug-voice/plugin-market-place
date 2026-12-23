#include <stdlib.h>
#include "mirrorsync.h"

int main(int argc, char **argv)
{
    int failed = 0;

    if (argc < 3) {
        fprintf(stderr, "usage: mirrorsync <base-url> <file>...\n");
        return 2;
    }
    curl_global_init(CURL_GLOBAL_DEFAULT);
    if (ms_pool_init() != 0)
        return 1;

    if (!ms_h3_reachable(argv[1]))
        fprintf(stderr, "HTTP/3 is not reachable from this site; using HTTP/2\n");

    for (int i = 2; i < argc; i++) {
        char url[2048];
        curl_off_t expected = -1;
        CURL *handle = ms_pool_acquire();
        FILE *out = fopen(argv[i], "wb");

        if (handle == NULL || out == NULL) {
            failed = 1;
            break;
        }
        snprintf(url, sizeof(url), "%s/%s", argv[1], argv[i]);
        if (ms_fetch(handle, url, out, &expected) != 0)
            failed = 1;
        fclose(out);
        ms_pool_release(handle);
    }

    ms_pool_cleanup();
    curl_global_cleanup();
    return failed;
}
