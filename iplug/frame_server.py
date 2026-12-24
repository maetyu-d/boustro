"""Build the 3.14.1 private scsynth with a frame clock for scheduled bundles."""
from pathlib import Path
import hashlib,os,subprocess
root=Path(__file__).resolve().parents[1]
src=Path(os.getenv("SC_INCLUDE",root/"build/sc314-headers/include")).resolve().parent
build=root/"build/frame-server"
build.mkdir(parents=True,exist_ok=True)
driver=(src/"server/scsynth/SC_CoreAudio.cpp").read_text()
if hashlib.sha1(b"blob "+str(len(driver.encode())).encode()+b"\0"+driver.encode()).hexdigest()!="81e49c4c7779ba886d1d89add93ea3b27ef7d185":
    raise ValueError("Expected SC 3.14.1 Core Audio driver")
start=driver.index("void SC_CoreAudioDriver::Run(const AudioBufferList")
end=driver.index("oscTime = mOSCbuftime = nextTime;",start)
body=driver[start:end]
body=body.replace("mOSCbuftime = oscTime;", """
        // This standalone process owns exactly one world. Immediate commands,
        // including boot and /sync, don't anchor the performance.
        static int64 origin=0,frames=0;
        static int outputShift=0;
        static float carry[2][512]={};
        const bool fixed=boustroPrivate && world->mSampleRate==48000.;
        auto atFrame=[](int64 frame)->int64 {
            return origin + (frame / 48000) * 4294967296LL
                + ((frame % 48000)*4294967296LL+24000)/48000;
        };
        if(fixed && largeDSP::mapping.bank &&
           __atomic_exchange_n(&largeDSP::mapping.bank->reanchor,0,__ATOMIC_ACQ_REL)){
            origin=frames=0;
            outputShift=0;
            memset(carry,0,sizeof(carry));
            __atomic_store_n(&largeDSP::mapping.bank->rendered,0,__ATOMIC_RELEASE);
            __atomic_store_n(&largeDSP::mapping.bank->deviceOrigin,0,__ATOMIC_RELEASE);
            __atomic_store_n(&largeDSP::mapping.bank->stoppedFrame,0,__ATOMIC_RELEASE);
        }
        if (fixed && origin) oscTime=atFrame(frames);
        mOSCbuftime = oscTime;
""")
body=body.replace("int64 nextTime = oscTime + oscInc;", """
            int64 nextTime = oscTime + oscInc;
            if(fixed){
                auto *bank=largeDSP::mapping.bank;
                int64 deviceFrame=int64(llround(mPrevSampleTime))+bufFramePos;
                int64 request=(!origin && bank)?__atomic_load_n(&bank->requestedOrigin,__ATOMIC_ACQUIRE):0;
                // A replacement shares the output device's sample timeline.
                // Arm within one second of the timed /n_run only.
                bool armed=request>0 && bufFrames<=512 && mScheduler.NextTime()<oscTime+4294967296LL
                    && std::abs(request-deviceFrame)<48000;
                if(armed && request>=deviceFrame+bufFrames){
                    nextTime=std::min<int64>(nextTime,mScheduler.NextTime()-1);
                }else if(!origin && (armed||mScheduler.NextTime()<=nextTime)){
                    if(armed){
                        outputShift=int(std::max<int64>(0,request-deviceFrame));
                        bank->outputShift=outputShift;
                    }
                    if(largeDSP::mapping.bank)
                        __atomic_store_n(&largeDSP::mapping.bank->hostOrigin,
                            int64_t(llround(mPrevHostSecs*48000.))+bufFramePos,__ATOMIC_RELEASE);
                    if(largeDSP::mapping.bank)
                        __atomic_store_n(&largeDSP::mapping.bank->deviceOrigin,
                            int64_t(llround(mPrevSampleTime))+bufFramePos,__ATOMIC_RELEASE);
                    origin=mScheduler.NextTime();
                    oscTime=origin;
                }
                if(origin){
                    frames+=bufFrames;
                    nextTime=atFrame(frames);
                    oscToSamples=48000./4294967296.;
                }
            }
            // Half-open block boundary with rounding to nearest frame.
            const int64 cutoff=fixed && origin ? nextTime-44740 : nextTime;
""").replace("while ((schedTime = mScheduler.NextTime()) <= nextTime)", "while ((schedTime = mScheduler.NextTime()) <= cutoff)")
assert body.count("World_Run(world);")==1
body=body.replace("World_Run(world);", """World_Run(world);
            if(fixed && origin && largeDSP::mapping.bank){
                auto *clock=largeDSP::mapping.bank;
                if(reinterpret_cast<Node*>(world->mTopGroup)->mCalcFunc==Node_NullCalc){
                    int64_t unset=0;
                    __atomic_compare_exchange_n(&clock->stoppedFrame,&unset,frames-bufFrames+1,false,
                                                __ATOMIC_RELEASE,__ATOMIC_RELAXED);
                }
                bool test=clock->monitorDevice && numOutputBuses==2 && world->mNumAudioBusChannels>=4096;
                if(outputShift||test){
                    for(int ch=0;ch<2 && ch<numOutputBuses;++ch){
                        float *dst=outputBuses+ch*bufFrames;
                        int src=test?4094+ch:ch;
                        if(outputTouched[src]!=bufCounter)std::fill_n(dst,bufFrames,0.f);
                        else if(test)std::copy_n(outputBuses+src*bufFrames,bufFrames,dst);
                        if(outputShift){
                            float saved[512];
                            std::copy_n(dst+bufFrames-outputShift,outputShift,saved);
                            memmove(dst+outputShift,dst,(bufFrames-outputShift)*sizeof(float));
                            std::copy_n(carry[ch],outputShift,dst);
                            std::copy_n(saved,outputShift,carry[ch]);
                        }
                        if(test){
                            for(int k=0;k<bufFrames && frames-bufFrames+k<largeDSP::mixFrames;++k)
                                clock->samples[2*(frames-bufFrames+k)+ch]=dst[k];
                            std::fill_n(dst,bufFrames,0.f);
                        }
                        outputTouched[ch]=bufCounter;
                    }
                    if(test)__atomic_store_n(&clock->recorded,int(std::min<int64>(frames,largeDSP::mixFrames)),__ATOMIC_RELEASE);
                }
                __atomic_store_n(&clock->rendered,frames,__ATOMIC_RELEASE);
            }""")
