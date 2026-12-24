// SPDX-License-Identifier: GPL-3.0-or-later
#include "LargeDSP.hpp"
#include "../build/nh_hall.hpp"
#include <vector>
#include <cassert>
#include <cstdio>
int main(){
    nh_ugens::NHHall<> a(48000),b(48000);
    for(auto *u:{&a,&b}){
        u->set_rt60(9);u->set_stereo(.8f);
        u->set_low_shelf_parameters(250,.8f);u->set_hi_shelf_parameters(5200,.4f);
        u->set_early_diffusion(.7f);u->set_late_diffusion(.6f);
        u->set_mod_rate(.6f);u->set_mod_depth(.8f);
    }
    a.seed(302);b.seed(777);
    for(int i=0;i<72000;i++){
        a.process({{.1f*sinf(.013f*i),.2f*cosf(.021f*i)}});
        b.process({{0,0}});
    }
    std::vector<float> saved(a.historySize());
    a.history(saved.data(),false);
    b.history(saved.data(),true);
    double sum=0;
    for(int i=0;i<192000;i++){
        auto x=a.process({{0,0}}),y=b.process({{0,0}});
        assert(!memcmp(&x,&y,sizeof(x)));
        sum+=fabs(x[0])+fabs(x[1]);
    }
    assert(sum>0&&std::isfinite(sum));
    printf("NHHall: 192000 identical stereo frames, %zu history words\n",saved.size());
}
