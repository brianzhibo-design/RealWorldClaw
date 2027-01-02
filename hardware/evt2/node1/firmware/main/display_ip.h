#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#ifdef ESP_PLATFORM
#include "lwip/sockets.h"
#else
#include <arpa/inet.h>
#include <sys/socket.h>
#endif

// Accept IPv4 as well as IPv4-mapped peer addresses from a dual-stack HTTP listener.
static inline uint32_t kit_ipv4(const struct sockaddr_storage *s,socklen_t n){
    if(s->ss_family==AF_INET && n>=sizeof(struct sockaddr_in)){
        struct sockaddr_in a;
        memcpy(&a,s,sizeof(a));
        return ntohl(a.sin_addr.s_addr);
    }
#if !defined(ESP_PLATFORM) || CONFIG_LWIP_IPV6
    if(s->ss_family==AF_INET6 && n>=sizeof(struct sockaddr_in6)){
        struct sockaddr_in6 a;
        memcpy(&a,s,sizeof(a));
        if(IN6_IS_ADDR_V4MAPPED(&a.sin6_addr)){
            uint32_t ip;
            memcpy(&ip,((const uint8_t *)&a.sin6_addr)+12,4);
            return ntohl(ip);
        }
    }
#endif
    return 0;
}
static inline bool display_peer(uint32_t local,uint32_t peer){
    return local==0xc0a80401U && peer>0xc0a80401U && peer<0xc0a804ffU;
}
