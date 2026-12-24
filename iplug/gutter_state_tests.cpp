// SPDX-License-Identifier: GPL-3.0-or-later
#define BOUSTRO_STATE
#include "../examples/synthdefs/collections/gutter/native/GutterSynth.cpp"
#include "Osc.hpp"
#include <cassert>
#include <cstdio>

using Voice=GutterSynth::GutterSynth;
static std::vector<float> captured;
static int restored;
static void receive(Node*,int id,const char*,int n,const float* data){
    if(id<0)++restored;
    if(id==3&&data[0]==3)captured.assign(data,data+n);
}
struct Fixture {
    Graph graph{}; Rate rate{}; Wire wire{};
    float controls[109]={.16f,.02f,.3f,.35f,.5f,1.4f,1,0,0,1,.05f,1,.3f};
    Wire *wires[109];float *inputs[109],samples[256],*outputs[1]={samples};
    alignas(Voice) unsigned char storage[sizeof(Voice)]{};
    Voice *voice;
    Fixture(int block,int ratio,float pulse){
        graph.mNode.mID=100000042;
        rate.mSampleRate=48000;rate.mSlopeFactor=1./block;
        controls[8]=ratio;controls[10]=pulse;
        for(int i=0;i<109;++i){
            if(i>=13)controls[i]=i%2==1?100.f+8.f*i:22.f;
            inputs[i]=controls+i;wires[i]=&wire;
        }
        // scsynth supplies an initialised Unit prefix before placement construction.
        auto *unit=new(storage) Unit{};
        unit->mParent=&graph;unit->mRate=&rate;unit->mNumInputs=109;unit->mNumOutputs=1;
        unit->mInput=wires;unit->mInBuf=inputs;unit->mOutBuf=outputs;
        voice=new(storage) Voice;
    }
    void run(int n){voice->mCalcFunc(voice,n);}
    ~Fixture(){voice->~Voice();}
};
int main(){
    InterfaceTable table{};table.fSendNodeReply=receive;ft=&table;enabled=true;
    for(int n:{1,8,16,32,64,128,256})for(int ratio=0;ratio<5;++ratio){
        captured.clear();restored=0;
        Fixture a(n,ratio,.05f);
        for(int i=0;i<48000;i+=n){if(i>=47000)a.controls[10]=.04f;a.run(n);}
        a.controls[10]=.04f;a.run(n);
        assert(captured.size()==618);
        score::Packet message;message.text(",ii"+std::string(618,'f'));
        message.integer(3);message.integer(a.graph.mNode.mID);
        for(float f:captured)message.real(f);
        sc_msg_iter args(message.bytes.size(),(const char*)message.bytes.data());
        stateCommand(nullptr,nullptr,&args,nullptr);
        Fixture b(n,ratio,-.13f);
        for(int i=0;i<48000;i+=n){if(i>=47000)b.controls[10]=.04f;b.run(n);}
        b.controls[10]=.04f;b.run(n);
        assert(restored==1);
        double energy=0;
        for(int i=0;i<48000;i+=n){
            assert(!memcmp(a.samples,b.samples,n*sizeof(float)));
            for(int j=0;j<n;++j)energy+=fabs(a.samples[j]);
            a.controls[10]=b.controls[10]=.03f*sin(.002*i);
            a.run(n);b.run(n);
        }
        assert(std::isfinite(energy)&&energy>0);
        printf("Gutter %dx block %d matched (absolute sum %.5f)\n",1<<ratio,n,energy);
    }
}
