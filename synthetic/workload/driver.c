#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern uint64_t kernel(uint64_t);
int main(int argc,char **argv){if(argc!=2)return 1;char *end;uint64_t n=strtoull(argv[1],&end,10);if(*end||!n||n>1000000000)return 2;uint64_t expected=0;for(unsigned i=1;i<=8;i++)expected+=(uint32_t)(n*i);uint64_t got=kernel(n);if(got!=expected)return 3;printf("%llu\n",(unsigned long long)got);return 0;}
