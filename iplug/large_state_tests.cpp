// SPDX-License-Identifier: GPL-3.0-or-later
#ifdef TEST_DELAY
#include "../build/LargeDelayUGens.cpp"
#else
#include "../build/LargeReverbUGens.cpp"
#endif
#include <cassert>
#include <memory>
template<class T> struct Fixture{
    Graph graph{};Rate rate{};Wire wire{};T u{};
    float audio[256]{},left[256]{},right[256]{},*outputs[2]={left,right};
    float controls[5]={0,.8f,.82f,.52f,.45f},*inputs[5];Wire *wires[5];
    Fixture(int n,int channels){
        graph.mNode.mID=2042;
        rate={48000,1./48000,n/48000.,48000./n,1./n,2*M_PI/48000,n,n/3,n%3,1./std::max(1,n/3)};
        for(int i=0;i<5;i++){wires[i]=&wire;inputs[i]=controls+i;}
        inputs[0]=audio;
        if(channels==2)inputs[1]=audio;
#ifdef TEST_DELAY
        controls[1]=4;controls[2]=.375f;controls[3]=2;
#endif
        u.mParent=&graph;u.mParentIndex=17;u.mRate=&rate;u.mBufLength=n;u.mCalcRate=calc_FullRate;
        u.mNumInputs=5;u.mNumOutputs=channels;u.mInput=wires;u.mInBuf=inputs;u.mOutBuf=outputs;
        T::init(&u);
    }
    ~Fixture(){
#ifdef TEST_DELAY
        DelayUnit_Dtor(&u);
#endif
    }
    void run(int frame,float gain){
        for(int i=0;i<u.mBufLength;++i)audio[i]=gain*sin(.023*(frame+i));
        u.mCalcFunc(&u,u.mBufLength);
    }
};
template<class T>void check(const char* name,int channels=1){
    auto pool=std::make_unique<largeDSP::Bank>();
    largeDSP::mapping.bank=pool.get();
    for(int n:{1,8,16,32,64,128,256}){
        pool->used=0;auto &slot=pool->data[0];slot.record.key={};slot.matched=0;
        Fixture<T> a(n,channels),b(n,channels);
        int i=0;
#ifdef TEST_DELAY
        // Cross the 262144-sample wrap. Keep the two prehistories independent
        // until the checkpoint and start the next ramp from different settings.
        b.controls[2]=.21f;b.controls[3]=1.4f;
        auto other=std::make_unique<largeDSP::Bank>();
        for(;i+n<288000;i+=n){
            a.run(i,1);
            largeDSP::mapping.bank=other.get();b.run(i,-.25);
            largeDSP::mapping.bank=pool.get();
        }
        a.controls[2]=b.controls[2]=.32f;
        a.controls[3]=b.controls[3]=1.63f;
#else
        for(;i+n<24000;i+=n){a.run(i,1);b.run(i,-.25);}
#endif
        a.run(i,0);assert(slot.record.key.count>0);
        b.run(i,0);assert(slot.matched);
        double sum=0;
        for(int j=0;j<22000;j+=n){
            for(int c=0;c<channels;++c){
                assert(!memcmp(a.outputs[c],b.outputs[c],n*sizeof(float)));
                for(int k=0;k<n;k++)sum+=fabs(a.outputs[c][k]);
            }
            i+=n;a.run(i,0);b.run(i,0);
        }
        assert(std::isfinite(sum)&&sum>0);
    }
    largeDSP::mapping.bank=nullptr;
    printf("%s matched seven sizes\n",name);
}
int main(){
    InterfaceTable table{};ft=&table;
    table.fRTAlloc=[](World*,size_t n){return malloc(n);};
    table.fRTFree=[](World*,void*p){free(p);};
#ifdef TEST_DELAY
    check<LargeDelayN>("DelayN");
    check<LargeDelayL>("DelayL");
    check<LargeDelayC>("DelayC");
    check<LargeCombN>("CombN");
    check<LargeCombL>("CombL");
    check<LargeCombC>("CombC");
    check<LargeAllpassN>("AllpassN");
    check<LargeAllpassL>("AllpassL");
    check<LargeAllpassC>("AllpassC");
#else
    check<LargeFreeVerb>("FreeVerb");
    check<LargeFreeVerb2>("FreeVerb2",2);
#endif
}
