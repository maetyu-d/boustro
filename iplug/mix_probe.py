# In.ar(0,2) -> BoustroCompare. This tap has no output and precedes the mute monitor.
from struct import pack
from pathlib import Path
def name(s):
    return bytes([len(s)])+s.encode()
data=b"SCgf"+pack(">IH",2,1)+name("boustroCompare")
data+=pack(">IfIII",1,0.,0,0,2)
data+=name("In")+pack(">BIIHiiBB",2,1,2,0,-1,0,2,2)
data+=name("BoustroCompare")+pack(">BIIHiiiiH",2,2,0,0,0,0,0,1,0)
Path("build/boustroCompare.scsyndef").write_bytes(data)
