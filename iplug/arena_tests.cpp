#include "RecordingArena.hpp"
#include <cassert>
#include <iostream>
int main(){
    recording::Arena app,host;
    if(!app.open()){perror("create");return 1;}
    if(!host.open(app.name)){perror("attach");return 1;}
    app.detach();
    assert(!app.read(2,1));
    auto samples=host.allocate(2,2048);
    assert(samples&&host.owns(samples));
    samples[4095]=.375f;
    assert(app.read(2,2048)[4095]==.375f&&!app.read(2,2049));
    assert(!host.allocate(2,8)&&!app.read(2,1)&&!host.allocate(2,8));
    constexpr int last=recording::Arena::count-1;
    for(int id:{512,519,1024,last}){
        float *dst=host.allocate(id,17);
        assert(dst);
        dst[33]=float(id);
        assert(app.read(id,17)[33]==float(id));
    }
    assert(!app.read(-1,1)&&!app.read(last+1,1)&&!host.allocate(last+1,1));
    std::cout<<"Recording memory verified"<<std::endl;
}
