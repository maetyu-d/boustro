// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the interval between transform triggers with nonzero histories.
#include "../build/LargeFFT_UGens.cpp"
#include "../build/LargePV_UGens.cpp"
#include <memory>
#include <cassert>
InterfaceTable *ft;
struct Chain {
    World world{};Graph graph{};
    FFT analysis{};IFFT synthesis{};PV_MagFreeze hold{};
    float input[256]{},trigger=-1,gate=1,signal[256]{},token{};
    float *inputs[5]={&trigger,input,input,input,&gate},*output[1]={signal},*chain[1]={&token};
    float data[2048],overlap[2048],mags[1023];
    Chain(int n,float history){
        graph.mNode.mID=2701;world.mFullRate.mBufLength=n;
        int index=0;
        for(Unit *u:{(Unit*)&analysis,(Unit*)&synthesis,(Unit*)&hold}){
            u->mWorld=&world;u->mParent=&graph;u->mParentIndex=++index;
            u->mInBuf=inputs;u->mOutBuf=chain;
        }
        analysis.m_audiosize=synthesis.m_audiosize=2048;
        analysis.m_numSamples=synthesis.m_numSamples=n;
        analysis.m_hopsize=analysis.m_shuntsize=1024;
        analysis.m_inbuf=data;synthesis.m_olabuf=overlap;
        synthesis.mOutBuf=output;
        hold.m_mags=mags;hold.m_numbins=1023;
        hold.m_dc=history;hold.m_nyq=-history;
        for(int i=0;i<2048;i++){
            data[i]=history*sinf(.035f*i);
            overlap[i]=history*cosf(.02f*i);
            if(i<1023)mags[i]=history*(i+1);
        }
        analysis.timer.remaining=synthesis.timer.remaining=hold.timer.remaining=n;
    }
    void step(){
        FFT_next(&analysis,1);
        PV_MagFreeze_next(&hold,1);
        IFFT_next(&synthesis,synthesis.m_numSamples);
    }
};
int main(){
    auto pool=std::make_unique<largeDSP::Bank>();
    largeDSP::mapping.bank=pool.get();
    for(int n:{1,8,16,32,64,128,256}){
        pool->used=0;
        for(auto &s:pool->data)s={};
        Chain a(n,.25f),b(n,.15f);
        for(int i=0;i<768;i+=n){
            a.step();b.step();
            assert(!memcmp(a.data,b.data,sizeof(a.data)));
            assert(!memcmp(a.mags,b.mags,sizeof(a.mags)));
            assert(a.hold.m_dc==b.hold.m_dc&&a.hold.m_nyq==b.hold.m_nyq);
            assert(!memcmp(a.overlap,b.overlap,sizeof(a.overlap)));
            assert(!memcmp(a.signal,b.signal,n*sizeof(float)));
        }
        assert(pool->data[0].matched==12&&pool->data[1].matched==14&&pool->data[2].matched==13);
        printf("FFT, frozen bins and overlap matched block %d\n",n);
    }
    largeDSP::mapping.bank=nullptr;
}
