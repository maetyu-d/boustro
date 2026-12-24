#include <cstdio>
#include <cassert>
#include <memory>
#include "DistortionUGens.cpp"
#undef PluginLoad
#define PluginLoad(name) void registerPiano(InterfaceTable *inTable)
#define ft pianoTable
#include "MdaUGens.cpp"
#undef ft
template<class T>struct Fixture{
    Graph graph{}; Rate rate{}; RGen random; Wire wire{};
    float audio[256]{},left[256]{},right[256]{},*outputs[2]={left,right};
    float controls[16]{},*inputs[16]; Wire *wires[16];
    T u{};
    static constexpr bool piano=std::is_same_v<T,MdaPiano>;
    Fixture(int n,bool alternate,void(*ctor)(T*)){
        graph.mNode.mID=2042;random.init(alternate?50:54);graph.mRGen=&random;
        rate.mSampleRate=48000;rate.mSampleDur=1./48000;rate.mSlopeFactor=1./n;
        for(int i=0;i<16;i++){wires[i]=&wire;inputs[i]=controls+i;controls[i]=.45f;}
        if(piano){controls[0]=alternate?440:220;controls[1]=1;controls[2]=90;controls[14]=0;}
        else inputs[0]=audio;
        u.mParent=&graph;u.mParentIndex=17;u.mRate=&rate;u.mBufLength=n;u.mCalcRate=calc_FullRate;
        u.mNumInputs=16;u.mNumOutputs=piano?2:1;u.mInput=wires;u.mInBuf=inputs;u.mOutBuf=outputs;
        ctor(&u);
    }
    void run(int n,int i,bool alternate){
        if(!piano){
            for(int k=0;k<n;k++)audio[k]=(alternate?-.18f:.78f)*sin(.04*(i+k));
            if constexpr(std::is_same_v<T,SmoothDecimator>||std::is_same_v<T,Decimator>){
                controls[1]=alternate?6100:8700;controls[2]=std::is_same_v<T,Decimator>?9:.5f;
            }else controls[1]=alternate?.1f:.5f;
        }else if(i>54000)controls[1]=0;
        u.mCalcFunc(&u,n);
    }
};
template<class T>void test(const char *name,void(*ctor)(T*)){
    auto bank=std::make_unique<largeDSP::Bank>();largeDSP::mapping.bank=bank.get();
    for(int n:{1,8,16,32,64,128,256}){
        bank->data[0]={};bank->used=0;
        Fixture<T> a(n,false,ctor),b(n,true,ctor);
        int i=0;
        for(;i+n<24000;i+=n){a.run(n,i,false);b.run(n,i,true);}
        double energy=0;
        for(int j=0;j<48000;j+=n,i+=n){
            a.run(n,i,false);b.run(n,i,false);
            assert(bank->data[0].matched);
            for(int c=0;c<a.u.mNumOutputs;c++){
                assert(!memcmp(a.outputs[c],b.outputs[c],n*sizeof(float)));
                for(int k=0;k<n;k++)energy+=fabs(a.outputs[c][k]);
            }
        }
        assert(energy>0&&std::isfinite(energy));
    }
    largeDSP::mapping.bank=nullptr;printf("%s matched seven sizes\n",name);
}
int main(){
    InterfaceTable table{};ft=pianoTable=&table;
#define CHECK(name) test(#name,name##_Ctor)
    CHECK(CrossoverDistortion);CHECK(SmoothDecimator);CHECK(Decimator);
    CHECK(Disintegrator);CHECK(MdaPiano);
}
