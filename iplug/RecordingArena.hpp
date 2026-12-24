// Private server recording memory. Allocated and populated off the audio thread.
#pragma once
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <fcntl.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
namespace recording {
struct Arena {
    static constexpr int count=65536, words=64000000+count*16;
    struct Region {int offset,size;};
    struct alignas(16384) Storage {Region slot[count];alignas(64) float samples[words];};
    Storage *data=nullptr;
    int used=0;
    char name[31]{};
    Arena()=default;
    Arena(const Arena&)=delete;
    void detach(){if(name[0]){shm_unlink(name);name[0]=0;}}
    ~Arena(){detach();if(data)munmap(data,sizeof(Storage));}
    bool open(const char *path=nullptr){
        if(data)return false;
        char unique[31];
        if(!path)std::snprintf(unique,sizeof(unique),"/brec-%08x%08x%08x",arc4random(),arc4random(),arc4random());
        int fd=shm_open(path?path:unique,path?O_RDWR:O_RDWR|O_CREAT|O_EXCL,0600);
        if(fd<0)return false;
        if(!path)std::strcpy(name,unique);
        struct stat st{};
        if((path||!ftruncate(fd,sizeof(Storage)))&&!fstat(fd,&st)&&st.st_size==sizeof(Storage)){
            void *p=mmap(nullptr,sizeof(Storage),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
            if(p!=MAP_FAILED)data=static_cast<Storage*>(p);
        }
        close(fd);
        return data!=nullptr;
    }
    bool owns(const void *p)const{
        return data&&uintptr_t(p)-uintptr_t(data)<sizeof(Storage);
    }
    float *allocate(int id,int frames){
        if(!data||id<0||id>=count)return nullptr;
        auto &r=data->slot[id];
        // A reused slot may fall back to private storage. Never expose its old take.
        if(__atomic_load_n(&r.size,__ATOMIC_ACQUIRE)){
            __atomic_store_n(&r.size,-1,__ATOMIC_RELEASE);
            return nullptr;
        }
        if(frames<1||frames>(words-used)/2)return nullptr;
        auto dest=data->samples+used;
        std::memset(dest,0,8ull*frames);
        r.offset=used;
        used+=(2*frames+15)&~15;
        __atomic_store_n(&r.size,frames,__ATOMIC_RELEASE);
        return dest;
    }
    const float *read(int id,int frames)const{
        if(!data||id<0||id>=count||frames<=0)return nullptr;
        auto &r=data->slot[id];
        if(frames>__atomic_load_n(&r.size,__ATOMIC_ACQUIRE)||frames>words/2||
           r.offset<0||r.offset>words-2*frames)return nullptr;
        return data->samples+r.offset;
    }
};
#ifdef BOUSTRO_BUFFER_SERVER
inline Arena server;
inline const bool connected=[](){
    auto path=std::getenv("BOUSTRO_RECORDING_BANK");
    return path&&!std::strncmp(path,"/brec-",6)&&server.open(path);
}();
#endif
}
