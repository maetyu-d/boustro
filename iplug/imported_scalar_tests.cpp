// SPDX-License-Identifier: GPL-3.0-or-later
#include "SC_PlugIn.h"
#include "ImportedHistory.hpp"
#include <cassert>
#include <cstdio>
#include <limits>

template<class T> void roundTrip(T value){
    using C=boustro::Scalar<T>;
    float words[C::words];
    C::save(words,value);
    T out{};
    assert(C::load(words,out)&&!memcmp(&value,&out,sizeof value));
    for(float invalid:{-1.f,65536.f,.5f,INFINITY,NAN}){
        words[0]=invalid;
        assert(!C::load(words,out)&&!memcmp(&value,&out,sizeof value));
    }
}
int main(){
    roundTrip(uint64_t(-1));roundTrip(uint32_t(-1));
    roundTrip(-0.);roundTrip(std::numeric_limits<double>::denorm_min());
    roundTrip(std::numeric_limits<double>::max());
    uint64_t rng=1;
    for(int i=0;i<100000;i++){
        rng=rng*6364136223846793005ULL+1442695040888963407ULL;
        roundTrip(rng);roundTrip(uint32_t(rng));
        double d;memcpy(&d,&rng,sizeof d);
        if(std::isfinite(d))roundTrip(d);
    }
    float invalid[4]={65535,65535,65535,65535};
    double out=123;
    assert(!boustro::Scalar<double>::load(invalid,out)&&out==123);
    puts("Imported scalar round trips and malformed records passed");
}
