// SPDX-License-Identifier: GPL-3.0-or-later
// Example external UGen. Its two feedback lines cross into opposite channels.
// It accepts the same five input ports as FreeVerb2 for the integration test.
#include "SC_PlugIn.h"
#include "ImportedHistory.hpp"
static InterfaceTable *ft;
using Stream=boustro::Scalar<uint64_t>;
using Phase=boustro::Scalar<double>;
struct ImportedTank: Unit {
    static constexpr int size=4096;
    boustro::ImportedHistory<17,2,2*size+1+Stream::words+Phase::words> history;
    uint64_t rng;
    double phase;
    float ring[2][size];
    int pos;
};
static void processTank(ImportedTank *unit,int frames){
    unit->history.process(unit,frames,[&](float *p){
        *p=unit->pos;memcpy(p+1,unit->ring,sizeof(unit->ring));
        Stream::save(p+8193,unit->rng);
        Phase::save(p+8193+Stream::words,unit->phase);
    },[&](const float *p){
        if(!(p[0]>=0 && p[0]<ImportedTank::size && p[0]==floorf(p[0])))return false;
        for(int i=1;i<=2*ImportedTank::size;++i)
            if(!std::isfinite(p[i])||fabsf(p[i])>1)return false;
        uint64_t rng;double phase;
        if(!Stream::load(p+8193,rng)||!Phase::load(p+8193+Stream::words,phase)||
           phase<0||phase>=1)return false;
        unit->rng=rng;unit->phase=phase;
        unit->pos=int(p[0]);memcpy(unit->ring,p+1,sizeof(unit->ring));return true;
    });
    const float base=.45f+.45f*std::clamp(IN0(3),0.f,1.f);
    for(int i=0;i<frames;++i){
        unit->rng=unit->rng*6364136223846793005ULL+1442695040888963407ULL;
        unit->phase+=.37/48000.;
        if(unit->phase>=1)unit->phase-=1;
        float gain=base+.025f*float(unit->phase)+.01f*float(unit->rng>>40)/16777216.f;
        int j=unit->pos;
        float l=unit->ring[0][j],r=unit->ring[1][j];
        unit->ring[0][j]=tanhf(IN(0)[i]+gain*r);
        unit->ring[1][j]=tanhf(IN(1)[i]+gain*l);
        OUT(0)[i]=l;OUT(1)[i]=r;
        unit->pos=(j+1)%ImportedTank::size;
    }
}
static void ImportedTank_Ctor(ImportedTank *unit){
    unit->rng=UINT64_MAX;unit->phase=.123456789012345;
    unit->history={};unit->pos=0;memset(unit->ring,0,sizeof(unit->ring));
    SETCALC(processTank);
    OUT0(0)=OUT0(1)=0;
}
PluginLoad(ImportedTank){
    ft=inTable;boustro::connectHistory();DefineSimpleUnit(ImportedTank);
}
