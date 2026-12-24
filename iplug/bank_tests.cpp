// SPDX-License-Identifier: GPL-3.0-or-later
#include "LargeDSP.hpp"
#include <cassert>
#include <cstdio>
using namespace largeDSP;
int main(){
    char path[31];
    snprintf(path,sizeof(path),"/bou-%08x%08x",arc4random(),arc4random());
    Mapping host;
    assert(host.openBank(path,true));
    assert(mapping.openBank(path,false));
    host.unlinkName();
    Key key{20,3,12,64,0,2048};
    Clock first;
    float input[2048]{};
    auto copy=[&](float *p,bool read){
        if(read)memcpy(input,p,sizeof(input));else memcpy(p,input,sizeof(input));
    };
    auto &s=host.bank->data[0];
    assert(s.take());
    first.tick(24000,key,copy);assert(!s.record.key.node);
    s.release();
    input[7]=.75f;
    first.tick(24000,key,copy);assert(s.record.key.age==2);
    Clock second;input[7]=0;
    second.tick(24000,key,copy);assert(input[7]==0);
    second.tick(24000,key,copy);assert(input[7]==.75f);
    assert(s.matched==12);
    // A different block size must not import prior samples.
    Clock mismatch;input[7]=0;key.block=128;
    mismatch.tick(24000,key,copy);mismatch.tick(24000,key,copy);
    assert(input[7]==0);
    key.block=64;key.count=capacity;
    int calls=0;
    for(int i=1;i<slots;++i){
        Clock extra;key.node++;
        extra.tick(24000,key,[&](float *p,bool read){
            assert(!read);p[0]=1;p[capacity-1]=1;++calls;
        });
    }
    assert(calls==(words-2048)/capacity);
    assert(host.bank->used<=words&&host.bank->samples[7]==.75f);
    puts("Cross-mapping copy, contention, age, block mismatch and pool exhaustion passed");
}
