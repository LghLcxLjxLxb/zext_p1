#include <duktape.h>
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    int n = atoi(argv[1]);
    if (n < 1) return 2;
    char *buf = malloc(4000000);
    if (!buf) return 3;
    size_t len = fread(buf, 1, 4000000, stdin);
    if (ferror(stdin) || !feof(stdin)) return 4;
    duk_context *ctx = duk_create_heap_default();
    if (!ctx) return 5;
    if (duk_peval_lstring(ctx, buf, len)) {
        fprintf(stderr, "%s\n", duk_safe_to_string(ctx, -1));
        return 6;
    }
    free(buf);
    for (int i = 0; i < n; ++i) {
        duk_dup(ctx, -1);
        if (duk_pcall(ctx, 0)) return 7;
        puts(duk_require_string(ctx, -1));
        duk_pop(ctx);
    }
    duk_destroy_heap(ctx);
    return 0;
}
