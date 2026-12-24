// SPDX-License-Identifier: GPL-3.0-or-later
#define BOUSTRO_STATE
#include "../examples/synthdefs/collections/galdr/native/Galdr.cpp"
#include "Osc.hpp"
#include <cassert>
#include <cstdio>

static std::vector<float> captured;
static int restored;
static void receive(Node*,int id,const char*,int n,const float* data){
    if(id<0)++restored;
    if(data[0]==3&&id>0)captured.assign(data,data+n);
}
template<class T> struct Fixture{
    Graph graph{}; Rate rate{}; RGen random{}; T unit{};
    float controls[18]={184,1,5,14,.6,.4,.7,.8,261,2,4,8,.5,.45,.1,.6,.4,0};
    float *inputs[18],outputs[2][256],*out[2]={outputs[0],outputs[1]};
    Fixture(uint32_t seed){
        random.init(seed);graph.mRGen=&random;graph.mNode.mID=101023455;
        rate.mSampleRate=48000;
        for(int i=0;i<18;++i)inputs[i]=controls+i;
        unit.mInBuf=inputs;unit.mOutBuf=out;unit.mParent=&graph;unit.mRate=&rate;
        if constexpr(std::is_same_v<T,GaldrSnow>){
            controls[1]=.18;controls[2]=800;controls[3]=.5;controls[4]=.75;
            GaldrSnow_Ctor(&unit);
        }else GaldrOsc_Ctor(&unit);
    }
    void run(int block){
        if constexpr(std::is_same_v<T,GaldrSnow>)GaldrSnow_next(&unit,block);
        else GaldrOsc_next(&unit,block);
    }
};
template<class T> void compare(int kind,int block){
    captured.clear();restored=0;
    Fixture<T> a(819);
    for(int i=0;i<48000;i+=block)a.run(block);
    a.run(block);
    assert(captured.size()==(kind==1?16:487));
    score::Packet message;
    message.text(",ii"+std::string(captured.size(),'f'));
    message.integer(kind);message.integer(a.graph.mNode.mID);
    for(float f:captured)message.real(f);
    sc_msg_iter args(message.bytes.size(),(const char*)message.bytes.data());
    stateCommand(nullptr,nullptr,&args,nullptr);
    Fixture<T> b(9839);
    for(int i=0;i<48000;i+=block)b.run(block);
    b.run(block);
    assert(restored==1);
    double energy=0;
    for(int i=0;i<96000;i+=block){
        for(int c=0;c<2;++c){
            assert(!memcmp(a.outputs[c],b.outputs[c],block*sizeof(float)));
            for(int j=0;j<block;++j)energy+=fabs(a.outputs[c][j]);
        }
        a.run(block);b.run(block);
    }
    assert(energy>0&&std::isfinite(energy));
    printf("Galdr %d block %d: 96000 identical stereo frames (absolute sum %.2f)\n",kind,block,energy);
}
int main(){
    InterfaceTable table{};table.fSendNodeReply=receive;ft=&table;enabled=true;
    for(int n:{1,8,16,32,64,128,256}){
        compare<GaldrOsc>(1,n);compare<GaldrSnow>(2,n);
    }
}
