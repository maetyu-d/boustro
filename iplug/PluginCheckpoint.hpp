// SPDX-License-Identifier: GPL-3.0-or-later
// Only the dedicated scsynth opts in. No pointers, object layouts or file I/O
// cross the audio-thread boundary. Both callbacks run on the server RT thread.
#include <sc_msg_iter.h>
#include "CheckpointFormat.h"
struct StateClock {int remaining,sequence;};
struct SavedUnit {int node,kind;float data[618];};
static SavedUnit saved[128];
static bool enabled=false;
static void stateCommand(World *world,void*,sc_msg_iter *args,void*){
    int kind=args->geti(-1),node=args->geti();
    if(!kind){
        enabled=true;
        for(auto &slot:saved)slot.node=0;
#if !defined(BOUSTRO_FILTER) && !defined(BOUSTRO_GUTTER) && !defined(BOUSTRO_TAPE)
        for(uint32 i=0;i<world->mNumRGens;++i)
            world->mRGen[i].init(uint32(node)+i*2654435769u);
#endif
        return;
    }
#ifdef BOUSTRO_FILTER
    if(!enabled||node<=0||!isFilter(kind))return;
#elif defined(BOUSTRO_TAPE)
    if(!enabled||node<=0||kind!=BOUSTRO_TAPE)return;
#elif defined(BOUSTRO_GUTTER)
    if(!enabled||node<=0||kind!=3)return;
#else
    if(!enabled||node<=0||(kind!=1&&kind!=2))return;
#endif
    int count=unitWords(kind);
    if(args->remain()!=4*count)return;
    for(auto &slot:saved)if(!slot.node){
        for(int i=0;i<count;++i){
            float x=args->getf();
            if(!std::isfinite(x)||fabsf(x)>1e12f)return;
            if(i==0&&(x<1||x>1000000||x!=floorf(x)))return;
            if(i&&kind==1&&(x<0||x>1.001f))return;
            if(kind==2&&i>0){
                if(i>=481){if(x<0||x>65535||x!=floorf(x))return;}
                else if((i-1)%10==0){if(x<0||x>48000||x!=floorf(x))return;}
                else if(fabsf(x)>1e6f)return;
            }
            if((isFilter(kind)||kind==3)&&i>=1&&i<=585){
                if(x<0||x>4194303||x!=floorf(x))return;
                if(i%3==0){
                    if(x>1048575)return;
                    uint64_t bits=uint64_t(slot.data[i-2])|(uint64_t(slot.data[i-1])<<22)|(uint64_t(x)<<44);
                    double val;memcpy(&val,&bits,8);
                    if(!std::isfinite(val)||fabs(val)>1e12)return;
                }
            }
            if(kind==4&&i){
                if(i==3||i==4||i==5||i==6||(i>=7&&i<=12)||i==16||i==20||i==24){
                    float limit=i==3?192000:i==4?32767:i==6?1:65535;
                    if(x<0||x>limit||x!=floorf(x))return;
                }else if(fabsf(x)>48000)return;
            }
            if(kind==5&&i){
                if(i==74&&(x<0||x>=69||x!=floorf(x)))return;
                if(fabsf(x)>128)return;
            }
            slot.data[i]=x;
        }
        slot.node=node;slot.kind=kind;return;
    }
}
static inline void moveValue(float *&dst,float &x,bool read){
    if(read)x=*dst;else *dst=x;
    ++dst;
}
template<class T,class F>
static inline void checkpoint(T *unit,int frames,int kind,int count,F transfer){
    if(!enabled)return;
    auto &clock=unit->clock;
    if(clock.remaining>0){clock.remaining-=frames;return;}
    clock.remaining+=24000-frames;
    ++clock.sequence;
    int node=unit->mParent->mNode.mID;
    bool restored=false;
    for(auto &slot:saved)if(slot.node==node&&slot.kind==kind&&slot.data[0]==clock.sequence){
        transfer(slot.data+1,true);slot.node=0;restored=true;break;
    }
    float payload[618];payload[0]=float(clock.sequence);
    transfer(payload+1,false);
    SendNodeReply(&unit->mParent->mNode,restored?-kind:kind,"/boustroUnit",count+1,payload);
}
