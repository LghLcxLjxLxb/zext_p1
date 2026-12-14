#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zstd.h>
#include <lzma.h>
#include <brotli/encode.h>
#include <zlib.h>
static unsigned char src[4<<20], dst[8<<20];
int main(int argc,char **argv){
 if(argc!=4)return 1;
 size_t n=fread(src,1,sizeof src,stdin),size=0;
 int mode=atoi(argv[1]),level=atoi(argv[2]),repeat=atoi(argv[3]);
 if(!n||!feof(stdin)||repeat<1)return 2;
 while(repeat--){
   size=sizeof dst;
   switch(mode){
   case 0:size=ZSTD_compress(dst,size,src,n,level);if(ZSTD_isError(size))return 3;break;
   case 1:size=0;if(lzma_easy_buffer_encode(level,LZMA_CHECK_CRC64,NULL,src,n,dst,&size,sizeof dst))return 4;break;
   case 2:if(!BrotliEncoderCompress(level,22,BROTLI_MODE_GENERIC,n,src,&size,dst))return 5;break;
   case 3:if(compress2(dst,&size,src,n,level))return 6;break;
   default:return 7;
   }
 }
 return fwrite(dst,1,size,stdout)!=size;
}