driver=driver[:start]+body+driver[end:]
driver=driver.replace('#include <stdlib.h>', '#include <stdlib.h>\n#include "../../iplug/LargeDSP.hpp"\n#include "SC_Node.h"\nextern "C" void Node_NullCalc(Node*);\nstatic const bool boustroPrivate=[](){largeDSP::mapping.connect();return getenv("BOUSTRO_DSP_BANK")!=nullptr;}();',1)
# Identify which scheduled bundle was late in isolated timing tests.
driver=driver.replace('scprintf("late %.9f\\n", seconds);', r"""
                scprintf("late %.9f\n", seconds);
                if(packet->mSize>20 && std::getenv("BOUSTRO_TRACE_LATE")){
                    const char* ptr=packet->mData+20;
                    const char* end=packet->mData+packet->mSize;
                    for(int field=0;field<3 && ptr<end;++field){
                        auto nul=(const char*)memchr(ptr,0,end-ptr);
                        if(!nul)break;
                        scprintf("OSC field %d %.*s\n",field,int(nul-ptr),ptr);
                        auto len=((nul-ptr+4)&~3);
                        if(len>=end-ptr)break;
                        ptr+=len;
                    }
                }""")
if not (build/"SC_CoreAudio.cpp").exists() or (build/"SC_CoreAudio.cpp").read_text()!=driver:
    (build/"SC_CoreAudio.cpp").write_text(driver)
world=(src/"server/scsynth/SC_World.cpp").read_text()
if hashlib.sha1(b"blob "+str(len(world.encode())).encode()+b"\0"+world.encode()).hexdigest()!="25682d4997de10c0333a5b409f3b74a89674ea3a":
    raise ValueError("Expected SC 3.14.1 World lifecycle")
# Helpers run plug-in code during the final audio callback and unit destructors.
# Unload only after both have completed.
unload="    if (unload_plugins)\n        deinitialize_library();"
finish="    free_alig(world);\n}"
assert world.count(unload)==1 and world.count(finish)==1
world=world.replace(unload,"").replace(finish,"    free_alig(world);\n"+unload+"\n}")
arena='#define BOUSTRO_BUFFER_SERVER 1\n#include "../../iplug/RecordingArena.hpp"\n'
# Crash tests kill private servers without running SC's destructor. Unlink
# the test-only mapping once created. Its open mapping lives until host exit.
control="world->mControlBus = hw->mShmem->get_control_busses();"
assert world.count(control)==1
world=world.replace(control,control+"""
            if (std::getenv("BOUSTRO_RECOVERY_TEST"))
                server_shared_memory_creator::cleanup(inOptions->mSharedMemoryID);""")
assert world.count("void zfree(void* ptr) { return free_alig(ptr); }")==1
world=arena+world.replace("void zfree(void* ptr) { return free_alig(ptr); }",
    "void zfree(void* ptr) { if (!recording::server.owns(ptr)) free_alig(ptr); }")
for item in ("nrtbuf","rtbuf"):
    assert world.count("free_alig("+item+"->data);")==1
    world=world.replace("free_alig("+item+"->data);","zfree("+item+"->data);")
commands=(src/"server/scsynth/SC_SequencedCommand.cpp").read_text()
start=commands.index("bool BufAllocCmd::Stage2()")
assign=commands.index("    mSndBuf = *buf;",start)
commands=arena+commands[:assign]+"""
    if (mNumChannels==2 && recording::connected) {
        if (auto *shared=recording::server.allocate(mBufIndex,mNumFrames)) {
            zfree(buf->data);
            buf->data=shared;
        }
    }
"""+commands[assign:]
if not (build/"SC_SequencedCommand.cpp").exists() or (build/"SC_SequencedCommand.cpp").read_text()!=commands:
    (build/"SC_SequencedCommand.cpp").write_text(commands)
if not (build/"SC_World.cpp").exists() or (build/"SC_World.cpp").read_text()!=world:
    (build/"SC_World.cpp").write_text(world)
subprocess.run(["cmake","-S",str(root/"iplug/server"),"-B",str(build),"-G","Ninja",
                "-DSC_ROOT="+str(src),"-DCMAKE_BUILD_TYPE=Release","-DCMAKE_OSX_ARCHITECTURES=arm64",
                "-DCMAKE_OSX_DEPLOYMENT_TARGET=12.0"],check=True)
subprocess.run(["cmake","--build",str(build),"-j3"],check=True)
