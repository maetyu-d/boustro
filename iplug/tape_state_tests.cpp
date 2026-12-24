// SPDX-License-Identifier: GPL-3.0-or-later
#define BOUSTRO_STATE
#ifdef TEST_DEGRADE
#include "AnalogDegrade.cpp"
#include <memory>
using Voice=AnalogDegrade::AnalogDegrade;
#elif defined(TEST_MODAL)
#include "ModalUnit.cpp"
using Voice=Resonator::Resonator;
#elif defined(TEST_CHEW)
#include "AnalogChew.cpp"
using Voice=AnalogChew::AnalogChew;
#else
#include "AnalogLoss.cpp"
using Voice=AnalogLoss::AnalogLoss;
#endif
#ifdef TEST_DEGRADE
constexpr int kind=5;
#else
constexpr int kind=BOUSTRO_TAPE, words=unitWords(kind);
#endif
#include "Osc.hpp"
#include <cassert>
#include <cstdio>


static std::vector<float> captured;
static int restored;
static void receive(Node*,int id,const char*,int n,const float* data){
    if(id<0)++restored;
    if(id==kind&&data[0]==3)captured.assign(data,data+n);
}
struct Fixture {
    Graph graph{}; Rate rate{}; Wire wire{};
    RGen rng;
    float audio[256]{},controls[7]={0,.5,.5,.5,.5,.5,.7};
    Wire *wires[7];float *inputs[7],samples[256],*outputs[1]={samples};
    alignas(Voice) unsigned char storage[sizeof(Voice)]{};
    Voice *voice;
    Fixture(int block,int seed){
        graph.mNode.mID=100000042;
        rate.mSampleRate=48000;rate.mSlopeFactor=1./block;
        rng.init(seed);graph.mRGen=&rng;
        if(kind==6){controls[1]=440;controls[3]=24;}
        for(int i=0;i<7;++i){
            inputs[i]=i?controls+i:audio;wires[i]=&wire;
        }
        // scsynth supplies an initialised Unit prefix before placement construction.
        auto *unit=new(storage) Unit{};
        unit->mBufLength=block;unit->mCalcRate=calc_FullRate;unit->mParent=&graph;unit->mRate=&rate;unit->mNumInputs=kind==6?7:kind;unit->mNumOutputs=1;
        unit->mInput=wires;unit->mInBuf=inputs;unit->mOutBuf=outputs;
        voice=new(storage) Voice;
    }
    void run(int n,int frame,float gain=1){
        for(int i=0;i<n;++i)audio[i]=gain*.7f*sin(.04*(frame+i));
        controls[1]=kind==6?(frame<72000?310.f:500.f):frame<47000?gain*.6f:frame<72000?.5f:.8f;
        voice->mCalcFunc(voice,n);}
    ~Fixture(){voice->~Voice();}
};
#ifdef TEST_DEGRADE
int main(){
    InterfaceTable table{};ft=&table;
    auto pool=std::make_unique<largeDSP::Bank>();
    largeDSP::mapping.bank=pool.get();
    for(int n:{1,8,16,32,64,128,256}){
        auto &slot=pool->data[0];slot={};pool->used=0;
        Fixture a(n,42),b(n,99);
        int i=0;
        for(;i+n<24000;i+=n){a.run(n,i);b.run(n,i,.25);}
        a.run(n,i);b.run(n,i);
        assert(slot.matched==33);
        double energy=0;
        for(int j=0;j<48000;j+=n){
            assert(!memcmp(a.samples,b.samples,n*sizeof(float)));
            for(int k=0;k<n;k++)energy+=fabs(a.samples[k]);
            i+=n;a.run(n,i);b.run(n,i);
        }
        assert(std::isfinite(energy)&&energy>0);
        printf("AnalogDegrade matched block %d\n",n);
    }
    largeDSP::mapping.bank=nullptr;
}
#else
int main(){
    InterfaceTable table{};table.fSendNodeReply=receive;ft=&table;enabled=true;
    for(int n:{1,8,16,32,64,128,256}){
        captured.clear();restored=0;
        Fixture a(n,42);
        for(int i=0;i<48000;i+=n)a.run(n,i,i<47000?1:1);
        a.run(n,48000);
        assert(captured.size()==words);
        score::Packet message;message.text(",ii"+std::string(words,'f'));
        message.integer(kind);message.integer(a.graph.mNode.mID);
        for(float f:captured)message.real(f);
        sc_msg_iter args(message.bytes.size(),(const char*)message.bytes.data());
        stateCommand(nullptr,nullptr,&args,nullptr);
        Fixture b(n,99);
        for(int i=0;i<48000;i+=n)b.run(n,i,i<47000?.25:1);
        b.run(n,48000);
        assert(restored==1);
        double energy=0;
        for(int i=0;i<48000;i+=n){
            assert(!memcmp(a.samples,b.samples,n*sizeof(float)));
            for(int j=0;j<n;++j)energy+=fabs(a.samples[j]);
            a.run(n,48000+i+n);b.run(n,48000+i+n);
        }
        assert(std::isfinite(energy)&&energy>0);
        printf("Processor %d block %d matched (absolute sum %.5f)\n",kind,n,energy);
    }
}

#endif
