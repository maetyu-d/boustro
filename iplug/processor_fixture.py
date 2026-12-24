"""Build an audio-rate mixed graph using the real bundled UGen names."""
from struct import pack

def mixed_graph(graph):
    # Retain the fixture's original controls, stereo input, HPFs and predelays.
    header=11+graph[10]
    assert graph[header:header+4]==pack(">i",2)
    start=graph.index(b"\x07Control")-4
    assert graph[start:start+4]==pack(">i",8)
    original=graph[start+4:graph.index(b"\x0cImportedTank")]
    constants=[.25,1.]
    units=[]
    def wire(x):
        if isinstance(x,tuple):return x
        if x not in constants:constants.append(x)
        return (-1,constants.index(x))
    def unit(name,inputs,outputs=1,op=0):
        index=len(units)+6
        units.append(pack(">B",len(name))+name.encode()+pack(">BiiH",2,len(inputs),outputs,op)
                     +b"".join(pack(">ii",*wire(x)) for x in inputs)+bytes([2])*outputs)
        return index,0
    voices=[
        unit("BLOsc",[131,.4,1]),
        unit("HarmonicOsc",[110,1]+[.04]*16),
        unit("NeoFormant",[740,115,.25]),
        unit("NeoVarSawOsc",[173,.37,.6]),
        unit("OscBank",[191,.4]+[.1]*7),
        unit("VarShapeOsc",[214,.37,.6,1,162]),
        unit("VosimOsc",[97,419,752,.44]),
        unit("ZOsc",[139,623,.4,.25]),
        unit("AnalogBassDrum",[0,1,.5,82,.45,.6,.1,.1]),
        unit("AnalogSnareDrum",[0,1,.5,163,.5,.7,.45]),
        unit("StringVoice",[0,1,121,.5,.4,.44,.65]),
    ]
    piano=unit("MdaPiano",[220,1,92]+[.5]*11+[0],2)
    sends=[]
    for c in range(2):
        mix=(piano[0],c)
        for voice in voices[c::2]:mix=unit("BinaryOpUGen",[mix,voice])
        mix=unit("BinaryOpUGen",[mix,.07],op=2)
        mix=unit("BinaryOpUGen",[mix,(3+2*c,0)])
        if c==0:
            mix=unit("CrossoverDistortion",[mix,.015,.5])
            mix=unit("SmoothDecimator",[mix,12500,.4])
        else:
            mix=unit("Decimator",[mix,16400,9])
            mix=unit("Disintegrator",[mix,.4,.75])
        sends.append(unit("AnalogDegrade",[mix,(0,2),(0,3),.25,(0,2)]))
    tank=unit("ImportedTank",sends+[1,(0,2),(0,3)],2)
    unit("Out",[(0,1),tank,(tank[0],1)],0)
    return (graph[:header]+pack(">i",len(constants))+b"".join(pack(">f",x) for x in constants)
            +graph[header+12:start]+pack(">i",len(units)+6)+original+b"".join(units)+pack(">H",0))
