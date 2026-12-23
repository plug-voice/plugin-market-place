#include "mirrorsync.h"

/* 同時に MS_POOL_SIZE 本まで転送する。ハンドルは使い回す。 */
static CURL *handles[MS_POOL_SIZE];
static int   in_use[MS_POOL_SIZE];

int ms_pool_init(void)
{
    for (int i = 0; i < MS_POOL_SIZE; i++) {
        handles[i] = curl_easy_init();
        if (handles[i] == NULL)
            return -1;
        /* 大きいファイルが多いので、受信バッファは libcurl が許す上限にしておく。 */
        curl_easy_setopt(handles[i], CURLOPT_BUFFERSIZE, (long)CURL_MAX_READ_SIZE);
        curl_easy_setopt(handles[i], CURLOPT_TCP_KEEPALIVE, 1L);
    }
    return 0;
}

CURL *ms_pool_acquire(void)
{
    for (int i = 0; i < MS_POOL_SIZE; i++) {
        if (!in_use[i]) {
            in_use[i] = 1;
            return handles[i];
        }
    }
    return NULL;
}

void ms_pool_release(CURL *handle)
{
    for (int i = 0; i < MS_POOL_SIZE; i++) {
        if (handles[i] == handle)
            in_use[i] = 0;
    }
}

void ms_pool_cleanup(void)
{
    for (int i = 0; i < MS_POOL_SIZE; i++) {
        if (handles[i] != NULL)
            curl_easy_cleanup(handles[i]);
        handles[i] = NULL;
    }
}
