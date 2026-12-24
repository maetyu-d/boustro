"""Create the native Tuned Body adapter from portedplugins and DaisySP."""
from pathlib import Path
import os

root=Path(os.getenv("PORTED_SRC","build/ported-upstream"))
out=Path("build/modal-state")
out.mkdir(parents=True,exist_ok=True)
def adapt(filename,*changes):
    src=(root/filename).read_text()
    for before,after in changes:
        if before not in src: raise ValueError(f"Unsupported source {filename}")
        src=src.replace(before,after,1)
    (out/("modal.cpp" if filename.endswith("/resonator.cpp") else "ModalUnit.cpp" if filename.endswith("/Resonator.cpp") else Path(filename).name)).write_text(src)

daisy="DaisySP/Source/PhysicalModeling/"
adapt(daisy+"resonator.h",("  private:", """
    void transfer(float *&p,bool read){
        for(auto &x:state_1_)moveValue(p,x,read);
        for(auto &x:state_2_)moveValue(p,x,read);
    }
  private:"""),
    ("    int   resolution_;","""  public:
    void transfer(float *&p,bool read){
        static_assert(kMaxNumModes==24);
        for(auto &filter:mode_filters_)filter.transfer(p,read);
    }
  private:
    int resolution_;"""))
adapt(daisy+"resonator.cpp",("using namespace daisysp;", "namespace daisysp {"),("i < resolution;","i < resolution_;"))
with (out/"modal.cpp").open("a") as f: f.write("\n}\n")
base="plugins/Resonator/Resonator."
adapt(base+"hpp",('#include "daisysp.h"','#include "resonator.h"'),
      ("  Resonator();","  StateClock clock{};\n  Resonator();"))
adapt(base+"cpp",("static InterfaceTable *ft;",""),
      ('#include "Resonator.hpp"','''#include "SC_PlugIn.hpp"
static InterfaceTable *ft;
#define BOUSTRO_TAPE 6
#include "PluginCheckpoint.hpp"
#include "modal.cpp"
#include "Resonator.hpp"'''),
      ("  ft = inTable;",'''  ft = inTable;
  DefinePlugInCmd("boustroResonator1",stateCommand,nullptr);'''),
      ("  const float *input",'''  checkpoint(this,nSamples,6,52,[&](float *p,bool read){
      moveValue(p,m_freq_past,read);moveValue(p,m_structure_past,read);
      moveValue(p,m_brightness_past,read);moveValue(p,m_damping_past,read);
      resonator.transfer(p,read);
  });
  const float *input'''))
