// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
// Include after SC_PlugIn.h in the translation unit that registers the UGen.
#include "LargeDSP.hpp"
namespace boustro {
// Encode explicit scalar fields as base-65536 digits. Even all-one RNG
// states survive the finite float transport. Never encode a whole object.
template<class T> struct Scalar {
    static_assert(std::is_same_v<T,uint32_t>||std::is_same_v<T,uint64_t>||std::is_same_v<T,double>);
    static constexpr int words=sizeof(T)/2;
    static void save(float *dst,T value){
        using Bits=std::conditional_t<sizeof(T)==8,uint64_t,uint32_t>;
        Bits bits;
        memcpy(&bits,&value,sizeof bits);
        for(int i=0;i<words;++i){dst[i]=float(bits&65535u);bits>>=16;}
    }
    static bool load(const float *src,T &value){
        using Bits=std::conditional_t<sizeof(T)==8,uint64_t,uint32_t>;
        Bits bits=0;
        for(int i=words-1;i>=0;--i){
            float x=src[i];
            if(!(x>=0&&x<=65535&&x==std::floor(x)))return false;
            bits=(bits<<16)|Bits(x);
        }
        T candidate;
        memcpy(&candidate,&bits,sizeof candidate);
        if constexpr(std::is_same_v<T,double>)if(!std::isfinite(candidate))return false;
        value=candidate;
        return true;
    }
};

static inline void connectHistory(){largeDSP::mapping.connect();}

// Reserve one of 16 schema numbers within a plug-in build. Increment the
// version whenever the meaning of a saved word changes. Keep loaders bounded.
template<int Schema,int Version,int Words> struct ImportedHistory {
    static_assert(Schema>=17 && Schema<=32 && Version>0 && Version<=16777215);
    static_assert(Words>0 && Words<largeDSP::capacity);
    largeDSP::Clock clock{};
    template<class Save,class Load>
    void process(Unit *unit,int frames,Save save,Load load){
        if(unit->mCalcRate!=calc_FullRate)return;
        clock.tick(frames,{unit->mParent->mNode.mID,unit->mParentIndex,Schema,
                           unit->mBufLength,0,Words+1},
            [&](float *data,bool read){
                if(read)return data[0]==Version && load(static_cast<const float*>(data+1));
                data[0]=Version;
                save(data+1);
                return true;
            });
    }
};
}
