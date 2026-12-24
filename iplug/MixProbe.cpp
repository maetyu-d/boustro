// Test-only final bus capture. Only an explicitly armed private bank accepts writes.
#include "SC_PlugIn.h"
#include "LargeDSP.hpp"
static InterfaceTable *ft;
struct BoustroCompare: Unit {int pos;};
static void capture(BoustroCompare *unit,int n){
    auto *bank=largeDSP::mapping.bank;
    if(!bank||!bank->probe||(bank->probe==1&&unit->pos>=largeDSP::mixFrames))return;
    for(int i=0;i<n;i++){
        float *p=bank->samples+2*(unit->pos%largeDSP::mixFrames);
        p[0]=IN(0)[i];p[1]=IN(1)[i];
        if(++unit->pos==largeDSP::mixFrames&&bank->probe==1)break;
    }
    __atomic_store_n(&bank->recorded,unit->pos,__ATOMIC_RELEASE);
}
static void BoustroCompare_Ctor(BoustroCompare *unit){
    // A live graph reset recreates this unit in the same capture bank.
    // Only a new server/bank starts a new whole-performance recording.
    auto *bank=largeDSP::mapping.bank;
    unit->pos=bank&&bank->probe==2?__atomic_load_n(&bank->recorded,__ATOMIC_ACQUIRE):0;
    SETCALC(capture);
}
PluginLoad(BoustroCompare){
    ft=inTable;largeDSP::mapping.connect();
    DefineSimpleUnit(BoustroCompare);
}
