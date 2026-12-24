#include <string>
#include <memory>
#include <cassert>
#include <cstdio>
#include VOICE_FILE
using Voice=::VOICE_NAME::VOICE_NAME;
struct Fixture {
    Graph graph{};Rate rate{};Wire wire{};RGen rng;
    float controls[24],*inputs[24],samples[256],*outputs[1]={samples};
    Wire *wires[24];
    alignas(Voice) unsigned char storage[sizeof(Voice)]{};
    Voice *voice;
    Fixture(int block,int seed){
        graph.mNode.mID=100000042;rate.mSampleRate=48000;rate.mSlopeFactor=1./block;
        rng.init(seed);graph.mRGen=&rng;
        for(int i=0;i<24;i++){inputs[i]=controls+i;wires[i]=&wire;controls[i]=.35f;}
        controls[0]=220;
        std::string name=VOICE_FILE;
        if(name=="BLOsc.cpp")controls[2]=1;
        if(name=="NeoFormant.cpp"||name=="VosimOsc.cpp")controls[1]=400;
        if(name=="VosimOsc.cpp")controls[2]=800;
        if(name=="VarShapeOsc.cpp")controls[4]=330;
        if(name=="ZOsc.cpp")controls[1]=500;
        if(name=="HarmonicOsc.cpp")controls[1]=1;
        if(name.find("Drum")!=std::string::npos||name=="StringVoice.cpp"){
            controls[0]=1;controls[1]=1;controls[name=="StringVoice.cpp"?2:3]=125;
        }
        auto *u=new(storage) Unit{};
        u->mBufLength=block;u->mCalcRate=calc_FullRate;u->mParent=&graph;u->mRate=&rate;
        u->mNumInputs=24;u->mNumOutputs=1;u->mInput=wires;u->mInBuf=inputs;u->mOutBuf=outputs;
        voice=new(storage) Voice;
    }
    ~Fixture(){voice->~Voice();}
    void run(int n,int i,bool other){
        if(controls[0]<=1){controls[0]=i%4096<n;controls[5]=other?.1f:.62f; if(std::string_view(VOICE_FILE)=="StringVoice.cpp")controls[2]=other?25:135;}
        else controls[0]=other?131:337;
        voice->mCalcFunc(voice,n);
    }
};
int main(){
    InterfaceTable table{};ft=&table;
    auto pool=std::make_unique<largeDSP::Bank>();
    largeDSP::mapping.bank=pool.get();
    for(int n:{1,8,16,32,64,128,256}){
        auto &slot=pool->data[0];slot={};pool->used=0;
        Fixture a(n,42),b(n,99);
        int i=0;
        for(;i+n<24000;i+=n){a.run(n,i,false);b.run(n,i,true);}
        double energy=0;
        for(int j=0;j<48000;j+=n,i+=n){
            a.run(n,i,false);b.run(n,i,false);
            if(!slot.matched||memcmp(a.samples,b.samples,n*sizeof(float))){
                fprintf(stderr,"%s mismatch n=%d frame=%d matched=%d\n",VOICE_FILE,n,j,slot.matched);return 1;
            }
            for(int k=0;k<n;k++)energy+=fabs(a.samples[k]);
        }
        assert(std::isfinite(energy)&&energy>0);
    }
    largeDSP::mapping.bank=nullptr;
    printf("%s matched seven block sizes\n",VOICE_FILE);
}
