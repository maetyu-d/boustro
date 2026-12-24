#pragma once
#include "SC_PlugIn.hpp"
#include "ImportedHistory.hpp"
#include "Utility/delayline.h"
namespace daisyState {
template<class T> constexpr int words=std::is_same_v<T,uint32_t>?2:std::extent_v<T>?std::extent_v<T>:1;
template<size_t N> constexpr int words<daisysp::DelayLine<float,N>> = N+1;
template<size_t N> bool field(float *&p,daisysp::DelayLine<float,N>& line,bool read,bool apply){
    if(read){
        if(!(*p>=0&&*p<N&&*p==floorf(*p)))return false;
        if(apply){
            line.write_ptr_=size_t(*p);
            memcpy(line.line_,p+1,sizeof line.line_);
        }
    }else{
        *p=float(line.write_ptr_);
        memcpy(p+1,line.line_,sizeof line.line_);
    }
    p+=N+1;
    return true;
}
template<class T> bool field(float *&p,T &x,bool read,bool apply){
    if constexpr(std::is_array_v<T>){
        static_assert(std::is_same_v<std::remove_extent_t<T>,float>);
        if(!read)memcpy(p,x,sizeof x);
        else if(apply)memcpy(x,p,sizeof x);
        p+=words<T>;
    }else if constexpr(std::is_same_v<T,uint32_t>){
        using Bits=boustro::Scalar<uint32_t>;
        if(!read)Bits::save(p,x);
        else{
            T candidate;
            if(!Bits::load(p,candidate)||!candidate)return false;
            if(apply)x=candidate;
        }
        p+=2;
    }else{
        static_assert(std::is_same_v<T,float>||std::is_integral_v<T>);
        if(!read)*p=float(x);
        else{
            // Cursors and counters are determined by elapsed frames or bounded
            // scalar controls. Require exact wrap alignment for delay indices.
            if constexpr(std::is_integral_v<T>){
                if(*p!=floorf(*p)||*p<0||*p>(std::is_same_v<T,bool>?1:16777215))return false;
            }
            if(apply)x=T(*p);
        }
        ++p;
    }
    return true;
}
template<int Kind,class... T> void tick(Unit *u,largeDSP::Clock &clock,int frames,T&... fields){
    if(u->mCalcRate!=calc_FullRate)return;
    constexpr int count=1+(words<T>+...);
    clock.tick(frames,{u->mParent->mNode.mID,u->mParentIndex,Kind,u->mBufLength,0,count},
        [&](float *data,bool read){
            if(read&&data[0]!=1)return false;
            if(!read)data[0]=1;
            if(read){
                if constexpr(Kind==46)if(data[2]>7)return false;
                if constexpr(Kind==49){
                    // Note, comb cursor, step, fraction, position, end, loop.
                    // Never let checkpoint data select another sample region.
                    if(data[2]>127||data[3]>127||data[4]>16777215||data[5]>65535||
                       data[6]>data[7]||data[7]>586343||data[8]>data[7]||
                       data[4]>data[8]*65536.f)return false;
                }
            }
            auto *p=data+1;
            if(!(field(p,fields,read,false)&&...))return false;
            if(read){
                p=data+1;
                return (field(p,fields,true,true)&&...);
            }
            return true;
        });
}
}
