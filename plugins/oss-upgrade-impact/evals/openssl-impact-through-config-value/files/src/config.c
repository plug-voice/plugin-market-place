#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "tagger.h"

static char *trim(char *s)
{
    char *end;

    while (*s == ' ' || *s == '\t')
        s++;
    end = s + strlen(s);
    while (end > s && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\n' || end[-1] == '\r'))
        *--end = '\0';
    return s;
}

/* key = value の形の設定を読む。成功したら 1。 */
int tg_config_load(const char *path, struct tg_config *cfg)
{
    char line[256];
    FILE *fp = fopen(path, "r");

    if (fp == NULL)
        return 0;
    memset(cfg, 0, sizeof(*cfg));
    while (fgets(line, sizeof(line), fp) != NULL) {
        char *eq, *key, *value;

        if (line[0] == '#' || (eq = strchr(line, '=')) == NULL)
            continue;
        *eq = '\0';
        key = trim(line);
        value = trim(eq + 1);
        if (strcmp(key, "id_digest") == 0)
            snprintf(cfg->id_digest, sizeof(cfg->id_digest), "%s", value);
        else if (strcmp(key, "fw_digest") == 0)
            snprintf(cfg->fw_digest, sizeof(cfg->fw_digest), "%s", value);
        else if (strcmp(key, "tag_ttl_days") == 0)
            cfg->tag_ttl_days = atoi(value);
    }
    fclose(fp);
    return cfg->id_digest[0] != '\0' && cfg->fw_digest[0] != '\0';
}
