// SPDX-License-Identifier: GPL-3.0-or-later
#include "../build/LargeJPverbRaw.cpp"
#include <cassert>
#include <memory>
#include <vector>
int main(){
    auto a=std::make_unique<mydsp>(),b=std::make_unique<mydsp>();
    std::vector<float> data(561412);
    float in[256],silence[256]{},l[256],r[256],l2[256],r2[256];
    float *excite[]={in,in},*zero[]={silence,silence},*ref[]={l,r},*test[]={l2,r2};
    for(int n:{1,8,16,32,64,128,256}){
        a->init(48000);b->init(48000);
        for(int t=0;t<96000;t+=n){
            for(int i=0;i<n;i++)in[i]=.125f*sin((i+t)*.0123f);
            a->compute(n,excite,ref);b->compute(n,zero,test);
        }
        assert(memcmp(l,l2,n*sizeof(float))!=0);
        a->history(data.data(),false);b->history(data.data(),true);
        double energy=0;
        for(int t=0;t<96000;t+=n){
            a->compute(n,zero,ref);b->compute(n,zero,test);
            assert(!memcmp(l,l2,n*sizeof(float))&&!memcmp(r,r2,n*sizeof(float)));
            for(int i=0;i<n;i++)energy+=fabs(l[i])+fabs(r[i]);
        }
        assert(energy>0&&std::isfinite(energy));
        printf("JPverb tail matched block %d, sum %.6f\n",n,energy);
    }
}
