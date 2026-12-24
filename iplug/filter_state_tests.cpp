// SPDX-License-Identifier: GPL-3.0-or-later
#include "../build/NativeFilters.cpp"
#include "Osc.hpp"
#include <cassert>
#include <cstdio>
static float snapshot[34];
static int tag,restores;
static void reply(Node*,int id,const char*,int n,const float* data){
    assert(n==34);
    if(id<0){assert(-id==tag);++restores;}
    else {tag=id;memcpy(snapshot,data,sizeof(snapshot));}
}
template<class T> struct Fixture{
    Graph graph{};Rate rate{};Wire wire{};T u{};
    float audio[256]{},outbuf[256]{},*outp[1]={outbuf};
    float ctrl[6]={0,.13,.12,.09,.06,.04},*inp[6];Wire *wires[6];
    Fixture(int n,int index){
        graph.mNode.mID=2042;
        rate={48000,1./48000,n/48000.,48000./n,1./n,2*M_PI/48000,n,n/3,n%3,1./std::max(1,n/3)};
        for(int i=0;i<6;i++){wires[i]=&wire;inp[i]=i?ctrl+i:audio;}
        if((index>=1&&index<=9)||(index>=21&&index<=23))ctrl[1]=740;
        u.mParent=&graph;u.mParentIndex=17;u.mRate=&rate;u.mBufLength=n;u.mCalcRate=calc_FullRate;
        u.mNumInputs=6;u.mNumOutputs=1;u.mInput=wires;u.mInBuf=inp;u.mOutBuf=outp;
        T::init(&u);
    }
    void run(int frame,float gain){
        for(int i=0;i<u.mBufLength;++i)audio[i]=gain*(.3f+.6f*sin(.023*(frame+i)));
        u.mCalcFunc(&u,u.mBufLength);
    }
};
template<class T>void check(int index,const char* name){
    for(int n:{1,8,16,32,64,128,256}){
        restores=tag=0;
        Fixture<T> a(n,index),b(n,index);
        int i=0;
        for(;i<24000;i+=n){a.run(i,1);b.run(i,-.2);}
        a.run(i,1);
        assert(tag==64+17*64+index);
        score::Packet msg;msg.text(",ii"+std::string(34,'f'));
        msg.integer(tag);msg.integer(2042);
        for(float v:snapshot)msg.real(v);
        sc_msg_iter args(msg.bytes.size(),(const char*)msg.bytes.data());
        stateCommand(nullptr,nullptr,&args,nullptr);
        b.run(i,1);assert(restores==1);
        double sum=0;
        for(int j=0;j<12000;j+=n){
            assert(!memcmp(a.outbuf,b.outbuf,n*sizeof(float)));
            for(int k=0;k<n;++k)sum+=fabs(a.outbuf[k]);
            if(j==4096){a.ctrl[1]*=.9f;b.ctrl[1]=a.ctrl[1];}
            i+=n;a.run(i,1);b.run(i,1);
        }
        assert(std::isfinite(sum)&&sum>0);
    }
    printf("%s matched at seven block sizes\n",name);
}
int main(){
    InterfaceTable table{};table.fSendNodeReply=reply;ft=&table;enabled=true;
    #include "../build/filter_cases.inc"
}
