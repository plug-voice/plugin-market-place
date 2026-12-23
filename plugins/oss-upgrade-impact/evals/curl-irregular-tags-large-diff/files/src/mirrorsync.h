#ifndef MIRRORSYNC_H
#define MIRRORSYNC_H

#include <stdio.h>
#include <curl/curl.h>

#define MS_POOL_SIZE 64

/* pool.c */
int   ms_pool_init(void);
CURL *ms_pool_acquire(void);
void  ms_pool_release(CURL *handle);
void  ms_pool_cleanup(void);

/* fetch.c */
int ms_fetch(CURL *handle, const char *url, FILE *out, curl_off_t *expected_size);

/* h3probe.c */
int ms_h3_reachable(const char *url);

#endif
