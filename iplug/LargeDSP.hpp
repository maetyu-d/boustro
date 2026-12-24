// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <algorithm>
#include <type_traits>
namespace largeDSP {
// Fixed-length comparison probes must span late structural handoffs.
// The sample area is reserved only by comparison builds at run time.
constexpr int mixFrames=48000*12;
constexpr int capacity=561412, slots=128, words=8*1024*1024;
struct Key {
    int32_t node,index,type,block,age,count;
    bool valid()const{
        return node>0 && index>=0 && index<=32767 && type>0 && type<=49 &&
            block>0 && block<=8192 && age>0 && count>0 && count<=capacity;
    }
};
struct Record {
    Key key;
    int offset;
    size_t size()const{return sizeof(Key)+sizeof(float)*key.count;}
};
struct Slot {
    int busy,matched;
    Record record;
    bool take(){return !__atomic_exchange_n(&busy,1,__ATOMIC_ACQUIRE);}
    void release(){__atomic_store_n(&busy,0,__ATOMIC_RELEASE);}
};
struct alignas(16384) Bank {
    Slot data[slots];
    int used;
    float samples[words];
    int probe, recorded;
    uint64_t continuation;
    int outputShift,monitorDevice,reanchor;
    int64_t stoppedFrame;
    int64_t hostOrigin;
    int64_t deviceOrigin,requestedOrigin; // Core Audio sample time of the first timed block
    int64_t rendered; // completed private server blocks since the first timed cue
    // The host populates this arena before launch. After launch there is
    // only one allocator, the private scsynth real-time thread.
    bool reserve(Record &r,const Key &key){
        if(r.key.node)return r.key.count==key.count&&r.key.block==key.block;
        if(key.count>words-used)return false;
        r.offset=used;used+=key.count;
        return true;
    }
};
struct Mapping {
    Bank *bank=nullptr;
    int descriptor=-1;
    bool inherit(int fd,uint64_t token){
        struct stat st{};
        if(fd<64||!token||bank||fstat(fd,&st)||st.st_size!=sizeof(Bank))return false;
        void *p=mmap(nullptr,sizeof(Bank),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
        if(p==MAP_FAILED)return false;
        auto *b=static_cast<Bank*>(p);
        if(b->continuation!=token||b->used<0||b->used>words){
            munmap(p,sizeof(Bank));return false;
        }
        bank=b;descriptor=fd;
        fcntl(fd,F_SETFD,FD_CLOEXEC);
        return true;
    }
    char name[31]{};
    void unlinkName(){if(*name){shm_unlink(name);*name=0;}}
    ~Mapping(){if(descriptor>=0)close(descriptor);unlinkName();if(bank)munmap(bank,sizeof(Bank));}
    bool openBank(const char *path,bool create){
        int fd=shm_open(path,create?O_RDWR|O_CREAT|O_EXCL:O_RDWR,0600);
        if(fd<0)return false;
        if(create)strlcpy(name,path,sizeof(name));
        struct stat st{};
        if((!create||!ftruncate(fd,sizeof(Bank)))&&!fstat(fd,&st)&&st.st_size==sizeof(Bank)){
            void *p=mmap(nullptr,sizeof(Bank),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
            if(p!=MAP_FAILED){
                bank=(Bank*)p;
                if(create)memset(bank,0,sizeof(Bank));
                else {
                    // Touch pages at module load, before the server starts audio.
                    volatile unsigned char *b=(unsigned char*)p;
                    for(size_t i=0;i<sizeof(Bank);i+=4096)(void)b[i];
                }
            }
        }
        if(create&&bank){
            descriptor=fd;fcntl(fd,F_SETFD,FD_CLOEXEC);
            arc4random_buf(&bank->continuation,sizeof(bank->continuation));
        }else close(fd);
        return bank!=nullptr;
    }
    void connect(){
        auto path=getenv("BOUSTRO_DSP_BANK");
        if(path&&!strncmp(path,"/bou-",5))openBank(path,false);
    }
};
static Mapping mapping;
struct Clock{
    int remaining=24000,age=0,slot=-1;
    template<class F> void tick(int frames,Key key,F transfer){
        if(!mapping.bank)return;
        remaining-=frames;
        if(remaining>0)return;
        remaining+=24000;
        key.age=++age;
        if(!key.valid())return;
        // Single server writer. Host readers take a slot only for a bounded copy.
        auto &pool=mapping.bank->data;
        if(slot<0){
            int free=-1;
            for(int i=0;i<slots;i++){
                auto &k=pool[i].record.key;
                if(!k.node&&free<0)free=i;
                if(k.node==key.node&&k.index==key.index&&k.type==key.type){slot=i;break;}
            }
            if(slot<0)slot=free;
        }
        if(slot<0)return;
        Slot &s=pool[slot];
        if(!s.take())return;
        Record &r=s.record;
        if(r.key.age<=age&&mapping.bank->reserve(r,key)){
            auto samples=mapping.bank->samples+r.offset;
            if(!memcmp(&r.key,&key,sizeof key)){
                if constexpr(std::is_same_v<decltype(transfer(samples,true)),bool>){
                    if(!transfer(samples,true)){s.release();return;}
                }else transfer(samples,true);
                __atomic_store_n(&s.matched,key.type,__ATOMIC_RELEASE);
            }
            r.key=key;
            transfer(samples,false);
        }
        s.release();
    }
};
}
