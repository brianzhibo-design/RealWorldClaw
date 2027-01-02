#include "../../node1/firmware/main/display_ip.h"
#include <assert.h>
#include <stdio.h>
static uint32_t parse(const char *name,int family,bool short_input){
    struct sockaddr_storage text={0};
    text.ss_family=family;
    void *p=family==AF_INET?(void*)&((struct sockaddr_in*)&text)->sin_addr:(void*)&((struct sockaddr_in6*)&text)->sin6_addr;
    assert(inet_pton(family,name,p)==1);
    return kit_ipv4(&text,short_input?5:sizeof(text));
}
int main(void){
    uint32_t ap=parse("192.168.4.1",AF_INET,false);
    uint32_t peer=parse("::ffff:192.168.4.2",AF_INET6,false);
    assert(display_peer(ap,peer));
    assert(display_peer(parse("::ffff:192.168.4.1",AF_INET6,false),parse("192.168.4.9",AF_INET,false)));
    assert(!display_peer(ap,parse("::1",AF_INET6,false)));
    assert(!display_peer(ap,parse("::ffff:192.168.4.3",AF_INET6,true)));
    assert(!display_peer(ap,parse("192.168.4.255",AF_INET,false)));
    assert(!display_peer(ap,parse("192.168.2.123",AF_INET,false)));
    assert(!display_peer(parse("192.168.9.1",AF_INET,false),peer));
    puts("OK: IPv4, mapped IPv4 and 5 invalid variants on host");
}
