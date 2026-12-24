#pragma once

// Based on
// https://ccrma.stanford.edu/~jos/filters/DC_Blocker_Software_Implementations.html
namespace dcblocker {
class Dcblocker {
public:
  void init() {
    xm1 = 0.0;
    ym1 = 0.0;

    r = 0.995f;
  };

#ifdef BOUSTRO_STATE
  void history(float *&v,bool read){
    if(read){xm1=v[0];ym1=v[1];}else{v[0]=xm1;v[1]=ym1;}
    v+=2;
  }
#endif
  float process(float sample) {
    float y = sample - xm1 + r * ym1;
    xm1 = sample;
    ym1 = y;
    return y;
  };

private:
  float xm1, ym1, r;
};
} // namespace dcblocker
