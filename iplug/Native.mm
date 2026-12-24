#import <Cocoa/Cocoa.h>
#import <QuartzCore/CATransaction.h>
#import <CommonCrypto/CommonDigest.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include "Live.h"
#include "SongEditor.h"
#include "PhraseEdit.hpp"
#include "SynthDef.hpp"
#include <regex>
#include "Stock.h"
#include "LegacySnapshot.h"
#include "Osc.hpp"
struct Action {int kind;float x,y;int flag;};
extern "C" {
void *studio_open(NSView*);
void studio_place(void*,int,int,int,int);
void studio_send(void*,const char*,int);
int studio_next(void*,Action*);
int studio_paints(void*);
void studio_preview(void*,const char*);
void studio_close(void*);
}
static void sendScene(void *s,NSDictionary *data,int doc=0){
  NSData *buf=[NSJSONSerialization dataWithJSONObject:data options:0 error:nil];
  studio_send(s,[[NSString alloc]initWithData:buf encoding:NSUTF8StringEncoding].UTF8String,doc);
}
#include <memory>
#include <atomic>
using Cancellation=std::shared_ptr<std::atomic<bool>>;
// Preserve the original document schema and publish only complete folders.
static NSArray *assetsFor(NSDictionary *doc){
  return [doc[@"bindings"] arrayByAddingObjectsFromArray:doc[@"effects"]?:@[]];
}
// Imported instruments can share an internal name. Effect definitions still
// share the server namespace, so do not silently shadow them with a voice.
static void checkDefinitionSources(NSArray *assets){
  NSMutableDictionary *sources=[NSMutableDictionary dictionary];
  NSMutableSet *effects=[NSMutableSet set];
  for(NSDictionary *binding in assets)
    if(!binding[@"pitch"]&&binding[@"synthDef"])[effects addObject:binding[@"synthDef"]];
  for(NSDictionary *binding in assets){
    NSString *name=binding[@"synthDef"],*file=binding[@"file"];
    if(!name.length||[NSBundle.mainBundle pathForResource:name ofType:@"scsyndef"])continue;
    if(!file.length)throw std::runtime_error("Missing imported SynthDef file");
    if(sources[name]&&![sources[name] isEqual:file]&&[effects containsObject:name])
      throw std::runtime_error("Conflicting effect definition "+std::string(name.UTF8String));
    sources[name]=file;
  }
}
static std::shared_ptr<const std::string> stageRevision(NSString *alias,NSData *original){
  // Reuse a live path across rolling windows so plan comparisons stay stable.
  static std::mutex lock;
  static std::map<std::string,std::weak_ptr<const std::string>> files;
  std::lock_guard<std::mutex> guard(lock);
  for(auto it=files.begin();it!=files.end();)
    if(it->second.expired())it=files.erase(it);else ++it;
  auto &cached=files[alias.UTF8String];
  if(auto path=cached.lock())return path;
  NSMutableData *copy=[original mutableCopy];
  auto bytes=static_cast<const uint8_t*>(original.bytes);
  auto length=strlen(alias.UTF8String);
  if(length>127)throw std::runtime_error("Revision name too long");
  [copy replaceBytesInRange:NSMakeRange(11,bytes[10]) withBytes:alias.UTF8String length:length];
  static_cast<uint8_t*>(copy.mutableBytes)[10]=uint8_t(length);
  NSString *path=[NSTemporaryDirectory() stringByAppendingPathComponent:
                    [NSUUID.UUID.UUIDString stringByAppendingPathExtension:@"scsyndef"]];
  if(![copy writeToFile:path options:NSDataWritingWithoutOverwriting error:nil])
    throw std::runtime_error("Cannot stage imported SynthDef revision");
  auto lease=std::shared_ptr<const std::string>(new std::string(path.fileSystemRepresentation),
    [](const std::string *file){unlink(file->c_str());delete file;});
  cached=lease;
  return lease;
}
// Check each binding independently even when several share one compiled file.
static bool mappedPort(NSDictionary *voice,NSString *port){
  for(NSString *role in @[@"pitch",@"gate",@"stop"])if([voice[role][@"control"] isEqual:port])return true;
  if([voice[@"durationControl"] isEqual:port]||[voice[@"tempoControl"] isEqual:port])return true;
  for(NSString *key in voice[@"controls"])if([(voice[@"controls"][key][@"control"]?:key) isEqual:port])return true;
  return false;
}
static void validateVoicePorts(NSDictionary *voice,const score::SynthDef &def){
  if(!voice[@"pitch"]&&!voice[@"policy"])return; // effect or infrastructure
  auto requirePort=[&](id port){
    if(![port isKindOfClass:NSString.class]||!def.controls.count([port UTF8String]))
      throw std::runtime_error([[NSString stringWithFormat:@"%@ (%@): missing SynthDef control %@",
        voice[@"id"],voice[@"synthDef"],port] UTF8String]);
  };
  requirePort(voice[@"pitch"][@"control"]);
  for(NSString *role in @[@"gate",@"stop"])
    if(voice[role][@"control"]||([role isEqual:@"gate"]&&[voice[@"policy"] isEqual:@"gated"]))
      requirePort(voice[role][@"control"]);
  for(NSString *key in @[@"durationControl",@"tempoControl"])if(voice[key])requirePort(voice[key]);
  for(NSString *key in voice[@"controls"])requirePort(voice[@"controls"][key][@"control"]?:key);
}
static void checkVoiceImport(NSDictionary *doc,NSDictionary *candidate){
  for(NSDictionary *binding in doc[@"bindings"])
    if([binding[@"id"] isEqual:candidate[@"id"]])throw std::runtime_error("Binding name already in project");
  checkDefinitionSources([assetsFor(doc) arrayByAddingObject:candidate]);
}
static NSMutableDictionary *savePortable(NSDictionary *score,NSURL *dest,bool update=false,bool adopt=false){
  NSFileManager *fm=NSFileManager.defaultManager;
  if(!update&&[fm fileExistsAtPath:dest.path])throw std::runtime_error("Choose a new project folder name");
  checkDefinitionSources(assetsFor(score));
  dest=dest.URLByResolvingSymlinksInPath;
  NSURL *stage=update?dest:[dest.URLByDeletingLastPathComponent URLByAppendingPathComponent:NSUUID.UUID.UUIDString];
  NSURL *assets=[stage URLByAppendingPathComponent:@"synthdefs"];
  NSError *error=nil;
  if(update){
    NSURL *manifest=[dest URLByAppendingPathComponent:@"project.json"];
    if(![dest.pathExtension.lowercaseString isEqual:@"boustro"]||![fm fileExistsAtPath:manifest.path]||
       ![manifest.URLByResolvingSymlinksInPath.path isEqual:manifest.path]||
       ![assets.URLByResolvingSymlinksInPath.path isEqual:assets.path])
      throw std::runtime_error("Missing project or linked project files. Save a new portable copy.");
  }
  if(!update&&![fm createDirectoryAtURL:stage withIntermediateDirectories:NO attributes:nil error:&error])
    throw std::runtime_error(error.localizedDescription.UTF8String);
  @try{
    if(![fm createDirectoryAtURL:assets withIntermediateDirectories:YES attributes:nil error:&error])
      throw std::runtime_error(error.localizedDescription.UTF8String);
    NSData *json=[NSJSONSerialization dataWithJSONObject:score options:0 error:&error];
    NSMutableDictionary *doc=[NSJSONSerialization JSONObjectWithData:json options:NSJSONReadingMutableContainers error:&error];
    std::map<std::string,score::SynthDef> portableDefs;
    NSMutableDictionary *copies=[NSMutableDictionary dictionary];
    NSMutableSet *names=[NSMutableSet set];
    for(NSMutableDictionary *binding in assetsFor(doc)){
      NSString *name=binding[@"synthDef"],*source=binding[@"file"];
      if(!name.length||![name isEqual:name.lastPathComponent])throw std::runtime_error("Invalid SynthDef name");
      NSString *builtin=[NSBundle.mainBundle pathForResource:name ofType:@"scsyndef"];
      if(builtin)source=builtin;
      else if(!source||![[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"][source] isEqual:name])
        throw std::runtime_error("Import missing project voices first");
      if(!copies[source]){
        NSData *data=[NSData dataWithContentsOfFile:source options:0 error:&error];
        if(!data)throw std::runtime_error(error.localizedDescription.UTF8String);
        if(!builtin&&portableDefs.try_emplace(source.UTF8String,data.bytes,data.length).first->second.name!=name.UTF8String)
          throw std::runtime_error("Imported voice changed");
        NSString *file=[name stringByAppendingPathExtension:@"scsyndef"];
        int n=1;
        for(;;){
          NSURL *target=[assets URLByAppendingPathComponent:file];
          if(![names containsObject:file.lowercaseString]){
            if(![fm fileExistsAtPath:target.path]&&![fm destinationOfSymbolicLinkAtPath:target.path error:nil]){
              if(![data writeToURL:target options:NSDataWritingWithoutOverwriting error:&error])
                throw std::runtime_error(error.localizedDescription.UTF8String);
              break;
            }
            if([target.URLByResolvingSymlinksInPath.path isEqual:target.path]&&
               [data isEqualToData:[NSData dataWithContentsOfURL:target]])break;
          }
          file=[NSString stringWithFormat:@"%@-%d.scsyndef",name,++n];
        }
        [names addObject:file.lowercaseString];
        copies[source]=[@"synthdefs" stringByAppendingPathComponent:file];
      }
      if(!builtin)validateVoicePorts(binding,portableDefs.at(source.UTF8String));
      binding[@"file"]=copies[source];
    }
    NSData *out=[NSJSONSerialization dataWithJSONObject:doc options:NSJSONWritingPrettyPrinted error:&error];
    if(!out||![out writeToURL:[stage URLByAppendingPathComponent:@"project.json"] options:NSDataWritingAtomic error:&error]||
       (!update&&![fm moveItemAtURL:stage toURL:dest error:&error]))
      throw std::runtime_error(error.localizedDescription.UTF8String);
    if(!adopt)return doc;
    // Only sources already trusted above are promoted to the packaged paths.
    NSMutableDictionary *paths=[[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"] mutableCopy]?:[NSMutableDictionary dictionary];
    for(NSMutableDictionary *asset in assetsFor(doc)){
      NSString *name=asset[@"synthDef"];
      if([NSBundle.mainBundle pathForResource:name ofType:@"scsyndef"])continue;
      NSString *local=[dest URLByAppendingPathComponent:asset[@"file"]].path;
      paths[local]=name;asset[@"file"]=local;
    }
    if(![paths isEqual:[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"]?:@{}])
      [NSUserDefaults.standardUserDefaults setObject:paths forKey:@"ImportedFiles"];
    return doc;
  }@finally{
    if(!update)[fm removeItemAtURL:stage error:nil];
  }
}
static bool resolvePortable(NSDictionary *doc,NSURL *root){
  NSMutableDictionary *paths=[[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"] mutableCopy]?:[NSMutableDictionary dictionary];
  NSMutableArray *unknown=[NSMutableArray array];
  NSString *base=[root.URLByResolvingSymlinksInPath.path stringByAppendingString:@"/"];
  for(NSMutableDictionary *binding in assetsFor(doc)){
    NSString *name=binding[@"synthDef"],*file=binding[@"file"];
    if(!name.length||![name isEqual:name.lastPathComponent])throw std::runtime_error("Invalid project voice");
    if([NSBundle.mainBundle pathForResource:name ofType:@"scsyndef"])continue;
    if(!file.length||file.absolutePath||![file.pathExtension.lowercaseString isEqual:@"scsyndef"])
      throw std::runtime_error("Expected a relative SynthDef file");
    NSString *path=[root URLByAppendingPathComponent:file].URLByResolvingSymlinksInPath.path;
    if(![path hasPrefix:base])throw std::runtime_error("SynthDef outside project folder");
    NSData *data=[NSData dataWithContentsOfFile:path];
    if(!data)throw std::runtime_error("Missing portable SynthDef");
    score::SynthDef def(data.bytes,data.length);
    if(def.name!=name.UTF8String)throw std::runtime_error("Mismatched portable SynthDef");
    validateVoicePorts(binding,def);
    if(![paths[path] isEqual:name])[unknown addObject:name];
    paths[path]=name;binding[@"file"]=path;
  }
  checkDefinitionSources(assetsFor(doc));
  if(unknown.count){
    NSAlert *prompt=[NSAlert new];
    prompt.messageText=@"Trust this project’s custom SynthDefs?";
    prompt.informativeText=[unknown componentsJoinedByString:@", "];
    [prompt addButtonWithTitle:@"Cancel"];[prompt addButtonWithTitle:@"Trust and Open"];
    if([prompt runModal]!=NSAlertSecondButtonReturn)return false;
    [NSUserDefaults.standardUserDefaults setObject:paths forKey:@"ImportedFiles"];
  }
  return true;
}
static int playbackSize(NSDictionary *doc,int requested){
  if(requested)return requested;
  for(NSDictionary *binding in doc[@"bindings"]){
    NSString *name=binding[@"synthDef"];
    if([name hasPrefix:@"galdr"]||[name isEqual:@"gutterBody"]||[name isEqual:@"gutterSynth"])return 64;
  }
  for(NSDictionary *fx in doc[@"effects"]){
    NSString *name=fx[@"synthDef"];
    if([name isEqual:@"boustroLongHall"]||[name isEqual:@"boustroDiffuseHall"])return 64;
  }
  for(NSString *key in @[@"spectral",@"vocoders",@"song",@"cells"]){
    NSString *value=[doc[key] description];
    if([value containsString:@"spectral"]||[value containsString:@"vocode"]||
       (([key isEqual:@"spectral"]||[key isEqual:@"vocoders"])&&[doc[key] count]))return 64;
  }
  return 1;
}
static int blockPreference(NSString *key,int fallback){
  NSInteger size=[NSUserDefaults.standardUserDefaults integerForKey:key];
  return [@[@1,@8,@16,@32,@64,@128,@256] containsObject:@(size)]?int(size):fallback;
}
// Retain only scheduling inputs that can change while a grid is running.
static score::Sequence::RegionClock regionClock(NSDictionary *area,double master){
  id spec=area[@"clock"];
  if(![spec isKindOfClass:NSDictionary.class])throw std::runtime_error("Expected a region clock object");
  auto value=[&](NSString *key,double fallback){
    id n=spec[key];if(!n)return fallback;
    if(![n isKindOfClass:NSNumber.class]||CFGetTypeID((__bridge CFTypeRef)n)==CFBooleanGetTypeID())
      throw std::runtime_error("Region clock fields must be numbers");
    return [n doubleValue];
  };
  double bpm=value(@"bpm",master);
  return {[area[@"x"] intValue],[area[@"y"] intValue],[area[@"width"] intValue],[area[@"height"] intValue],
          master,bpm,value(@"subdivisions",1),value(@"target",bpm),value(@"beats",0)};
}
static NSDictionary *windowInputs(NSDictionary *doc){
  return @{@"cells":doc[@"cells"],@"playheads":doc[@"playheads"]?:@[],@"grid":doc[@"grid"],@"sequences":doc[@"sequences"]?:@[],@"regions":doc[@"regions"]?:@[]};
}
static bool validWindowLayout(NSDictionary *item){
  if(id heads=item[@"playheads"]){
    if(![heads isKindOfClass:NSArray.class]||![heads count])return false;
    for(id h in heads)if(![h isKindOfClass:NSDictionary.class]||
      ![h[@"id"] isKindOfClass:NSNumber.class]||![h[@"instrument"] isKindOfClass:NSString.class]||
      ![h[@"sequence"] isKindOfClass:NSString.class])return false;
  }
  if(item[@"rebuildGraph"]&&(![item[@"rebuildGraph"] isKindOfClass:NSNumber.class]||!item[@"untilFrame"]))return false;
  if(item[@"restartGrid"]&&(![item[@"restartGrid"] isKindOfClass:NSNumber.class]||!item[@"untilFrame"]))return false;
  if(!item[@"grid"])return !item[@"sequences"]&&!item[@"regions"];
  if(![item[@"grid"] isKindOfClass:NSDictionary.class])return false;
  for(NSString *key in @[@"width",@"height"]){
    id v=item[@"grid"][key];
    if(![v isKindOfClass:NSNumber.class]||[v intValue]<1||[v intValue]>4096||[v doubleValue]!=[v intValue])return false;
  }
  for(NSString *key in @[@"sequences",@"regions"]){
    if(![item[key] isKindOfClass:NSArray.class])return false;
    for(id area in item[key]){
      if(![area isKindOfClass:NSDictionary.class]||![area[@"id"] isKindOfClass:NSString.class])return false;
      for(NSString *field in @[@"x",@"y",@"width",@"height"])
        if(![area[field] isKindOfClass:NSNumber.class]||[area[field] doubleValue]!=[area[field] intValue])return false;
    }
  }
  return true;
}
struct GridWindow {
  double begin=0,evictedThrough=-1;
  std::map<int,score::Sequence::Cursor> lanes;
  score::World world;
  std::map<std::string,std::vector<score::Event>> held;
  std::any graph;
  bool processing=false;
  int latency=0;
  std::vector<score::Cue> overlap,external;
  std::vector<score::Event> visible;
  std::vector<int> capacities;
  std::vector<score::Plan::Replay> ongoingReplays;
  score::RollingSlots banks;
  std::vector<std::string> bankTakes;
  int longestTake=0;
  bool runtimeTakes=false;
  std::set<std::string> authoredTakes;
};
// Evaluate the version at the audible beat, never the scheduler's lookahead.
static NSMutableArray *evolvedGrid(NSArray *cells,const score::World &world,double beat){
  using Point=std::pair<int,int>;
  std::map<Point,std::string> sources;
  std::map<Point,double> replaced;
  for(NSDictionary *cell in cells)sources[{[cell[@"x"] intValue],[cell[@"y"] intValue]}]=[cell[@"source"] UTF8String];
  for(auto &[pos,writes]:world.writes){
    auto it=writes.upper_bound({score::historyBeat(beat),INT_MAX});
    if(it!=writes.begin()){--it;sources[pos]=it->second;replaced[pos]=it->first.first;}
  }
  for(auto &[pos,fields]:world.edits){
    auto &src=sources[pos];
    for(auto &[key,history]:fields){
      auto it=history.upper_bound(beat);if(it==history.begin())continue;--it;
      if(replaced.count(pos)&&replaced[pos]>it->first)continue;
      src=score::GridMaterial::editedNote(src,key,it->second);
    }
  }
  for(auto &[pos,history]:world.transpositions){
    auto it=history.upper_bound({score::historyBeat(beat),INT_MAX});if(it==history.begin())continue;--it;
    auto &src=sources[pos];
    if(!src.empty()&&it->second&&(!replaced.count(pos)||replaced[pos]<=it->first.first))
      src="transpose("+score::GridMaterial::literal(it->second)+",{"+src+"})";
  }
  NSMutableArray *out=[NSMutableArray array];
  for(auto &[pos,src]:sources)if(!src.empty())
    [out addObject:[@{@"x":@(pos.first),@"y":@(pos.second),@"source":@(src.c_str())} mutableCopy]];
  return out;
}
static NSData *renderSC(const std::vector<score::Event>& notes,double tempo,NSDictionary *voices,NSDictionary *instruments,NSArray *effects,double beats,int block,bool master,Cancellation cancel,score::Plan *plan,GridWindow *window=nullptr,size_t slotLimit=recording::Arena::count,bool sharedAudio=false,NSDictionary *openedFiles=nil,std::vector<double> *oscStarts=nullptr,NSDictionary *audioFiles=nil,NSURL *audioRoot=nil){
  NSString *resources=NSBundle.mainBundle.resourcePath;
  NSString *helper=[resources stringByAppendingPathComponent:@"../Helpers/boustroAudio.app/Contents"];
  NSString *tmp=plan?nil:[NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
  NSFileManager *fm=NSFileManager.defaultManager;
  if(tmp&&![fm createDirectoryAtPath:tmp withIntermediateDirectories:NO attributes:nil error:nil])return nil;
  @try {
    NSString *input=[tmp stringByAppendingPathComponent:@"events.osc"],*output=[tmp stringByAppendingPathComponent:@"print.wav"];
    score::Packet file;file.block=block;
    std::vector<score::Cue> offline;
    NSMutableSet *imported=[NSMutableSet set];
    auto schedule=[&](int64_t frame,const score::Packet& p,bool structural=true,bool restore=true){
      if(plan)plan->cues.push_back({frame,p,structural,0,{},restore});
      else offline.push_back({frame,p,structural});
    };
    NSMutableSet *loaded=[NSMutableSet set];
    NSMutableArray *definitions=[voices.allValues mutableCopy];
    for(auto &note:notes)if(!note.instrument.empty()){
      NSDictionary *instrument=instruments[@(note.instrument.c_str())];
      if(!instrument)return nil;
      if(![definitions containsObject:instrument])[definitions addObject:instrument];
    }
    for(NSString *name in @[@"boustroPartInput",@"boustroPartOutput",@"boustroSend",@"boustroControlLine",@"boustroAudioLine",@"boustroSampleInput",@"boustroSampleClock",@"boustroSampleRecord",@"boustroSampleReplay"])
      [definitions addObject:@{@"synthDef":name}];
    if(plan)for(NSString *probe in @[@"boustroSampleResume",@"boustroTailBefore",@"boustroTailAfter",@"boustroTailSingle"])
      [definitions addObject:@{@"synthDef":probe}];
    if(sharedAudio)for(NSString *voice in @[@"boustroBusMix",@"boustroBusReplay"])
      [definitions addObject:@{@"synthDef":voice}];
    BOOL meter=plan&&[NSProcessInfo.processInfo.arguments containsObject:@"--test-meter"];
    NSString *monitorName=block==1?@"boustroTestMonitorSingle":@"boustroTestMonitor";
    if(meter&&([NSProcessInfo.processInfo.arguments containsObject:@"--replay-swap"]||[NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"]||[NSProcessInfo.processInfo.arguments containsObject:@"--large-shared-bank"])&&
       (NSProcessInfo.processInfo.environment[@"BOUSTRO_ISOLATED_TEST_PORT"]||[NSProcessInfo.processInfo.arguments containsObject:@"--private-replay"])&&
       NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_TAKE"])monitorName=@"boustroReplayMonitor";
    BOOL compare=meter&&[NSProcessInfo.processInfo.arguments containsObject:@"--mix-test"];
    if(compare)[definitions addObject:@{@"synthDef":@"boustroCompare"}];
    if(meter)[definitions addObject:@{@"synthDef":monitorName}];
    if(plan)[definitions addObject:@{@"synthDef":@"boustroCountIn"}];
    bool processing=window&&window->processing;
    int latency=window?window->latency:0;
    if(window)[definitions addObjectsFromArray:instruments.allValues];
    for(auto &event:notes)if(event.processor){
      processing=true;
      int window=event.processor->window();
      if(window&&window%block)throw std::runtime_error("FFT size must be divisible by the processing block");
      latency=std::max(latency,window-block);
    }
    if(window){
      if(window->begin&&(processing!=window->processing||latency!=window->latency))
        throw std::runtime_error("New processor routing needs a restart");
      window->processing=processing;window->latency=latency;
    }
    if(processing)for(NSString *name in @[@"boustroSpectralCue",@"boustroSpectral",@"boustroClassic8",@"boustroClassic16",@"boustroClassic32",@"boustroClassic64",@"boustroFFT",@"boustroAlign"])
      [definitions addObject:@{@"synthDef":name}];
    if(effects)[definitions addObjectsFromArray:effects];
    // Preload stock definitions only for editable private transports. The
    // server can then create new returns and voices at a timed graph boundary.
    if(plan&&plan->stockReady){
      for(NSDictionary *bank in [stockLibrary()[@"banks"] allValues])
        [definitions addObjectsFromArray:bank.allValues];
      for(NSDictionary *entry in stockLibrary()[@"returns"])
        [definitions addObject:entry[@"binding"]];
    }
    std::map<std::string,score::SynthDef> rampDefs;
    checkDefinitionSources(definitions);
    // Consider every project binding, even if one revision starts in a later window.
    NSMutableDictionary *firstFile=[NSMutableDictionary dictionary],*aliases=[NSMutableDictionary dictionary];
    NSMutableSet *duplicates=[NSMutableSet set],*reserved=[NSMutableSet set];
    for(NSDictionary *voice in [definitions arrayByAddingObjectsFromArray:instruments.allValues?:@[]]){
      NSString *name=voice[@"synthDef"],*source=voice[@"file"];
      if(!name)continue;
      [reserved addObject:name];
      if(!source||!voice[@"pitch"])continue;
      if(firstFile[name]&&![firstFile[name] isEqual:source])[duplicates addObject:name];
      firstFile[name]=source;
    }
    auto serverName=[&](NSDictionary *binding)->NSString *{
      NSString *source=binding[@"file"];
      return (source?aliases[source]:nil)?:binding[@"synthDef"];
    };
    std::vector<std::shared_ptr<const std::string>> offlineFiles;
    NSArray *order=@[[NSSortDescriptor sortDescriptorWithKey:@"synthDef" ascending:YES],
                     [NSSortDescriptor sortDescriptorWithKey:@"file" ascending:YES]];
    for(NSDictionary *binding in [definitions sortedArrayUsingDescriptors:order]){
      NSString *name=binding[@"synthDef"];
      if([loaded containsObject:name])continue;
      if(![name isEqual:name.lastPathComponent])return nil;
      NSString *path=[resources stringByAppendingPathComponent:[name stringByAppendingString:@".scsyndef"]];
      if(![fm fileExistsAtPath:path]){
        NSString *source=binding[@"file"];
        NSData *selected=source?openedFiles[source]:nil;
        if(!source||(!selected&&![[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"][source] isEqual:name]))
          throw std::runtime_error("Missing SynthDef · import the compiled voice first");
        if(selected&&![selected isEqualToData:[NSData dataWithContentsOfFile:source]])
          throw std::runtime_error("The selected SynthDef changed. Open it again.");
        NSData *data=[NSData dataWithContentsOfFile:source options:NSDataReadingMappedIfSafe error:nil];
        score::SynthDef parsed(data.bytes,data.length);
        if(parsed.name!=name.UTF8String)throw std::runtime_error("SynthDef name changed");
        unsigned char hash[CC_SHA256_DIGEST_LENGTH];
        CC_SHA256(data.bytes,(CC_LONG)data.length,hash);
        path=source;
        if([duplicates containsObject:name]){
          NSMutableString *alias=[NSMutableString stringWithString:@"boustroBound_"];
          for(unsigned char byte:hash)[alias appendFormat:@"%02x",byte];
          while([reserved containsObject:alias])[alias appendString:@"_"];
          name=[alias copy];aliases[source]=name;
          if([loaded containsObject:name])continue;
          auto lease=stageRevision(name,data);
          path=[NSFileManager.defaultManager stringWithFileSystemRepresentation:lease->c_str() length:lease->size()];
          (plan?plan->revisionFiles:offlineFiles).push_back(std::move(lease));
        }
        rampDefs.emplace(name.UTF8String,std::move(parsed));
        if(plan){
          NSString *digest=[[NSData dataWithBytes:hash length:sizeof(hash)] base64EncodedStringWithOptions:0];
          plan->imports[name.UTF8String]=digest.UTF8String;
        }
        [imported addObject:name];
      }
      [loaded addObject:name];
      score::Packet load;
      load.text("/d_load");load.text(",s");load.text(path.UTF8String);
      if(plan)plan->setup.push_back(load);else file.schedule(0,load);
    }
    // An opt-in hold belongs to the binding only when its physical port
    // is free and the standard gate convention is still in use.
    NSMutableDictionary *timedBindings=[NSMutableDictionary dictionary];
    for(NSDictionary *voice in definitions){
      if(![imported containsObject:serverName(voice)])continue;
      const auto &def=rampDefs.at([serverName(voice) UTF8String]);
      validateVoicePorts(voice,def);
      if(![voice[@"policy"] isEqual:@"gated"]||
         ![voice[@"gate"] isEqual:@{@"control":@"gate",@"start":@1,@"release":@0}])continue;
      NSString *port=@(def.holdPort().c_str());
      if(port.length&&!mappedPort(voice,port))timedBindings[voice[@"id"]]=port;
    }
    // Snapshot restoration routes the entire performance through one group.
    // Recorders and FX added later must always precede the output mute.
    int root=plan&&plan->warmUntil?900:0;
    if(root){
      score::Packet group;group.text("/g_new");group.text(",iii");group.integer(root);group.integer(1);group.integer(0);
      if(sharedAudio){
        // Preserve earlier clients' mix on our reserved prior bus. Dynamic
        // writers stay inside 900, before the removable isolation group.
        score::Packet prior;prior.text("/s_new");prior.text(",siiisf");prior.text("boustroTailBefore");
        prior.integer(902);prior.integer(1);prior.integer(0);prior.text("scratch");prior.real(4);
        score::Packet isolation;isolation.text("/g_new");isolation.text(",iii");
        isolation.integer(901);isolation.integer(1);isolation.integer(0);
        score::Packet clear;clear.text("/s_new");clear.text(",siiisf");clear.text("boustroPartInput");
        clear.integer(903);clear.integer(1);clear.integer(901);clear.text("scratch");clear.real(2);
        score::Packet restore;restore.text("/s_new");restore.text(",siiisf");restore.text("boustroPartOutput");
        restore.integer(904);restore.integer(1);restore.integer(901);restore.text("scratch");restore.real(4);
        plan->recoveryGate={prior,group,isolation,clear,restore};
      }else{
        plan->setup.push_back(group);
        score::Packet mute;mute.text("/s_new");mute.text(",siiisf");mute.text("boustroPartInput");
        mute.integer(901);mute.integer(1);mute.integer(0);mute.text("scratch");mute.real(4094);
        plan->setup.push_back(mute);plan->recoveryGate={group,mute};
      }
    }
    // Persistent synth updates belong to one playback row. Part-level
    // automation and stop commands still address every row of the part.
    using Owner=std::pair<int,std::string>;
    int idn=1000;std::map<std::pair<Owner,int>,int> live;
    size_t firstOffset=0,countOffset=0;
    auto synth=[&](int64_t frame,NSString *name,int action,int target,NSDictionary *params,bool clipReader=false){
      score::Packet m;
      std::string tags=",siii";
      for(NSUInteger k=0;k<params.count;++k)tags+="sf";
      m.text("/s_new");m.text(tags);m.text(name.UTF8String);
      int node=clipReader?-1:idn++;m.integer(node);m.integer(action);m.integer(!target&&![name isEqual:monitorName]&&![name isEqual:@"boustroCompare"]?root:target);
      for(NSString *key in [params.allKeys sortedArrayUsingSelector:@selector(compare:)]){
        m.text(key.UTF8String);
        if([key isEqual:@"first"])firstOffset=m.bytes.size();
        if([key isEqual:@"frames"])countOffset=m.bytes.size();
        m.real(score::Sequence::number([params[key] description].UTF8String));
      }
      schedule(frame,m,!clipReader,![name isEqual:@"boustroSampleRecord"]&&![name isEqual:@"boustroBusReplay"]&&![name isEqual:@"boustroSampleReplay"]&&![name isEqual:@"boustroSampleClock"]);return node;
    };
    struct Ramp{int node=0;double start=0,end=0,from=0,to=0;};
    std::map<int,int> groups;
    std::map<std::pair<int,std::string>,Ramp> automation;
    std::map<std::string,int> buses;
    auto frame=[&](double beat){return llround(beat*60*48000/tempo);};
    struct Take{int buf,frames;double end;};
    std::map<std::string,Take> takes;
    score::ReplaySources<Take> replaySources;
    int buffers=0;int64_t totalFrames=0;
    // Immutable clip buffers live above the recording arena. Allocate every
    // stem in stable lane order, including muted parts, for live launches.
    std::map<int,std::pair<int,int64_t>> clips;
    if(audioFiles){
      if(![audioFiles isKindOfClass:NSDictionary.class]||audioFiles.count>32||!audioRoot||sharedAudio||window)
        throw std::runtime_error("Audio slices need a saved song and the private server");
      int slot=int(slotLimit);
      for(NSString *key in [audioFiles.allKeys sortedArrayUsingSelector:@selector(compare:)]){
        NSString *clipName=audioFiles[key];
        if(![clipName isKindOfClass:NSString.class]||![clipName isEqual:clipName.lastPathComponent]||
           ![clipName.pathExtension.lowercaseString isEqual:@"wav"]||![key isEqual:@(key.intValue).stringValue])
          throw std::runtime_error("Expected an adjacent WAV file and numeric part ID");
        NSURL *url=[audioRoot URLByAppendingPathComponent:clipName];
        if(![url.URLByResolvingSymlinksInPath.URLByDeletingLastPathComponent.path isEqual:audioRoot.URLByResolvingSymlinksInPath.path])
          throw std::runtime_error("Clip must stay beside its score");
        auto attr=[fm attributesOfItemAtPath:url.path error:nil];
        if(![attr[NSFileType] isEqual:NSFileTypeRegular]||attr.fileSize>128000044)
          throw std::runtime_error("Missing or oversized clip");
        NSData *data=[NSData dataWithContentsOfURL:url options:NSDataReadingMappedIfSafe error:nil];
        auto raw=(const unsigned char*)data.bytes;
        auto word=[&](int i){uint32_t v;memcpy(&v,raw+i,4);return v;};
        if(data.length<48||memcmp(raw,"RIFF",4)||memcmp(raw+8,"WAVEfmt ",8)||word(16)!=16||
           word(20)!=131073||word(24)!=48000||word(32)!=1048580||memcmp(raw+36,"data",4)||
           word(40)!=data.length-44||word(40)%4)throw std::runtime_error("Expected stereo PCM16 48 kHz WAV");
        int frames=word(40)/4;totalFrames+=frames;
        if(--slot<0||totalFrames>32000000)throw std::runtime_error("Audio clips exceed buffer capacity");
        clips[key.intValue]={slot,frames};
        score::Packet load;load.text("/b_allocRead");load.text(",isii");load.integer(slot);
        load.text(url.path.fileSystemRepresentation);load.integer(0);load.integer(frames);
        if(plan)plan->setup.push_back(load);else file.schedule(0,load);
      }
      slotLimit=slot;
    }
    std::vector<int> sizes,recordSlots;
    std::vector<std::pair<std::string,int64_t>> onsets;
    for(auto &e:notes)if(e.x==-4){
      onsets.emplace_back(e.effect,frame(e.beat));
      auto count=frame(e.beat+e.duration)-frame(e.beat);
      if(count<1||count>16777210)return nil;
      if(plan)plan->captureKeys.push_back(e.effect+"@"+std::to_string(frame(e.beat))+"/"+std::to_string(count));
      sizes.push_back(int(count));
    }
    if(window){
      if(!window->begin){
        // Alternate banks so replay can read the last take across a handoff.
        std::vector<std::pair<std::string,double>> starts;
        for(auto &e:notes)if(e.x==-4)starts.emplace_back(e.effect,e.beat);
        auto desired=score::rollingSlots(starts,window->authoredTakes.size());
        window->banks.limit=slotLimit;
        if(window->longestTake&&!window->runtimeTakes)window->banks.seed(window->capacities,desired,window->longestTake);
      }
      auto reads=window->banks.protectReaders(notes,frame,block);
      recordSlots=window->banks.assign(fmod(window->begin,16.)>=8,
          window->capacities,sizes,onsets,latency,block,reads);
      sizes=window->capacities;
    }else recordSlots=score::finiteSlots(notes,frame,latency,block,sizes,slotLimit,!sharedAudio);
    for(int count:sizes){
      totalFrames+=count;
      if(totalFrames>32000000||size_t(buffers)>=slotLimit)return nil;
      score::Packet alloc;alloc.text("/b_alloc");alloc.text(",iii");
      alloc.integer(buffers++);alloc.integer(count+1);alloc.integer(2);
      if(plan)plan->setup.push_back(alloc);else file.schedule(0,alloc);
    }
    if(buffers||latency||(window&&(window->longestTake||window->runtimeTakes)))synth(0,@"boustroSampleInput",1,0,@{@"prior":@4});
    bool recycled=plan&&plan->useSamples&&
      std::set<int>(recordSlots.begin(),recordSlots.end()).size()<recordSlots.size();
    size_t recordIndex=0;
    if(plan&&!sizes.empty()){
      if(window)plan->priorTakes=window->bankTakes;
      plan->priorTakes.resize(sizes.size());
      for(size_t i=0;i<recordSlots.size();++i)
        plan->scheduledTakes.push_back({size_t(recordSlots[i]),onsets[i].second,plan->captureKeys.at(i)});
      if(window)window->bankTakes=plan->takesAt(INT64_MAX);
    }
    for(NSNumber *key in [voices.allKeys sortedArrayUsingSelector:@selector(compare:)]){
      int lane=key.intValue;
      int group=groups[lane]=idn++;
      if(plan){
        plan->groupLanes.push_back(lane);
        plan->laneSynths[lane]=[serverName(voices[key]) UTF8String];
      }
      if(plan&&effects.count)plan->tailInputs.push_back(group);
      score::Packet g;g.text("/g_new");g.text(",iii");g.integer(group);g.integer(1);g.integer(root);schedule(0,g);
      synth(0,@"boustroPartInput",1,group,@{@"scratch":@2});
      automation[{lane,""}].node=synth(0,@"boustroPartOutput",1,group,@{@"scratch":@2,@"initial":@0,@"target":@0,@"seconds":@0});
    }
    struct ControlBus{
      int bus=0,node=0;
      double start=0,end=0,from=0,to=0;
      bool native=false,audio=false;
      std::string prefix;
      std::set<int> mappedGates;
      std::string mapping()const{return (audio?"a":"c")+std::to_string(bus);}
      std::string port;
      double value(double t)const{return from+(to-from)*std::clamp((t-start)/(end-start),0.,1.);}
    };
    std::multimap<double,std::pair<Owner,int>> held;
    const bool trackGates=(plan&&plan->trackGates)||std::any_of(notes.begin(),notes.end(),[](const auto &e){return e.x==-6;});

    std::map<std::tuple<int,std::string,std::string>,ControlBus> lines;
    std::map<std::string,int> returns;
    int bus=6;
    auto newGroup=[&](){
      int id=idn++;
      score::Packet g;g.text("/g_new");g.text(",iii");g.integer(id);g.integer(1);g.integer(root);schedule(0,g);
      return id;
    };
    int spectralGroup=processing?newGroup():0;
    if(plan&&effects.count&&spectralGroup)plan->tailInputs.push_back(spectralGroup);
    std::map<int,int> taps;
    auto stereo=[&](){if(bus>1022)throw std::runtime_error("No free stereo bus");bus+=2;return bus-2;};
    auto tap=[&](int lane){
      if(!taps.count(lane)){
        int index=taps[lane]=stereo();
        synth(window?frame(window->begin):0,@"boustroSend",1,groups.at(lane),@{@"scratch":@2,@"bus":@(index),@"initial":@1,@"target":@1,@"seconds":@0});
      }
      return taps.at(lane);
    };

    NSMutableDictionary *returnSpecs=[NSMutableDictionary dictionary];
    for(NSDictionary *effect in effects){
      if(bus>=1024||![effect[@"id"] isKindOfClass:NSString.class])return nil;
      buses[[effect[@"id"] UTF8String]]=bus;
      if(returnSpecs[effect[@"id"]])throw std::runtime_error("Duplicate effect return");
      returnSpecs[effect[@"id"]]=effect;
      if(plan){
        plan->returnSynths.emplace_back([effect[@"id"] UTF8String]);
        plan->returnSynths.emplace_back([effect[@"synthDef"] UTF8String]);
      }
      NSMutableDictionary *params=returnParams(effect,bus,tempo);
      int returnNode=synth(0,effect[@"synthDef"],1,0,params);bus+=2;
      returns[[effect[@"id"] UTF8String]]=returnNode;
      if(plan)plan->returnPorts[returnNode]={[(effect[@"input"]?:@"inBus") UTF8String],
                                             [(effect[@"output"]?:@"outBus") UTF8String]};
      // Keep the return controls even in rolling windows that drop setup cues.
      if(plan)plan->returnSetup.push_back(plan->cues.back().message.bytes);
    }
    int vocoderGroup=processing?newGroup():0;
    if(latency)synth(0,@"boustroAlign",1,vocoderGroup,@{@"prior":@4,@"frames":@(latency)});
    struct Strip{int cue=0,donor=0,nodes[2]={},voc=0;bool active=false,isVoc=false;};
    std::map<int,Strip> strips;
    int token=0;
    std::map<std::tuple<int,int64_t,bool>,const score::Event*> changes;
    for(auto &event:notes)if(event.processor)changes[{event.lane,frame(event.beat),event.processor->vocoder}]=&event;
    auto route=[&](const score::Event& event){
      auto &strip=strips[event.lane];
      auto &p=*event.processor;
      auto at=frame(event.beat);
      if(changes.at({event.lane,at,p.vocoder})!=&event)return;
      auto cue=[&](int index,int group,int code,double amount){
        synth(at,@"boustroSpectralCue",0,group,@{@"bus":@(index),@"code":@(code),@"amount":@(amount)});
      };
      if(strip.active&&p.mode=="off"&&strip.isVoc!=p.vocoder)return;
      if(strip.active&&(p.mode=="off"||p.vocoder!=strip.isVoc)){
        if(strip.isVoc)cue(strip.voc,vocoderGroup,++token,0);
        else cue(strip.cue,spectralGroup,strip.donor*8+5,0);
        strip.active=false;
      }
      if(p.mode=="off")return;
      strip.active=true;strip.isVoc=p.vocoder;
      int input=tap(event.lane),donor=tap(p.source);
      auto samples=[&](double beats){return std::max<int64_t>(0,frame(event.beat+beats)-at);};
      const auto &c=p.controls;
      if(p.vocoder){
        if(!strip.voc)strip.voc=stereo();
        int other=p.alternate<0?donor:tap(p.alternate);
        cue(strip.voc,vocoderGroup,++token,0);
        NSString *name=p.window()?@"boustroFFT":[NSString stringWithFormat:@"boustroClassic%d",int(c.at("bands"))];
        NSMutableDictionary *values=[@{@"cue":@(strip.voc),@"token":@(token),@"input":@(input),@"donor":@(donor),@"other":@(other),@"frames":@(latency),@"freeze":@(c.count("freeze")?samples(c.at("freeze")):-1)} mutableCopy];
        for(auto &[key,value]:p.parameters(48000))values[@(key.c_str())]=@(value);
        for(int ch=0;ch<2;ch++){values[@"out"]=@(ch);synth(at,name,1,vocoderGroup,values);}
      }else{
        if(!strip.cue)strip.cue=stereo();
        int code=p.mode=="envelope"?1:p.mode=="morph"?2:p.mode=="freeze"?3:4;
        cue(strip.cue,spectralGroup,donor*8+code,c.at("amount"));
        double decay=c.at("decay")*60/tempo,after=samples(c.at("after"));
        int previous=strip.donor?:donor;
        for(int ch=0;ch<2;ch++){
          if(!strip.nodes[ch]){
            strip.nodes[ch]=synth(at,@"boustroSpectral",1,spectralGroup,@{@"cue":@(strip.cue),@"input":@(input+ch),@"out":@(ch),@"donor":@(donor),@"previous":@(previous),@"decay":@(decay),@"after":@(after)});
          }else{
            score::Packet change;change.text("/n_set");change.text(",isfsfsfsf");change.integer(strip.nodes[ch]);
            change.text("donor");change.real(donor);change.text("previous");change.real(previous);
            change.text("decay");change.real(decay);change.text("after");change.real(after);schedule(at,change);
          }
        }
        strip.donor=donor;
      }
    };
    // The monitor replaces bus zero with silence. Dynamic recorders must
    // read the mix before that final node, including in later grid windows.
    if(compare&&![monitorName isEqual:@"boustroReplayMonitor"])synth(0,@"boustroCompare",1,0,@{});
    int monitor=meter?synth(0,monitorName,1,0,@{}):0;
    if(plan)plan->monitorNode=monitor;
    // OffsetOut flushes a pending partial block when its node is freed.
    // A retiring client must never flush those samples onto bus zero.
    std::map<int,std::pair<int,int>> replayBuses;
    std::map<int,int64_t> replayAnchor;
    score::RecorderClocks clocks;
    std::map<int,std::pair<int64_t,score::Packet>> scheduledClocks;
    auto graph=[&]{
      return std::tie(idn,live,automation,takes,lines,bus,taps,strips,token,clocks,replayBuses,held);
    };
    auto snapshot=[&]{return std::apply([](const auto&... v){return std::make_tuple(v...);},graph());};
    if(window&&window->begin){
      graph()=std::any_cast<const decltype(snapshot())&>(window->graph);
      // Groups, effect returns and running voices remain on the server.
      plan->replays=window->ongoingReplays;
      for(auto &r:plan->replays)if(r.start>=frame(window->begin))
        plan->sampleReads.emplace_back(r.slot,r.start);
      plan->cues=window->overlap;
      plan->external=window->external;
    }
    auto releaseThrough=[&](double beat){
      while(!held.empty()&&held.begin()->first<=beat){
        auto it=held.begin();
        const auto &[owner,node]=it->second;
        for(auto &[key,line]:lines){
          if(std::get<0>(key)!=owner.first||std::get<1>(key)!=owner.second)continue;
          // A completed bus segment is still mapped until explicitly detached.
          // Otherwise the next sweep also modulates the old release tail.
          if(line.native?it->first>=line.end:!line.mappedGates.erase(node))continue;
          score::Packet freeze;freeze.text("/n_set");freeze.text(",isf");freeze.integer(node);
          freeze.text(line.native?line.prefix+"Time_"+line.port:line.port);
          freeze.real(line.native?-1:line.value(it->first));
          schedule(frame(it->first),freeze,false,false);
        }
        held.erase(it);
      }
    };
    auto segment=[&](const ControlBus &line,double beat){
      auto count=frame(line.end)-frame(beat);
      return std::map<std::string,double>{{line.port,count?line.value(beat):line.to},
        {line.prefix+"To_"+line.port,line.to},{line.prefix+"Time_"+line.port,count/48000.},
        {"t_"+line.prefix+"Ramp_"+line.port,1}};
    };
    for(auto &e:notes){
      releaseThrough(e.beat);
      if(e.processor){route(e);continue;}
      auto owner=std::make_pair(e.lane,e.instrument);
      auto rowOwner=std::make_pair(owner,e.replayRow);
      if(e.x==-9){
        for(const auto &[keyOwner,node]:live)if(keyOwner.first==owner){
          auto key=@(e.effect.c_str());
          NSString *control=instruments[@(e.instrument.c_str())][@"controls"][key][@"control"]?:key;
          score::Packet point;
          point.text("/n_set");point.text(",isf");point.integer(node);
          point.text(control.UTF8String);point.real(e.degree);
          schedule(frame(e.beat),point,false);
        }
        continue;
      }
      if(e.x==-8){
        score::Packet change;
        change.text("/n_set");std::string tags=",i";
        for(auto &entry:e.controls)tags+="sf";
        if(!returns.count(e.effect))throw std::runtime_error("Unknown effect return: "+e.effect);
        change.text(tags);change.integer(returns.at(e.effect));
        for(auto &entry:e.controls){
          double v=entry.second;
          NSString *port=effectPort(returnSpecs[@(e.effect.c_str())],@(entry.first.c_str()),v,tempo);
          change.text(port.UTF8String);change.real(v);
        }
        schedule(frame(e.beat),change,false);continue;
      }
      if(e.x==-6){
        auto &line=lines[{e.lane,e.instrument,e.effect}];
        NSDictionary *binding=e.instrument.empty()?voices[@(e.lane)]:instruments[@(e.instrument.c_str())];
        NSString *key=@(e.effect.c_str()),*name=serverName(binding);
        NSString *port=binding[@"controls"][key][@"control"]?:key;
        if(!name||!(e.duration>0))throw std::runtime_error("Invalid ramp binding or length");
        if(!rampDefs.count(name.UTF8String)){
          NSString *path=[imported containsObject:name]?binding[@"file"]:
            [resources stringByAppendingPathComponent:[name stringByAppendingString:@".scsyndef"]];
          NSData *bytes=[NSData dataWithContentsOfFile:path];
          rampDefs.try_emplace(name.UTF8String,bytes.bytes,bytes.length);
        }
        line.port=port.UTF8String;
        line.prefix=rampDefs.at(name.UTF8String).rampPrefix(line.port);
        // Legacy graph controls explicitly assigned to the user stay theirs.
        if(line.prefix=="wend")for(NSString *prefix in @[@"wendTo_",@"wendTime_",@"t_wendRamp_"])
          if(mappedPort(binding,[prefix stringByAppendingString:port]))line.prefix.clear();
        line.native=!line.prefix.empty();
        line.start=e.beat;line.end=e.beat+e.duration;line.from=e.degree;line.to=e.amp;
        if(!line.native){
          const auto &ports=rampDefs.at(name.UTF8String).controls;
          line.audio=ports.count(line.port)&&ports.at(line.port).audio;
          if(!line.node){
            if(line.audio&&bus>=1024)throw std::runtime_error("No free audio automation bus");
            line.bus=line.audio?bus++:int(lines.size());
          }
          if(line.bus>=4096)return nil;
          if(!line.audio){
            score::Packet initial;initial.text("/c_set");initial.text(",if");
            initial.integer(line.bus);initial.real(line.from);
            schedule(frame(e.beat),initial);
          }
          auto duration=frame(line.end)-frame(line.start);
          line.node=synth(frame(e.beat),line.audio?@"boustroAudioLine":@"boustroControlLine",
            line.node?4:0,line.node,@{@"bus":@(line.bus),@"initial":@(e.degree),
              @"target":@(e.amp),@"seconds":@(std::max(1LL,duration)/48000.)});
        }
        auto applyRamp=[&](int node,bool restore){
          score::Packet bind;bind.text("/n_set");
          if(line.native){
            bind.text(",isfsfsfsf");bind.integer(node);
            for(auto &[field,value]:segment(line,e.beat)){bind.text(field);bind.real(value);}
          }else{
            bind.text(",iss");bind.integer(node);
            bind.text(line.port);bind.text(line.mapping());
            if(!restore)line.mappedGates.insert(node);
          }
          schedule(frame(e.beat),bind,false,restore);
        };
        for(const auto &[keyOwner,node]:live)if(keyOwner.first==owner)applyRamp(node,true);
        for(auto &[end,item]:held)if(item.first==owner)applyRamp(item.second,false);
        continue;
      }
      if(e.x>=0&&e.effect=="audioSlice"){
        if(!clips.count(e.lane))throw std::runtime_error("No audio clip for this playhead");
        auto [buf,total]=clips.at(e.lane);
        if(e.degree<0||e.degree>total*tempo/2880000.+1e-8)throw std::runtime_error("Invalid audio slice offset");
        auto start=frame(e.degree),at=frame(e.beat),count=frame(e.beat+e.duration)-at;
        if(count<=0||start+count>total)throw std::runtime_error("Audio slice extends beyond clip");
        // Pre-cut readers at all possible launch points. A launch can change
        // the following clip without shortening a previously sent reader.
        int64_t nextBeat=int64_t(floor(e.beat))+1;
        auto finish=at+count;
        while(at<finish){
          auto until=std::min(finish,frame(nextBeat++));
          if(until<=at)continue;
          auto n=until-at;
          synth(at,@"boustroSampleReplay",2,automation.at({e.lane,""}).node,@{@"buf":@(buf),@"first":@(start),@"frames":@(n),@"playFrames":@(n),@"reverse":@0},true);
          start+=n;at=until;
        }
        continue;
      }
      if(e.x==-4||e.x==-5){
        auto at=frame(e.beat);
        int count=int(frame(e.beat+e.duration)-at);
        if(count<=0)return nil;
        if(e.x==-4){
          int slot=recordSlots.at(recordIndex++);
          takes[e.effect]={slot,count,e.beat+e.duration};
          if(window&&count>sizes.at(slot))throw std::runtime_error("Recording exceeds buffer length");
          int clockBus=clocks.acquire(bus,at,count,latency,block);
          // A compact bank holds only the last contents of each slot.
          // Replay earlier writers during warm-up to reconstruct historical reads.
          if(plan&&plan->useSamples&&!recycled&&at+count+latency<=plan->warmUntil){
            continue;
          }
          bool beforeMeter=monitor&&!root;
          auto pulse=scheduledClocks.find(clockBus);
          if(pulse==scheduledClocks.end()||pulse->second.first!=at){
            synth(at,@"boustroSampleClock",beforeMeter?2:1,beforeMeter?monitor:0,@{@"clockBus":@(clockBus)});
            scheduledClocks[clockBus]={at,plan?plan->cues.back().message:score::Packet{}};
          }
          synth(at,@"boustroSampleRecord",beforeMeter?2:1,beforeMeter?monitor:0,@{@"clockBus":@(clockBus),@"prior":@4,@"buf":@(slot),@"first":@1,@"frames":@(count),@"latency":@(latency)});
          if(plan)plan->writers.push_back({at,count,scheduledClocks.at(clockBus).second,
                                          plan->cues.back().message,firstOffset,countOffset});
        }else{
          if(!takes.count(e.effect))throw std::runtime_error("Missing recording: "+e.effect);
          auto take=replaySources.select(e,takes.at(e.effect));
          if(take.end>e.beat+1e-9)
            throw std::runtime_error("Sample not yet recorded: "+e.effect);
          if(window)window->banks.busy.at(take.buf)=std::max<int64_t>(
              window->banks.busy.at(take.buf),at+count+3*block);
          int lo=lrint(take.frames*e.slice.lo),hi=lrint(take.frames*e.slice.hi);
          if(hi<=lo)return nil;
          if(plan)plan->sampleReads.emplace_back(take.buf,at);
          int replayTarget=automation.at({e.lane,""}).node;
          NSMutableDictionary *params=[@{@"buf":@(take.buf),@"first":@(1+lo),@"frames":@(hi-lo),@"playFrames":@(count),@"reverse":@(e.slice.reverse)} mutableCopy];
          if(sharedAudio){
            auto &route=replayBuses[e.lane];
            if(!route.second){
              route.first=stereo();
              route.second=synth(at,@"boustroBusMix",2,replayTarget,@{@"inBus":@(route.first)});
            }
            params[@"inBus"]=@(route.first);
            replayTarget=route.second;
          }
          auto play=[&](int64_t onset){
            int64_t issued=onset;
            if(sharedAudio){
              // Use one timestamp per short cluster. Never move a reader
              // ahead of its source recording or across a compiled window.
              auto found=replayAnchor.find(e.lane);
              if(found!=replayAnchor.end()&&found->second<=onset&&onset-found->second<=9600&&
                 frame(take.end)<=found->second)issued=found->second;
              else replayAnchor[e.lane]=onset;
              params[@"waitFrames"]=@(onset-issued);
            }
            int node=synth(issued,sharedAudio?@"boustroBusReplay":@"boustroSampleReplay",2,replayTarget,params);
            if(plan)plan->replays.push_back({onset,count,take.buf,node,replayTarget,1+lo,hi-lo,e.slice.reverse,onset-issued});
          };
          play(at);
          if(plan&&sharedAudio&&monitor&&getenv("BOUSTRO_TEST_TAKE")&&
             [NSProcessInfo.processInfo.arguments containsObject:@"--wide-replay"]&&
             [NSProcessInfo.processInfo.arguments containsObject:@"--test-meter"]){
            // Stagger the initial attacks, then resume all readers at one cut.
            for(int i=1;i<64;++i){
              auto onset=at+128*i;
              play(onset);
              plan->sampleReads.emplace_back(take.buf,onset);
            }
          }
        }
        continue;
      }
      if(e.x==-2||e.x==-3){
        auto &r=automation[{e.lane,e.effect}];
        double from=e.beat>=r.end?r.to:r.from+(r.to-r.from)*(e.beat-r.start)/(r.end-r.start);
        if(!e.duration)from=e.amp;
        // Share the restored graph's ramp value with external OSC, including
        // ramps interrupted after the previous rolling window ended.
        if(oscStarts)oscStarts->push_back(from);
        NSMutableDictionary *params=[@{@"scratch":@2,@"initial":@(from),@"target":@(e.amp),@"seconds":@(e.duration*60/tempo)} mutableCopy];
        if(e.x==-3){
          if(!buses.count(e.effect))throw std::runtime_error("Unknown effect: "+e.effect);
          params[@"bus"]=@(buses.at(e.effect));
        }
        int node=synth(llround(e.beat*60*48000/tempo),e.x==-3?@"boustroSend":@"boustroPartOutput",
          r.node?4:1,r.node?r.node:groups.at(e.lane),params);
        r={node,e.beat,e.beat+e.duration,from,e.amp};
        continue;
      }

      NSDictionary *binding=e.instrument.empty()?voices[@(e.lane)]:instruments[@(e.instrument.c_str())];
      bool persistent=[binding[@"policy"] isEqual:@"persistent"];
      bool update=persistent&&live.count(rowOwner);
      if(e.x<0){
        for(auto it=live.begin();it!=live.end();){
          if(it->first.first.first!=e.lane){++it;continue;}
          NSDictionary *stop=instruments[@(it->first.first.second.c_str())][@"stop"];
          score::Packet release;
          if(stop[@"control"]){
            release.text("/n_set");release.text(",isf");release.integer(it->second);
            release.text([stop[@"control"] UTF8String]);release.real([stop[@"value"] floatValue]);
          }else{
            release.text("/n_free");release.text(",i");release.integer(it->second);
          }
          schedule(frame(e.beat),release);
          it=live.erase(it);
        }
        continue;
      }
      NSMutableDictionary *params=[NSMutableDictionary dictionary];
      // Resolve language aliases once. Pitch, gate and sweep fields already
      // name physical SynthDef ports and must never pass through this map.
      params[binding[@"pitch"][@"control"]]=@(e.hz);
      auto setParameter=[&](NSString *key,double value){
        NSDictionary *spec=binding[@"controls"][key];
        if(update&&[spec[@"rate"] isEqual:@"initial"])return;
        params[spec[@"control"]?:key]=@(value);
      };
      if(e.amp>=0)setParameter(@"amp",e.amp);
      for(auto &[key,value]:e.controls)setParameter(@(key.c_str()),value);
      bool explicitGate=[imported containsObject:serverName(binding)]&&[binding[@"policy"] isEqual:@"gated"]&&
                        !timedBindings[binding[@"id"]];
      const auto startFrame=frame(e.beat);
      const auto releaseFrame=std::max(startFrame+(e.hold>0),frame(e.beat+e.hold));
      const double holdSeconds=(releaseFrame-startFrame)/48000.;
      score::Packet off;
      if(explicitGate){
        NSString *gate=binding[@"gate"][@"control"];
        if(!gate.length)throw std::runtime_error("Missing gate control");
        params[gate]=binding[@"gate"][@"start"]?:@1;
        off.text("/n_set");off.text(",isf");off.integer(idn);
        off.text(gate.UTF8String);off.real([binding[@"gate"][@"release"] floatValue]);
      }else if([binding[@"policy"] isEqual:@"gated"]){
        params[@"gate"]=@1;
        params[timedBindings[binding[@"id"]]?:@"i_boustroHold"]=@(holdSeconds);
      }
      if(binding[@"durationControl"])params[binding[@"durationControl"]]=@(holdSeconds);
      if(binding[@"tempoControl"]&&!params[binding[@"tempoControl"]])params[binding[@"tempoControl"]]=@(tempo);
      NSMutableDictionary *mappedBuses=nil;
      for(auto &[id,line]:lines){
        if(std::get<0>(id)!=e.lane||std::get<1>(id)!=e.instrument)continue;
        NSString *key=@(line.port.c_str());
        if(e.beat<line.end){
          if(update||line.native)[params removeObjectForKey:key];
          if(!update&&line.native)for(auto &[field,value]:segment(line,e.beat))
            params[@(field.c_str())]=@(value);
          if(!update&&!line.native&&(persistent||e.hold>0)){
            if(!params[key])params[key]=@(line.value(e.beat));
            if(!mappedBuses)mappedBuses=[NSMutableDictionary dictionary];
            mappedBuses[key]=@(line.mapping().c_str());
            if(!persistent)line.mappedGates.insert(idn);
          }
        }else if(update&&line.native&&params[key]){
          params[@((line.prefix+"Time_"+line.port).c_str())]=@0;
        }
      }
      score::Packet m;
      std::string tags=update?",i":",siii";
      NSArray *keys=[params.allKeys sortedArrayUsingSelector:@selector(compare:)];
      for(NSString *key in keys)tags+=mappedBuses[key]?"ss":"sf";
      size_t nodeOffset=0;
      m.text(update?"/n_set":"/s_new");m.text(tags);
      if(update)m.integer(live.at(rowOwner));
      else{
        m.text([serverName(binding) UTF8String]);
        if(persistent)live[rowOwner]=idn;
        bool addressable=trackGates&&[binding[@"policy"] isEqual:@"gated"]&&e.hold>0;
        if(addressable)held.emplace(e.beat+e.hold,std::make_pair(owner,idn));
        if(plan&&!persistent&&!explicitGate&&!addressable)nodeOffset=m.bytes.size();
        m.integer(nodeOffset?0:idn++);m.integer(2);m.integer(automation.at({e.lane,""}).node);
      }
      for(NSString *key in keys){
        double val=score::Sequence::number([params[key] description].UTF8String);
        if(fabs(val)>48000||([key isEqual:@"amp"]&&(val<0||val>1)))return nil;

        m.text(key.UTF8String);
        NSString *mapping=mappedBuses[key];
        if(mapping)m.text(mapping.UTF8String);
        else m.real(val);
      }
      schedule(frame(e.beat),m,explicitGate||(persistent&&!update),persistent);
      if(plan&&persistent&&!update)
        plan->cues.back().identity=std::to_string(e.lane)+":"+std::to_string(live.at(rowOwner))+":"+[serverName(binding) UTF8String];
      if(plan)plan->cues.back().nodeOffset=nodeOffset;
      // At zero hold the gate must close after /s_new in the same bundle.
      if(explicitGate)schedule(releaseFrame,off,true,false);
    }
    releaseThrough(window?beats:INFINITY);
    score::Packet end;end.text("/g_freeAll");end.text(",i");end.integer(0);
    if(plan){
      plan->block=block;
      plan->latency=latency;plan->length=frame(beats)+48000+latency;
      if(window){
        plan->start=frame(window->begin);
        window->graph=snapshot();
        window->ongoingReplays.clear();
        for(auto &r:plan->replays)if(r.start+r.frames>frame(beats))window->ongoingReplays.push_back(r);
        plan->length=frame(beats);
      }else schedule(plan->length+(compare?block:0),end);
    }else{
      std::stable_sort(offline.begin(),offline.end(),[](auto &a,auto &b){return a.frame<b.frame;});
      int64_t last=llround((beats*60/tempo+1)*48000)+latency;
      for(auto &cue:offline)if(cue.frame<last)file.schedule(cue.frame,cue.message);
      file.schedule(last,end);
    }
    if(!plan&&![[NSData dataWithBytes:file.bytes.data() length:file.bytes.size()]writeToFile:input atomically:YES])return nil;
    // scsynth may exit successfully with a short file. Never publish partial PCM.
    const int64_t requiredFrames=llround((beats*60/tempo+1)*48000)+latency;
    for(int attempt=0;;++attempt){
    NSTask *task=[NSTask new];
    task.executableURL=[NSURL fileURLWithPath:[helper stringByAppendingPathComponent:@"MacOS/scsynth"]];
    int memory=65536;
    for(NSDictionary *b in voices.allValues){
      NSString *instrument=b[@"synthDef"];
      if([instrument hasPrefix:@"galdr"]||[instrument hasPrefix:@"gutter"])memory=262144;
    }
    for(NSDictionary *effect in effects)
      if([@[@"boustroLongHall",@"boustroDiffuseHall"] containsObject:effect[@"synthDef"]])memory+=4096;
    if(plan){plan->memory=plan->stockReady?std::max(memory,262144+8192):memory;return [NSData data];}
    NSString *log=[tmp stringByAppendingPathComponent:@"server.log"];
    if(![fm createFileAtPath:log contents:nil attributes:nil])return nil;
    NSFileHandle *handle=[NSFileHandle fileHandleForWritingAtPath:log];
    if(!handle)return nil;
    task.standardOutput=handle;task.standardError=handle;
    task.arguments=@[@"-b",@(recording::Arena::count).stringValue,@"-m",@(memory).stringValue,@"-w",@"256",@"-a",@"4096",@"-c",@"16384",@"-U",[helper stringByAppendingPathComponent:@"Resources/plugins"],@"-z",@(block).stringValue,@"-o",@"2",@"-i",@"0",@"-D",@"0",@"-V",@"-1",@"-N",input,@"_",output,@"48000",@"WAV",master?@"int24":@"int16"];
    if((cancel&&cancel->load())||![task launchAndReturnError:nil])return nil;
    if(cancel)while(task.running){
      if(cancel->load()){
        [task terminate];
        break;
      }
      [NSThread sleepForTimeInterval:0.015];
    }
    [task waitUntilExit];
    [handle closeFile];
    if(cancel&&cancel->load())return nil;
    NSString *diagnostics=[NSString stringWithContentsOfFile:log encoding:NSUTF8StringEncoding error:nil];
    if(!diagnostics)throw std::runtime_error("Unable to verify SuperCollider diagnostics");
    for(NSString *line in [diagnostics componentsSeparatedByString:@"\n"]){
      for(NSString *failure in @[@"alloc failed",@"FAILURE IN SERVER",@"out of real time memory",@"not installed",@"exception in",@"synthdef not found",@"ERROR:"])
        if([line localizedCaseInsensitiveContainsString:failure])throw std::runtime_error(line.UTF8String);
    }
    if(task.terminationStatus)throw std::runtime_error("SuperCollider render failed");
    NSMutableData *wav=[NSMutableData dataWithContentsOfFile:output];
    if(!attempt&&[NSProcessInfo.processInfo.arguments containsObject:@"--test-short-wav"]&&
       [NSProcessInfo.processInfo.arguments containsObject:@"--test-stock"]&&wav.length>4096){
      static std::atomic<bool> injected{false};
      if(!injected.exchange(true))wav.length=4096;
    }
    const auto raw=static_cast<const uint8_t*>(wav.bytes);
    const size_t stride=master?6:4;
    int64_t available=-1;
    if(wav.length>=12&&!memcmp(raw,"RIFF",4)&&!memcmp(raw+8,"WAVE",4)){
      for(size_t pos=12;pos+8<=wav.length;){
        uint32_t size;memcpy(&size,raw+pos+4,4);
        if(!memcmp(raw+pos,"data",4)){
          if(size<=wav.length-pos-8&&size%stride==0)available=size/stride;
          break;
        }
        pos+=8ULL+size+(size&1);
      }
    }
    if(available<requiredFrames){
      auto freeBytes=[[fm attributesOfFileSystemForPath:tmp error:nil][NSFileSystemFreeSize] longLongValue];
      NSString *reason=[NSString stringWithFormat:@"Incomplete WAV for %@ · %lld of %lld frames · %lu bytes · %lld free · %@",
        voices.allKeys,available,requiredFrames,(unsigned long)wav.length,freeBytes,diagnostics];
      NSLog(@"%@",reason);
      if(attempt||![fm removeItemAtPath:output error:nil]||
         (freeBytes>0&&freeBytes+(int64_t)wav.length<requiredFrames*(int64_t)stride+4096))
        throw std::runtime_error(reason.UTF8String);
      continue;
    }
    if(!latency)return wav;
    auto bytes=static_cast<uint8_t*>(wav.mutableBytes);
    for(size_t pos=12;pos+8<=wav.length;){
      uint32_t size;memcpy(&size,bytes+pos+4,4);
      if(size>wav.length-pos-8)break;
      if(!memcmp(bytes+pos,"data",4)){
        size_t trim=latency*(master?6:4);
        if(trim>=size)break;
        uint32_t remaining=size-trim,total=wav.length-trim-8;
        memcpy(bytes+4,&total,4);memcpy(bytes+pos+4,&remaining,4);
        [wav replaceBytesInRange:NSMakeRange(pos+8,trim) withBytes:nullptr length:0];
        return wav;
      }
      pos+=8+size+(size&1);
    }
    throw std::runtime_error("Cannot align WAV data");
    }
  } @finally { if(tmp)[fm removeItemAtPath:tmp error:nil]; }
}
static NSString *importKey(NSString *name,NSString *prefix){
  NSString *key=[name stringByReplacingOccurrencesOfString:@"[^a-zA-Z0-9_]" withString:@"_" options:NSRegularExpressionSearch range:NSMakeRange(0,name.length)];
  if(!key.length)return prefix;
  if([key characterAtIndex:0]>='0'&&[key characterAtIndex:0]<='9')return [prefix stringByAppendingFormat:@"_%@",key];
  return key;
}
static BOOL routingPort(NSString *port){
  return [@[@"in",@"out",@"bus",@"inbus",@"outbus",@"gate"] containsObject:port.lowercaseString];
}
static NSArray *importModes(){
  return @[@"midi",@"frequency",@"raw",@"scaleDegree",@"table",@"ratio",@"variant",@"nTet"];
}
static NSDictionary *pitchSpec(NSString *pitch,NSString *mode,NSDictionary *previous){
  if([previous[@"mode"] isEqual:mode]){
    NSMutableDictionary *copy=[previous mutableCopy];copy[@"control"]=pitch;return copy;
  }
  NSMutableDictionary *primary=[@{@"mode":mode,@"control":pitch} mutableCopy];
  if([mode isEqual:@"ratio"]||[mode isEqual:@"nTet"])primary[@"rootHz"]=@261.625565;
  if([mode isEqual:@"nTet"]){primary[@"period"]=@2;primary[@"divisions"]=@12;}
  if([mode isEqual:@"scaleDegree"]||[mode isEqual:@"table"]){
    primary[@"rootHz"]=@261.625565;primary[@"period"]=@2;
    NSMutableArray *ratios=[NSMutableArray array];
    for(int semitone:{0,2,4,5,7,9,11})[ratios addObject:@(std::exp2(semitone/12.))];
    primary[@"ratios"]=ratios;
  }
  return primary;
}
static NSDictionary *makeBinding(const score::SynthDef& def,NSString *path,NSString *alias,NSString *pitch,NSString *mode,NSString *gate){
  NSMutableDictionary *mapping=[NSMutableDictionary dictionary],*defaults=[NSMutableDictionary dictionary];
  NSMutableSet *used=[NSMutableSet setWithArray:@[@"step",@"hold",@"instrument",@"degree",@"params"]];
  for(auto &[name,param]:def.controls){
    NSString *port=@(name.c_str());
    if(!port.length)throw std::runtime_error("Invalid control name");
    if([port isEqual:pitch]||[port isEqual:gate]||routingPort(port)||
       name==def.holdPort())continue;
    bool privateRamp=false;
    for(std::string family:{"boustro","wend"})
      for(auto prefix:{family+"To_",family+"Time_","t_"+family+"Ramp_"})
        if(name.rfind(prefix,0)==0&&def.rampPrefix(name.substr(prefix.size()))==family)privateRamp=true;
    if(privateRamp)continue;
    NSString *key=importKey(port,@"param");
    while([used containsObject:key])key=[@"sc_" stringByAppendingString:key];
    [used addObject:key];
    mapping[key]=@{@"control":port,@"rate":param.initial?@"initial":@"control"};
    defaults[key]=@(param.value);
  }
  NSDictionary *primary=pitchSpec(pitch,mode,nil);
  NSMutableDictionary *binding=[@{@"id":alias,@"synthDef":@(def.name.c_str()),@"file":path,
    @"pitch":primary,@"policy":gate?@"gated":@"oneShot",@"controls":mapping,@"defaults":defaults} mutableCopy];
  if(gate)binding[@"gate"]=@{@"control":gate,@"start":@1,@"release":@0};
  return binding;
}
static NSString *suggestPitch(const score::SynthDef &def){
  for(NSString *candidate in @[@"freq",@"frequency",@"fundfreq",@"midinote",@"pitch",@"tone",@"cutoff",@"amp",@"pan"])
    for(auto &entry:def.controls)if([[@(entry.first.c_str()) lowercaseString] isEqual:candidate])return @(entry.first.c_str());
  for(auto &entry:def.controls){
    NSString *port=@(entry.first.c_str());
    if(!routingPort(port)&&![port containsString:@"boustro"])return port;
  }
  throw std::runtime_error("No playable scalar controls");
}
static NSDictionary *openedVoice(NSURL *url,NSArray *taken,NSMutableDictionary *openedFiles){
  NSString *path=url.URLByStandardizingPath.path;
  NSData *bytes=[NSData dataWithContentsOfFile:path];
  if(!bytes.length)throw std::runtime_error("Cannot read compiled SynthDef");
  score::SynthDef def(bytes.bytes,bytes.length);
  NSString *name=@(def.name.c_str());
  if(!name.length||![name isEqual:name.lastPathComponent])throw std::runtime_error("Invalid SynthDef name");
  NSString *stock=[NSBundle.mainBundle pathForResource:name ofType:@"scsyndef"];
  if(stock&&![bytes isEqualToData:[NSData dataWithContentsOfFile:stock]])
    throw std::runtime_error("This name belongs to a different bundled SynthDef");
  for(NSDictionary *family in [stockLibrary()[@"banks"] allValues])for(NSDictionary *voice in family.allValues)
    if(stock&&[voice[@"synthDef"] isEqual:name]){
      if([taken containsObject:voice])return voice;
      NSMutableDictionary *copy=[voice mutableCopy];
      copy[@"id"]=freeAlias(taken,voice[@"id"]);return copy;
    }
  if(stock)throw std::runtime_error("Bundled processor is not an instrument");
  for(NSDictionary *voice in taken)if([voice[@"synthDef"] isEqual:name]&&[bytes isEqualToData:[NSData dataWithContentsOfFile:voice[@"file"]]]){
    openedFiles[path]=bytes;
    return voice;
  }
  NSString *pitch=suggestPitch(def),*gate=nil;
  for(auto &[port,spec]:def.controls){
    NSString *key=@(port.c_str());
    if(!spec.initial&&[key.lowercaseString isEqual:@"gate"]&&![key isEqual:pitch])gate=key;
  }
  NSString *mode=[@[@"freq",@"frequency",@"fundfreq"] containsObject:pitch.lowercaseString]?@"midi":@"raw";
  auto binding=makeBinding(def,path,freeAlias(taken,importKey(name,@"voice")),pitch,mode,gate);
  openedFiles[path]=bytes;
  return binding;
}
static void acceptOpened(NSDictionary *project,NSDictionary *binding,NSDictionary *openedFiles){
  NSString *path=binding[@"file"];
  if(!path||!openedFiles[path]||[project[@"bindings"] containsObject:binding])return;
  if(![openedFiles[path] isEqualToData:[NSData dataWithContentsOfFile:path]])
    throw std::runtime_error("The selected SynthDef changed. Open it again.");
  checkVoiceImport(project,binding);
  NSMutableDictionary *paths=[[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"] mutableCopy]?:[NSMutableDictionary dictionary];
  paths[path]=binding[@"synthDef"];
  [NSUserDefaults.standardUserDefaults setObject:paths forKey:@"ImportedFiles"];
}
static NSDictionary *mapVoice(NSDictionary *binding,const score::SynthDef &def,NSString *mapping){
  if(def.name!=[binding[@"synthDef"] UTF8String])throw std::runtime_error("Choose the matching SynthDef");
  NSMutableDictionary *result=[binding mutableCopy],*controls=[NSMutableDictionary dictionary],*defaults=[NSMutableDictionary dictionary];
  NSMutableSet *used=[NSMutableSet set];
  for(NSString *role in @[@"pitch",@"gate",@"stop"]){
    NSString *port=binding[role][@"control"];
    if(!port)continue;
    if(!def.controls.count(port.UTF8String)||[used containsObject:port])throw std::runtime_error("Missing or duplicate pitch or release control");
    [used addObject:port];
  }
  for(NSString *pair in [mapping componentsSeparatedByString:@","]){
    NSString *clean=[pair stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if(!clean.length)continue;
    NSArray *fields=[clean componentsSeparatedByString:@"="];
    NSString *key=[fields.firstObject stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    NSString *port=[fields.lastObject stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if(fields.count>2||!std::regex_match(key.UTF8String,std::regex("[A-Za-z_][A-Za-z_0-9]*"))||
       [@[@"step",@"hold",@"instrument",@"degree",@"params"] containsObject:key]||
       controls[key]||[used containsObject:port]||!def.controls.count(port.UTF8String))
      throw std::runtime_error("Invalid, reserved or duplicate mapping: "+std::string(clean.UTF8String));
    [used addObject:port];
    auto spec=def.controls.at(port.UTF8String);
    controls[key]=@{@"control":port,@"rate":spec.initial?@"initial":@"control"};
    defaults[key]=@(spec.value);
    for(NSString *old in binding[@"controls"])
      if([(binding[@"controls"][old][@"control"]?:old) isEqual:port]){
        defaults[key]=binding[@"defaults"][old];
        NSMutableDictionary *metadata=[binding[@"controls"][old] mutableCopy];
        metadata[@"control"]=port;
        if(spec.initial)metadata[@"rate"]=@"initial";
        controls[key]=metadata;break;
      }
  }
  if(binding[@"defaults"][@"hold"])defaults[@"hold"]=binding[@"defaults"][@"hold"];
  result[@"controls"]=controls;result[@"defaults"]=defaults;
  return result;
}
static NSString *mappingText(NSDictionary *binding){
  NSMutableArray *parts=[NSMutableArray array];
  for(NSString *key in [[binding[@"controls"] allKeys] sortedArrayUsingSelector:@selector(compare:)]){
    NSString *port=binding[@"controls"][key][@"control"]?:key;
    [parts addObject:[key isEqual:port]?key:[NSString stringWithFormat:@"%@=%@",key,port]];
  }
  return [parts componentsJoinedByString:@", "];
}
static NSString *mappingForRoles(NSDictionary *binding){
  NSMutableDictionary *available=[binding[@"controls"] mutableCopy];
  for(NSString *key in binding[@"controls"]){
    NSString *port=binding[@"controls"][key][@"control"]?:key;
    for(NSString *role in @[@"pitch",@"gate",@"stop"])
      if([binding[role][@"control"] isEqual:port])[available removeObjectForKey:key];
  }
  return mappingText(@{@"controls":available?:@{}});
}
@interface PitchModeMenu:NSPopUpButton
@property(strong) NSTextField *rootHz,*period,*divisions,*ratios;
-(void)updateTuning:(id)sender;
@end
@implementation PitchModeMenu
-(void)updateTuning:(id)sender{
  NSString *m=self.titleOfSelectedItem;
  BOOL table=[m isEqual:@"table"]||[m isEqual:@"scaleDegree"];
  self.divisions.enabled=[m isEqual:@"nTet"];
  self.ratios.enabled=table;
  self.period.enabled=table||self.divisions.enabled;
  self.rootHz.enabled=self.period.enabled||[m isEqual:@"ratio"];
}
@end

static double tuningNumber(NSString *source,NSString *field){
  auto parse=[&](NSString *s){
    NSScanner *scanner=[NSScanner scannerWithString:s];
    double n;
    if(![scanner scanDouble:&n]||!scanner.isAtEnd||!std::isfinite(n)||n<=0)
      throw std::runtime_error(std::string(field.UTF8String)+" needs a positive number");
    return n;
  };
  NSArray *parts=[source componentsSeparatedByString:@"/"];
  if(parts.count>2)throw std::runtime_error("Expected a number or fraction");
  double n=parse(parts[0]);
  if(parts.count==2)n/=parse(parts[1]);
  if(!std::isfinite(n)||n<=0)throw std::runtime_error("Tuning value outside numeric range");
  return n;
}
struct InstrumentForm {
  NSAlert *alert=[NSAlert new];
  NSPopUpButton *pitch,*policy,*gate;
  PitchModeMenu *mode;
  NSScrollView *scroll;
  NSTextView *text;
  NSString *original;
  NSTextField *alias=nil;
  InstrumentForm(NSDictionary *voice,const score::SynthDef &def,NSString *suggestion=nil){
    alert.messageText=[@"Edit instrument · " stringByAppendingString:voice[@"id"]];
    alert.informativeText=@"Choose how notes play. Check cells that use renamed controls.";
    NSView *form=[[NSView alloc]initWithFrame:NSMakeRect(0,0,472,426)];
    auto label=[&](NSString *title,CGFloat x,CGFloat y){
      NSTextField *f=[NSTextField labelWithString:title];
      f.font=[NSFont systemFontOfSize:12 weight:NSFontWeightSemibold];
      f.frame=NSMakeRect(x,y,224,18);[form addSubview:f];
    };
    auto popup=[&](NSString *title,CGFloat x,CGFloat y){
      y+=90;label(title,x,y+28);
      NSPopUpButton *button=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(x,y,228,26) pullsDown:NO];
      button.accessibilityLabel=title;[form addSubview:button];return button;
    };
    pitch=popup(@"Pitch control",0,288);
    label(@"Pitch mode",244,406);
    mode=[[PitchModeMenu alloc]initWithFrame:NSMakeRect(244,378,228,26) pullsDown:NO];
    mode.accessibilityLabel=@"Pitch mode";[form addSubview:mode];
    policy=popup(@"Voice policy",0,230);gate=popup(@"Release control",244,230);
    [policy addItemsWithTitles:@[@"oneShot",@"gated",@"persistent"]];
    [policy selectItemWithTitle:voice[@"policy"]];
    [mode addItemsWithTitles:importModes()];[mode selectItemWithTitle:voice[@"pitch"][@"mode"]];
    [gate addItemWithTitle:@"No release gate"];
    for(auto &[name,param]:def.controls){
      NSString *port=@(name.c_str());
      [pitch addItemWithTitle:port];if(!param.initial)[gate addItemWithTitle:port];
    }
    [pitch selectItemWithTitle:voice[@"pitch"][@"control"]];
    [gate selectItemWithTitle:voice[@"gate"][@"control"]?:voice[@"stop"][@"control"]?:@"No release gate"];
    auto tuningField=[&](NSString *title,NSString *value,CGFloat x,CGFloat y,CGFloat width){
      NSTextField *caption=[NSTextField labelWithString:title];
      caption.font=[NSFont systemFontOfSize:11 weight:NSFontWeightMedium];
      caption.frame=NSMakeRect(x,y+24,width,16);[form addSubview:caption];
      NSTextField *field=[NSTextField textFieldWithString:value];
      field.frame=NSMakeRect(x,y,width,23);field.accessibilityLabel=title;
      field.font=[NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightRegular];
      field.cell.scrollable=YES;[form addSubview:field];return field;
    };
    NSDictionary *tuning=voice[@"pitch"];
    mode.rootHz=tuningField(@"Root (Hz)",[tuning[@"rootHz"] description]?:@"261.625565",0,272,156);
    mode.period=tuningField(@"Period ratio",[tuning[@"period"] description]?:@"2",168,272,144);
    mode.divisions=tuningField(@"Equal divisions",[tuning[@"divisions"] description]?:@"12",324,272,148);
    NSArray *steps=tuning[@"ratios"]?:pitchSpec(@"freq",@"table",nil)[@"ratios"];
    mode.ratios=tuningField(@"Scale ratios   ·   Comma-separated, e.g. 1, 5/4, 3/2",
                            [steps componentsJoinedByString:@", "],0,225,472);
    mode.target=mode;mode.action=@selector(updateTuning:);[mode updateTuning:nil];
    label(@"Control mappings",0,200);
    NSTextField *hint=[NSTextField labelWithString:@"Use one name or alias per line, such as tone=cutoff. Commas also work."];
    hint.font=[NSFont systemFontOfSize:11];hint.textColor=NSColor.secondaryLabelColor;
    hint.frame=NSMakeRect(0,180,472,18);[form addSubview:hint];
    scroll=[[NSScrollView alloc]initWithFrame:NSMakeRect(0,0,472,174)];
    scroll.borderType=NSBezelBorder;scroll.hasVerticalScroller=YES;scroll.autohidesScrollers=NO;
    text=[[NSTextView alloc]initWithFrame:NSMakeRect(0,0,scroll.contentSize.width,scroll.contentSize.height)];
    text.richText=NO;text.automaticQuoteSubstitutionEnabled=NO;text.automaticDashSubstitutionEnabled=NO;
    text.automaticSpellingCorrectionEnabled=NO;text.automaticTextReplacementEnabled=NO;
    text.allowsUndo=YES;text.verticallyResizable=YES;text.horizontallyResizable=NO;
    text.autoresizingMask=NSViewWidthSizable;text.textContainer.widthTracksTextView=YES;
    text.font=[NSFont monospacedSystemFontOfSize:13 weight:NSFontWeightRegular];
    text.textContainerInset=NSMakeSize(7,7);text.accessibilityLabel=@"Control mappings";
    original=[mappingText(voice) stringByReplacingOccurrencesOfString:@", " withString:@"\n"];
    text.string=original;scroll.documentView=text;[form addSubview:scroll];
    if(suggestion){
      alert.messageText=@"Edit audition mapping";
      alert.informativeText=@"Changes stay in this browser until you add or assign the instrument.";
      [form setFrameSize:NSMakeSize(472,468)];
      label(@"Binding name",0,438);
      alias=[NSTextField textFieldWithString:suggestion];alias.frame=NSMakeRect(130,434,340,24);
      alias.accessibilityLabel=@"Binding name";[form addSubview:alias];
    }
    alert.accessoryView=form;[alert addButtonWithTitle:@"Apply"];[alert addButtonWithTitle:@"Cancel"];
  }
  NSDictionary *binding(NSDictionary *voice,const score::SynthDef &def,NSString *path){
    NSMutableDictionary *b=[voice mutableCopy];
    if(alias){
      NSString *identifier=[alias.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
      if(!std::regex_match(identifier.UTF8String,std::regex("[a-zA-Z_][a-zA-Z0-9_]*")))
        throw std::runtime_error("Use letters, digits and underscores, starting with a letter or underscore.");
      b[@"id"]=identifier;
    }
    b[@"policy"]=policy.titleOfSelectedItem;b[@"file"]=path;
    [mode updateTuning:nil];
    NSMutableDictionary *spec=[pitchSpec(pitch.titleOfSelectedItem,mode.titleOfSelectedItem,voice[@"pitch"]) mutableCopy];
    if(mode.rootHz.enabled)spec[@"rootHz"]=@(tuningNumber(mode.rootHz.stringValue,@"Root"));
    if(mode.period.enabled)spec[@"period"]=@(tuningNumber(mode.period.stringValue,@"Period"));
    if(mode.divisions.enabled){
      double n=tuningNumber(mode.divisions.stringValue,@"Divisions");
      if(n!=floor(n)||n>INT_MAX)throw std::runtime_error("Divisions must be a positive integer");
      spec[@"divisions"]=@(int(n));
    }
    if(mode.ratios.enabled){
      NSMutableArray *values=[NSMutableArray array];
      for(NSString *part in [mode.ratios.stringValue componentsSeparatedByString:@","])
        [values addObject:@(tuningNumber(part,@"Each ratio"))];
      spec[@"ratios"]=values;
    }
    b[@"pitch"]=spec;
    [b removeObjectForKey:@"gate"];[b removeObjectForKey:@"stop"];
    if([b[@"policy"] isEqual:@"gated"]){
      if(!gate.indexOfSelectedItem)throw std::runtime_error("Select a release gate");
      b[@"gate"]=@{@"control":gate.titleOfSelectedItem,@"start":voice[@"gate"][@"start"]?:@1,@"release":voice[@"gate"][@"release"]?:@0};
    }else if([b[@"policy"] isEqual:@"persistent"]&&gate.indexOfSelectedItem)
      b[@"stop"]=@{@"control":gate.titleOfSelectedItem,@"value":voice[@"stop"][@"value"]?:@0};
    NSString *mapping=[text.string isEqual:original]?mappingForRoles(b):
      [[text.string componentsSeparatedByCharactersInSet:NSCharacterSet.newlineCharacterSet] componentsJoinedByString:@","];
    return mapVoice(b,def,mapping);
  }
};

// Raw and variant ports may represent a filter frequency, pan or selector.
// A constant preview value can silence the instrument or change its timbre.
static double previewDefault(NSDictionary *binding,NSString *port,NSDictionary *openedFiles){
  NSString *name=binding[@"synthDef"];
  NSString *path=[NSBundle.mainBundle pathForResource:name ofType:@"scsyndef"];
  NSData *bytes=nil;
  if(path)bytes=[NSData dataWithContentsOfFile:path];
  else{
    NSString *source=binding[@"file"];
    if(source)bytes=openedFiles[source];
    if(!bytes&&source&&[[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"][source] isEqual:name])
      bytes=[NSData dataWithContentsOfFile:source];
  }
  if(!bytes.length||!port.length)throw std::runtime_error("Missing preview definition or port");
  score::SynthDef def(bytes.bytes,bytes.length);
  if(def.name!=name.UTF8String||!def.controls.count(port.UTF8String))
    throw std::runtime_error("Invalid SynthDef preview port");
  return def.controls.at(port.UTF8String).value;
}
static score::Event auditionEvent(NSDictionary *binding,NSDictionary *openedFiles=nil){
  score::Event note{};
  NSString *mode=binding[@"pitch"][@"mode"];
  note.hz=([mode isEqual:@"raw"]||[mode isEqual:@"variant"])?previewDefault(binding,binding[@"pitch"][@"control"],openedFiles):261.625565;note.hold=.5;note.duration=1;
  NSDictionary *spec=binding[@"pitch"];
  if([mode isEqual:@"table"]||[mode isEqual:@"scaleDegree"]||[mode isEqual:@"nTet"]||[mode isEqual:@"ratio"]){
    std::vector<double> ratios;
    for(NSNumber *value in spec[@"ratios"])ratios.push_back(value.doubleValue);
    note.degree=[mode isEqual:@"ratio"]?1:0;
    note.hz=score::Sequence::mapNote(mode.UTF8String,note.degree,[spec[@"rootHz"] doubleValue],
      [(spec[@"period"]?:@2) doubleValue],ratios,[spec[@"divisions"] doubleValue]);
    if(!std::isfinite(note.hz)||note.hz<1||note.hz>=24000)throw std::runtime_error("Audition pitch outside audio range");
  }
  note.instrument=[binding[@"id"] UTF8String];
  for(NSString *key in binding[@"defaults"])if(![key isEqual:@"hold"])
    note.controls[key.UTF8String]=score::Sequence::number([binding[@"defaults"][key] description].UTF8String);
  if(binding[@"controls"][@"amp"])note.controls["amp"]=.06;
  return note;
}
static std::vector<score::Event> revoiceBar(const score::Clip &clip,NSArray *bindings,NSDictionary *candidate,NSDictionary *openedFiles=nil){
  NSMutableDictionary *sources=[NSMutableDictionary dictionary];
  for(NSDictionary *b in bindings)sources[b[@"id"]]=b;
  auto raw=[](NSDictionary *b){
    NSString *m=b[@"pitch"][@"mode"];return [m isEqual:@"raw"]||[m isEqual:@"variant"];
  };
  auto number=[](id value){return score::Sequence::number([value description].UTF8String);};
  // Bar auditions retain the source pitch. Only a single-note preview
  // starts at the candidate's tuning root.
  score::Event base{};
  base.instrument=[candidate[@"id"] UTF8String];
  base.hz=440*std::exp2(-9./12.);
  for(NSString *key in candidate[@"defaults"])if(candidate[@"controls"][key])
    base.controls[key.UTF8String]=number(candidate[@"defaults"][key]);
  if(raw(candidate))base.hz=previewDefault(candidate,candidate[@"pitch"][@"control"],openedFiles);
  std::vector<score::Event> notes;
  for(auto &original:clip.notes){
    NSDictionary *source=sources[@(original.instrument.c_str())];
    if(!source)throw std::runtime_error("Missing source instrument");
    auto e=base;
    e.beat=original.beat;e.hold=std::min(original.hold,clip.beats()-e.beat);
    e.duration=e.hold;
    if(raw(source)==raw(candidate)&&(!raw(source)||[source[@"pitch"][@"control"] isEqual:candidate[@"pitch"][@"control"]]))
      e.hz=original.hz;
    auto controls=original.controls;
    if(original.amp>=0)controls["amp"]=original.amp;
    for(auto &[key,v]:controls){
      NSDictionary *rule=candidate[@"controls"][@(key.c_str())];if(!rule)continue;
      if(rule[@"min"])v=std::max(v,number(rule[@"min"]));
      if(rule[@"max"])v=std::min(v,number(rule[@"max"]));
      e.controls[key]=v;
    }
    notes.push_back(std::move(e));
  }
  return notes;
}

static std::shared_ptr<score::Plan> auditionPlan(NSDictionary *binding,int block,NSDictionary *openedFiles=nil){
  auto note=auditionEvent(binding,openedFiles);
  auto plan=std::make_shared<score::Plan>();
  if(!renderSC({note},120,@{@0:binding},@{binding[@"id"]:binding},@[],2,block,false,nullptr,plan.get(),nullptr,recording::Arena::count,false,openedFiles))
    throw std::runtime_error("Cannot prepare this instrument");
  plan->seal();return plan;
}

@interface WorkspaceDivider:NSView
@property BOOL vertical;
@property(copy) void (^resize)(CGFloat,BOOL);
@end
@implementation WorkspaceDivider
-(void)resetCursorRects{
  [self addCursorRect:self.bounds cursor:self.vertical?NSCursor.resizeLeftRightCursor:NSCursor.resizeUpDownCursor];
}
-(void)drawRect:(NSRect)rect{
  NSRect r=self.bounds;
  CGFloat x=floor(NSMidX(r)),y=floor(NSMidY(r));
  [NSColor.separatorColor setFill];
  NSRectFill(self.vertical?NSMakeRect(x,0,1,r.size.height):NSMakeRect(0,y,r.size.width,1));
  [NSColor.secondaryLabelColor setFill];
  NSRect grip=self.vertical?NSMakeRect(x-1,y-13,3,26):NSMakeRect(x-13,y-1,26,3);
  [[NSBezierPath bezierPathWithRoundedRect:grip xRadius:1.5 yRadius:1.5] fill];
}
-(void)mouseDown:(NSEvent*)e{if(e.clickCount==2)self.resize(0,YES);}
-(void)mouseDragged:(NSEvent*)e{
  NSPoint p=[self.superview convertPoint:e.locationInWindow fromView:nil];
  self.resize(self.vertical?self.superview.bounds.size.width-p.x+18:p.y-156,NO);
}
@end

@interface App:NSObject<NSApplicationDelegate,NSWindowDelegate,NSMenuItemValidation,NSMenuDelegate>{
  NSMutableArray *stageHeads;
  NSView *stageStrip,*stageZoom;
  NSPopUpButton *stageScene,*stagePart,*stageQuantum;
  NSDictionary *performanceSong;
  NSString *queuedName;
  int64_t queuedFrame;
  double queuedBeat,queuedSource,sceneOffset;
  NSButton *stageMute,*stageFreeze;
  CGFloat stageSidebar;
  BOOL stageOwnsScreen,stageEdited,stageClock;
  NSMenu *sendMenu,*fxMenu;
  NSWindow *window;
  WorkspaceDivider *columnDivider,*rowDivider;
  CGFloat sidebar,extra;
  NSScrollView *editor;
  NSButton *commitButton;
  NSTextView *input;
  NSTextField *status;
  LivePlayer *player;
  score::Output outputConfig;
  std::shared_ptr<score::Server> negotiated;
  size_t sharedSlots;
  std::shared_ptr<score::Plan> livePlan;
  GridWindow stream;
  int64_t visibleStart;
  int editSerial,waitingRevision,stagingRevision;
  BOOL countIn;
  App *pendingEdit,*parked;
  NSString *parkedTitle;
  dispatch_queue_t liveQueue;
  Cancellation cancel;
  dispatch_queue_t queue;
  BOOL printing;
  NSMutableDictionary *project;
  NSMutableArray *undoGrid,*redoGrid;
  void *grid,*bar;
  int col,row,cols,rows,anchorX,anchorY;
  id keyboard;
  NSButton *showRoutes,*follow;
  double cw,ch,ox,oy,tempo,span;
  struct Camera { double zoom=1,x=0,y=0; } cameras[3];
  std::vector<score::Event> events,heard;
  double heardUntil,heardFrom;
  score::Clip clip,originalClip;
  std::vector<score::Clip> phraseUndo,phraseRedo;
  LivePlayer *clipPreview;
  NSURL *documentURL,*portableRoot;
  int64_t resumeFrame,warmUntil,serverStart;
  std::shared_ptr<score::Transport> lostTransport;
  BOOL restoreAudio;
  NSArray *recordings,*handoffPCM;
  BOOL editedDuringRun;
  NSDictionary *committedScore,*unitArchive,*wetHistory;
  double nextRecovery;
  BOOL recoveryAttempted;
  int handSocket,handLease,handClock;uint64_t handToken;int64_t handFrame;
  NSArray *runEffects,*runBindings,*runHeads,*savedWindows,*runWindows; NSDictionary *runInputs; int snapshotBlock;
  NSData *authoredGrid;
  std::shared_ptr<const score::Plan> lastPlayed;
  double lastPlayedBeat;
  BOOL checking,dirty,traceOnly;
  double auditionEnd;
  NSArray *routePreview;
  int routeSerial;
  NSButton *enabled,*revert;
  NSPopUpButton *inspector,*controlPicker;
  NSButton *setButton,*rampButton;
  NSTextField *details;
  int currentView,playBlock,requestedBlock,printBlock,previewBeats;
  NSURL *pendingDocument;
  BOOL originalEnabled;
  NSSegmentedControl *tabs;
  NSArray *sections,*lanes;
  double songLength,scale;
  int choice,part;
  NSString *draft;
  NSDictionary *contract;
  NSArray *catalog;
}
-(BOOL)handleKey:(NSEvent*)event;
@end
@implementation App
-(BOOL)application:(NSApplication*)sender openFile:(NSString*)filename{
  // AppKit can forward a command-line test fixture as a document at launch.
  if([NSProcessInfo.processInfo.arguments containsObject:@"--check"])return NO;
  if(![NSFileManager.defaultManager isReadableFileAtPath:filename])return NO;
  NSURL *url=[NSURL fileURLWithPath:filename];
  if(!window){pendingDocument=url;return YES;}
  if(printing||![self allowLeave])return NO;
  [self load:url];
  [window makeKeyAndOrderFront:nil];
  return [window.title hasSuffix:url.lastPathComponent];
}
-(void)applicationDidFinishLaunching:(NSNotification*)n{
  checking=[NSProcessInfo.processInfo.arguments containsObject:@"--check"];
  window=[[NSWindow alloc]initWithContentRect:NSMakeRect(0,0,1080,640) styleMask:15 backing:NSBackingStoreBuffered defer:NO];
  window.minSize=NSMakeSize(800,440);window.delegate=self;window.releasedWhenClosed=NO;
  [window center];
  [self readRoutes];
  countIn=YES;liveQueue=dispatch_queue_create("music.boustro.live",DISPATCH_QUEUE_SERIAL);
  queue=dispatch_queue_create("music.boustro.render",DISPATCH_QUEUE_SERIAL);
  previewBeats=8;
  requestedBlock=checking?0:blockPreference(@"PlaybackBlock",0);
  playBlock=requestedBlock?:64;
  printBlock=checking?1:blockPreference(@"WavBlock",1);
  catalog=[NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfURL:[NSBundle.mainBundle URLForResource:@"catalog" withExtension:@"json"]] options:0 error:nil];
  auto childMenu=[](NSMenu *parent,NSString *title){
    NSMenu *child=[[NSMenu alloc]initWithTitle:title];
    [parent addItemWithTitle:title action:nil keyEquivalent:@""].submenu=child;
    return child;
  };
  NSMenu *main=[NSMenu new];
  for(NSString *name in @[@"boustro Native",@"File",@"Edit",@"View",@"Grid",@"Arrangement",@"Phrase",@"Instruments",@"Effects",@"Playback",@"Examples"]){
    NSMenuItem *item=[main addItemWithTitle:name action:nil keyEquivalent:@""];
    NSMenu *menu=[[NSMenu alloc]initWithTitle:name];item.submenu=menu;
    if([name isEqual:@"File"]){
      [menu addItemWithTitle:@"New Score" action:@selector(newScore:) keyEquivalent:@"n"].target=self;
      [menu addItemWithTitle:@"Open…" action:@selector(open:) keyEquivalent:@"o"].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Save" action:@selector(save:) keyEquivalent:@"s"].target=self;
      [menu addItemWithTitle:@"Save As…" action:@selector(saveAs:) keyEquivalent:@"S"].target=self;
      [menu addItemWithTitle:@"Save Evolved Snapshot…" action:@selector(saveSnapshot:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Save Portable Project…" action:@selector(portable:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Move Project…" action:@selector(moveProject:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Export 48 kHz / 24-bit WAV…" action:@selector(exportAudio:) keyEquivalent:@"e"].target=self;
    }else if([name isEqual:@"Edit"]){
      for(NSArray *a in @[@[@"Undo",@"undo:",@"z"],@[@"Cut",@"cut:",@"x"],@[@"Copy",@"copy:",@"c"],@[@"Paste",@"paste:",@"v"],@[@"Select All",@"selectAll:",@"a"]])
        [menu addItemWithTitle:a[0] action:NSSelectorFromString(a[1]) keyEquivalent:a[2]];
      [menu addItem:NSMenuItem.separatorItem];
      int gridIndex=0;
      for(NSString *title in @[@"Undo Grid Edit",@"Redo Grid Edit",@"Copy Cells",@"Cut Cells",@"Paste Cells",@"Flip Horizontally",@"Flip Vertically",@"Clear Cells",@"Paste at Active Cell"]){
        if(gridIndex==2||gridIndex==5)[menu addItem:NSMenuItem.separatorItem];
        NSMenuItem *option=[menu addItemWithTitle:title action:@selector(gridEdit:) keyEquivalent:@""];
        option.target=self;option.tag=gridIndex++;
      }
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Commit Cell" action:@selector(commit:) keyEquivalent:@"\r"].target=self;
      [menu addItemWithTitle:@"Revert Cell" action:@selector(revertCell:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Select Entire Grid" action:@selector(selectGrid:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Transform Selection…" action:@selector(transformDialog:) keyEquivalent:@""].target=self;
      NSMenu *templates=[[NSMenu alloc]initWithTitle:@"Insert Cell Template"];
      [menu addItemWithTitle:templates.title action:nil keyEquivalent:@""].submenu=templates;
      for(NSArray *group in stockLibrary()[@"templates"]){
        NSMenu *sub=[[NSMenu alloc]initWithTitle:group[0]];
        [templates addItemWithTitle:group[0] action:nil keyEquivalent:@""].submenu=sub;
        for(NSArray *pair in group[1]){
          NSMenuItem *option=[sub addItemWithTitle:pair[0] action:@selector(useTemplate:) keyEquivalent:@""];
          option.target=self;option.representedObject=pair[1];
        }
      }
    }else if([name isEqual:@"Grid"]){
      [menu addItemWithTitle:@"Tempo…" action:@selector(editTempo:) keyEquivalent:@"t"].target=self;
      [menu addItemWithTitle:@"Resize Grid…" action:@selector(resizeGrid:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Edit Selected Playhead…" action:@selector(editPlayhead:) keyEquivalent:@""].target=self;
      for(int mode=0;mode<2;++mode){
        NSMenu *directions=[[NSMenu alloc]initWithTitle:mode?@"Add Playhead at Cell":@"Move Playhead to Cell"];
        [menu addItemWithTitle:directions.title action:nil keyEquivalent:@""].submenu=directions;
        for(NSString *dir in @[@"right",@"down",@"left",@"up"]){
          NSMenuItem *item=[directions addItemWithTitle:dir.capitalizedString action:@selector(placeHead:) keyEquivalent:@""];
          item.target=self;item.tag=mode;item.representedObject=dir;
        }
      }
      int headIndex=0;
      for(NSString *title in @[@"Toggle Playhead Mute",@"Duplicate Selected Playhead",@"Remove Selected Playhead"]){
        NSMenuItem *option=[menu addItemWithTitle:title action:@selector(manageHead:) keyEquivalent:@""];
        option.target=self;option.tag=headIndex++;
      }
      int groupIndex=0;
      for(NSArray *titles in @[@[@"Create Sequence from Selection…",@"Select Sequence…",@"Redefine Sequence from Selection…",@"Assign Playhead to Sequence…",@"Copy Sequence to Cell…"],@[@"Name Selected Region…",@"Select Region…",@"Redefine Region from Selection…",@"Region Tempo…"]]){
        if(!groupIndex)[menu addItem:NSMenuItem.separatorItem];
        NSMenu *area=childMenu(menu,groupIndex?@"Regions":@"Sequences");
        int tag=groupIndex++*10;
        for(NSString *title in titles){
          NSMenuItem *option=[area addItemWithTitle:title action:@selector(areaCommand:) keyEquivalent:@""];
          option.target=self;option.tag=tag++;
        }
      }
    }else if([name isEqual:@"Phrase"]){
      int operation=0;
      for(NSString *title in @[@"Capture Phrase…",@"Inspect Captured Events…",@"Edit Captured Phrase…",@"Undo Phrase Edit",@"Redo Phrase Edit",@"Restore Original Capture",@"Audition Captured Phrase",@"Audition Mirrored Phrase",@"Export Captured Phrase as WAV…",@"Save Captured Phrase as Project…"]){
        if(operation==3||operation==6||operation==8)[menu addItem:NSMenuItem.separatorItem];
        NSMenuItem *option=[menu addItemWithTitle:title action:@selector(phraseCommand:) keyEquivalent:@""];
        option.target=self;option.tag=operation++;
      }
    }else if([name isEqual:@"View"]){
      int index=0;
      for(NSString *title in @[@"Grid",@"Arrangement",@"Flows"]){
        NSMenuItem *option=[menu addItemWithTitle:title action:@selector(switchView:) keyEquivalent:@(index+1).stringValue];
        option.target=self;option.tag=index++;
      }
      [menu addItem:NSMenuItem.separatorItem];
      int step=-1;
      for(NSString *title in @[@"Zoom Out",@"Zoom to Fit",@"Zoom In"]){
        NSMenuItem *option=[menu addItemWithTitle:title action:@selector(menuZoom:) keyEquivalent:(@[@"-",@"0",@"="])[step+1]];
        option.target=self;option.tag=step++;
      }
    }else if([name isEqual:@"Arrangement"]){
      [menu addItemWithTitle:@"Edit Song…" action:@selector(editSong:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      auto section=[&](NSString *title, NSInteger tag){
        NSMenuItem *option=[menu addItemWithTitle:title action:@selector(editSection:) keyEquivalent:@""];
        option.target=self;
        option.tag=tag;
      };
      section(@"Add Section…",5);
      section(@"Edit Section…",6);
      section(@"Duplicate Section",0);
      section(@"Move Section Left",1);
      section(@"Move Section Right",2);
      section(@"Remove Section…",3);
      [menu addItem:NSMenuItem.separatorItem];
      section(@"Apply Cell to Scene",7);
      section(@"Clear Cell Override",4);
    }else if([name isEqual:@"Instruments"]){
      [menu addItemWithTitle:@"Browse and Audition…" action:@selector(browseVoices:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Audition SynthDefs…" action:@selector(openAuditionFiles:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Import SynthDefs…" action:@selector(importVoices:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Edit Selected Control Default…" action:@selector(editVoiceDefault:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Duplicate and Assign Instrument…" action:@selector(manageVoice:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Edit Imported Instrument…" action:@selector(configureImported:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Save to Library…" action:@selector(saveLibraryVoice:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Manage Instrument Library…" action:@selector(manageLibrary:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      for(NSString *family in @[@"Acid",@"GutterSynth",@"Galdr"]){
        NSMenu *sub=[[NSMenu alloc]initWithTitle:family];
        [menu addItemWithTitle:family action:nil keyEquivalent:@""].submenu=sub;
        NSDictionary *bank=stockLibrary()[@"banks"][family];
        for(NSString *key in [bank.allKeys sortedArrayUsingSelector:@selector(localizedStandardCompare:)]){
          NSMenuItem *item=[sub addItemWithTitle:key action:@selector(browseVoices:) keyEquivalent:@""];
          item.target=self;item.representedObject=bank[key];
        }
      }
    }else if([name isEqual:@"Effects"]){
      NSMenu *returns=childMenu(menu,@"Add Effect");
      for(NSDictionary *entry in stockLibrary()[@"returns"]){
        NSString *title=[entry[@"title"] stringByAppendingString:@"…"];
        NSMenuItem *add=[returns addItemWithTitle:title action:@selector(addReturn:) keyEquivalent:@""];
        add.target=self;add.representedObject=entry[@"binding"];
      }
      [menu addItemWithTitle:@"Import Effect SynthDef…" action:@selector(addReturn:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      sendMenu=[[NSMenu alloc]initWithTitle:@"Insert Send"];sendMenu.delegate=self;
      [menu addItemWithTitle:sendMenu.title action:nil keyEquivalent:@""].submenu=sendMenu;
      fxMenu=[[NSMenu alloc]initWithTitle:@"Insert Effect Change"];fxMenu.delegate=self;
      [menu addItemWithTitle:fxMenu.title action:nil keyEquivalent:@""].submenu=fxMenu;
    }else if([name isEqual:@"Playback"]){
      NSMenuItem *performance=[menu addItemWithTitle:@"Performance Mode" action:@selector(toggleStage:) keyEquivalent:@"p"];
      performance.target=self;performance.keyEquivalentModifierMask=NSEventModifierFlagCommand|NSEventModifierFlagShift;
      NSMenuItem *count=[menu addItemWithTitle:@"One-Bar Count-In" action:@selector(toggleCount:) keyEquivalent:@""];
      count.target=self;count.state=NSControlStateValueOn;
      [menu addItemWithTitle:@"Play from Selected Section" action:@selector(startSection:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Restart on Current Grid" action:@selector(restartEvolved:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Restore Authored Grid" action:@selector(restoreAuthored:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"Restart from Beginning" action:@selector(clearSnapshot:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      NSMenu *sub=childMenu(menu,@"Performance State");
      [sub addItemWithTitle:@"Suspend Performance in Memory" action:@selector(parkPerformance:) keyEquivalent:@""].target=self;
      [sub addItemWithTitle:@"Resume Suspended Performance" action:@selector(resumePerformance:) keyEquivalent:@""].target=self;
      [sub addItemWithTitle:@"Discard Suspended Performance…" action:@selector(discardPerformance:) keyEquivalent:@""].target=self;
      [sub addItem:NSMenuItem.separatorItem];
      [sub addItemWithTitle:@"Recover Last Performance…" action:@selector(recoverPerformance:) keyEquivalent:@""].target=self;
      [sub addItemWithTitle:@"Rebuild Audio on Snapshot Resume" action:@selector(toggleRestoreAudio:) keyEquivalent:@""].target=self;
      [sub addItemWithTitle:@"Restart App and Preserve Audio…" action:@selector(relaunchAudio:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"SuperCollider Server…" action:@selector(chooseServer:) keyEquivalent:@""].target=self;
      [menu addItemWithTitle:@"External OSC Output…" action:@selector(configureOSC:) keyEquivalent:@""].target=self;
      [menu addItem:NSMenuItem.separatorItem];
      NSMenuItem *duration=[menu addItemWithTitle:@"Grid Export Length" action:nil keyEquivalent:@""];
      duration.submenu=[[NSMenu alloc]initWithTitle:duration.title];
      for(NSNumber *length in @[@8,@16,@32,@64,@128,@256,@512]){
        NSMenuItem *option=[duration.submenu addItemWithTitle:[length.stringValue stringByAppendingString:@" beats"] action:@selector(setLength:) keyEquivalent:@""];
        option.target=self;option.tag=length.intValue;option.state=(option.tag==previewBeats);
      }
      for(NSString *title in @[@"Playback Block Size",@"Export Block Size"]){
        NSMenuItem *parent=[menu addItemWithTitle:title action:nil keyEquivalent:@""];
        parent.submenu=[[NSMenu alloc]initWithTitle:title];
        if([title isEqual:@"Playback Block Size"]){
          NSMenuItem *automatic=[parent.submenu addItemWithTitle:@"Automatic (by project)" action:@selector(setBlock:) keyEquivalent:@""];
          automatic.target=self;automatic.tag=0;automatic.state=!requestedBlock;
        }
        for(NSNumber *n in @[@1,@8,@16,@32,@64,@128,@256]){
          NSMenuItem *option=[parent.submenu addItemWithTitle:n.stringValue action:@selector(setBlock:) keyEquivalent:@""];
          option.target=self;option.tag=n.intValue;
          option.representedObject=@([title isEqual:@"Export Block Size"]);
          option.state=(n.intValue==([option.representedObject boolValue]?printBlock:requestedBlock));
        }
      }
    }else if([name isEqual:@"Examples"]){
      for(NSArray *group in catalog){
        if([group[0] isEqual:@"Full pieces"])[menu addItem:NSMenuItem.separatorItem];
        NSMenuItem *parent=[menu addItemWithTitle:group[0] action:nil keyEquivalent:@""];
        parent.submenu=[[NSMenu alloc]initWithTitle:group[0]];
        for(NSArray *example in group[1]){
          NSMenuItem *exampleItem=[parent.submenu addItemWithTitle:example[0] action:@selector(chooseExample:) keyEquivalent:@""];
          exampleItem.target=self;
          exampleItem.representedObject=example;
        }
      }
    }else{
      [menu addItemWithTitle:@"About boustro Native" action:@selector(orderFrontStandardAboutPanel:) keyEquivalent:@""];
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Hide boustro Native" action:@selector(hide:) keyEquivalent:@"h"];
      [menu addItemWithTitle:@"Show All" action:@selector(unhideAllApplications:) keyEquivalent:@""];
      [menu addItem:NSMenuItem.separatorItem];
      [menu addItemWithTitle:@"Quit boustro Native" action:@selector(terminate:) keyEquivalent:@"q"];
    }
  }
  NSApp.mainMenu=main;
  NSView *host=window.contentView;
  NSSegmentedControl *zoom=[NSSegmentedControl segmentedControlWithLabels:@[@"−", @"Fit", @"+"] trackingMode:NSSegmentSwitchTrackingMomentary target:self action:@selector(zoomView:)];
  zoom.frame=NSMakeRect(12,564,142,28);zoom.autoresizingMask=NSViewMinYMargin;
  stageZoom=zoom;window.collectionBehavior|=NSWindowCollectionBehaviorFullScreenPrimary;[host addSubview:zoom];
  showRoutes=[NSButton checkboxWithTitle:@"Flows" target:self action:@selector(inspect:)];
  showRoutes.state=NSControlStateValueOn;
  follow=[NSButton checkboxWithTitle:@"Follow" target:self action:@selector(inspect:)];
  showRoutes.frame=NSMakeRect(160,564,78,28);follow.frame=NSMakeRect(244,564,83,28);
  for(NSButton *button in @[showRoutes,follow]){
    button.autoresizingMask=NSViewMinYMargin;[host addSubview:button];
  }
  window.minSize=NSMakeSize(1020,460);
  editor=[[NSScrollView alloc]initWithFrame:NSMakeRect(805,200,260,360)];
  editor.autoresizingMask=NSViewMinXMargin|NSViewHeightSizable;
  editor.hasVerticalScroller=YES;editor.autohidesScrollers=YES;
  input=[[NSTextView alloc]initWithFrame:editor.contentView.bounds];
  input.autoresizingMask=NSViewWidthSizable;input.verticallyResizable=YES;
  input.textContainer.widthTracksTextView=YES;
  input.richText=NO;input.allowsUndo=YES;input.font=[NSFont monospacedSystemFontOfSize:15 weight:0];
  input.automaticQuoteSubstitutionEnabled=NO;input.automaticDashSubstitutionEnabled=NO;
  input.automaticSpellingCorrectionEnabled=NO;
  input.textContainerInset=NSMakeSize(9,10);
  editor.documentView=input;[host addSubview:editor];
  inspector=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(804,122,262,30) pullsDown:NO];
  inspector.autoresizingMask=NSViewMinXMargin;
  inspector.target=self;inspector.action=@selector(inspect:);[host addSubview:inspector];
  controlPicker=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(804,94,120,26) pullsDown:NO];
  setButton=[NSButton buttonWithTitle:@"Set…" target:self action:@selector(writeControl:)];
  rampButton=[NSButton buttonWithTitle:@"Ramp…" target:self action:@selector(writeControl:)];
  setButton.frame=NSMakeRect(925,93,62,29);rampButton.frame=NSMakeRect(987,93,80,29);
  for(NSControl *control in @[controlPicker,setButton,rampButton]){
    control.autoresizingMask=NSViewMinXMargin;[host addSubview:control];
  }
  details=[NSTextField wrappingLabelWithString:@""];
  details.frame=NSMakeRect(810,43,252,49);details.autoresizingMask=NSViewMinXMargin;
  details.font=[NSFont monospacedSystemFontOfSize:12 weight:0];[host addSubview:details];
  revert=[NSButton buttonWithTitle:@"Revert" target:self action:@selector(revertCell:)];
  revert.frame=NSMakeRect(898,158,76,34);revert.autoresizingMask=NSViewMinXMargin;[host addSubview:revert];
  NSButton *commit=[NSButton buttonWithTitle:@"Commit" target:self action:@selector(commit:)];
  commit.frame=NSMakeRect(804,158,96,34);commit.autoresizingMask=NSViewMinXMargin;
  commitButton=commit;[host addSubview:commit];
  enabled=[NSButton checkboxWithTitle:@"Enabled" target:nil action:nil];
  enabled.frame=NSMakeRect(974,158,94,34);enabled.autoresizingMask=NSViewMinXMargin;
  [host addSubview:enabled];
  status=[NSTextField labelWithString:@""];status.frame=NSMakeRect(14,10,1050,32);
  status.autoresizingMask=NSViewWidthSizable;[host addSubview:status];
  contract=[NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfURL:[NSBundle.mainBundle URLForResource:@"contract" withExtension:@"json"]] options:0 error:nil];
  tabs=[NSSegmentedControl segmentedControlWithLabels:@[@"Grid",@"Arrangement",@"Flows"] trackingMode:NSSegmentSwitchTrackingSelectOne target:self action:@selector(change:)];
  tabs.frame=NSMakeRect(375,564,330,28);
  tabs.autoresizingMask=NSViewMinYMargin|NSViewMinXMargin|NSViewMaxXMargin;
  tabs.selectedSegment=0;
  [host addSubview:tabs];
  grid=studio_open(host);bar=studio_open(host);
  sidebar=300;
  __weak App *workspace=self;
  columnDivider=[WorkspaceDivider new];columnDivider.vertical=YES;
  rowDivider=[WorkspaceDivider new];
  for(WorkspaceDivider *divider in @[columnDivider,rowDivider]){
    BOOL vertical=divider.vertical;
    divider.toolTip=vertical?@"Drag to resize the editor · Double-click to reset":@"Drag to resize the inspector · Double-click to reset";
    divider.resize=^(CGFloat value,BOOL reset){
      App *app=workspace;if(!app)return;
      if(vertical)app->sidebar=reset?300:round(value);
      else app->extra=reset?0:round(value);
      [app windowDidResize:[NSNotification notificationWithName:NSWindowDidResizeNotification object:app->window]];
    };
    [host addSubview:divider];
  }
  sendScene(bar,@{@"view":@"bar"},1);
  if(pendingDocument)[self load:pendingDocument];
  if(!project)[self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
  if(!checking&&!pendingDocument)[self acceptContinuation];
  pendingDocument=nil;
  [window makeKeyAndOrderFront:nil];[NSApp activateIgnoringOtherApps:YES];
  __weak App *owner=self;
  keyboard=[NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyDown handler:^NSEvent*(NSEvent *event){
    App *app=owner;
    if(!app||event.window!=app->window||NSApp.modalWindow)return event;
    return [app handleKey:event]?nil:event;
  }];
  [NSTimer scheduledTimerWithTimeInterval:.025 target:self selector:@selector(tick:) userInfo:nil repeats:YES];
}
-(void)configureImported:(id)sender{
  NSDictionary *voice=self.currentBinding;
  if(!voice||[NSBundle.mainBundle pathForResource:voice[@"synthDef"] ofType:@"scsyndef"])return;
  NSString *path=voice[@"file"];
  NSMutableDictionary *trusted=[[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"] mutableCopy]?:[NSMutableDictionary dictionary];
  if(!path||![trusted[path] isEqual:voice[@"synthDef"]]||![NSFileManager.defaultManager fileExistsAtPath:path]){
    NSOpenPanel *picker=NSOpenPanel.openPanel;
    picker.message=@"Locate the matching compiled SynthDef. Only choose a file you trust.";
    if([picker runModal]!=NSModalResponseOK)return;
    path=picker.URL.path;
  }
  try{
    NSData *data=[NSData dataWithContentsOfFile:path];
    score::SynthDef def(data.bytes,data.length);
    InstrumentForm form(voice,def);
    while([form.alert runModal]==NSAlertFirstButtonReturn){
      try{
        NSDictionary *updated=form.binding(voice,def,path);
        NSMutableArray *bank=[project[@"bindings"] mutableCopy];NSUInteger index=[bank indexOfObject:voice];
        if(index==NSNotFound)return;
        [self rememberGrid];bank[index]=updated;project[@"bindings"]=bank;
        trusted[path]=voice[@"synthDef"];[NSUserDefaults.standardUserDefaults setObject:trusted forKey:@"ImportedFiles"];
        dirty=YES;[self refreshControls];[self refresh];[self frame];return;
      }catch(const std::exception &e){form.alert.informativeText=@(e.what());}
    }
  }catch(const std::exception &e){status.stringValue=@(e.what());}
}
-(void)importVoices:(id)sender{
  if([self hasDraft]){status.stringValue=@"Commit or revert the draft first.";return;}
  NSOpenPanel *panel=NSOpenPanel.openPanel;
  panel.allowsMultipleSelection=YES;panel.canChooseDirectories=NO;
  if([panel runModal]!=NSModalResponseOK)return;
  for(NSURL *url in panel.URLs)@autoreleasepool{
    try{
      NSData *bytes=[NSData dataWithContentsOfURL:url options:NSDataReadingMappedIfSafe error:nil];
      score::SynthDef def(bytes.bytes,bytes.length);
      NSString *name=@(def.name.c_str());
      if(!name.length||![name isEqual:name.lastPathComponent]||[NSBundle.mainBundle URLForResource:name withExtension:@"scsyndef"])
        throw std::runtime_error("A unique SynthDef name is required. Bundled names are reserved.");
      NSAlert *prompt=[NSAlert new];prompt.messageText=[@"Import " stringByAppendingString:name];
      prompt.informativeText=@"Choose a binding name, pitch control, pitch interpretation and release control. Import only SynthDefs you trust.";
      NSView *form=[[NSView alloc]initWithFrame:NSMakeRect(0,0,360,138)];
      NSTextField *alias=[NSTextField textFieldWithString:freeAlias(project[@"bindings"],importKey(name,@"voice"))];alias.frame=NSMakeRect(120,106,235,24);
      NSPopUpButton *pitch=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(120,72,235,26) pullsDown:NO];
      NSPopUpButton *mode=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(120,38,235,26) pullsDown:NO];
      NSPopUpButton *gate=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(120,4,235,26) pullsDown:NO];
      [gate addItemWithTitle:@"One shot"];
      for(auto &[parameter,spec]:def.controls){
        NSString *key=@(parameter.c_str());
        if(!key.length)throw std::runtime_error("Invalid control name");
        [pitch addItemWithTitle:key];if(!spec.initial)[gate addItemWithTitle:key];
      }
      [pitch selectItemWithTitle:suggestPitch(def)];
      for(NSString *item in gate.itemTitles)if([item.lowercaseString isEqual:@"gate"])[gate selectItemWithTitle:item];
      [mode addItemsWithTitles:importModes()];
      if(![@[@"freq",@"frequency",@"fundfreq"] containsObject:pitch.titleOfSelectedItem.lowercaseString])[mode selectItemWithTitle:@"raw"];
      for(NSView *view in @[alias,pitch,mode,gate])[form addSubview:view];
      int y=106;
      for(NSString *label in @[@"Binding",@"Pitch control",@"Mode",@"Release gate"]){
        auto f=[NSTextField labelWithString:label];f.frame=NSMakeRect(0,y,114,24);y-=34;[form addSubview:f];
      }
      prompt.accessoryView=form;[prompt addButtonWithTitle:@"Add to Project"];[prompt addButtonWithTitle:@"Skip"];
      if([prompt runModal]!=NSAlertFirstButtonReturn)continue;
      if(!std::regex_match(alias.stringValue.UTF8String,std::regex("[a-zA-Z_][a-zA-Z0-9_]*")))
        throw std::runtime_error("Use an identifier for the binding name");
      NSString *release=gate.indexOfSelectedItem?gate.titleOfSelectedItem:nil;
      if([pitch.titleOfSelectedItem isEqual:release])throw std::runtime_error("Choose separate pitch and gate controls");
      NSDictionary *binding=makeBinding(def,url.path,alias.stringValue,pitch.titleOfSelectedItem,mode.titleOfSelectedItem,release);
      checkVoiceImport(project,binding);
      NSMutableDictionary *paths=[[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"] mutableCopy]?:[NSMutableDictionary dictionary];
      paths[url.path]=name;
      [NSUserDefaults.standardUserDefaults setObject:paths forKey:@"ImportedFiles"];
      [self rememberGrid];project[@"bindings"]=[project[@"bindings"] arrayByAddingObject:binding];dirty=YES;
      [self storeBinding:binding as:freeAlias([self voiceLibrary].allValues,binding[@"id"])];
      status.stringValue=[NSString stringWithFormat:@"Added %@  ·  Choose Instruments → Browse and Audition",alias.stringValue];
    }catch(const std::exception &e){
      NSAlert *alert=[NSAlert new];alert.messageText=url.lastPathComponent;alert.informativeText=@(e.what());[alert runModal];
    }
  }
}
-(void)menuNeedsUpdate:(NSMenu*)menu{
  if(menu!=sendMenu&&menu!=fxMenu)return;
  [menu removeAllItems];
  for(NSDictionary *effect in project[@"effects"]){
    NSString *key=effect[@"id"];
    if(menu==fxMenu){
      NSMenu *options=[[NSMenu alloc]initWithTitle:key];
      [menu addItemWithTitle:key action:nil keyEquivalent:@""].submenu=options;
      for(NSString *parameter in [[effect[@"controls"] allKeys] sortedArrayUsingSelector:@selector(compare:)]){
        NSDictionary *spec=effect[@"controls"][parameter];
        NSString *title=[spec[@"unit"] isEqual:@"beats"]?[parameter stringByAppendingString:@" (beats)"]:parameter;
        id value=effect[@"defaults"][parameter]?:spec[@"min"]?:@0;
        NSMenuItem *option=[options addItemWithTitle:title action:@selector(insertSend:) keyEquivalent:@""];
        option.target=self;
        option.representedObject=[NSString stringWithFormat:@"fx(\\%@, %@: %@)",key,parameter,value];
      }
      continue;
    }
    NSMenuItem *entry=[menu addItemWithTitle:key action:@selector(insertSend:) keyEquivalent:@""];
    entry.target=self;entry.representedObject=key;
  }
  if(!menu.numberOfItems)[menu addItemWithTitle:@"No returns in this project" action:nil keyEquivalent:@""];
}
-(void)insertSend:(NSMenuItem*)item{
  if(!input.editable)return;
  BOOL change=[item.representedObject hasPrefix:@"fx("];
  NSString *code=change?item.representedObject:[NSString stringWithFormat:@"send(\\%@, 0.3)",item.representedObject];
  [window makeFirstResponder:input];
  if(![self hasDraft])[input selectAll:nil];
  [input insertText:code replacementRange:input.selectedRange];
  status.stringValue=change?@"Effect change drafted · Commit to apply":@"Send drafted · Commit to apply";
}
-(void)appendReturn:(NSDictionary*)binding{
  NSMutableArray *updated=[project[@"effects"] mutableCopy]?:[NSMutableArray array];
  [updated addObject:binding];project[@"effects"]=updated;
  dirty=YES;[self updateLive];
}
-(void)addReturn:(NSMenuItem*)item{
  NSDictionary *effect=item.representedObject;
  if(!effect){
    NSOpenPanel *picker=NSOpenPanel.openPanel;
    picker.allowedContentTypes=@[[UTType typeWithFilenameExtension:@"scsyndef"]];
    if([picker runModal]!=NSModalResponseOK)return;
    try{
      NSData *bytes=[NSData dataWithContentsOfURL:picker.URL];
      score::SynthDef def(bytes.bytes,bytes.length);
      NSString *name=@(def.name.c_str());
      if(!name.length||![name isEqual:name.lastPathComponent]||[NSBundle.mainBundle URLForResource:name withExtension:@"scsyndef"])
        throw std::runtime_error("Choose a unique effect name. Bundled names are reserved.");
      for(NSDictionary *asset in assetsFor(project))
        if([name isEqual:asset[@"synthDef"]]&&![asset[@"file"] isEqual:picker.URL.path])
          throw std::runtime_error("This SynthDef name already belongs to another file");
      NSAlert *bus=[NSAlert new];bus.messageText=[@"Import stereo effect · " stringByAppendingString:name];
      bus.informativeText=@"Choose the input and output bus controls. Only import compiled effects you trust.";
      NSView *form=[[NSView alloc]initWithFrame:NSMakeRect(0,0,320,72)];
      NSMutableArray *choices=[NSMutableArray array];
      for(int i=0;i<2;i++){
        NSPopUpButton *ports=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(88,39-i*34,226,28) pullsDown:NO];
        for(auto &p:def.controls)[ports addItemWithTitle:@(p.first.c_str())];
        [ports selectItemWithTitle:i?@"outBus":@"inBus"];
        NSTextField *label=[NSTextField labelWithString:i?@"Output":@"Input"];
        label.frame=NSMakeRect(0,39-i*34,84,24);
        [form addSubview:label];[form addSubview:ports];[choices addObject:ports];
      }
      bus.accessoryView=form;[bus addButtonWithTitle:@"Continue"];[bus addButtonWithTitle:@"Cancel"];
      if([bus runModal]!=NSAlertFirstButtonReturn)return;
      effect=importedReturn(def,picker.URL.path,[choices[0] titleOfSelectedItem],[choices[1] titleOfSelectedItem]);
    }catch(const std::exception &e){status.stringValue=@(e.what());return;}
  }
  NSAlert *dialog=[NSAlert new];dialog.messageText=@"Add effect return";
  dialog.informativeText=@"Name the return used by send and fx. Stock returns can be added during private playback.";
  NSTextField *alias=[NSTextField textFieldWithString:freeAlias(project[@"effects"],effect[@"id"])];
  alias.frame=NSMakeRect(0,0,300,26);dialog.accessoryView=alias;
  [dialog addButtonWithTitle:@"Add Return"];[dialog addButtonWithTitle:@"Cancel"];
  while([dialog runModal]==NSAlertFirstButtonReturn){
    NSString *key=alias.stringValue;
    if(!std::regex_match(key.UTF8String,std::regex("[A-Za-z_][A-Za-z_0-9]*"))||
       ![freeAlias(project[@"effects"],key) isEqual:key]){
      dialog.informativeText=@"Choose an unused identifier using letters, digits and underscores.";continue;
    }
    if(!item.representedObject){
      NSMutableDictionary *paths=[[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"] mutableCopy]?:[NSMutableDictionary dictionary];
      paths[effect[@"file"]]=effect[@"synthDef"];
      [NSUserDefaults.standardUserDefaults setObject:paths forKey:@"ImportedFiles"];
    }
    NSMutableDictionary *binding=[effect mutableCopy];binding[@"id"]=key;
    [self appendReturn:binding];
    status.stringValue=[NSString stringWithFormat:@"Added %@ · Effects → Insert Send in Cell Editor",key];
    return;
  }
}
-(void)selectGrid:(id)sender{
  [self selectArea:project[@"grid"]];
}
-(void)useTemplate:(NSMenuItem*)item{
  if(!input.editable)return;
  [window makeFirstResponder:input];
  if(![self hasDraft])[input selectAll:nil];
  [input insertText:item.representedObject replacementRange:input.selectedRange];
  status.stringValue=@"Template drafted · Commit to apply";
}
-(NSString*)askName:(NSString*)title suggestion:(NSString*)suggestion{
  NSAlert *alert=[NSAlert new];alert.messageText=title;
  NSTextField *field=[NSTextField textFieldWithString:suggestion];
  field.frame=NSMakeRect(0,0,300,24);alert.accessoryView=field;
  [alert addButtonWithTitle:@"Apply"];[alert addButtonWithTitle:@"Cancel"];
  while([alert runModal]==NSAlertFirstButtonReturn){
    if(std::regex_match(field.stringValue.UTF8String,std::regex("[A-Za-z_][A-Za-z_0-9]*")))return field.stringValue;
    alert.informativeText=@"Use a letter or underscore followed by letters, digits or underscores.";
  }
  return nil;
}
-(BOOL)defineArea:(NSString*)key name:(NSString*)name replacing:(BOOL)replace{
  NSMutableArray *areas=[project[key] mutableCopy]?:[NSMutableArray array];
  NSUInteger index=[[areas valueForKey:@"id"] indexOfObject:name];
  if(replace!=(index!=NSNotFound))return NO;
  for(NSString *other in @[@"regions",@"sequences"])
    if(![other isEqual:key]&&[[project[other] valueForKey:@"id"] containsObject:name])return NO;
  if([stockLibrary()[@"reserved"] containsObject:name])return NO;
  NSDictionary *area=@{@"id":name,@"x":@(std::min(col,anchorX)),@"y":@(std::min(row,anchorY)),
    @"width":@(1+abs(anchorX-col)),@"height":@(1+abs(anchorY-row))};
  [self rememberGrid];
  if(replace&&areas[index][@"clock"]){
    NSMutableDictionary *updated=[area mutableCopy];
    updated[@"clock"]=areas[index][@"clock"];area=updated;
  }
  if(replace)areas[index]=area;else [areas addObject:area];
  project[key]=areas;[self finishGridChange];return YES;
}
-(void)selectArea:(NSDictionary*)area{
  int x=[area[@"x"] intValue],y=[area[@"y"] intValue];
  [self selectX:x+[area[@"width"] intValue]-1 y:y+[area[@"height"] intValue]-1];
  anchorX=x;anchorY=y;[self revealX:x y:y];[self frame];
}
-(BOOL)copyArea:(NSDictionary*)source name:(NSString*)name{
  int x=[source[@"x"] intValue],y=[source[@"y"] intValue];
  int w=[source[@"width"] intValue],h=[source[@"height"] intValue];
  if(x<0||y<0||w<1||h<1||w>cols-x||h>rows-y||w>cols-col||h>rows-row||w*h>65536)return NO;
  if([stockLibrary()[@"reserved"] containsObject:name])return NO;
  for(NSString *group in @[@"sequences",@"regions"])
    if([[project[group] valueForKey:@"id"] containsObject:name])return NO;
  NSMutableArray *block=[NSMutableArray array];
  for(int i=0;i<h;i++){
    NSMutableArray *line=[NSMutableArray array];
    for(int j=0;j<w;j++)[line addObject:@""];
    [block addObject:line];
  }
  for(NSDictionary *cell in project[@"cells"]){
    int u=[cell[@"x"] intValue]-x,v=[cell[@"y"] intValue]-y;
    if(u>=0&&v>=0&&u<w&&v<h)block[v][u]=cell[@"source"];
  }
  NSDictionary *copy=@{@"id":name,@"x":@(col),@"y":@(row),@"width":@(w),@"height":@(h)};
  if(![self applyBlock:block active:YES])return NO;
  project[@"sequences"]=[project[@"sequences"] arrayByAddingObject:copy];
  [self refresh];[self frame];return YES;
}

-(void)setClock:(NSDictionary*)clock region:(NSInteger)index{
  NSMutableArray *areas=[project[@"regions"] mutableCopy];
  NSMutableDictionary *area=[areas[index] mutableCopy];
  if(clock){area[@"clock"]=clock;regionClock(area,tempo);}
  else [area removeObjectForKey:@"clock"];
  [self rememberGrid];areas[index]=area;project[@"regions"]=areas;
  [self finishGridChange];
}
-(void)editClock:(NSInteger)index{
  NSDictionary *area=project[@"regions"][index],*clock=area[@"clock"];
  NSAlert *panel=[NSAlert new];
  panel.messageText=[NSString stringWithFormat:@"Region tempo · %@",area[@"id"]];
  panel.informativeText=[NSString stringWithFormat:@"Master %.2f BPM. Leave start blank to follow it. A subdivision of 2 plays two local beats per beat. Optional ramps start at song beat zero.",tempo];
  NSView *form=[[NSView alloc]initWithFrame:NSMakeRect(0,0,360,128)];
  NSArray *labels=@[@"Start BPM",@"Subdivisions (1–64)",@"Target BPM (optional)",@"Ramp in master beats"];
  NSArray *keys=@[@"bpm",@"subdivisions",@"target",@"beats"];
  NSMutableArray<NSTextField*> *fields=[NSMutableArray array];
  for(int i=0;i<4;++i){
    int y=98-i*32;
    NSTextField *label=[NSTextField labelWithString:labels[i]];label.frame=NSMakeRect(0,y,189,24);
    NSTextField *f=[[NSTextField alloc]initWithFrame:NSMakeRect(192,y,157,25)];
    f.stringValue=[clock[keys[i]] description]?:(i==1?@"1":@"");
    [form addSubview:label];[form addSubview:f];[fields addObject:f];
  }
  panel.accessoryView=form;[panel addButtonWithTitle:@"Apply"];[panel addButtonWithTitle:@"Cancel"];[panel addButtonWithTitle:@"Remove Clock"];
  for(;;){
    NSInteger answer=[panel runModal];
    if(answer==NSAlertThirdButtonReturn){[self setClock:nil region:index];return;}
    if(answer!=NSAlertFirstButtonReturn)return;
    try{
      NSMutableDictionary *values=[NSMutableDictionary dictionary];
      for(int i=0;i<4;++i){
        NSString *v=[fields[i].stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        if(v.length)values[keys[i]]=@(score::Sequence::number(v.UTF8String));
      }
      if(!!values[@"target"]!=!!values[@"beats"]||(values[@"beats"]&&[values[@"beats"] doubleValue]<=0))throw std::runtime_error("Incomplete ramp");
      [self setClock:values region:index];return;
    }catch(const std::exception&){
      panel.informativeText=@"Use 1–999 BPM and whole subdivisions from 1 to 64. For a ramp, provide both a target and a positive duration.";
    }
  }
}
-(void)areaCommand:(NSMenuItem*)item{
  NSString *key=item.tag>=10?@"regions":@"sequences";
  int action=int(item.tag%10);
  if(!action){
    NSString *name=[self askName:item.title suggestion:freeAlias(project[key],item.tag?@"region1":@"sequence1")];
    if(name&&![self defineArea:key name:name replacing:NO])status.stringValue=@"Name in use or reserved";
    return;
  }
  NSArray *areas=project[key];if(!areas.count)return;
  NSAlert *alert=[NSAlert new];alert.messageText=item.title;
  NSPopUpButton *names=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,0,300,26) pullsDown:NO];
  [names addItemsWithTitles:[areas valueForKey:@"id"]];alert.accessoryView=names;
  [alert addButtonWithTitle:@"Apply"];[alert addButtonWithTitle:@"Cancel"];
  if([alert runModal]!=NSAlertFirstButtonReturn)return;
  NSDictionary *area=areas[names.indexOfSelectedItem];
  if(item.tag==13){[self editClock:names.indexOfSelectedItem];return;}
  if(action==4){
    NSString *name=[self askName:@"Copy sequence over destination cells" suggestion:freeAlias(project[key],area[@"id"])];
    if(name&&![self copyArea:area name:name])status.stringValue=@"Check the new name and the available space at the active cell";
  }else if(action==1)[self selectArea:area];
  else if(action==2)[self defineArea:key name:area[@"id"] replacing:YES];
  else if(action==3){
    NSInteger i=inspector.indexOfSelectedItem;if(i<0)return;
    [self rememberGrid];
    NSMutableArray *heads=[project[@"playheads"] mutableCopy];
    NSMutableDictionary *head=[heads[i] mutableCopy];
    head[@"sequence"]=area[@"id"];head[@"x"]=area[@"x"];head[@"y"]=area[@"y"];
    heads[i]=head;project[@"playheads"]=heads;
    [self reloadHeads:i];[self finishGridChange];
  }
}
-(BOOL)updateHead:(NSInteger)i x:(int)x y:(int)y direction:(NSString*)direction sequence:(NSString*)sequence instrument:(NSString*)instrument audible:(BOOL)audible{
  NSMutableArray *heads=[project[@"playheads"] mutableCopy];
  if(i<0||i>=heads.count||![@[@"right",@"left",@"up",@"down"] containsObject:direction]||
     ![[project[@"bindings"] valueForKey:@"id"] containsObject:instrument])return NO;
  for(NSDictionary *area in project[@"sequences"]){
    if(![area[@"id"] isEqual:sequence])continue;
    int dx=x-[area[@"x"] intValue],dy=y-[area[@"y"] intValue];
    if(dx<0||dy<0||dx>=[area[@"width"] intValue]||dy>=[area[@"height"] intValue])return NO;
    NSMutableDictionary *head=[heads[i] mutableCopy];
    [head addEntriesFromDictionary:@{@"x":@(x),@"y":@(y),@"direction":direction,
      @"sequence":sequence,@"instrument":instrument,@"audible":@(audible)}];
    [self rememberGrid];heads[i]=head;project[@"playheads"]=heads;
    [self reloadHeads:i];[self finishGridChange];return YES;
  }
  return NO;
}
-(void)editPlayhead:(id)sender{
  NSInteger i=inspector.indexOfSelectedItem;if(i<0)return;
  NSDictionary *head=project[@"playheads"][i];
  NSAlert *alert=[NSAlert new];
  alert.messageText=[NSString stringWithFormat:@"Edit playhead %@",head[@"id"]];
  alert.informativeText=@"Start coordinates use the full grid and must lie inside the selected sequence.";
  NSView *form=[[NSView alloc]initWithFrame:NSMakeRect(0,0,340,192)];
  NSMutableArray *fields=[NSMutableArray array];
  NSArray *labels=@[@"Start X",@"Start Y",@"Direction",@"Sequence",@"Instrument",@"Output"];
  NSArray *choices=@[@[@"right",@"left",@"up",@"down"],[project[@"sequences"] valueForKey:@"id"],
    [project[@"bindings"] valueForKey:@"id"],@[@"Audible",@"Silent"]];
  NSArray *values=@[head[@"x"]?:@0,head[@"y"]?:@0,head[@"direction"]?:@"right",head[@"sequence"]?:@"",
    head[@"instrument"]?:@"",[head[@"audible"] isEqual:@NO]?@"Silent":@"Audible"];
  for(int j=0;j<6;++j){
    int top=160-j*32;
    NSTextField *label=[NSTextField labelWithString:labels[j]];
    label.frame=NSMakeRect(0,top+3,100,20);[form addSubview:label];
    NSControl *field;
    if(j<2)field=[NSTextField textFieldWithString:[values[j] stringValue]];
    else{
      NSPopUpButton *popup=[[NSPopUpButton alloc]initWithFrame:NSZeroRect pullsDown:NO];
      [popup addItemsWithTitles:choices[j-2]];[popup selectItemWithTitle:values[j]];field=popup;
    }
    field.frame=NSMakeRect(104,top,230,26);field.accessibilityLabel=labels[j];
    [fields addObject:field];[form addSubview:field];
  }
  alert.accessoryView=form;[alert addButtonWithTitle:@"Apply"];[alert addButtonWithTitle:@"Cancel"];
  while([alert runModal]==NSAlertFirstButtonReturn){
    auto coordinate=[&](int index){
      NSString *v=[fields[index] stringValue];
      if(!v.length||v.length>4||[v rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location!=NSNotFound)return -1;
      return v.intValue;
    };
    if([self updateHead:i x:coordinate(0) y:coordinate(1) direction:[fields[2] titleOfSelectedItem]
        sequence:[fields[3] titleOfSelectedItem] instrument:[fields[4] titleOfSelectedItem]
        audible:[fields[5] indexOfSelectedItem]==0])return;
    alert.informativeText=@"Check the start coordinates, sequence and instrument.";
  }
}
-(void)manageHead:(NSMenuItem*)item{
  NSInteger i=inspector.indexOfSelectedItem;if(i<0)return;
  NSMutableArray *heads=[project[@"playheads"] mutableCopy];
  NSMutableDictionary *head=[heads[i] mutableCopy];
  if(item.tag==2){
    if(heads.count<=1||project[@"song"])return;
    [self rememberGrid];[heads removeObjectAtIndex:i];i=std::min(i,(NSInteger)heads.count-1);
  }else{
    [self rememberGrid];
    if(item.tag==1){
      int lane=0;NSArray *ids=[heads valueForKey:@"id"];while([ids containsObject:@(lane)])++lane;
      head[@"id"]=@(lane);i=heads.count;
    }else head[@"audible"]=@([head[@"audible"] isEqual:@NO]);
    heads[i]=head;
  }
  project[@"playheads"]=heads;[self reloadHeads:i];[self finishGridChange];
}
-(BOOL)changeDefault:(NSString*)key value:(NSString*)text{
  NSDictionary *binding=self.currentBinding,*rule=binding[@"controls"][key];
  if(!rule)return NO;
  NSMutableDictionary *defaults=[binding[@"defaults"] mutableCopy]?:[NSMutableDictionary dictionary];
  if(!text.length)[defaults removeObjectForKey:key];
  else try{
    auto number=[](id n){return score::Sequence::number([n description].UTF8String);};
    double v=number(text);
    if(!std::isfinite(v)||(rule[@"min"]&&v<number(rule[@"min"]))||(rule[@"max"]&&v>number(rule[@"max"])))return NO;
    defaults[key]=text;
  }catch(const std::exception&){return NO;}
  NSMutableArray *bank=[project[@"bindings"] mutableCopy];
  NSUInteger i=[bank indexOfObject:binding];if(i==NSNotFound)return NO;
  NSMutableDictionary *copy=[binding mutableCopy];copy[@"defaults"]=defaults;bank[i]=copy;
  [self rememberGrid];project[@"bindings"]=bank;dirty=YES;
  [self updateLive];[self refreshControls];[self frame];return YES;
}
-(void)editVoiceDefault:(id)sender{
  NSDictionary *binding=self.currentBinding;
  NSString *key=controlPicker.titleOfSelectedItem;
  if(!binding||!key)return;
  NSDictionary *spec=binding[@"controls"][key];
  NSAlert *alert=[NSAlert new];
  alert.messageText=[NSString stringWithFormat:@"%@ · %@ default",binding[@"id"],key];
  NSString *help=[NSString stringWithFormat:@"Applies to all parts using this instrument. Leave blank to use its SynthDef default. Range %@ to %@.",spec[@"min"]?:@"−∞",spec[@"max"]?:@"∞"];
  alert.informativeText=help;
  NSTextField *field=[NSTextField textFieldWithString:[binding[@"defaults"][key] description]?:@""];
  field.frame=NSMakeRect(0,0,260,24);alert.accessoryView=field;
  [alert addButtonWithTitle:@"Apply"];[alert addButtonWithTitle:@"Cancel"];
  while([alert runModal]==NSAlertFirstButtonReturn){
    if([self changeDefault:key value:field.stringValue])return;
    alert.informativeText=[@"Enter a number or fraction within the allowed range. " stringByAppendingString:help];
  }
}
-(BOOL)transformSelection:(NSString*)method{
  int w=abs(anchorX-col)+1,h=abs(anchorY-row)+1;
  if(w*h>65536)return NO;
  std::map<std::string,score::Area> areas;
  score::Patches locals; auto &selection=locals["selection"].emplace_back();
  for(NSArray *line in [self rectangle]){
    selection.emplace_back();
    for(NSString *cellText in line)selection.back().emplace_back(cellText.UTF8String);
  }
  std::map<std::pair<int,int>,std::string> source;
  score::GridHistory history;
  score::Random rng([project[@"seed"] unsignedIntValue]);
  const std::function<double(const std::string&)> evaluate=score::Sequence::number;
  int budget=200000;
  score::GridMaterial material{areas,locals,source,history,evaluate,rng,{0,0,w,h},{0,0,w,h},0,budget};
  try{
    std::string command=method.UTF8String;
    command.erase(std::remove_if(command.begin(),command.end(),[](unsigned char c){return std::isspace(c);}),command.end());
    auto patch=material.material("selection."+command);
    NSMutableArray *block=[NSMutableArray array];
    for(auto &line:patch){
      NSMutableArray *values=[NSMutableArray array];
      for(auto &code:line)[values addObject:@(code.c_str())];
      [block addObject:values];
    }
    return [self applyBlock:block];
  }catch(const std::exception&){return NO;}
}
-(void)transformDialog:(id)sender{
  NSAlert *dialog=[NSAlert new];dialog.messageText=@"Transform selection";
  dialog.informativeText=@"Write from the top left of the selection. A larger result overwrites neighbouring cells. Try repeat(x:2), mirror(axis:\\x) or randomise(target:\\columns,seed:7).";
  NSTextField *field=[NSTextField textFieldWithString:@"mirror(axis:\\x)"];
  field.frame=NSMakeRect(0,0,360,24);dialog.accessoryView=field;
  [dialog addButtonWithTitle:@"Apply"];[dialog addButtonWithTitle:@"Cancel"];
  while([dialog runModal]==NSAlertFirstButtonReturn){
    if([self transformSelection:field.stringValue])return;
    dialog.informativeText=@"Check the transform, selection size and space available in the grid.";
  }
}

-(NSMutableDictionary*)voiceLibrary{
  NSData *data=[NSUserDefaults.standardUserDefaults dataForKey:@"NativeVoiceLibrary"];
  id entries=data?[NSJSONSerialization JSONObjectWithData:data options:NSJSONReadingMutableContainers error:nil]:nil;
  return [entries isKindOfClass:NSMutableDictionary.class]?entries:[NSMutableDictionary dictionary];
}
-(BOOL)writeLibrary:(NSDictionary*)entries{
  NSError *err=nil;
  NSData *data=[NSJSONSerialization dataWithJSONObject:entries options:0 error:&err];
  if(!data){status.stringValue=err.localizedDescription;return NO;}
  [NSUserDefaults.standardUserDefaults setObject:data forKey:@"NativeVoiceLibrary"];
  return YES;
}
-(BOOL)storeBinding:(NSDictionary*)binding as:(NSString*)name{
  if(!binding||!name.length||!std::regex_match(name.UTF8String,std::regex("[a-zA-Z_][a-zA-Z_0-9]*")))return NO;
  NSMutableDictionary *entries=[self voiceLibrary];
  if(entries[name])return NO;
  NSMutableDictionary *copy=[binding mutableCopy];copy[@"id"]=name;
  entries[name]=copy;return [self writeLibrary:entries];
}
-(void)saveLibraryVoice:(id)sender{
  NSDictionary *voice=self.currentBinding;if(!voice)return;
  NSString *name=[self askName:@"Save instrument with its current defaults" suggestion:freeAlias([self voiceLibrary].allValues,voice[@"id"])];
  if(name)status.stringValue=[self storeBinding:voice as:name]?@"Saved · available in Browse and Audition":@"Choose an unused instrument identifier";
}
-(void)manageLibrary:(id)sender{
  for(;;){
    NSMutableDictionary *entries=[self voiceLibrary];
    if(!entries.count){status.stringValue=@"Save or import an instrument to start your library";return;}
    NSAlert *alert=[NSAlert new];alert.messageText=@"Instrument library";
    alert.informativeText=@"Changes here leave existing scores and SynthDef files intact.";
    NSPopUpButton *picker=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,0,340,28) pullsDown:NO];
    [picker addItemsWithTitles:[entries.allKeys sortedArrayUsingSelector:@selector(compare:)]];
    alert.accessoryView=picker;
    for(NSString *title in @[@"Done",@"Rename…",@"Remove…"])[alert addButtonWithTitle:title];
    NSInteger action=[alert runModal];
    if(action==NSAlertFirstButtonReturn)return;
    NSString *old=picker.titleOfSelectedItem;
    if(action==NSAlertSecondButtonReturn){
      NSString *name=[self askName:@"Rename library instrument" suggestion:old];
      if(!name||[name isEqual:old])continue;
      if(entries[name]||!std::regex_match(name.UTF8String,std::regex("[a-zA-Z_][a-zA-Z_0-9]*"))){
        status.stringValue=@"Choose an unused instrument identifier";return;
      }
      entries[name]=entries[old];entries[name][@"id"]=name;
    }else if(action==NSAlertThirdButtonReturn){
      NSAlert *confirm=[NSAlert new];confirm.messageText=[NSString stringWithFormat:@"Remove %@ from the library?",old];
      [confirm addButtonWithTitle:@"Cancel"];[confirm addButtonWithTitle:@"Remove"];
      if([confirm runModal]!=NSAlertSecondButtonReturn)continue;
    }else return;
    [entries removeObjectForKey:old];if(![self writeLibrary:entries])return;
  }
}
-(void)manageVoice:(NSMenuItem*)item{
  NSDictionary *binding=self.currentBinding;if(!binding)return;
  NSString *name=[self askName:@"Duplicate and assign instrument" suggestion:freeAlias(project[@"bindings"],binding[@"id"])];
  if(!name)return;
  if(![freeAlias(project[@"bindings"],name) isEqual:name]){status.stringValue=@"Instrument name already in use";return;}
  NSMutableDictionary *copy=[binding mutableCopy];copy[@"id"]=name;
  [self assignVoice:copy];
}
-(void)assignVoice:(NSDictionary*)binding{
  [self assignVoice:binding atIndex:inspector.indexOfSelectedItem];
}
-(void)assignVoice:(NSDictionary*)binding atIndex:(NSInteger)i{
  if(i<0||i>=[project[@"playheads"] count])return;
  NSInteger savedChoice=choice,savedPart=part;
  [self rememberGrid];
  NSMutableArray *bank=[project[@"bindings"] mutableCopy];
  if(![bank containsObject:binding])[bank addObject:[binding mutableCopy]];
  project[@"bindings"]=bank;
  NSMutableArray *heads=[project[@"playheads"] mutableCopy];
  NSMutableDictionary *head=[heads[i] mutableCopy];head[@"instrument"]=binding[@"id"];
  heads[i]=head;project[@"playheads"]=heads;
  dirty=YES;[self updateLive];[self refreshControls];[self refresh];
  if(tabs.selectedSegment==1){choice=savedChoice;part=savedPart;}
  [self frame];
}

// Check a detached score before touching live playback or the undo stack.
-(NSString*)checkBrowserVoice:(NSDictionary*)binding target:(NSInteger)target{
  if(target<0||target>=[project[@"playheads"] count])return @"Select a playhead first.";
  App *job=[self renderSnapshot];
  job->project=[job->project mutableCopy];
  NSMutableArray *bank=[job->project[@"bindings"] mutableCopy];
  if(![bank containsObject:binding]){
    if([[bank valueForKey:@"id"] containsObject:binding[@"id"]])return @"Instrument name already in use.";
    [bank addObject:binding];job->project[@"bindings"]=bank;
  }
  NSMutableArray *heads=[job->project[@"playheads"] mutableCopy];
  NSMutableDictionary *head=[heads[target] mutableCopy];
  head[@"instrument"]=binding[@"id"];heads[target]=head;
  job->project[@"playheads"]=heads;
  job->traceOnly=YES;job->previewBeats=64;
  try{
    if(![job render])return @"Could not evaluate the score with this instrument.";
  }catch(const std::exception &e){return @(e.what());}
  return nil;
}
-(BOOL)addBrowserVoice:(NSDictionary*)binding{
  if([[project[@"bindings"] valueForKey:@"id"] containsObject:binding[@"id"]])return NO;
  [self rememberGrid];
  project[@"bindings"]=[project[@"bindings"] arrayByAddingObject:[binding mutableCopy]];
  dirty=YES;
  status.stringValue=[NSString stringWithFormat:@"Added %@ · playheads unchanged",binding[@"id"]];
  return YES;
}

-(NSInteger)auditionIndex{
  NSArray *heads=project[@"playheads"];
  if(tabs.selectedSegment==1&&part>=0){
    for(NSInteger i=0;i<heads.count;i++)
      if([heads[i][@"id"] integerValue]==part)return i;
    return -1;
  }
  NSInteger index=inspector.indexOfSelectedItem;
  return index>=0&&index<heads.count?index:-1;
}
-(score::Clip)barForAudition{
  NSInteger i=[self auditionIndex];
  if(i<0)throw std::runtime_error("Select a playhead");
  int lane=[project[@"playheads"][i][@"id"] intValue];
  double length=[project[@"song"][@"beatsPerBar"] doubleValue];if(length<=0)length=4;
  double recent=heardUntil-length;
  if(recent>=heardFrom&&std::any_of(heard.begin(),heard.end(),[&](const auto &e){
    return e.x>=0&&e.lane==lane&&e.beat>=recent-1e-9&&e.beat<heardUntil-1e-9;
  }))return score::Clip::capture(heard,lane,recent,heardUntil,length);
  double anchor=0;
  if(tabs.selectedSegment==1&&choice>=0&&choice<sections.count)
    anchor=[sections[choice][0] doubleValue];
  // Replay the prefix for stateful commands, preserving the actual section
  // lengths. Extend only when this lane has no notes in the current window.
  NSDictionary *song=project[@"song"];
  double limit=song?0:64;
  for(NSDictionary *section in song[@"timeline"])limit+=songedit::duration(section[@"beats"]);
  if(!std::isfinite(limit)||!(length>0))throw std::runtime_error("Invalid preview duration");
  for(double lookahead=length;anchor<limit;lookahead*=2){
    @autoreleasepool{
      App *job=[self renderSnapshot];job->traceOnly=YES;
      job->auditionEnd=std::min(anchor+lookahead,limit);
      if(![job render])throw std::runtime_error("Cannot evaluate playhead");
      for(auto &e:job->events)if(e.x>=0&&e.lane==lane&&e.beat>=anchor-1e-9&&e.beat<job->auditionEnd-1e-9){
        double start=anchor+floor((e.beat-anchor+1e-9)/length)*length;
        double end=std::min(start+length,limit);
        return score::Clip::capture(job->events,lane,start,end,end-start);
      }
      if(job->auditionEnd>=limit)break;
    }
  }
  throw std::runtime_error("No sounding notes in preview range");
}
-(NSArray*)previewCells:(NSDictionary*)binding primary:(NSString*)primary explicitVoice:(BOOL)explicitVoice{
  NSString *mode=binding[@"pitch"][@"mode"],*synth=binding[@"synthDef"];
  NSString *family=nil,*stockID=nil;
  for(NSString *group in stockLibrary()[@"banks"]){
    NSDictionary *bank=stockLibrary()[@"banks"][group];
    for(NSString *identifier in bank)if([bank[identifier][@"synthDef"] isEqual:synth]){
      family=group;stockID=identifier;break;
    }
  }
  NSArray *notes=@[@0,@2,@4,@7],*steps=@[@"1/2",@"1/2",@"1",@"2"],*holds=@[@"1/3",@"1/3",@"2/3",@"3/2"];
  NSArray *extras=nil;
  int count=4;
  if([mode isEqual:@"midi"]){
    int root=[family isEqual:@"Galdr"]||[family isEqual:@"GutterSynth"]?60:
      [synth isEqual:@"boustroHotrod309"]?55:[synth isEqual:@"snareOto309"]?50:[synth isEqual:@"sosTom"]?48:36;
    notes=@[@(root),@(root+7),@(root+3),@(root+12)];
  }else if([mode isEqual:@"frequency"])notes=@[@220,@330,@275,@440];
  else if([mode isEqual:@"ratio"])notes=@[@1,@"3/2",@"5/4",@2];
  auto nativeDefault=[&](NSString *port){
    NSString *path=[NSBundle.mainBundle pathForResource:synth ofType:@"scsyndef"]?:binding[@"file"];
    NSData *bytes=[NSData dataWithContentsOfFile:path];score::SynthDef def(bytes.bytes,bytes.length);
    return def.controls.at(port.UTF8String).value;
  };
  if([mode isEqual:@"raw"]||[mode isEqual:@"variant"])
    notes=@[[NSString stringWithFormat:@"%.7g",nativeDefault(binding[@"pitch"][@"control"])]];
  if([family isEqual:@"Galdr"]){
    if([synth isEqual:@"galdrCourtOfIcicles"]){
      notes=@[@60,@63,@67,@72,@75,@79];count=16;steps=@[@"1/4"];holds=@[@"11/80"];
    }else if([synth isEqual:@"galdrBlastFurnace"]){
      notes=@[@48,@67,@51,@72,@55,@63,@79,@60,@75];count=32;steps=@[@"1/8"];holds=@[@"9/80"];
    }else if([synth isEqual:@"galdrDoomProcession"]){
      notes=@[@36,@43,@39,@46];steps=@[@1];holds=@[@"19/20"];
    }else if(nativeDefault(@"attack")>=.4){
      notes=@[@"[48,55,63]"];count=1;steps=@[@4];holds=@[@"7/2"];
    }else if([synth isEqual:@"galdrTundraBass"]||[synth isEqual:@"galdrBlackenedBass"])notes=@[@36,@43,@39,@48];
  }else if([synth isEqual:@"gutterBody"]&&binding[@"controls"][@"hardness"]&&binding[@"controls"][@"contact"]&&binding[@"controls"][@"focus"])
    extras=@[@",hardness:0.25",@",hardness:0.8",@",contact:1,hardness:0.35",@",contact:0.58,focus:0.72"];
  else if([family isEqual:@"Acid"]){
    if([binding[@"policy"] isEqual:@"persistent"]&&binding[@"controls"][@"hit"]&&binding[@"controls"][@"slide"]&&binding[@"controls"][@"accent"])
      extras=@[@",hit:1,accent:1",@",hit:0,slide:0.11",@",hit:1,slide:0",@",hit:1,accent:1"];
    else if([@[@"hat",@"snare309",@"clap309"] containsObject:stockID]&&binding[@"controls"][@"amp"])
      extras=@[@"",@"",@",hits:3,amp:[0.14,0.07,0.1]",@""];
  }
  primary=[primary stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
  if(primary.length){
    if(!std::regex_match(primary.UTF8String,std::regex(R"(-?([0-9]+(\.[0-9]+)?|[0-9]+/[0-9]+))")))
      throw std::runtime_error("Enter a number or fraction such as 60 or 3/2.");
    score::Sequence::number(primary.UTF8String);
    count=1;notes=@[primary];steps=@[@4];holds=@[@2];extras=nil;
  }
  NSString *target=@"";
  if(explicitVoice){
    NSString *name=binding[@"id"];
    if(!std::regex_match(name.UTF8String,std::regex("[a-zA-Z_][a-zA-Z0-9_]*")))
      throw std::runtime_error("Choose an instrument with an identifier name.");
    target=[NSString stringWithFormat:@",instrument:\\%@",name];
  }
  NSMutableArray *cells=[NSMutableArray array];
  for(int i=0;i<count;i++){
    NSString *code=[NSString stringWithFormat:@"note(%@%@,step:%@,hold:%@%@)",notes[i%notes.count],target,steps[i%steps.count],holds[i%holds.count],extras?extras[i]:@""];
    [cells addObject:@{@"x":@(i),@"y":@0,@"source":code}];
  }
  return cells;
}
-(std::vector<score::Event>)instrumentPhrase:(NSDictionary*)binding primary:(NSString*)primary{
  NSArray *cells=[self previewCells:binding primary:primary explicitVoice:NO];
  return [self tracePreview:cells binding:binding];
}
-(std::vector<score::Event>)tracePreview:(NSArray*)cells binding:(NSDictionary*)binding{
  NSInteger count=cells.count;
  App *job=[App new];job->tempo=tempo;job->playBlock=playBlock;job->traceOnly=YES;job->previewBeats=4;
  job->project=[@{@"bindings":@[binding],@"cells":cells,@"grid":@{@"width":@(count),@"height":@1},
    @"playheads":@[@{@"id":@0,@"instrument":binding[@"id"],@"sequence":@"preview",@"x":@0,@"y":@0,@"direction":@"right"}]} mutableCopy];
  if(![job render])throw std::runtime_error("Could not prepare instrument phrase");
  return std::move(job->events);
}

-(BOOL)draftVoiceNote:(NSDictionary*)binding primary:(NSString*)primary opened:(NSDictionary*)openedFiles{
  NSArray *cells=[self previewCells:binding primary:primary explicitVoice:YES];
  NSMutableOrderedSet *choices=[NSMutableOrderedSet orderedSetWithArray:[cells valueForKey:@"source"]];
  BOOL install=![[project[@"bindings"] valueForKey:@"id"] containsObject:binding[@"id"]];
  NSAlert *dialog=[NSAlert new];dialog.messageText=@"Use instrument note in Grid";
  dialog.informativeText=install?@"Add this instrument to the project and draft a note in the selected cell.":@"Choose a note to draft in the selected cell.";
  NSPopUpButton *notePicker=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,0,540,28) pullsDown:NO];
  [notePicker addItemsWithTitles:choices.array];dialog.accessoryView=notePicker;
  [dialog addButtonWithTitle:install?@"Add and Draft":@"Draft"];[dialog addButtonWithTitle:@"Cancel"];
  if([dialog runModal]!=NSAlertFirstButtonReturn)return NO;
  if(install){acceptOpened(project,binding,openedFiles);[self addBrowserVoice:binding];}
  tabs.selectedSegment=0;[self change:nil];
  NSMenuItem *item=[NSMenuItem new];item.representedObject=notePicker.titleOfSelectedItem;
  [self useTemplate:item];return YES;
}

-(NSArray*)voiceMatches:(NSDictionary*)bank query:(NSString*)query{
  NSString *term=[query stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
  NSMutableArray *names=[NSMutableArray array];
  for(NSString *label in bank){
    NSDictionary *b=bank[label];
    NSString *family=@"";
    for(NSString *group in stockLibrary()[@"banks"]){
      NSDictionary *voices=stockLibrary()[@"banks"][group];
      if([voices[b[@"id"]] isEqual:b]||([label hasPrefix:@"Stock · "]&&voices[[label substringFromIndex:8]])){
        family=group;break;
      }
    }
    NSString *text=[NSString stringWithFormat:@"%@ %@ %@",family,label,b[@"synthDef"]];
    if(!term.length||[text localizedCaseInsensitiveContainsString:term])[names addObject:label];
  }
  return [names sortedArrayUsingSelector:@selector(localizedStandardCompare:)];
}
-(NSInteger)auditionQueue:(NSArray*)names bank:(NSDictionary*)bank picker:(NSPopUpButton*)picker silent:(BOOL)silent opened:(NSDictionary*)openedFiles{
  NSAlert *progress=[NSAlert new];progress.messageText=@"Audition all";
  NSTextField *label=[NSTextField labelWithString:@""];
  label.frame=NSMakeRect(0,0,360,26);progress.accessoryView=label;
  [progress addButtonWithTitle:@"Stop"].keyEquivalent=@"\033";
  [progress addButtonWithTitle:@"Next"];
  NSInteger finished=0;
  for(NSString *name in names)@autoreleasepool{
    [picker selectItemWithTitle:name];
    NSDictionary *b=bank[name];
    label.stringValue=[NSString stringWithFormat:@"%ld of %ld   ·   %@",(long)finished+1,(long)names.count,name];
    auto notes=[self instrumentPhrase:b primary:@""];
    auto plan=std::make_shared<score::Plan>();
    if(!renderSC(notes,tempo,@{@0:b},@{b[@"id"]:b},@[],4,playBlock,false,nullptr,plan.get(),nullptr,recording::Arena::count,false,openedFiles))
      throw std::runtime_error("Cannot prepare instrument phrase");
    plan->seal();
    score::Output route;route.silent=silent;
    LivePlayer *voicePlayer=[[LivePlayer alloc]initWithPlan:plan output:route];
    NSTimer *poll=[NSTimer timerWithTimeInterval:.05 repeats:YES block:^(NSTimer *timer){
      if(NSApp.modalWindow==progress.window&&voicePlayer->engine->done)
        [NSApp stopModalWithCode:NSAlertThirdButtonReturn];
    }];
    [NSRunLoop.mainRunLoop addTimer:poll forMode:NSModalPanelRunLoopMode];
    NSInteger action=[progress runModal];
    [poll invalidate];[voicePlayer stop];
    if(action==NSAlertFirstButtonReturn)return finished;
    if(voicePlayer->engine->done&&!voicePlayer->engine->error.empty())
      throw std::runtime_error(voicePlayer->engine->error);
    ++finished;
  }
  return finished;
}

-(void)requestPreviewMapping:(id)sender{
  [NSApp stopModalWithCode:4801];
}
-(NSDictionary*)remapPreview:(NSDictionary*)binding opened:(NSDictionary*)files taken:(NSArray*)taken{
  NSString *path=binding[@"file"];
  NSString *stock=[NSBundle.mainBundle pathForResource:binding[@"synthDef"] ofType:@"scsyndef"];
  NSData *data=stock?[NSData dataWithContentsOfFile:stock]:files[path];
  if(!data||(!stock&&![data isEqualToData:[NSData dataWithContentsOfFile:path]]))
    throw std::runtime_error("The selected file changed. Open it again.");
  score::SynthDef def(data.bytes,data.length);
  InstrumentForm form(binding,def,freeAlias(taken,binding[@"id"]));
  while([form.alert runModal]==NSAlertFirstButtonReturn){
    try{
      NSDictionary *candidate=form.binding(binding,def,path);
      if([[taken valueForKey:@"id"] containsObject:candidate[@"id"]])
        throw std::runtime_error("This binding name is already in use.");
      return candidate;
    }catch(const std::exception &e){form.alert.informativeText=@(e.what());}
  }
  return nil;
}
-(void)openAuditionFiles:(id)sender{
  if([self hasDraft]){status.stringValue=@"Commit or revert the draft first.";return;}
  NSOpenPanel *files=NSOpenPanel.openPanel;files.allowsMultipleSelection=YES;files.canChooseDirectories=NO;
  files.message=@"Choose trusted compiled SynthDefs to audition. Opening files leaves your project unchanged.";
  if([files runModal]==NSModalResponseOK)[self browseVoices:files.URLs];
}
-(void)browseVoices:(id)sender{
  if([self hasDraft]){status.stringValue=@"Commit or revert the draft first.";return;}
  NSMutableDictionary *bank=[NSMutableDictionary dictionary];
  for(NSArray *group in catalog)for(NSArray *example in group[1]){
    NSString *file=[example[1] lastPathComponent];
    NSData *data=[NSData dataWithContentsOfURL:[NSBundle.mainBundle URLForResource:file.stringByDeletingPathExtension withExtension:@"json"]];
    if(!data)continue;
    NSDictionary *doc=[NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    for(NSDictionary *b in doc[@"bindings"])bank[b[@"id"]]=b;
  }
  for(NSDictionary *binding in project[@"bindings"])bank[binding[@"id"]]=binding;
  NSDictionary *preset=[sender isKindOfClass:NSMenuItem.class]?[sender representedObject]:nil;
  NSInteger target=[self auditionIndex];
  NSDictionary *head=target<0?nil:project[@"playheads"][target];
  NSString *selection=head[@"instrument"];
  for(NSDictionary *family in [stockLibrary()[@"banks"] allValues])for(NSDictionary *b in family.allValues){
    NSString *label=b[@"id"];
    NSDictionary *existing=bank[label];
    if(existing&&![existing isEqual:b]){
      label=[@"Stock · " stringByAppendingString:label];
      if([[project[@"bindings"] valueForKey:@"id"] containsObject:b[@"id"]]){
        NSMutableDictionary *copy=[b mutableCopy];copy[@"id"]=freeAlias(project[@"bindings"],b[@"id"]);
        bank[label]=copy;
      }else bank[label]=b;
    }else bank[label]=b;
    if([preset isEqual:b])selection=label;
  }
  for(NSDictionary *saved in [self voiceLibrary].allValues){
    NSMutableDictionary *b=[saved mutableCopy];
    b[@"id"]=freeAlias(project[@"bindings"],saved[@"id"]);
    bank[[@"Library · " stringByAppendingString:saved[@"id"]]]=b;
  }
  NSMutableDictionary *openedFiles=[NSMutableDictionary dictionary];
  BOOL opened=[sender isKindOfClass:NSArray.class];
  if(opened){
    [bank removeAllObjects];selection=nil;
    NSMutableArray *errors=[NSMutableArray array];
    for(NSURL *url in sender)try{
      NSDictionary *b=openedVoice(url,[project[@"bindings"] arrayByAddingObjectsFromArray:bank.allValues],openedFiles);
      NSString *label=[NSString stringWithFormat:@"%@ · %@",b[@"id"],url.lastPathComponent];
      if(bank[label])label=[label stringByAppendingFormat:@" · %@",url.path];
      bank[label]=b;
    }catch(const std::exception &e){
      [errors addObject:[NSString stringWithFormat:@"%@ · %s",url.lastPathComponent,e.what()]];
    }
    if(errors.count){
      NSAlert *warning=[NSAlert new];warning.messageText=@"Could not open some SynthDefs";
      warning.informativeText=[errors componentsJoinedByString:@"\n"];[warning runModal];
    }
    if(!bank.count)return;
  }
  NSAlert *panel=[NSAlert new];panel.messageText=opened?@"Audition opened SynthDefs":@"Browse and audition";
  panel.informativeText=head?[NSString stringWithFormat:@"Playhead %@ · %@\nPreview the latest bar or the first sounding bar from the selected section.",head[@"id"],head[@"name"]?:selection]:@"Select a playhead to assign an instrument.";
  NSPopUpButton *picker=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,0,320,28) pullsDown:NO];
  [picker addItemsWithTitles:[bank.allKeys sortedArrayUsingSelector:@selector(compare:)]];
  if(selection)[picker selectItemWithTitle:selection];
  NSView *container=[[NSView alloc]initWithFrame:NSMakeRect(0,0,360,134)];
  picker.frame=NSMakeRect(0,68,360,28);
  NSPopUpButton *mode=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,0,320,28) pullsDown:NO];
  [mode addItemsWithTitles:@[@"Instrument phrase",@"Selected playhead · one bar",@"Captured phrase",@"Single note",@"Audition all matching voices"]];
  mode.frame=NSMakeRect(0,36,360,28);
  NSTextField *primary=[NSTextField textFieldWithString:@""];
  primary.frame=NSMakeRect(2,4,356,24);
  primary.placeholderString=@"Instrument phrase pitch · blank for example";
  primary.toolTip=@"Use the instrument’s pitch units. Fractions such as 3/2 are accepted.";
  NSSearchField *search=[[NSSearchField alloc]initWithFrame:NSMakeRect(2,102,356,26)];
  search.placeholderString=@"Filter by bank, instrument or SynthDef";
  NSButton *remap=nil;
  if(opened){
    remap=[NSButton buttonWithTitle:@"Edit Mapping…" target:self action:@selector(requestPreviewMapping:)];
    search.frame=NSMakeRect(2,102,215,26);remap.frame=NSMakeRect(218,100,142,30);
    [container addSubview:remap];
  }
  [container addSubview:search];
  [container addSubview:primary];[container addSubview:picker];[container addSubview:mode];panel.accessoryView=container;
  score::Clip barClip;
  [panel addButtonWithTitle:@"Audition"];[panel addButtonWithTitle:@"Done"];[panel addButtonWithTitle:@"Assign"].enabled=head!=nil;
  [panel addButtonWithTitle:@"Add to Project"];
  NSButton *draftNote=[panel addButtonWithTitle:@"Use Note…"];
  id observer=[NSNotificationCenter.defaultCenter addObserverForName:NSControlTextDidChangeNotification object:search queue:nil usingBlock:^(NSNotification *notification){
    NSString *prior=picker.titleOfSelectedItem;
    [picker removeAllItems];[picker addItemsWithTitles:[self voiceMatches:bank query:search.stringValue]];
    if(prior&&[picker itemWithTitle:prior])[picker selectItemWithTitle:prior];
    remap.enabled=picker.numberOfItems>0;
    for(NSButton *button in panel.buttons)if(button!=panel.buttons[1])
      button.enabled=picker.numberOfItems>0&&(button!=panel.buttons[2]||head!=nil);
  }];
  LivePlayer *preview=nil;
  while(true){
    NSInteger answer=[panel runModal];[preview stop];preview=nil;
    if(answer==NSAlertSecondButtonReturn)break;
    NSDictionary *b=bank[picker.titleOfSelectedItem];
    if(answer==4801&&opened&&b){
      try{
        NSString *old=picker.titleOfSelectedItem;
        NSMutableDictionary *others=[bank mutableCopy];[others removeObjectForKey:old];
        NSArray *taken=[project[@"bindings"] arrayByAddingObjectsFromArray:others.allValues];
        NSDictionary *updated=[self remapPreview:b opened:openedFiles taken:taken];
        if(updated){
          NSString *newName=[updated[@"id"] stringByAppendingString:[old substringFromIndex:[b[@"id"] length]]];
          [bank removeObjectForKey:old];bank[newName]=updated;
          search.stringValue=@"";primary.stringValue=@"";
          [picker removeAllItems];[picker addItemsWithTitles:[self voiceMatches:bank query:@""]];
          [picker selectItemWithTitle:newName];[mode selectItemAtIndex:0];
          panel.informativeText=@"Mapping updated for audition. The project is unchanged.";
        }
      }catch(const std::exception &e){panel.informativeText=@(e.what());}
      continue;
    }
    if(answer==NSAlertThirdButtonReturn+1){
      try{acceptOpened(project,b,openedFiles);}catch(const std::exception &e){panel.informativeText=@(e.what());continue;}
      if([self addBrowserVoice:b])break;
      panel.informativeText=@"This instrument is already in the project.";continue;
    }
    if(answer==NSAlertThirdButtonReturn){
      NSString *issue=[self checkBrowserVoice:b target:target];
      if(issue){
        panel.informativeText=[NSString stringWithFormat:@"Playhead %@ unchanged. %@\nChoose another instrument or add it without assigning.",head[@"id"],issue];
        continue;
      }
      try{acceptOpened(project,b,openedFiles);}catch(const std::exception &e){panel.informativeText=@(e.what());continue;}
      [self assignVoice:b atIndex:target];
      status.stringValue=[NSString stringWithFormat:@"Assigned %@ to playhead %@",b[@"id"],head[@"id"]];break;
    }
    try{
      std::shared_ptr<score::Plan> plan;
      if(answer==NSAlertFirstButtonReturn+[panel.buttons indexOfObject:draftNote]){
        if([self draftVoiceNote:b primary:primary.stringValue opened:openedFiles])break;
        continue;
      }
      if(mode.indexOfSelectedItem==4){
        NSArray *matchingNames=picker.itemTitles;
        NSInteger count=[self auditionQueue:matchingNames bank:bank picker:picker silent:NO opened:openedFiles];
        panel.informativeText=count==matchingNames.count?@"Finished auditioning matching voices.":@"Audition stopped.";
        continue;
      }
      if(mode.indexOfSelectedItem==3)plan=auditionPlan(b,playBlock,openedFiles);
      else if(mode.indexOfSelectedItem==0){
        auto notes=[self instrumentPhrase:b primary:primary.stringValue];
        plan=std::make_shared<score::Plan>();
        if(!renderSC(notes,tempo,@{@0:b},@{b[@"id"]:b},@[],4,playBlock,false,nullptr,plan.get(),nullptr,recording::Arena::count,false,openedFiles))
          throw std::runtime_error("Cannot prepare instrument phrase");
        plan->seal();
      }
      else{
        if(mode.indexOfSelectedItem==1&&barClip.notes.empty())barClip=[self barForAudition];
        auto &excerpt=mode.indexOfSelectedItem==1?barClip:clip;
        if(excerpt.notes.empty())throw std::runtime_error("Capture a phrase first");
        auto notes=revoiceBar(excerpt,project[@"bindings"],b,openedFiles);
        plan=std::make_shared<score::Plan>();
        if(!renderSC(notes,tempo,@{@0:b},@{b[@"id"]:b},@[],excerpt.beats(),playBlock,false,nullptr,plan.get(),nullptr,recording::Arena::count,false,openedFiles))
          throw std::runtime_error("Cannot prepare playhead audition");
        plan->seal();
      }
      preview=[[LivePlayer alloc]initWithPlan:plan output:score::Output{}];
      panel.informativeText=[NSString stringWithFormat:@"%@  ·  %@  ·  %@",b[@"id"],b[@"synthDef"],b[@"policy"]];
    }catch(const std::exception &e){panel.informativeText=@(e.what());}
  }
  [NSNotificationCenter.defaultCenter removeObserver:observer];
}

-(void)readRoutes{
  NSDictionary *saved=[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ExternalRoutes"];
  if(!saved)return;
  @try{
    try{
      score::Output config;
      config.host=[saved[@"host"] UTF8String]?:"";
      config.port=[saved[@"port"] intValue];
      for(auto &routeRow:config.routes){
        NSArray *values=saved[@(routeRow.key.c_str())];
        if(values.count!=3)return;
        routeRow.enabled=[values[0] boolValue];routeRow.address=[values[1] UTF8String]?:"";routeRow.args=[values[2] UTF8String]?:"";
      }
      config.validate();outputConfig=config;
    }catch(const std::exception&){}
  }@catch(NSException *exception){}
}
-(void)chooseServer:(id)sender{
  NSAlert *panel=[NSAlert new];panel.messageText=@"SuperCollider Server";
  panel.informativeText=@"Private launches a dedicated server. For shared playback enter a local scsynth UDP port. Use 48 kHz, stereo output and the same block size as Playback Block. Shared pause drains scheduled events first.";
  NSTextField *port=[NSTextField textFieldWithString:@(outputConfig.sharedPort?:57110).stringValue];
  port.frame=NSMakeRect(0,0,260,24);panel.accessoryView=port;
  for(NSString *title in @[@"Use Shared",@"Use Private",@"Cancel"])[panel addButtonWithTitle:title];
  auto result=[panel runModal];
  if(result!=NSAlertFirstButtonReturn&&result!=NSAlertSecondButtonReturn)return;
  int n=result==NSAlertFirstButtonReturn?port.intValue:0;
  if(result==NSAlertFirstButtonReturn&&(n<1024||n>65535||![@(n).stringValue isEqual:port.stringValue])){
    status.stringValue=@"Enter a local server port from 1024 to 65535";return;
  }
  [self stopPlayback];outputConfig.sharedPort=n;
  status.stringValue=n?[NSString stringWithFormat:@"Shared scsynth · localhost · %d",n]:@"Private scsynth";
}
-(void)configureOSC:(id)sender{
  NSAlert *panel=[NSAlert new];panel.messageText=@"External OSC output";
  panel.informativeText=@"Use space-separated fields. Add param:amp to a note route to send one control. Applying changes stops playback.";
  NSView *content=[[NSView alloc]initWithFrame:NSMakeRect(0,0,720,356)];
  auto check=[&](NSString *name,int x,int y,int w,bool state){
    auto box=[NSButton checkboxWithTitle:name target:nil action:nil];
    box.frame=NSMakeRect(x,y,w,24);box.state=state;[content addSubview:box];return box;
  };
  auto field=[&](const std::string &value,int x,int y,int w){
    auto f=[NSTextField textFieldWithString:@(value.c_str())];
    f.frame=NSMakeRect(x,y,w,24);[content addSubview:f];return f;
  };
  auto active=check(@"Send OSC",0,322,110,outputConfig.enabled);
  auto host=field(outputConfig.host,115,322,215);
  auto port=field(std::to_string(outputConfig.port),338,322,80);
  auto silent=check(@"Silent playback",435,322,225,outputConfig.silent);
  NSMutableArray *routeFields=[NSMutableArray array];
  for(auto &routeRow:outputConfig.routes){
    int y=278-34*(int)routeFields.count;
    auto on=check(@(routeRow.key.c_str()),0,y,105,routeRow.enabled);
    auto path=field(routeRow.address,115,y,190);
    auto args=field(routeRow.args,310,y,408);
    args.toolTip=[NSString stringWithFormat:@"Default fields  %@",@(score::defaults()[routeFields.count].args.c_str())];
    [routeFields addObject:@[on,path,args]];
  }
  panel.accessoryView=content;
  [panel addButtonWithTitle:@"Apply"];[panel addButtonWithTitle:@"Cancel"];[panel addButtonWithTitle:@"Restore Routes"];
  while(true){
    auto answer=[panel runModal];
    if(answer==NSAlertSecondButtonReturn)return;
    if(answer==NSAlertThirdButtonReturn){
      int i=0;
      for(auto &r:score::defaults()){
        NSArray *routeRow=routeFields[i++];
        [routeRow[0] setState:NSControlStateValueOn];[routeRow[1] setStringValue:@(r.address.c_str())];[routeRow[2] setStringValue:@(r.args.c_str())];
      }
      continue;
    }
    try{
      score::Output config;
      config.enabled=active.state;config.silent=silent.state;
      config.host=host.stringValue.UTF8String;
      std::string value=port.stringValue.UTF8String;
      if(!std::regex_match(value,std::regex("[0-9]{1,5}")))throw std::runtime_error("Invalid port");
      config.port=std::stoi(value);
      NSMutableDictionary *prefs=[@{@"host":host.stringValue,@"port":@(config.port)} mutableCopy];
      int i=0;
      for(auto &r:config.routes){
        NSArray *routeRow=routeFields[i++];
        r.enabled=[routeRow[0] state]==NSControlStateValueOn;
        r.address=[routeRow[1] stringValue].UTF8String;r.args=[routeRow[2] stringValue].UTF8String;
        prefs[@(r.key.c_str())]=@[@(r.enabled),[routeRow[1] stringValue],[routeRow[2] stringValue]];
      }
      config.validate();
      [self stopPlayback];config.sharedPort=outputConfig.sharedPort;outputConfig=config;
      [NSUserDefaults.standardUserDefaults setObject:prefs forKey:@"ExternalRoutes"];
      status.stringValue=config.enabled?@"External OSC enabled":@"External OSC off";[self frame];return;
    }catch(const std::exception &e){panel.informativeText=@(e.what());}
  }
}

-(void)toggleCount:(NSMenuItem*)sender{
  countIn=!countIn;sender.state=countIn;
}
-(void)setLength:(NSMenuItem*)item{
  previewBeats=(int)item.tag;
  for(NSMenuItem *option in item.menu.itemArray)option.state=(option==item);
  if(!project[@"song"]){[self stopPlayback];[self frame];}
}
-(void)setBlock:(NSMenuItem*)item{
  if([item.representedObject boolValue])printBlock=(int)item.tag;
  else {requestedBlock=(int)item.tag;snapshotBlock=0;[self stopPlayback];playBlock=playbackSize(project,requestedBlock);[self frame];}
  if(!checking)[NSUserDefaults.standardUserDefaults setInteger:item.tag forKey:([item.representedObject boolValue]?@"WavBlock":@"PlaybackBlock")];
  for(NSMenuItem *option in item.menu.itemArray)option.state=(option==item);
}
-(void)chooseExample:(NSMenuItem*)sender{
  if(![self allowLeave])return;
  [self loadExample:sender.representedObject];
}
-(void)loadExample:(NSArray*)example{
  NSString *file=[example[1] lastPathComponent];
  NSURL *url=[NSBundle.mainBundle URLForResource:file.stringByDeletingPathExtension withExtension:@"json"];
  if(!url){status.stringValue=@"Missing bundled example";return;}
  [self load:url];
  tabs.selectedSegment=[example[2] isEqual:@"arrangement"]?1:[example[2] isEqual:@"flows"]?2:0;
  [self change:nil];
}
-(void)load:(NSURL*)url{
  if(url.hasDirectoryPath)url=[url URLByAppendingPathComponent:@"project.json"];
  NSData *data=[NSData dataWithContentsOfURL:url];
  id obj=data?[NSJSONSerialization JSONObjectWithData:data options:NSJSONReadingMutableContainers error:nil]:nil;
  int64_t position=0;NSArray *versions=@[];int savedBlock=0;NSArray *pcm=nil;
  BOOL original=[obj isKindOfClass:NSDictionary.class]&&obj[@"snapshotVersion"];
  NSData *baseline=nil;
  if(original){
    try{
      legacy::require([obj[@"snapshotVersion"] isEqual:@1]&&[obj[@"state"] isKindOfClass:NSDictionary.class]&&
        [obj[@"project"] isKindOfClass:NSDictionary.class]);
      NSDictionary *state=obj[@"state"];obj=obj[@"project"];
      legacy::require([obj[@"grid"] isKindOfClass:NSDictionary.class]&&[obj[@"cells"] isKindOfClass:NSArray.class]);
      for(NSString *key in @[@"width",@"height"])legacy::require([obj[@"grid"][key] isKindOfClass:NSNumber.class]);
      auto cells=legacy::cells(state,[obj[@"grid"][@"width"] intValue],[obj[@"grid"][@"height"] intValue]);
      BOOL restart=[NSProcessInfo.processInfo.arguments containsObject:@"--legacy-grid"];
      if(!checking){
        NSAlert *alert=[NSAlert new];alert.messageText=@"Open original boustro snapshot";
        alert.informativeText=@"Open the saved evolved cells at beat zero, or reconstruct playback from the authored score and saved beat. Reconstruction cannot recover live edits, audio buffers or custom random state.";
        [alert addButtonWithTitle:@"Open Evolved Grid"];[alert addButtonWithTitle:@"Reconstruct Playback"];[alert addButtonWithTitle:@"Cancel"];
        auto answer=[alert runModal];if(answer==NSAlertThirdButtonReturn)return;
        restart=answer==NSAlertFirstButtonReturn;
      }
      if(restart){
        baseline=[NSJSONSerialization dataWithJSONObject:obj[@"cells"] options:0 error:nil];obj[@"cells"]=cells;
      }else{
        legacy::require([obj[@"tempo"] isKindOfClass:NSNumber.class]);
        double beat=score::Sequence::number(legacy::fraction(state[@"now"]).UTF8String);
        double at=beat*2880000./[obj[@"tempo"] doubleValue];
        legacy::require(at>=0&&at<48000.*86400.);
        // Original snapshots are written after draining all events due at now.
        position=llround(at)+1;
      }
    }catch(const std::exception &e){status.stringValue=@(e.what());return;}
  }
  BOOL snapshot=!original&&[obj isKindOfClass:NSDictionary.class]&&obj[@"nativeSnapshotVersion"];
  NSDictionary *envelope=snapshot?obj:nil;
  id snapshotData=envelope[@"dspState1"];
  int64_t origin=0;
  if(snapshot){
    id at=obj[@"frame"];
    if(![obj[@"nativeSnapshotVersion"] isEqual:@1]||![at isKindOfClass:NSNumber.class]||
       [at doubleValue]!=[at longLongValue]||[at longLongValue]<0||[at longLongValue]>48000LL*86400){
      status.stringValue=@"Invalid native snapshot";return;
    }
    if(id start=obj[@"serverStart"]){
      if(![start isKindOfClass:NSNumber.class]||[start doubleValue]!=[start longLongValue]||
         [start longLongValue]<0||[start longLongValue]>[at longLongValue])return;
      origin=[start longLongValue];
    }
    if(obj[@"playBlock"]){
      if(![@[@1,@8,@16,@32,@64,@128,@256] containsObject:obj[@"playBlock"]])return;
      savedBlock=[obj[@"playBlock"] intValue];
    }
    pcm=obj[@"stereoFloat32BE"];
    if(pcm&&(![pcm isKindOfClass:NSArray.class]||pcm.count>(outputConfig.sharedPort?16777216:recording::Arena::count)))return;
    for(id entry in pcm)if(![entry isKindOfClass:NSString.class])return;
    position=[at longLongValue];versions=obj[@"windows"]?:@[];
    if(![versions isKindOfClass:NSArray.class]||versions.count>4096)return;
    int64_t last=0,lastCut=0;
    if(![obj[@"project"] isKindOfClass:NSDictionary.class])return;
    BOOL finite=obj[@"project"][@"song"]!=nil;
    for(id item in versions){
      if(![item isKindOfClass:NSDictionary.class]||![item[@"cells"] isKindOfClass:NSArray.class]||!validWindowLayout(item))return;
      id limit=item[finite?@"untilFrame":@"until"];
      if(![limit isKindOfClass:NSNumber.class]||[limit doubleValue]!=[limit longLongValue]||
         [limit longLongValue]<last||[limit longLongValue]>48000LL*86400)return;
      if(!finite&&item[@"untilFrame"]){
        id cut=item[@"untilFrame"];
        if(![cut isKindOfClass:NSNumber.class]||[cut doubleValue]!=[cut longLongValue]||
           [cut longLongValue]<=lastCut||[cut longLongValue]>position)return;
        lastCut=[cut longLongValue];
      }else if([limit longLongValue]==last)return;
      last=[limit longLongValue];
      if(finite){
        if(last>position||![item[@"song"] isKindOfClass:NSDictionary.class]||
           ![item[@"song"][@"timeline"] isKindOfClass:NSArray.class])return;
      }else if(last%8)return;
      for(id cell in item[@"cells"])if(![cell isKindOfClass:NSDictionary.class]||
         ![cell[@"source"] isKindOfClass:NSString.class]||![cell[@"x"] isKindOfClass:NSNumber.class]||
         ![cell[@"y"] isKindOfClass:NSNumber.class])return;
    }
    obj=obj[@"project"];
  }
  if(![obj isKindOfClass:NSDictionary.class]||![obj[@"grid"] isKindOfClass:NSDictionary.class]||![obj[@"cells"] isKindOfClass:NSArray.class])return;
  if(![obj[@"grid"][@"width"] isKindOfClass:NSNumber.class]||![obj[@"grid"][@"height"] isKindOfClass:NSNumber.class])return;
  int w=[obj[@"grid"][@"width"] intValue],h=[obj[@"grid"][@"height"] intValue];
  if(w<1||w>4096||h<1||h>4096)return;
  for(id c in obj[@"cells"])if(![c isKindOfClass:NSDictionary.class]||![c[@"source"] isKindOfClass:NSString.class])return;
  if(![obj[@"bindings"] isKindOfClass:NSArray.class]||![obj[@"bindings"] count])return;
  if(!obj[@"sequences"])obj[@"sequences"]=@[@{@"id":@"main",@"x":@0,@"y":@0,@"width":@(w),@"height":@(h)}];
  if(![obj[@"sequences"] isKindOfClass:NSArray.class]||![obj[@"sequences"] count])return;
  if(!obj[@"playheads"]){
    id first=obj[@"bindings"][0],area=obj[@"sequences"][0];
    if(![first isKindOfClass:NSDictionary.class]||![area isKindOfClass:NSDictionary.class]||!first[@"id"]||!area[@"id"])return;
    obj[@"playheads"]=@[@{@"id":@0,@"x":@0,@"y":@0,@"direction":@"right",@"sequence":area[@"id"],@"instrument":first[@"id"]}];
  }
  if(![obj[@"playheads"] isKindOfClass:NSArray.class])return;
  if([url.lastPathComponent isEqual:@"project.json"]){
    try{if(!resolvePortable(obj,url.URLByDeletingLastPathComponent))return;}
    catch(const std::exception &e){status.stringValue=@(e.what());return;}
  }
  if(!obj[@"tempo"])obj[@"tempo"]=@120;
  heard.clear();heardUntil=heardFrom=0;clip={};originalClip={};phraseUndo.clear();phraseRedo.clear();
  undoGrid=[NSMutableArray array];redoGrid=[NSMutableArray array];
  for(auto &camera:cameras)camera=Camera{};
  showRoutes.hidden=NO;anchorX=anchorY=0;dirty=NO;currentView=0;enabled.hidden=YES;[self stopPlayback];tabs.selectedSegment=0;input.editable=YES;project=obj;cols=w;rows=h;tempo=[obj[@"tempo"] doubleValue];
  [inspector removeAllItems];
  for(NSDictionary *head in project[@"playheads"])
    [inspector addItemWithTitle:[NSString stringWithFormat:@"Playhead %@  ·  %@",head[@"id"],head[@"sequence"]?:head[@"instrument"]]];
  NSURL *parent=url.URLByDeletingLastPathComponent;
  portableRoot=([url.lastPathComponent isEqual:@"project.json"]&&[parent.pathExtension.lowercaseString isEqual:@"boustro"])?parent.URLByResolvingSymlinksInPath:nil;
  playBlock=playbackSize(project,requestedBlock);
  lastPlayed.reset();authoredGrid=baseline;serverStart=origin;resumeFrame=position;recordings=pcm;restoreAudio=snapshot&&position>0&&!outputConfig.sharedPort&&!outputConfig.silent;snapshotBlock=savedBlock;if(savedBlock)playBlock=savedBlock;savedWindows=versions;runWindows=nil;runInputs=nil;editedDuringRun=NO;
  wetHistory=nil;
  handoffPCM=nil;
  if(snapshot&&origin&&[envelope[@"handoffPCM"] isKindOfClass:NSArray.class]){
    if([envelope[@"handoffPCM"] count]>recording::Arena::count)return;
    handoffPCM=envelope[@"handoffPCM"];
  }
  if(snapshot&&origin&&[envelope[@"wetHistory"] isKindOfClass:NSDictionary.class])
    wetHistory=envelope[@"wetHistory"];
  unitArchive=snapshot&&[snapshotData isKindOfClass:NSDictionary.class]?snapshotData:nil;
  documentURL=(original||snapshot||[url.path hasPrefix:NSBundle.mainBundle.bundlePath]||[url.lastPathComponent isEqual:@"project.json"])?nil:url;
  window.title=[@"boustro Native · " stringByAppendingString:url.lastPathComponent];
  [self selectX:0 y:0];[self refreshControls];[self refresh];[self windowDidResize:[NSNotification notificationWithName:NSWindowDidResizeNotification object:window]];
  status.stringValue=baseline?@"Original snapshot · evolved cells ready at beat zero":(snapshot||original)?[NSString stringWithFormat:@"Snapshot ready at beat %.3f · Play to resume",position*tempo/2880000.]:@"Ready   ·   Real-time SuperCollider   ·   Save As writes JSON";
}
-(BOOL)hasDraft{
  return input.editable && (![draft isEqual:input.string] ||
    (currentView==1 && originalEnabled!=(enabled.state==NSControlStateValueOn)));
}
-(BOOL)allowLeave{
  if(checking||(!dirty && ![self hasDraft]))return YES;
  NSAlert *alert=[NSAlert new];
  alert.messageText=@"Discard unsaved edits?";
  alert.informativeText=@"Use Commit cell and Save to keep your edits.";
  [alert addButtonWithTitle:@"Cancel"];
  [alert addButtonWithTitle:@"Discard"];
  return [alert runModal]==NSAlertSecondButtonReturn;
}
-(BOOL)windowShouldClose:(NSWindow*)w{
  if(printing){status.stringValue=@"Finishing WAV export…";return NO;}
  return [self allowLeave];
}
-(NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication*)sender{
  if(printing)return NSTerminateCancel;
  return (!window.visible||[self allowLeave])?NSTerminateNow:NSTerminateCancel;
}
-(void)newScore:(id)sender{
  if(![self allowLeave])return;
  [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
  [project[@"cells"] removeAllObjects];
  cols=16;rows=8;tempo=120;
  project[@"grid"]=@{@"width":@(cols),@"height":@(rows)};
  project[@"sequences"]=@[@{@"id":@"main",@"x":@0,@"y":@0,@"width":@(cols),@"height":@(rows)}];
  project[@"playheads"]=@[@{@"id":@0,@"sequence":@"main",@"instrument":project[@"bindings"][0][@"id"],@"x":@0,@"y":@0,@"direction":@"right"}];
  project[@"tempo"]=@(tempo);window.title=@"boustro Native · Untitled";
  [inspector removeAllItems];[inspector addItemWithTitle:@"Playhead 0  ·  main"];
  [self refreshControls];[self selectX:0 y:0];[self refresh];[self windowDidResize:[NSNotification notificationWithName:NSWindowDidResizeNotification object:window]];dirty=NO;
}
-(void)editTempo:(id)sender{
  NSAlert *panel=[NSAlert new];panel.messageText=@"Tempo in BPM";
  panel.informativeText=@"Enter 30–300 BPM. Changing tempo stops playback.";
  NSTextField *field=[NSTextField textFieldWithString:@(tempo).stringValue];
  field.frame=NSMakeRect(0,0,230,24);panel.accessoryView=field;
  [panel addButtonWithTitle:@"Set Tempo"];[panel addButtonWithTitle:@"Cancel"];
  while([panel runModal]==NSAlertFirstButtonReturn){
    try{
      double bpm=score::Sequence::number(field.stringValue.UTF8String);
      if(bpm>=30&&bpm<=300){
        [self stopPlayback];tempo=bpm;project[@"tempo"]=@(bpm);dirty=YES;[self frame];return;
      }
    }catch(const std::exception&){}
    panel.informativeText=@"Choose a number from 30 to 300.";
  }
}
-(BOOL)applyWidth:(int)w height:(int)h{

  if(w<1||h<1||w>4096||h>4096)return NO;
  for(NSString *key in @[@"cells",@"playheads"])
    for(NSDictionary *point in project[key])
      if([point[@"x"] intValue]>=w||[point[@"y"] intValue]>=h)return NO;
  for(NSDictionary *area in project[@"regions"])
    if([area[@"x"] intValue]+[area[@"width"] intValue]>w||[area[@"y"] intValue]+[area[@"height"] intValue]>h)return NO;
  NSMutableArray *areas=[NSMutableArray array];
  for(NSDictionary *area in project[@"sequences"]){
    int x=[area[@"x"] intValue],y=[area[@"y"] intValue];
    int a=[area[@"width"] intValue],b=[area[@"height"] intValue];
    if(x==0&&y==0&&a==cols&&b==rows){
      NSMutableDictionary *full=[area mutableCopy];
      full[@"width"]=@(w);full[@"height"]=@(h);[areas addObject:full];
    }else{
      if(x+a>w||y+b>h)return NO;
      [areas addObject:area];
    }
  }
  if(cols==w&&rows==h)return YES;
  [self rememberGrid];
  NSMutableDictionary *newGrid=[project[@"grid"] mutableCopy];
  newGrid[@"width"]=@(w);newGrid[@"height"]=@(h);
  project[@"grid"]=newGrid;project[@"sequences"]=areas;
  cols=w;rows=h;anchorX=col=std::min(col,w-1);anchorY=row=std::min(row,h-1);
  cameras[0]=Camera{};[self finishGridChange];return YES;
}
-(void)resizeGrid:(id)sender{
  NSAlert *panel=[NSAlert new];panel.messageText=@"Grid size";
  panel.informativeText=player?@"The grid must still contain all cells, regions and playheads.":@"Columns × rows (1–4096). Full-grid sequences resize with the grid.";
  NSTextField *w=[NSTextField textFieldWithString:@(cols).stringValue],*h=[NSTextField textFieldWithString:@(rows).stringValue];
  NSStackView *box=[NSStackView stackViewWithViews:@[w,[NSTextField labelWithString:@"×"],h]];
  box.frame=NSMakeRect(0,0,240,26);box.distribution=NSStackViewDistributionFillEqually;
  panel.accessoryView=box;[panel addButtonWithTitle:@"Resize"];[panel addButtonWithTitle:@"Cancel"];
  while([panel runModal]==NSAlertFirstButtonReturn){
    if([w.stringValue isEqual:@(w.intValue).stringValue]&&[h.stringValue isEqual:@(h.intValue).stringValue]&&[self applyWidth:w.intValue height:h.intValue])return;
    panel.informativeText=@"Use whole numbers from 1 to 4096. Keep all cells, playheads and sequence regions inside the grid.";
  }
}
-(NSDictionary*)areaAtSelection{
  NSString *preferred=inspector.indexOfSelectedItem<0?nil:project[@"playheads"][inspector.indexOfSelectedItem][@"sequence"];
  NSDictionary *match=nil;
  for(NSDictionary *area in project[@"sequences"]){
    int x=[area[@"x"] intValue],y=[area[@"y"] intValue];
    if(col<x||row<y||col>=x+[area[@"width"] intValue]||row>=y+[area[@"height"] intValue])continue;
    if([preferred isEqual:area[@"id"]])return area;
    if(!match)match=area;
  }
  return match;
}
-(void)reloadHeads:(NSInteger)selection{
  [inspector removeAllItems];
  for(NSDictionary *head in project[@"playheads"])
    [inspector addItemWithTitle:[NSString stringWithFormat:@"Playhead %@  ·  %@",head[@"id"],head[@"sequence"]?:head[@"instrument"]]];
  if(selection>=0&&selection<inspector.numberOfItems)[inspector selectItemAtIndex:selection];
  [self refreshControls];
}
-(void)placeHead:(NSMenuItem*)item{
  if(![self validateMenuItem:item])return;
  NSInteger i=inspector.indexOfSelectedItem;
  NSMutableArray *heads=[project[@"playheads"] mutableCopy];
  NSMutableDictionary *head=[heads[i] mutableCopy];
  NSDictionary *area=[self areaAtSelection];
  [self rememberGrid];
  if(item.tag){
    int lane=0;
    NSSet *used=[NSSet setWithArray:[heads valueForKey:@"id"]];
    while([used containsObject:@(lane)])++lane;
    head=[@{@"id":@(lane),@"instrument":head[@"instrument"]} mutableCopy];
    i=heads.count;
  }
  head[@"x"]=@(col);head[@"y"]=@(row);head[@"sequence"]=area[@"id"];head[@"direction"]=item.representedObject;
  heads[i]=head;
  project[@"playheads"]=heads;
  [self reloadHeads:i];[self finishGridChange];
}
-(NSData*)gridState{
  return [NSJSONSerialization dataWithJSONObject:@[project[@"cells"],@(col),@(row),@(anchorX),@(anchorY),project[@"playheads"],@(inspector.indexOfSelectedItem),project[@"grid"],project[@"sequences"],project[@"regions"]?:@[],project[@"bindings"]] options:0 error:nil];
}
-(void)rememberGrid{
  [undoGrid addObject:[self gridState]];
  if(undoGrid.count>64)[undoGrid removeObjectAtIndex:0];
  [redoGrid removeAllObjects];
}
-(void)finishGridChange{
  int ax=anchorX,ay=anchorY;
  [self selectX:col y:row];anchorX=ax;anchorY=ay;
  dirty=YES;[self updateLive];[self refresh];[self frame];
}
-(void)restoreGrid:(BOOL)redo{
  NSMutableArray *source=redo?redoGrid:undoGrid;
  if(!source.count||currentView!=0||[self hasDraft])return;
  [(redo?undoGrid:redoGrid) addObject:[self gridState]];
  NSArray *saved=[NSJSONSerialization JSONObjectWithData:source.lastObject options:NSJSONReadingMutableContainers error:nil];
  [source removeLastObject];
  project[@"cells"]=saved[0];col=[saved[1] intValue];row=[saved[2] intValue];
  anchorX=[saved[3] intValue];anchorY=[saved[4] intValue];
  project[@"grid"]=saved[7];project[@"sequences"]=saved[8];project[@"regions"]=saved[9];project[@"bindings"]=saved[10];
  int w=[saved[7][@"width"] intValue],h=[saved[7][@"height"] intValue];
  if(w!=cols||h!=rows){cols=w;rows=h;cameras[0]=Camera{};}
  project[@"playheads"]=saved[5];[self reloadHeads:[saved[6] integerValue]];
  [self revealX:col y:row];[self finishGridChange];
}
-(NSArray*)rectangle{
  NSMutableDictionary *lookup=[NSMutableDictionary dictionary];
  for(NSDictionary *c in project[@"cells"])
    lookup[@([c[@"y"] intValue]*cols+[c[@"x"] intValue])]=c[@"source"];
  NSMutableArray *block=[NSMutableArray array];
  for(int y=std::min(row,anchorY);y<=std::max(row,anchorY);++y){
    NSMutableArray *line=[NSMutableArray array];
    for(int x=std::min(col,anchorX);x<=std::max(col,anchorX);++x)
      [line addObject:lookup[@(y*cols+x)]?:@""];
    [block addObject:line];
  }
  return block;
}
-(BOOL)applyBlock:(NSArray*)block{return [self applyBlock:block active:NO];}
-(BOOL)applyBlock:(NSArray*)block active:(BOOL)active{
  if(currentView!=0||[self hasDraft]||![block isKindOfClass:NSArray.class]||!block.count||![block[0] isKindOfClass:NSArray.class])return NO;
  int left=std::min(col,anchorX),top=std::min(row,anchorY);
  if(active){left=col;top=row;}
  NSUInteger height=block.count,width=[block[0] count];
  if(!width||height>rows-top||width>cols-left||width*height>65536)return NO;
  for(NSArray *line in block){
    if(![line isKindOfClass:NSArray.class]||line.count!=width)return NO;
    for(NSString *s in line)if(![s isKindOfClass:NSString.class]||s.length>65536)return NO;
  }
  [self rememberGrid];
  NSMutableArray *cells=[NSMutableArray array];
  for(NSDictionary *c in project[@"cells"]){
    int dx=[c[@"x"] intValue]-left,dy=[c[@"y"] intValue]-top;
    if(dx<0||dy<0||dx>=width||dy>=height)[cells addObject:c];
  }
  for(int y=0;y<height;++y)for(int x=0;x<width;++x){
    NSString *code=block[y][x];
    if(code.length)[cells addObject:[@{@"x":@(left+x),@"y":@(top+y),@"source":code} mutableCopy]];
  }
  project[@"cells"]=cells;anchorX=left;anchorY=top;col=left+(int)width-1;row=top+(int)height-1;
  [self finishGridChange];return YES;
}
-(void)gridEdit:(NSMenuItem*)item{
  if(currentView!=0||[self hasDraft])return;
  NSInteger op=item.tag;
  if(op<=1){[self restoreGrid:op==1];return;}
  if((1+abs(anchorX-col))*(1+abs(anchorY-row))>65536){status.stringValue=@"Select at most 65,536 cells.";return;}
  NSString *type=@"music.boustro.grid";
  if(op==4||op==8){
    NSPasteboard *board=NSPasteboard.generalPasteboard;
    NSArray *block=[board propertyListForType:type];
    if(!block){
      NSString *text=[board stringForType:NSPasteboardTypeString];
      if(!text.length||text.length>1048576)return;
      NSMutableArray *lines=[NSMutableArray array];
      for(NSString *line in [text componentsSeparatedByString:@"\n"])[lines addObject:[line componentsSeparatedByString:@"\t"]];
      block=lines;
    }
    if(![self applyBlock:block active:(op==8)])status.stringValue=@"Paste needs a rectangle that fits inside the grid.";
    return;
  }
  NSArray *block=[self rectangle];
  if(op==2||op==3){
    NSPasteboard *board=NSPasteboard.generalPasteboard;
    NSMutableArray *lines=[NSMutableArray array];
    for(NSArray *line in block)[lines addObject:[line componentsJoinedByString:@"\t"]];
    [board clearContents];[board setPropertyList:block forType:type];
    [board setString:[lines componentsJoinedByString:@"\n"] forType:NSPasteboardTypeString];
    if(op==2)return;
  }
  if(op==6){[self applyBlock:[block.reverseObjectEnumerator allObjects]];return;}
  NSMutableArray *output=[NSMutableArray array];
  for(NSArray *line in block){
    if(op==5)[output addObject:[line.reverseObjectEnumerator allObjects]];
    else{
      NSMutableArray *empty=[NSMutableArray array];
      for(NSUInteger i=0;i<line.count;++i)[empty addObject:@""];
      [output addObject:empty];
    }
  }
  [self applyBlock:output];
}

-(void)open:(id)sender{
  if(![self allowLeave])return;
  NSOpenPanel *panel=NSOpenPanel.openPanel;panel.canChooseDirectories=YES;
  if([panel runModal]==NSModalResponseOK){
    status.stringValue=@"Cannot read this project as a native score.";
    [self load:panel.URL];
  }
}
-(void)retainNotesUntil:(double)untilBeat{
  if(!(untilBeat>heardUntil))return;
  auto start=std::lower_bound(events.begin(),events.end(),heardUntil-1e-9,[](const auto &e,double b){return e.beat<b;});
  for(;start!=events.end()&&start->beat<untilBeat-1e-9;++start)if(start->x>=0)heard.push_back(*start);
  heardUntil=untilBeat;
  if(heard.size()>32768){
    auto keep=heard.end()-24576;
    heardFrom=keep->beat+1e-8;
    heard.erase(heard.begin(),keep);
  }
}
-(NSArray*)phraseInputs:(NSArray*)labels values:(NSArray*)values title:(NSString*)title{
  NSAlert *form=[NSAlert new];form.messageText=title;
  NSView *view=[[NSView alloc]initWithFrame:NSMakeRect(0,0,320,labels.count*32)];
  NSMutableArray *fields=[NSMutableArray array];
  for(int i=0;i<labels.count;i++){
    CGFloat y=32*(labels.count-1-i);
    NSTextField *label=[NSTextField labelWithString:labels[i]];
    label.frame=NSMakeRect(0,y,180,24);[view addSubview:label];
    NSTextField *field=[NSTextField textFieldWithString:[values[i] description]];
    field.frame=NSMakeRect(186,y,132,24);[view addSubview:field];[fields addObject:field];
  }
  form.accessoryView=view;[form addButtonWithTitle:@"Apply"];[form addButtonWithTitle:@"Cancel"];
  if([form runModal]!=NSAlertFirstButtonReturn)return nil;
  NSMutableArray *result=[NSMutableArray array];
  for(NSTextField *field in fields)[result addObject:@(score::Sequence::number(field.stringValue.UTF8String))];
  return result;
}
-(void)changeClip:(const score::Clip&)next{
  if(phraseUndo.size()>=16)phraseUndo.erase(phraseUndo.begin());
  phraseUndo.push_back(clip);phraseRedo.clear();clip=next;
}
-(NSData*)renderClip:(const score::Clip&)source plan:(score::Plan*)plan{
  NSMutableDictionary *bank=[NSMutableDictionary dictionary];
  for(NSDictionary *binding in project[@"bindings"])bank[binding[@"id"]]=binding;
  if(source.notes.empty())throw std::runtime_error("Empty capture");
  NSDictionary *first=bank[@(source.notes.front().instrument.c_str())];
  if(!first)throw std::runtime_error("Missing captured instrument");
  auto audio=renderSC(source.notes,tempo,@{@0:first},bank,@[],source.beats(),plan?playBlock:printBlock,!plan,nullptr,plan);
  if(!audio)throw std::runtime_error("Could not prepare phrase");
  if(plan)plan->seal();
  return audio;
}
-(NSDictionary*)clipDocument{
  if(clip.notes.empty())throw std::runtime_error("Capture some notes first");
  NSMutableArray *cells=[NSMutableArray array],*bindings=[NSMutableArray array];
  NSMutableSet *names=[NSMutableSet set];
  auto append=[&](NSString *code){
    if(cells.count>=4096)throw std::runtime_error("Choose a shorter phrase for a single-row project");
    [cells addObject:@{@"x":@(cells.count),@"y":@0,@"source":code}];
  };
  auto decimal=[](double v){
    NSString *text=[NSString stringWithFormat:@"%.12f",v];
    while([text hasSuffix:@"0"])text=[text substringToIndex:text.length-1];
    return [text hasSuffix:@"."]?[text substringToIndex:text.length-1]:text;
  };
  double at=0;
  for(auto &e:clip.notes){
    if(e.beat>at+1e-9)append([NSString stringWithFormat:@"wait(%@)",decimal(e.beat-at)]);
    at=e.beat;
    NSString *name=@(e.instrument.c_str());[names addObject:name];
    auto controls=e.controls;
    if(e.amp>=0)controls["amp"]=e.amp;
    NSMutableArray *params=[NSMutableArray array];
    for(auto &[key,value]:controls)
      [params addObject:[NSString stringWithFormat:@"%s:%@",key.c_str(),decimal(value)]];
    NSString *tail=params.count?[NSString stringWithFormat:@",params:(%@)",[params componentsJoinedByString:@","]]:@"";
    NSString *code=[NSString stringWithFormat:@"emit(%@,hold:%@,instrument:\\%@%@)",decimal(e.degree),decimal(e.hold),name,tail];
    if(e.transpose)code=[NSString stringWithFormat:@"transpose(%@,{%@})",decimal(e.transpose),code];
    append(code);
  }
  if(clip.beats()>at+1e-9)append([NSString stringWithFormat:@"wait(%@)",decimal(clip.beats()-at)]);
  append(@"stop()");
  for(NSDictionary *binding in project[@"bindings"])
    if([names containsObject:binding[@"id"]])[bindings addObject:binding];
  if(bindings.count!=names.count)throw std::runtime_error("A captured instrument is missing");
  return @{@"version":@1,@"tempo":@(tempo),@"grid":@{@"width":@(cells.count),@"height":@1},
    @"sequences":@[@{@"id":@"excerpt",@"x":@0,@"y":@0,@"width":@(cells.count),@"height":@1}],
    @"playheads":@[@{@"id":@0,@"x":@0,@"y":@0,@"direction":@"right",@"sequence":@"excerpt",
                      @"instrument":@(clip.notes.front().instrument.c_str())}],
    @"bindings":bindings,@"cells":cells};
}

-(void)phraseCommand:(NSMenuItem*)item{
  try{
    int action=int(item.tag);
    if(action==0){
      NSInteger i=inspector.indexOfSelectedItem;if(i<0)return;
      int lane=[project[@"playheads"][i][@"id"] intValue];
      double end=floor(heardUntil*4)/4;
      auto fields=[self phraseInputs:@[@"Start beat",@"End beat (exclusive)",@"Beats per column"]
        values:@[@(std::max(0.,end-4)),@(end),project[@"tick"]?:@"1/4"]
        title:[NSString stringWithFormat:@"Capture playhead %d · %.2f completed beats",lane,heardUntil]];
      if(!fields)return;
      double start=[fields[0] doubleValue],finish=[fields[1] doubleValue];
      if(start<heardFrom||finish>heardUntil+1e-9)throw std::runtime_error("Choose completed beats in the retained history");
      clip=score::Clip::capture(heard,lane,start,finish,[fields[2] doubleValue]);
      originalClip=clip;phraseUndo.clear();phraseRedo.clear();
    }else if(action==1){
      NSMutableString *text=[NSMutableString stringWithString:@"Beat       Degree    Hold      Shift    Instrument\n"];
      for(auto &e:clip.notes)[text appendFormat:@"%-10.5g %-9.5g %-9.5g %-8.5g %s\n",e.beat,e.degree,e.hold,e.transpose,e.instrument.c_str()];
      NSAlert *dialog=[NSAlert new];dialog.messageText=@"Captured notes";
      NSScrollView *view=[[NSScrollView alloc]initWithFrame:NSMakeRect(0,0,550,290)];
      NSTextView *list=[[NSTextView alloc]initWithFrame:view.bounds];
      list.font=[NSFont monospacedSystemFontOfSize:12 weight:NSFontWeightRegular];list.editable=NO;
      list.string=text;view.documentView=list;view.hasVerticalScroller=YES;
      dialog.accessoryView=view;[dialog runModal];return;
    }else if(action==2){
      auto fields=[self phraseInputs:@[@"First column (from 0)",@"End column (exclusive)",@"Reverse (0 or 1)",@"Copies"]
        values:@[@0,@(clip.width),@0,@1] title:@"Edit captured phrase"];
      if(!fields)return;
      auto integer=[&](int i,int max){return score::Harmony::integer([fields[i] doubleValue],0,max);};
      [self changeClip:clip.edit(integer(0,clip.width),integer(1,clip.width),integer(2,1),integer(3,128))];
    }else if(action==3||action==4){
      auto &from=action==3?phraseUndo:phraseRedo;
      auto &to=action==3?phraseRedo:phraseUndo;
      if(from.empty())return;
      to.push_back(std::move(clip));clip=std::move(from.back());from.pop_back();
    }else if(action==5)[self changeClip:originalClip];
    else if(action==6||action==7){
      [self stopPlayback];
      auto plan=std::make_shared<score::Plan>();
      auto selected=action==7?clip.edit(0,clip.width,true,1):clip;
      [self renderClip:selected plan:plan.get()];
      clipPreview=[[LivePlayer alloc]initWithPlan:plan output:score::Output{}];
      status.stringValue=@"Auditioning captured notes";return;
    }else if(action==9){
      NSSavePanel *panel=NSSavePanel.savePanel;panel.nameFieldStringValue=@"Phrase.boustro";
      if([panel runModal]!=NSModalResponseOK)return;
      NSURL *url=panel.URL;
      if(![url.pathExtension.lowercaseString isEqual:@"boustro"])url=[url URLByAppendingPathExtension:@"boustro"];
      savePortable([self clipDocument],url);status.stringValue=@"Captured phrase saved as a project";return;
    }else if(action==8){
      NSSavePanel *panel=NSSavePanel.savePanel;panel.nameFieldStringValue=@"Phrase.wav";
      if([panel runModal]!=NSModalResponseOK)return;
      NSURL *url=panel.URL;
      App *job=[self renderSnapshot];job->clip=clip;printing=YES;
      status.stringValue=@"Rendering captured notes…";
      dispatch_async(queue,^{
        NSString *message=@"Phrase WAV exported";
        try{
          NSData *data=[job renderClip:job->clip plan:nullptr];
          NSError *error=nil;
          if(![data writeToURL:url options:NSDataWritingAtomic error:&error])message=error.localizedDescription;
        }catch(const std::exception &e){message=@(e.what());}
        dispatch_async(dispatch_get_main_queue(),^{self->printing=NO;self->status.stringValue=message;});
      });return;
    }
    status.stringValue=[NSString stringWithFormat:@"Captured phrase · %zu notes · %.3g beats",clip.notes.size(),clip.beats()];
  }catch(const std::exception &e){status.stringValue=@(e.what());}
}

-(void)restartEvolved:(id)sender{
  if([self hasDraft]||waitingRevision||cancel)return;
  auto plan=player?std::atomic_load(&player->engine->active):lastPlayed;
  double beat=player?player.currentTime*tempo/60.:lastPlayedBeat;
  if(!plan||!plan->evolution.has_value()){status.stringValue=@"Play the score before restarting on its current grid";return;}
  try{
    auto &state=std::any_cast<const score::World&>(plan->evolution);
    auto cells=evolvedGrid(project[@"cells"],state,beat);
    if(!authoredGrid)authoredGrid=[NSJSONSerialization dataWithJSONObject:project[@"cells"] options:0 error:nil];
    [self clearSnapshot:nil];[self rememberGrid];project[@"cells"]=cells;
    lastPlayed.reset();[self finishGridChange];status.stringValue=@"Current grid ready · Undo or Restore Authored Grid to go back";
  }catch(const std::exception &e){status.stringValue=@(e.what());}
}
-(void)restoreAuthored:(id)sender{
  if(!authoredGrid||[self hasDraft])return;
  NSArray *cells=[NSJSONSerialization JSONObjectWithData:authoredGrid options:NSJSONReadingMutableContainers error:nil];
  for(NSDictionary *cell in cells)if([cell[@"x"] intValue]>=cols||[cell[@"y"] intValue]>=rows){
    status.stringValue=@"Resize the grid to fit the authored cells first";return;
  }
  [self clearSnapshot:nil];[self rememberGrid];project[@"cells"]=cells;
  authoredGrid=nil;lastPlayed.reset();[self finishGridChange];status.stringValue=@"Authored grid restored";
}
-(void)stopPlayback{
  lostTransport.reset();
  if(player&&player->engine->ready){
    lastPlayed=std::atomic_load(&player->engine->active);
    lastPlayedBeat=player.currentTime*tempo/60.;
  }
  if(cancel)cancel->store(true);
  cancel.reset();
  [clipPreview stop];clipPreview=nil;
  performanceSong=nil;sceneOffset=0;queuedFrame=0;
  BOOL ended=player!=nil;[player stop];player=nil;if(ended&&currentView==2)[self previewRoutes];pendingEdit=nil;waitingRevision=0;++editSerial;
  status.stringValue=@"Stopped";
}
-(App*)renderSnapshot{
  App *job=[App new];
  NSData *json=[NSJSONSerialization dataWithJSONObject:project options:0 error:nil];
  job->project=[NSJSONSerialization JSONObjectWithData:json options:0 error:nil];
  if(stageHeads){
    job->project=[job->project mutableCopy];job->project[@"playheads"]=[stageHeads copy];job->countIn=NO;
  }
  job->documentURL=documentURL;job->portableRoot=portableRoot;
  job->stageClock=stageClock||stageHeads!=nil;
  job->sharedSlots=sharedSlots;job->tempo=tempo;job->cols=cols;job->rows=rows;job->savedWindows=savedWindows;
  job->recordings=recordings;job->warmUntil=warmUntil;job->outputConfig=outputConfig;job->countIn=stageHeads?NO:countIn;job->previewBeats=previewBeats;job->playBlock=playBlock;job->printBlock=printBlock;
  return job;
}
-(void)prepareAudio:(NSURL*)destination{
  [self prepareAudio:destination recovering:NO];
}
-(void)prepareAudio:(NSURL*)destination recovering:(BOOL)recovering{
  if(!recovering&&[self hasDraft]){status.stringValue=@"Commit the draft first.";return;}
  BOOL master=destination!=nil;
  int64_t seek=master?0:resumeFrame;
  int64_t origin=seek?serverStart:0;
  NSDictionary *wet=origin&&!recovering?wetHistory:nil;
  NSArray *initialBank=origin?handoffPCM:nil;
  if(master?printing:bool(cancel))return;
  if(!master){
    [clipPreview stop];clipPreview=nil;
    // Freeze the block size for this transport, including future rolling windows.
    playBlock=snapshotBlock?:playbackSize(project,requestedBlock);
  }
  App *job=[self renderSnapshot];
  // The editor can hold an unfinished draft. Recover only the immutable
  // score accepted by the scheduler and leave the editor untouched.
  auto sharedRecovery=recovering&&outputConfig.sharedPort&&lostTransport;
  auto sharedBank=sharedRecovery?lostTransport->sharedSaved:nullptr;
  if(recovering)job->project=[committedScore mutableCopy];
  if(!seek||outputConfig.silent)job->recordings=nil;
  if(seek&&restoreAudio&&(!outputConfig.sharedPort||!recovering)&&!outputConfig.silent){
    job->warmUntil=seek;job->countIn=NO;
    // Rolling banks are reused every 16 beats. For longer prerolls the
    // archived bank cannot stand in for the earlier contents of the same ID.
    if(!project[@"song"]&&seek*tempo/2880000.>=16)job->recordings=nil;
    // Render through post-cut record commands normally. The initial bank is
    // uploaded separately after compilation, unlike a snapshot-time bank.
    if(initialBank)job->recordings=nil;
  }
  if(master)printing=YES;
  else {job->livePlan=std::make_shared<score::Plan>();job->cancel=cancel=std::make_shared<std::atomic<bool>>(false);}
  if(!master&&seek&&unitArchive&&(job->warmUntil||handFrame))job->livePlan->unitArchive=unitArchive;
  status.stringValue=master?@"Rendering 48 kHz / 24-bit WAV…":@"Preparing playback…";
  dispatch_async(master?queue:liveQueue,^{
    @autoreleasepool {
      if(job->cancel&&job->cancel->load())return;
      NSData *audio=nil;NSString *error=nil;
      @try{
        try{
          if(!master&&job->outputConfig.sharedPort&&!job->outputConfig.silent){
            auto until=score::monotonic()+8;
            for(;;){
              if(job->cancel->load())return;
              job->negotiated=std::make_shared<score::Server>();
              try{job->negotiated->negotiateShared(job->outputConfig.sharedPort,job->playBlock);break;}
              catch(const std::exception&){
                if(!sharedRecovery||job->negotiated->registered||score::monotonic()>=until)throw;
                job->negotiated.reset();
                std::this_thread::sleep_for(std::chrono::milliseconds(250));
              }
            }
            job->sharedSlots=job->negotiated->space.buffers;
          }
          auto restoreSong=[](App *job){
            // Recompile old score data on the planning queue. The final graph
            // owns the output gate, setup, bindings and future events.
            for(NSDictionary *version in [job->savedWindows reverseObjectEnumerator]){
              if(job->cancel->load())return;
              App *prior=[job renderSnapshot];
              prior->savedWindows=@[];
              NSMutableDictionary *scoreDoc=[job->project mutableCopy];
              for(NSString *key in @[@"cells",@"grid",@"sequences",@"regions",@"song",@"playheads"])
                if(version[key])scoreDoc[key]=version[key];
              prior->project=scoreDoc;
              prior->cols=[scoreDoc[@"grid"][@"width"] intValue];
              prior->rows=[scoreDoc[@"grid"][@"height"] intValue];
              prior->livePlan=std::make_shared<score::Plan>();
              if(![prior renderMaster:NO])throw std::runtime_error("Cannot restore prior song revision");
              bool rebuild=[version[@"rebuildGraph"] boolValue];
              if(rebuild&&job->outputConfig.sharedPort)throw std::runtime_error("Graph recovery requires private playback");
              const std::vector<score::Packet> empty;
              score::Timeline::retainPlayed(prior->livePlan,job->livePlan,[version[@"untilFrame"] longLongValue],rebuild?&empty:nullptr);
            }
          };
          audio=[job renderMaster:master];
          if(audio&&!master&&job->project[@"song"]&&job->savedWindows.count){
            restoreSong(job);
          }
          if(audio&&seek&&job->warmUntil&&!origin&&job->recordings.count&&
             !job->project[@"song"]&&job->recordings.count>score::bufferSizes(*job->livePlan).size()){
            // A snapshot taken after a grow contains more physical slots
            // than the first window. Install them before uploading audio.
            auto windowPlan=job->livePlan;
            while(windowPlan->length<=seek&&windowPlan->more){
              if(job->cancel->load())return;
              auto next=windowPlan->more();
              if(!next||next->length<=windowPlan->length)throw std::runtime_error("Invalid archive window");
              windowPlan=next;
            }
            if(windowPlan!=job->livePlan)score::includeBuffers(*job->livePlan,*windowPlan);
          }
          // Replacement servers receive only bootstrap controls before their
          // cut. Replaying earlier notes would excite the new effects twice.
          if(audio&&seek&&(!job->warmUntil||origin)){
            auto archive=job->livePlan->unitArchive;
            // A saved bank carries the audio prefix. Recreate its active
            // readers and writers at their saved offsets on fast resume.
            const bool resumeSamples=!job->warmUntil&&job->recordings.count>0;
            job->livePlan=score::resumePlan(job->livePlan,job->warmUntil?origin:seek,[&]{return job->cancel->load();},
                                             sharedRecovery||resumeSamples||bool(origin&&job->warmUntil));
            if(sharedRecovery){
              job->livePlan->sharedRecovery=true;
              if(sharedBank)job->recordings=sharedBank->expand(*job->livePlan);
              else if(!job->livePlan->priorTakes.empty())throw std::runtime_error("No verified shared recording bank");
            }
            job->livePlan->unitArchive=std::move(archive);
            if(initialBank&&job->warmUntil)job->recordings=initialBank;
            if(job->livePlan->display.has_value()){
              job->events=std::any_cast<const std::vector<score::Event>&>(job->livePlan->display);
              job->span=job->livePlan->length*job->tempo/2880000.;
            }
          }
          if(audio&&wet&&job->warmUntil){
            NSArray *entries=wet[@"graphs"]?:@[wet];
            if(![entries isKindOfClass:NSArray.class])
              throw std::runtime_error("Invalid return history");
            // Validate the whole timeline before allocating any replay graphs.
            int64_t previous=0;
            for(NSDictionary *entry in entries){
              if(![entry isKindOfClass:NSDictionary.class])throw std::runtime_error("Invalid return");
              id begin=entry[@"start"],end=entry[@"cut"];
              if((begin&&![begin isKindOfClass:NSNumber.class])||(end&&![end isKindOfClass:NSNumber.class]))
                throw std::runtime_error("Invalid return bounds");
              int64_t start=[begin longLongValue],cut=end?[end longLongValue]:origin;
              if(start<previous||cut<=start||cut>origin)throw std::runtime_error("Inconsistent return timeline");
              previous=cut;
            }
            for(NSDictionary *wet in entries){
            if(job->cancel&&job->cancel->load())throw std::runtime_error("Cancelled return recovery");
            int64_t start=[wet[@"start"] longLongValue];
            int64_t cut=wet[@"cut"]?[wet[@"cut"] longLongValue]:origin;
            NSDictionary *doc=wet[@"project"];
            if(![doc isKindOfClass:NSDictionary.class]||![doc[@"effects"] isKindOfClass:NSArray.class]||
               ![doc[@"cells"] isKindOfClass:NSArray.class]||![doc[@"playheads"] isKindOfClass:NSArray.class]||
               ![wet[@"seed"] isKindOfClass:NSNumber.class]||![wet[@"block"] isKindOfClass:NSNumber.class])
              throw std::runtime_error("Invalid wet history");
            App *old=[job renderSnapshot];old->project=[doc mutableCopy];old->savedWindows=wet[@"windows"]?:@[];
            if(![old->savedWindows isKindOfClass:NSArray.class]||old->savedWindows.count>4096)
              throw std::runtime_error("Invalid return revisions");
            for(id v in old->savedWindows)if(![v isKindOfClass:NSDictionary.class]||!validWindowLayout(v)||
                ![v[@"cells"] isKindOfClass:NSArray.class]||[v[@"untilFrame"] longLongValue]>cut)
              throw std::runtime_error("Invalid return revision");
            old->cancel=job->cancel;
            old->cols=[doc[@"grid"][@"width"] intValue];old->rows=[doc[@"grid"][@"height"] intValue];
            old->playBlock=[wet[@"block"] intValue];old->recordings=nil;
            if(old->playBlock<1||old->playBlock>1024||(old->playBlock&(old->playBlock-1)))
              throw std::runtime_error("Invalid return block");
            old->warmUntil=48000LL*86401;old->livePlan=std::make_shared<score::Plan>();
            if(![old render])throw std::runtime_error("Cannot rebuild outgoing return");
            if(doc[@"song"]&&old->savedWindows.count)restoreSong(old);
            auto root=score::resumePlan(old->livePlan,start,[&]{return job->cancel->load();},true);
            root->wetCut=cut;
            if([wet[@"bank"] isKindOfClass:NSArray.class])root->handoffPCM=(NSArray*)wet[@"bank"];
            root->unitArchive=(NSDictionary*)@{@"seed":wet[@"seed"]};
            auto p=root;
            while(p->length<cut){
              if(job->cancel->load())return;
              if(!p->more)throw std::runtime_error("Wet history beyond score");
              auto next=p->more();
              if(next->start!=p->length||next->length<=p->length)throw std::runtime_error("Invalid wet window");
              for(auto &c:next->cues)if(c.frame>=next->start&&c.frame<cut)root->cues.push_back(c);
              if(root->cues.size()>1000000)throw std::runtime_error("Wet score too large");
              p=next;
            }
            // The assembled replay has no rolling worker. Include every
            // physical slot its later windows added before launching it.
            if(root!=p)score::includeBuffers(*root,*p);
            root->seal();root->more={};
            job->livePlan->wetGraphs.push_back(root);
            }
          }
          if(!audio)error=@"This score cannot yet be rendered natively.";
          else if(master){
            NSError *failure=nil;
            if(![audio writeToURL:destination options:NSDataWritingAtomic error:&failure])error=failure.localizedDescription;
          }
        }catch(const std::exception &ex){error=[NSString stringWithUTF8String:ex.what()];}
      }@catch(NSException *exception){error=exception.reason;}
      dispatch_async(dispatch_get_main_queue(),^{
        if(master){
          self->printing=NO;
          self->status.stringValue=error?:@"WAV export complete";
          return;
        }
        if(job->cancel!=self->cancel||job->cancel->load()||error){
          // Shared disconnect drains pending commands. Keep it off the UI thread.
          if(job->negotiated)dispatch_async(self->liveQueue,^{job->negotiated.reset();});
          if(job->cancel!=self->cancel||job->cancel->load())return;
        }
        self->cancel.reset();
        if(error){self->lostTransport.reset();self->status.stringValue=error;return;}
        self->serverStart=origin;
        self->committedScore=job->project;self->nextRecovery=0;
        self->editedDuringRun=NO;
        self->runWindows=self->savedWindows?:@[];
        self->runInputs=windowInputs(job->project);self->runHeads=job->project[@"playheads"];
        self->runEffects=job->project[@"effects"]?:@[];self->runBindings=job->project[@"bindings"];
        self->heard.clear();self->heardUntil=self->heardFrom=seek*self->tempo/2880000.;
        self->visibleStart=0;self->events=std::move(job->events);self->span=job->span;
        if(self->handFrame){
          auto &plan=*job->livePlan;
          plan.inheritedSocket=self->handSocket;plan.inheritedLease=self->handLease;
          plan.inheritedClock=self->handClock;plan.inheritedToken=self->handToken;
          self->handFrame=0;
        }
        self->player=[[LivePlayer alloc]initWithPlan:job->livePlan output:job->outputConfig recordings:job->recordings previous:(sharedRecovery?nullptr:self->lostTransport.get()) negotiated:std::move(job->negotiated)];
        self->sharedSlots=job->sharedSlots;
        self->lostTransport.reset();
        self->status.stringValue=@"Starting SuperCollider…";
        [self frame];
      });
    }
  });
}
-(void)exportAudio:(id)sender{
  if(printing){status.stringValue=@"A WAV export is in progress.";return;}
  NSSavePanel *panel=NSSavePanel.savePanel;panel.nameFieldStringValue=@"Preview.wav";
  if([panel runModal]==NSModalResponseOK)[self prepareAudio:panel.URL];
}
-(BOOL)canPark{
  return !parked&&player&&player.playing&&player->engine->ready&&player.currentTime>0&&
    !outputConfig.sharedPort&&!outputConfig.silent&&!outputConfig.enabled&&
    !printing&&!waitingRevision&&!editedDuringRun&&![self hasDraft]&&!player->engine->capturing;
}
-(void)relaunchAudio:(id)sender{
  if(![self canPark]||restoreAudio)return;
  BOOL test=[NSProcessInfo.processInfo.arguments containsObject:@"--check"]&&[NSProcessInfo.processInfo.arguments containsObject:@"--dsp-restart"];
  if(!test){
    NSAlert *alert=[NSAlert new];alert.messageText=@"Restart boustro with this performance?";
    alert.informativeText=@"Audio pauses during restart. The score reopens as an unsaved copy. Save a separate snapshot first if you need a backup.";
    [alert addButtonWithTitle:@"Restart"];[alert addButtonWithTitle:@"Cancel"];
    if(alert.runModal!=NSAlertFirstButtonReturn)return;
  }
  LivePlayer *owner=player;auto engine=owner->engine;
  engine->parking=true;[owner pause];
  int serial=editSerial;
  [NSTimer scheduledTimerWithTimeInterval:.025 repeats:YES block:^(NSTimer *timer){
    if(self->player!=owner||engine->done){[timer invalidate];return;}
    if(!engine->suspended)return;
    [timer invalidate];
    NSString *key=NSUUID.UUID.UUIDString;
    NSURL *url=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:[key stringByAppendingString:@".json"]]];
    int sock=fcntl(engine->parkedSocket,F_DUPFD,64),lease=fcntl(engine->parkedLease,F_DUPFD,64);
    auto journal=engine->bank();
    int clockFd=journal->large.bank?fcntl(journal->large.descriptor,F_DUPFD,64):-1;
    if(sock>=0&&lease>=0&&serial==self->editSerial&&![self hasDraft]&&
       [self writeSnapshot:url frame:engine->parkedFrame]){
      NSString *token=[NSString stringWithFormat:@"%d,%d,%d,%@",getpid(),sock,lease,key];
      if(clockFd>=0)token=[token stringByAppendingFormat:@",%d,%llu",clockFd,journal->large.bank->continuation];
      fcntl(engine->parkedSocket,F_SETFD,FD_CLOEXEC);
      fcntl(engine->parkedLease,F_SETFD,FD_CLOEXEC);
      setenv("BOUSTRO_CONTINUE",token.UTF8String,1);
      const char *path=NSBundle.mainBundle.executablePath.fileSystemRepresentation;
      NSLog(@"Restarting with suspended DSP at frame %lld",engine->parkedFrame.load());
      if(test&&[NSProcessInfo.processInfo.arguments containsObject:@"--private-replay"]){
        auto args=NSProcessInfo.processInfo.arguments;
        std::vector<char*> cmd;
        for(NSString *arg in args)cmd.push_back(const_cast<char*>(arg.UTF8String));
        cmd.push_back(nullptr);execv(path,cmd.data());
      }else if(test)execl(path,path,"--check","--test-live","--test-meter","--dsp-restart","first-reverb",nullptr);
      else execl(path,path,nullptr);
      unsetenv("BOUSTRO_CONTINUE");
    }
    if(clockFd>=0)close(clockFd);
    if(sock>=0)close(sock);if(lease>=0)close(lease);
    engine->parking=false;[owner play];self->status.stringValue=@"Could not restart · original audio resumed";
  }];
}
-(BOOL)acceptContinuation{
  NSString *token=NSProcessInfo.processInfo.environment[@"BOUSTRO_CONTINUE"];
  if(!token)return NO;
  unsetenv("BOUSTRO_CONTINUE");
  NSArray *parts=[token componentsSeparatedByString:@","];
  if((parts.count!=4&&parts.count!=6)||[parts[0] intValue]!=getpid())return NO;
  NSUUID *key=[[NSUUID alloc]initWithUUIDString:parts[3]];
  int sock=[parts[1] intValue],lease=[parts[2] intValue];
  sockaddr_in address{};socklen_t size=sizeof(address);struct stat info{};
  if(!key||sock<64||lease<64||getpeername(sock,(sockaddr*)&address,&size)||
     address.sin_family!=AF_INET||address.sin_addr.s_addr!=htonl(INADDR_LOOPBACK)||
     fstat(lease,&info)||!S_ISFIFO(info.st_mode))return NO;
  fcntl(sock,F_SETFD,FD_CLOEXEC);fcntl(lease,F_SETFD,FD_CLOEXEC);
  NSURL *url=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:[key.UUIDString stringByAppendingString:@".json"]]];
  [self load:url];
  if(!resumeFrame){close(sock);close(lease);return NO;}
  [NSFileManager.defaultManager removeItemAtURL:url error:nil];
  handClock=parts.count==6?[parts[4] intValue]:-1;
  handToken=parts.count==6?strtoull([parts[5] UTF8String],nullptr,10):0;
  handSocket=sock;handLease=lease;handFrame=resumeFrame;
  recordings=nil;restoreAudio=NO;dirty=YES;countIn=NO;
  window.title=@"boustro Native · resumed performance";
  [self prepareAudio:nil];return YES;
}
-(void)parkPerformance:(id)sender{
  if(![self canPark])return;
  App *bank=[self renderSnapshot];
  NSData *json=[NSJSONSerialization dataWithJSONObject:project options:0 error:nil];
  bank->project=[NSJSONSerialization JSONObjectWithData:json options:NSJSONReadingMutableContainers error:nil];
  if(!bank->project)return;
  bank->player=player;bank->parkedTitle=window.title;
  bank->unitArchive=unitArchive;bank->committedScore=committedScore;bank->runWindows=runWindows;bank->runInputs=runInputs;bank->runHeads=runHeads;
  bank->runEffects=runEffects;bank->runBindings=runBindings;
  bank->handoffPCM=handoffPCM;bank->wetHistory=wetHistory;bank->serverStart=serverStart;bank->resumeFrame=resumeFrame;bank->restoreAudio=restoreAudio;bank->snapshotBlock=snapshotBlock;
  bank->authoredGrid=authoredGrid;bank->events=std::move(events);bank->span=span;
  bank->heard=std::move(heard);bank->heardUntil=heardUntil;bank->heardFrom=heardFrom;
  bank->player->engine->parking=true;[bank->player pause];
  parked=bank;player=nil;lastPlayed.reset();++editSerial;heardFrom=heardUntil=0;
  [self frame];status.stringValue=@"Suspended in memory · File → Resume Suspended Performance";
}
-(void)resumePerformance:(id)sender{
  if(!parked||printing||!parked->player->engine->suspended||parked->player->engine->done)return;
  if(![project isEqual:parked->project]||[self hasDraft]){
    if(![self allowLeave])return;
  }
  App *bank=parked;parked=nil;
  [self stopPlayback];
  project=bank->project;cols=bank->cols;rows=bank->rows;tempo=bank->tempo;
  runWindows=bank->runWindows;runInputs=bank->runInputs;runHeads=bank->runHeads;
  runEffects=bank->runEffects;runBindings=bank->runBindings;savedWindows=bank->savedWindows;
  playBlock=bank->playBlock;resumeFrame=bank->resumeFrame;restoreAudio=bank->restoreAudio;
  handoffPCM=bank->handoffPCM;wetHistory=bank->wetHistory;serverStart=bank->serverStart;recordings=bank->recordings;snapshotBlock=bank->snapshotBlock;authoredGrid=bank->authoredGrid;
  outputConfig=bank->outputConfig;events=std::move(bank->events);span=bank->span;
  heard=std::move(bank->heard);heardUntil=bank->heardUntil;heardFrom=bank->heardFrom;
  undoGrid=[NSMutableArray array];redoGrid=[NSMutableArray array];lastPlayed.reset();
  clip={};originalClip={};phraseUndo.clear();phraseRedo.clear();
  // Resume as an unsaved document so a newer copy cannot be overwritten.
  dirty=YES;documentURL=nil;portableRoot=nil;window.title=[bank->parkedTitle stringByAppendingString:@" · resumed"];
  currentView=0;tabs.selectedSegment=0;showRoutes.hidden=NO;enabled.hidden=YES;
  col=row=anchorX=anchorY=0;editedDuringRun=NO;visibleStart=-1;
  for(auto &camera:cameras)camera=Camera{};
  unitArchive=bank->unitArchive;committedScore=bank->committedScore;player=bank->player;bank->player=nil;
  [self reloadHeads:0];input.editable=YES;[self selectX:0 y:0];[self refresh];[self layoutCamera];
  player->engine->parking=false;[player play];[self frame];status.stringValue=@"Resuming suspended audio";
}
-(void)discardPerformance:(id)sender{
  if(!parked)return;
  NSAlert *alert=[NSAlert new];alert.messageText=@"Discard suspended audio?";
  alert.informativeText=@"The running synths and effect tails held in memory will be lost.";
  [alert addButtonWithTitle:@"Cancel"];[alert addButtonWithTitle:@"Discard"];
  if([alert runModal]!=NSAlertSecondButtonReturn)return;
  [parked->player stop];parked=nil;status.stringValue=@"Suspended performance released";
}
-(void)toggleRestoreAudio:(NSMenuItem*)item{
  restoreAudio=!restoreAudio;item.state=restoreAudio;
  status.stringValue=restoreAudio?@"Snapshot playback will rebuild audio in real time":@"Fast resume · loads embedded recordings without rebuilding effect tails";
}
-(void)startSection:(id)sender{
  if(currentView!=1||choice<0||choice>=sections.count||[self hasDraft])return;
  [self clearSnapshot:nil];
  resumeFrame=llround([sections[choice][0] doubleValue]*2880000./tempo);
  [self prepareAudio:nil];
}
-(void)recordWindowChange:(App*)job{
  if(!job->livePlan||!runInputs)return;
  NSDictionary *prior=committedScore;
  committedScore=job->project;
  nextRecovery=0;
  runHeads=job->project[@"playheads"];
  runEffects=job->project[@"effects"]?:@[];runBindings=job->project[@"bindings"];
  BOOL rebuilt=player->engine->rebuiltRevision==waitingRevision&&!outputConfig.sharedPort;
  if(job->livePlan->recompiled&&((!rebuilt&&player->engine->retainedRevision!=waitingRevision)||
      ![prior[@"bindings"] isEqual:runBindings]||![(prior[@"effects"]?:@[]) isEqual:runEffects])){
    auto seed=player->engine->outgoingSeed.load();
    auto cut=player->engine->changeAt.load();
    if(player->engine->swappedRevision==waitingRevision){
      NSArray *graphs=wetHistory[@"graphs"]?:@[];
      if(wetHistory&&!wetHistory[@"graphs"]&&serverStart){
        NSMutableDictionary *legacy=[wetHistory mutableCopy];legacy[@"cut"]=@(serverStart);
        graphs=@[legacy];
      }
      if(seed&&prior&&cut>serverStart){
        NSDictionary *entry=@{@"project":prior,@"seed":@(seed),@"block":@(playBlock),
          @"start":@(serverStart),@"cut":@(cut),@"windows":runWindows?:@[],@"bank":handoffPCM?:NSNull.null};
        graphs=[graphs arrayByAddingObject:entry];
      }
      wetHistory=graphs.count?@{@"graphs":graphs,@"block":graphs.lastObject[@"block"]}:nil;
      handoffPCM=job->livePlan->handoffPCM.has_value()?std::any_cast<NSArray*>(job->livePlan->handoffPCM):nil;
      serverStart=cut;
    }
    runWindows=@[];savedWindows=@[];runInputs=windowInputs(job->project);editedDuringRun=NO;return;
  }
  if(job->project[@"song"]){
    auto cut=player->engine->changeAt.load();
    auto last=[runWindows.lastObject[@"untilFrame"] longLongValue];
    if(!prior[@"song"]||cut<last||runWindows.count>=4096)return;
    if(cut>last){
      NSMutableDictionary *record=[runInputs mutableCopy];
      record[@"untilFrame"]=@(cut);record[@"song"]=prior[@"song"];
      if(rebuilt)record[@"rebuildGraph"]=@YES;
      runWindows=[runWindows arrayByAddingObject:[record copy]];
    }
    runInputs=windowInputs(job->project);editedDuringRun=NO;return;
  }
  int boundary=int(round(job->stream.begin));
  if(job->livePlan->checkpoint.has_value())
    boundary=int(std::any_cast<const GridWindow&>(job->livePlan->checkpoint).begin);
  int previous=[runWindows.lastObject[@"until"] intValue];
  if(boundary<previous||runWindows.count>=4096)return;
  NSDictionary *next=windowInputs(job->project);
  int64_t cut=player->engine->changeAt.load();
  if(cut>[runWindows.lastObject[@"untilFrame"] longLongValue]&&(job->livePlan->recompiled||![runInputs isEqual:next])){
    NSMutableDictionary *record=[runInputs mutableCopy];record[@"until"]=@(boundary);
    if(job->livePlan->recompiled)record[@"restartGrid"]=@YES;
    if(rebuilt)record[@"rebuildGraph"]=@YES;
    record[@"untilFrame"]=@(cut);
    runWindows=[runWindows arrayByAddingObject:record];
  }
  runInputs=next;editedDuringRun=NO;
}
-(void)clearSnapshot:(id)sender{
  [self stopPlayback];serverStart=0;handoffPCM=nil;wetHistory=nil;resumeFrame=0;recordings=nil;restoreAudio=NO;snapshotBlock=0;savedWindows=@[];runWindows=nil;runInputs=nil;editedDuringRun=NO;[self frame];
  status.stringValue=@"Ready from the beginning";
}
-(NSURL*)recoveryURL{
  if([NSProcessInfo.processInfo.arguments containsObject:@"--check"]){
    NSString *directory=NSProcessInfo.processInfo.environment[@"BOUSTRO_RECOVERY_TEST"];
    if(!directory)return nil;
    return [NSURL fileURLWithPath:[directory stringByAppendingPathComponent:@"performance.json"]];
  }
  NSURL *support=[NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory inDomains:NSUserDomainMask].firstObject;
  return [support URLByAppendingPathComponent:@"boustro/Recovery/performance.json"];
}
-(void)saveRecoveryPoint{
  double now=score::monotonic();
  if(player&&resumeFrame&&player->engine->ready&&player->engine->bank()->whole)return;
  if(now<nextRecovery||!player||!player.playing||!player->engine->ready||
     outputConfig.silent||outputConfig.sharedPort||outputConfig.enabled||
     editedDuringRun||waitingRevision||player.currentTime<.3||player.currentTime*48000<resumeFrame)return;
  nextRecovery=now+5;
  NSURL *url=self.recoveryURL;if(!url)return;
  // Keep JSON encoding off both the UI thread and the scheduler. Only the
  // immutable input that the renderer accepted can enter a recovery file.
  if(!committedScore)return;
  NSDictionary *doc=@{@"nativeSnapshotVersion":@1,@"playBlock":@(playBlock),
    @"handoffPCM":handoffPCM?:NSNull.null,@"wetHistory":wetHistory?:NSNull.null,@"serverStart":@(serverStart),@"frame":@(llround(player.currentTime*48000)),@"project":committedScore,@"windows":runWindows?:@[],@"dspState1":player->engine->bank()->snapshot()};
  static dispatch_queue_t writer=dispatch_queue_create("boustro.recovery",DISPATCH_QUEUE_SERIAL);
  dispatch_async(writer,^{
    @autoreleasepool{
      NSError *error=nil;
      NSData *data=[NSJSONSerialization dataWithJSONObject:doc options:0 error:&error];
      if(!data)return;
      [NSFileManager.defaultManager createDirectoryAtURL:url.URLByDeletingLastPathComponent withIntermediateDirectories:YES attributes:@{NSFilePosixPermissions:@0700} error:&error];
      if(!error)[data writeToURL:url options:NSDataWritingAtomic error:&error];
      if(error)NSLog(@"Performance recovery write failed %@",error);
    }
  });
}
-(void)recoverPerformance:(id)sender{
  NSURL *url=self.recoveryURL;
  if(!url||![self allowLeave])return;
  NSDictionary *previous=project;
  [self load:url];
  if(previous==project||!resumeFrame){status.stringValue=@"Cannot open recovery checkpoint";return;}
  [self stopPlayback];dirty=YES;documentURL=nil;
  window.title=@"boustro Native · recovered performance";
  status.stringValue=@"Recovered committed score · press Play to resume";
}
-(BOOL)writeSnapshot:(NSURL*)url frame:(int64_t)frame{
  if(frame<0||frame>48000LL*86400||editedDuringRun||[self hasDraft])return NO;
  NSError *error=nil;
  NSMutableDictionary *doc=[@{@"nativeSnapshotVersion":@1,@"playBlock":@(playBlock),@"serverStart":@(serverStart),@"frame":@(frame),@"project":project,@"windows":(player?runWindows:savedWindows)?:@[]} mutableCopy];
  if(handoffPCM)doc[@"handoffPCM"]=handoffPCM;
  if(wetHistory)doc[@"wetHistory"]=wetHistory;
  if(player)doc[@"dspState1"]=player->engine->bank()->snapshot();else if(unitArchive)doc[@"dspState1"]=unitArchive;
  if(recordings.count)doc[@"stereoFloat32BE"]=recordings;
  NSData *json=[NSJSONSerialization dataWithJSONObject:doc options:NSJSONWritingPrettyPrinted error:&error];
  if(!json||![json writeToURL:url options:NSDataWritingAtomic error:&error]){
    if(error)[NSApp presentError:error];return NO;
  }
  return YES;
}
-(void)captureAudioAt:(NSURL*)url finished:(void(^)(BOOL))finished{
  LivePlayer *owner=player;
  if(!owner||!owner->engine->ready||owner->engine->capturing){finished(NO);return;}
  auto engine=owner->engine;
  BOOL resume=owner.playing;
  auto request=std::make_shared<score::AudioArchive>();
  engine->capturing=true;engine->pause=true;
  std::atomic_store(&engine->download,request);
  status.stringValue=@"Saving recorded audio…";
  int serial=editSerial;
  [NSTimer scheduledTimerWithTimeInterval:.02 repeats:YES block:^(NSTimer *timer){
    if(!request->complete&&!engine->done&&self->player==owner)return;
    [timer invalidate];engine->capturing=false;
    if(self->player!=owner||engine->done){finished(NO);return;}
    int64_t frame=std::max<int64_t>(0,llround(engine->seconds*48000));
    if(!request->failure.empty()||serial!=self->editSerial){
      if(resume)[owner play];
      self->status.stringValue=request->failure.empty()?@"Score changed while capturing":@(request->failure.c_str());
      finished(NO);return;
    }
    NSArray *before=self->recordings;
    self->recordings=request->buffers;
    BOOL ok=[self writeSnapshot:url frame:frame];
    self->recordings=before;
    if(ok)self->status.stringValue=[NSString stringWithFormat:@"Saved %lu stereo buffers at beat %.3f",(unsigned long)request->buffers.count,frame*self->tempo/2880000.];
    finished(ok);
    // The completion may immediately replace or stop this transport.
    if(resume&&self->player==owner&&!engine->stop)[owner play];
  }];
}
-(void)saveSnapshot:(id)sender{
  if(editedDuringRun||[self hasDraft]||waitingRevision||cancel){
    status.stringValue=@"Commit drafts and wait for live edits to take effect before saving a snapshot";return;
  }
  NSSavePanel *panel=NSSavePanel.savePanel;
  panel.nameFieldStringValue=@"Evolved snapshot.json";
  panel.message=@"Saving recorded audio briefly pauses playback after you choose Save. Rebuilding running effects on open takes real time.";
  if([panel runModal]!=NSModalResponseOK)return;
  if(player&&!outputConfig.silent){
    auto plan=std::atomic_load(&player->engine->active);
    if(plan&&!score::bufferSizes(*plan).empty()){
      [self captureAudioAt:panel.URL finished:^(BOOL ok){}];return;
    }
  }
  auto frame=player?std::max<int64_t>(0,llround(player.currentTime*48000)):resumeFrame;
  if([self writeSnapshot:panel.URL frame:frame])
    status.stringValue=[NSString stringWithFormat:@"Snapshot saved at beat %.3f",frame*tempo/2880000.];
}
// Only rewrite binding locations. Earlier tuning, controls and assignments
// belong to the saved edit and must survive undo and redo unchanged.
-(void)relocateGridHistory:(NSString *(^)(NSDictionary *))location{
  for(NSMutableArray *stack in @[undoGrid,redoGrid]){
    for(NSUInteger i=0;i<stack.count;i++)@autoreleasepool{
      NSArray *saved=[NSJSONSerialization JSONObjectWithData:stack[i] options:NSJSONReadingMutableContainers error:nil];
      if(saved.count<=10)continue;
      BOOL changed=NO;
      for(NSMutableDictionary *voice in saved[10]){
        NSString *local=location(voice);
        if(local&&![voice[@"file"] isEqual:local]){voice[@"file"]=local;changed=YES;}
      }
      if(changed)stack[i]=[NSJSONSerialization dataWithJSONObject:saved options:0 error:nil];
    }
  }
}
-(void)adoptPackage:(NSURL*)dest update:(BOOL)update{
  NSArray *prior=project[@"bindings"];
  NSMutableDictionary *saved=savePortable(project,dest,update,true);
  NSMutableDictionary *relocations=[NSMutableDictionary dictionary];
  for(NSUInteger i=0;i<prior.count;i++){
    NSDictionary *voice=prior[i];
    NSString *old=voice[@"file"],*local=saved[@"bindings"][i][@"file"];
    if(old&&local&&![old isEqual:local]&&![NSBundle.mainBundle pathForResource:voice[@"synthDef"] ofType:@"scsyndef"])
      relocations[old]=saved[@"bindings"][i];
  }
  if(relocations.count)[self relocateGridHistory:^NSString *(NSDictionary *voice){
    NSDictionary *match=voice[@"file"]?relocations[voice[@"file"]]:nil;
    return [match[@"synthDef"] isEqual:voice[@"synthDef"]]?match[@"file"]:nil;
  }];
  project=saved;
}
-(BOOL)movePortableTo:(NSURL*)parent{
  if(!portableRoot||![portableRoot.pathExtension.lowercaseString isEqual:@"boustro"]||
     [portableRoot.path hasPrefix:NSBundle.mainBundle.bundlePath]){
    status.stringValue=@"Open or save a portable .boustro project first";return NO;
  }
  if(dirty||printing||player||[self hasDraft]){
    status.stringValue=@"Stop playback and save the portable project before moving it";return NO;
  }
  NSFileManager *fm=NSFileManager.defaultManager;
  NSURL *base=parent.URLByResolvingSymlinksInPath;
  NSURL *next=[base URLByAppendingPathComponent:portableRoot.lastPathComponent isDirectory:YES];
  NSString *prefix=[portableRoot.path stringByAppendingString:@"/"];
  if([next.path isEqual:portableRoot.path])return YES;
  if([next.path hasPrefix:prefix]||[fm fileExistsAtPath:next.path]||
     ![fm fileExistsAtPath:[portableRoot URLByAppendingPathComponent:@"project.json"].path]){
    status.stringValue=@"Choose a folder outside the project with no matching project name";return NO;
  }
  NSError *err=nil;
  if(![fm moveItemAtURL:portableRoot toURL:next error:&err]){
    status.stringValue=err.localizedDescription;return NO;
  }
  NSDictionary *trusted=[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"]?:@{};
  NSMutableDictionary *paths=[trusted mutableCopy];
  NSString *(^relocate)(NSDictionary *)=^NSString *(NSDictionary *asset){
    NSString *old=asset[@"file"];
    if(![old hasPrefix:prefix])return nil;
    NSString *updated=[next.path stringByAppendingPathComponent:[old substringFromIndex:prefix.length]];
    if([trusted[old] isEqual:asset[@"synthDef"]])paths[updated]=trusted[old];
    return updated;
  };
  for(NSMutableDictionary *asset in assetsFor(project)){
    NSString *updated=relocate(asset);
    if(updated)asset[@"file"]=updated;
  }
  [self relocateGridHistory:relocate];
  NSMutableDictionary *library=[self voiceLibrary];
  BOOL changed=NO;
  for(NSMutableDictionary *binding in library.allValues){
    NSString *updated=relocate(binding);
    if(updated){binding[@"file"]=updated;changed=YES;}
  }
  if(changed)[self writeLibrary:library];
  if(![paths isEqual:trusted])[NSUserDefaults.standardUserDefaults setObject:paths forKey:@"ImportedFiles"];
  portableRoot=next;
  status.stringValue=[@"Moved project to " stringByAppendingString:next.path];
  return YES;
}
-(void)moveProject:(id)sender{
  if(!portableRoot){status.stringValue=@"Open or save a portable .boustro project first";return;}
  NSOpenPanel *panel=NSOpenPanel.openPanel;
  panel.title=@"Move project to folder";panel.prompt=@"Move";
  panel.canChooseDirectories=YES;panel.canChooseFiles=NO;panel.canCreateDirectories=YES;
  if([panel runModal]==NSModalResponseOK)[self movePortableTo:panel.URL];
}
-(void)portable:(id)sender{
  if([self hasDraft]){status.stringValue=@"Commit or revert the draft before saving";return;}
  NSSavePanel *panel=NSSavePanel.savePanel;panel.nameFieldStringValue=@"Score.boustro";
  if([panel runModal]!=NSModalResponseOK)return;
  NSURL *dest=panel.URL;
  if(![dest.pathExtension.lowercaseString isEqual:@"boustro"])dest=[dest URLByAppendingPathExtension:@"boustro"];
  try{
    [self adoptPackage:dest update:NO];
    window.title=[@"boustro Native · " stringByAppendingString:dest.lastPathComponent];
    documentURL=nil;portableRoot=dest.URLByResolvingSymlinksInPath;dirty=NO;
    status.stringValue=[@"Saved portable project · " stringByAppendingString:dest.lastPathComponent];
  }catch(const std::exception &e){status.stringValue=@(e.what());}
}
-(BOOL)saveDocument:(NSURL*)url{
  if([self hasDraft])[self commit:nil];
  if([self hasDraft])return NO;
  NSError *err=nil;
  NSData *data=[NSJSONSerialization dataWithJSONObject:project options:NSJSONWritingPrettyPrinted error:&err];
  if(!data||![data writeToURL:url options:NSDataWritingAtomic error:&err]){
    if(err)[NSApp presentError:err];return NO;
  }
  documentURL=url;portableRoot=nil;dirty=NO;window.title=[@"boustro Native · " stringByAppendingString:url.lastPathComponent];
  status.stringValue=[@"Saved · " stringByAppendingString:url.lastPathComponent];return YES;
}
-(void)saveAs:(id)sender{
  NSSavePanel *panel=NSSavePanel.savePanel;panel.nameFieldStringValue=documentURL.lastPathComponent?:@"Score.json";
  if([panel runModal]==NSModalResponseOK)[self saveDocument:panel.URL];
}
-(void)save:(id)sender{
  if(portableRoot){
    if([self hasDraft])[self commit:nil];
    if([self hasDraft])return;
    try{
      [self adoptPackage:portableRoot update:YES];dirty=NO;
      status.stringValue=[@"Saved · " stringByAppendingString:portableRoot.lastPathComponent];
    }catch(const std::exception &e){status.stringValue=@(e.what());}
  }else if(documentURL)[self saveDocument:documentURL];else [self saveAs:sender];
}
-(NSMutableDictionary*)cell{
  for(id c in project[@"cells"])if([c[@"x"] intValue]==col&&[c[@"y"] intValue]==row)return c;
  return nil;
}
-(void)selectX:(int)x y:(int)y{
  col=anchorX=x;row=anchorY=y;draft=self.cell[@"source"]?:@"";input.string=draft;
  [input.undoManager removeAllActions];
}
-(void)moveX:(int)x y:(int)y extend:(BOOL)extend{
  if([self hasDraft]){status.stringValue=@"Commit or revert the draft first.";return;}
  int ax=anchorX,ay=anchorY;
  [self selectX:std::clamp(x,0,cols-1) y:std::clamp(y,0,rows-1)];
  if(extend){anchorX=ax;anchorY=ay;}
  [self revealX:col y:row];[self frame];
}
-(void)revealX:(int)x y:(int)y{
  auto &cam=cameras[currentView];
  NSSize size=window.contentView.bounds.size;
  cam.x=std::min(x*cw,std::max(cam.x,(x+1)*cw-(size.width-sidebar-(currentView==2?34:0))));
  cam.y=std::min(y*ch,std::max(cam.y,(y+1)*ch-(size.height-130-(currentView==2?22:0))));
  [self layoutCamera];
}
-(void)performanceLabels{
  NSInteger i=stagePart.indexOfSelectedItem;
  if(i>=0&&i<stageHeads.count){
    BOOL muted=[stageHeads[i][@"audible"] isEqual:@NO];
    NSString *label=muted?@"Unmute  M":@"Mute  M";if(![stageMute.title isEqual:label])stageMute.title=label;
    stageMute.state=muted?NSControlStateValueOn:NSControlStateValueOff;
  }
  NSString *title=player&&!player.playing?@"Resume  F":@"Freeze  F";if(![stageFreeze.title isEqual:title])stageFreeze.title=title;
}
-(void)performanceMute:(id)sender{
  NSInteger i=stagePart.indexOfSelectedItem;
  if(i<0||i>=stageHeads.count||cancel||waitingRevision||(player&&player->engine->pause)){NSBeep();return;}
  NSMutableDictionary *h=[stageHeads[i] mutableCopy];
  h[@"audible"]=@([h[@"audible"] isEqual:@NO]);stageHeads[i]=h;
  stageEdited=YES;[self performanceLabels];[self updateLive];
}
-(void)performanceFreeze:(id)sender{
  if(!player)return;
  if(player.playing){[player pause];status.stringValue=@"Frozen · F to resume";}
  else [player play];
  [self performanceLabels];[self frame];
}
-(void)queueSection:(NSInteger)index{
  LivePlayer *target=player;
  auto live=std::atomic_load(&target->engine->active);
  if(!live||!target->engine->ready||!target.playing||cancel||waitingRevision||editedDuringRun){
    status.stringValue=@"Wait for playback and pending edits before launching.";return;
  }
  NSArray *sectionsInScore=project[@"song"][@"timeline"];
  double barLength=std::max(1.,[project[@"song"][@"beatsPerBar"] doubleValue]);
  NSInteger unit=stageQuantum.indexOfSelectedItem;
  double quantum=unit==0?1:barLength*(unit==2?2:unit==3?4:1);
  double boundary=score::nextLaunchBeat(target.currentTime,tempo,quantum,live->latency);
  int64_t frame=llround(boundary*2880000./tempo);
  NSMutableDictionary *song=[(performanceSong?:project[@"song"]) mutableCopy];
  NSMutableArray *timeline=[NSMutableArray array];
  double beat=0;
  for(NSDictionary *section in song[@"timeline"]){
    if(beat>=boundary-1e-9)break;
    double length=songedit::duration(section[@"beats"]);
    NSMutableDictionary *copy=[section mutableCopy];
    if(beat+length>boundary)copy[@"beats"]=@(boundary-beat);
    [timeline addObject:copy];beat+=length;
  }
  if(beat<boundary-1e-9||frame>=live->length){
    status.stringValue=@"No launch boundary left in this song. Choose a shorter interval.";return;
  }
  [timeline addObjectsFromArray:[sectionsInScore subarrayWithRange:NSMakeRange(index,sectionsInScore.count-index)]];
  song[@"timeline"]=timeline;
  App *job=[self renderSnapshot];job->project=[job->project mutableCopy];job->project[@"song"]=song;
  job->savedWindows=@[];job->warmUntil=live->warmUntil;job->livePlan=std::make_shared<score::Plan>();
  int serial=++editSerial;target->engine->latest=serial;
  queuedFrame=frame;queuedBeat=boundary;queuedSource=0;
  for(NSInteger i=0;i<index;++i)queuedSource+=songedit::duration(sectionsInScore[i][@"beats"]);
  queuedName=[stageScene.titleOfSelectedItem copy];waitingRevision=serial;
  status.stringValue=[NSString stringWithFormat:@"Preparing %@ · beat %.0f",queuedName,boundary+1];
  dispatch_async(liveQueue,^{
    @autoreleasepool{
      NSString *failure=nil;
      @try{
        try{
          if(target->engine->stop)return;
          if(![job render])throw std::runtime_error("Cannot schedule this section");
          auto plan=job->livePlan;
          auto previous=std::make_shared<score::Plan>(*live);
          score::Timeline::retainPlayed(previous,plan,frame);
          // Preserve the unsent OSC prefix as well as the server bundles.
          auto earlier=[&](const score::Cue &c){return c.frame<frame;};
          auto &wire=plan->external;
          wire.erase(wire.begin(),std::find_if_not(wire.begin(),wire.end(),earlier));
          wire.insert(wire.begin(),live->external.begin(),std::find_if_not(live->external.begin(),live->external.end(),earlier));
        }catch(const std::exception &e){failure=@(e.what());}
      }@catch(NSException *exception){failure=exception.reason;}
      dispatch_async(dispatch_get_main_queue(),^{
        if(self->player!=target||self->editSerial!=serial)return;
        if(failure){
          self->waitingRevision=0;self->queuedFrame=0;
          self->status.stringValue=[@"Launch skipped · " stringByAppendingString:failure];return;
        }
        self->pendingEdit=job;
        target->engine->edit(job->livePlan,serial,frame);
        self->status.stringValue=[NSString stringWithFormat:@"Queued %@ · beat %.0f",self->queuedName,boundary+1];
      });
    }
  });
}
-(void)performanceLaunch:(id)sender{
  NSInteger j=stageScene.indexOfSelectedItem;
  NSArray *list=project[@"song"][@"timeline"];
  if(!stageHeads||j<0||j>=list.count)return;
  if(player){[self queueSection:j];return;}
  double at=0;
  for(NSInteger i=0;i<j;++i)at+=songedit::duration(list[i][@"beats"]);
  [self clearSnapshot:nil];
  resumeFrame=llround(at*2880000./tempo);
  [self prepareAudio:nil];
}
-(void)performFromX:(int)x y:(int)y{
  NSInteger i=stagePart.indexOfSelectedItem;
  if(i<0||i>=stageHeads.count||cancel||waitingRevision||(player&&player->engine->pause))return;
  NSMutableDictionary *h=[stageHeads[i] mutableCopy];
  for(NSDictionary *area in project[@"sequences"])if([area[@"id"] isEqual:h[@"sequence"]]){
    int l=[area[@"x"] intValue],t=[area[@"y"] intValue];
    if(x<l||y<t||x>=l+[area[@"width"] intValue]||y>=t+[area[@"height"] intValue]){
      status.stringValue=@"Choose a cell within this part’s sequence.";return;
    }
  }
  h[@"x"]=@(x);h[@"y"]=@(y);stageHeads[i]=h;stageEdited=YES;
  [self selectX:x y:y];
  if(player)[self updateLive];else [self prepareAudio:nil];
}
-(void)stageSelect:(id)sender{[self performanceLabels];}
-(void)stageReset:(id)sender{
  if(cancel||waitingRevision||(player&&player->engine->pause)){NSBeep();return;}
  stageHeads=[project[@"playheads"] mutableCopy];stageEdited=YES;
  [self performanceLabels];[self updateLive];
}
-(void)toggleStage:(id)sender{
  BOOL enter=!stageHeads;
  if(enter&&(!project||printing||cancel||[self hasDraft]||!inspector.numberOfItems))return;
  [window makeFirstResponder:nil];
  if(enter){
    stageSidebar=sidebar;stageEdited=NO;
    stageHeads=[project[@"playheads"] mutableCopy];
    stageOwnsScreen=![NSProcessInfo.processInfo.arguments containsObject:@"--check"]&&!(window.styleMask&NSWindowStyleMaskFullScreen);
    stageStrip=[[NSView alloc]initWithFrame:NSMakeRect(0,0,1000,34)];
    [window.contentView addSubview:stageStrip];
    auto button=[&](int x,int width,NSString *name,SEL action){
      NSButton *b=[NSButton buttonWithTitle:name target:self action:action];
      b.frame=NSMakeRect(x,1,width,31);[stageStrip addSubview:b];return b;
    };
    stageScene=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(0,2,162,29) pullsDown:NO];
    int number=0;
    for(NSDictionary *s in project[@"song"][@"timeline"])
      [stageScene addItemWithTitle:[NSString stringWithFormat:@"%02d   %@",++number,s[@"scene"]]];
    if(!number)[stageScene addItemWithTitle:@"Grid · click to play"];
    stageScene.enabled=number>0;[stageStrip addSubview:stageScene];
    button(254,90,@"Launch  ↵",@selector(performanceLaunch:)).enabled=number>0;
    stagePart=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(348,2,159,29) pullsDown:NO];
    [stagePart addItemsWithTitles:inspector.itemTitles];
    [stagePart selectItemAtIndex:MAX(0,inspector.indexOfSelectedItem)];
    stagePart.target=self;stagePart.action=@selector(stageSelect:);[stageStrip addSubview:stagePart];
    stageMute=button(508,104,@"Mute  M",@selector(performanceMute:));
    [stageMute setButtonType:NSButtonTypePushOnPushOff];
    stageFreeze=button(612,105,@"Freeze  F",@selector(performanceFreeze:));
    button(717,74,@"Reset",@selector(stageReset:)).toolTip=@"Restore authored playheads and mutes";
    stageQuantum=[[NSPopUpButton alloc]initWithFrame:NSMakeRect(163,2,89,29) pullsDown:NO];
    [stageQuantum addItemsWithTitles:@[@"Beat",@"1 bar",@"2 bars",@"4 bars"]];
    [stageQuantum selectItemAtIndex:1];stageQuantum.toolTip=@"Launch interval on the master clock";
    stageQuantum.enabled=number>0;[stageStrip addSubview:stageQuantum];
    button(793,72,@"Fit",@selector(stageFit:));
    button(869,129,@"Exit  ⇧⌘P",@selector(toggleStage:));
    [self performanceLabels];
    sidebar=24;
    status.stringValue=@"Performance   ·   1–3 views   ·   Click a grid cell to redirect a part   ·   Click a section to launch";
  }else{
    stageHeads=nil;sidebar=stageSidebar;
    [stageStrip removeFromSuperview];stageStrip=nil;stageScene=nil;stagePart=nil;stageQuantum=nil;stageMute=nil;stageFreeze=nil;
    if(queuedFrame&&stageEdited)[self stopPlayback];
    else if(stageEdited&&player&&player->engine->pause)[self stopPlayback];
    else if(stageEdited)[self updateLive];
  }
  for(NSView *v in @[stageZoom,showRoutes,follow,tabs,columnDivider,rowDivider,editor,commitButton,revert,enabled,inspector,controlPicker,setButton,rampButton,details])v.hidden=enter;
  enabled.hidden=enter||currentView!=1||part<0;
  showRoutes.hidden=enter||currentView!=0;
  [self windowDidResize:[NSNotification notificationWithName:NSWindowDidResizeNotification object:window]];
  if(stageOwnsScreen)[window toggleFullScreen:nil];
}
-(void)stageFit:(id)sender{cameras[currentView]=Camera{};[self layoutCamera];[self frame];}
-(void)windowDidExitFullScreen:(NSNotification*)note{
  stageOwnsScreen=NO;if(stageHeads)[self toggleStage:nil];
}

-(BOOL)handleKey:(NSEvent*)event{
  if(stageHeads&&!(event.modifierFlags&(NSEventModifierFlagCommand|NSEventModifierFlagOption|NSEventModifierFlagControl))){
    NSString *k=event.charactersIgnoringModifiers.lowercaseString;
    if(event.keyCode==36||[k isEqual:@"m"]||[k isEqual:@"f"]){
      if(!event.isARepeat){
        if(event.keyCode==36)[self performanceLaunch:nil];
        else if([k isEqual:@"m"])[self performanceMute:nil];
        else [self performanceFreeze:nil];
      }
      return YES;
    }
  }
  if(event.keyCode==53){[self stopPlayback];[self frame];return YES;}
  if([window.firstResponder isKindOfClass:NSTextView.class])return NO;
  if(currentView==0&&![self hasDraft]){
    NSInteger op=-1;
    if(event.modifierFlags&NSEventModifierFlagCommand){
      NSString *k=event.charactersIgnoringModifiers.lowercaseString;
      if([k isEqual:@"z"])op=(event.modifierFlags&NSEventModifierFlagShift)?1:0;
      if([k isEqual:@"c"])op=2;
      if([k isEqual:@"x"])op=3;
      if([k isEqual:@"v"])op=4;
    }else if(event.keyCode==51||event.keyCode==117)op=7;
    if(op>=0){NSMenuItem *item=[NSMenuItem new];item.tag=op;[self gridEdit:item];return YES;}
  }
  if(event.modifierFlags&(NSEventModifierFlagCommand|NSEventModifierFlagControl|NSEventModifierFlagOption))return NO;
  if(event.keyCode==49){
    if(!event.isARepeat){
      if(player.playing){[player pause];status.stringValue=@"Paused";}
      else if(player){[player play];}
      else if(!cancel)[self prepareAudio:nil];
      [self frame];
    }
    return YES;
  }
  NSString *key=event.charactersIgnoringModifiers;
  if(key.length!=1)return NO;
  unichar c=[key characterAtIndex:0];
  if(c>='1'&&c<='3'){tabs.selectedSegment=c-'1';[self change:nil];return YES;}
  if(c=='\r'&&input.editable){[window makeFirstResponder:input];return YES;}
  if(currentView==1)return NO;
  int dx=(c==NSRightArrowFunctionKey)-(c==NSLeftArrowFunctionKey);
  int dy=(c==NSDownArrowFunctionKey)-(c==NSUpArrowFunctionKey);
  if(!dx&&!dy)return NO;
  [self moveX:col+dx y:row+dy extend:(event.modifierFlags&NSEventModifierFlagShift)!=0];
  return YES;
}
-(void)revertCell:(id)sender{
  if(!input.editable)return;
  input.string=draft?:@"";
  if(currentView==1)enabled.state=originalEnabled?NSControlStateValueOn:NSControlStateValueOff;
  [input.undoManager removeAllActions];
}
-(NSDictionary*)currentBinding{
  NSInteger i=inspector.indexOfSelectedItem;
  if(i<0||i>=[project[@"playheads"] count])return nil;
  NSString *instrument=project[@"playheads"][i][@"instrument"];
  for(NSDictionary *binding in project[@"bindings"])if([instrument isEqual:binding[@"id"]])return binding;
  return nil;
}
-(void)refreshControls{
  NSString *prior=controlPicker.titleOfSelectedItem;
  [controlPicker removeAllItems];
  NSDictionary *binding=self.currentBinding;
  for(NSString *key in [[binding[@"controls"] allKeys] sortedArrayUsingSelector:@selector(compare:)])
    [controlPicker addItemWithTitle:key];
  if(prior&&[controlPicker indexOfItemWithTitle:prior]>=0)[controlPicker selectItemWithTitle:prior];
  setButton.enabled=controlPicker.enabled=currentView==0&&controlPicker.numberOfItems>0;
  rampButton.enabled=setButton.enabled&&[@[@"persistent",@"gated"] containsObject:binding[@"policy"]];
}
-(void)writeControl:(id)sender{
  if([self hasDraft]){status.stringValue=@"Commit or revert the draft first.";return;}
  NSString *key=controlPicker.titleOfSelectedItem;
  if(!key||currentView!=0)return;
  BOOL ramp=sender==rampButton;
  NSDictionary *binding=self.currentBinding,*rule=binding[@"controls"][key];
  double low=[(rule[@"min"]?:@(-48000)) doubleValue],high=[(rule[@"max"]?:@48000) doubleValue];
  NSAlert *panel=[NSAlert new];
  panel.messageText=[NSString stringWithFormat:@"%@ %@   ·   %g to %g",ramp?@"Ramp":@"Set",key,low,high];
  panel.informativeText=@"Review the instruction in the editor before committing.";
  NSView *content=[[NSView alloc]initWithFrame:NSMakeRect(0,0,300,ramp?100:32)];
  NSMutableArray *fields=[NSMutableArray array];
  for(NSString *label in (ramp?@[@"From",@"To",@"Beats"]:@[@"Value"])){
    double y=content.frame.size.height-30-32*fields.count;
    NSTextField *title=[NSTextField labelWithString:label];title.frame=NSMakeRect(2,y,72,22);
    NSTextField *field=[NSTextField textFieldWithString:fields.count==2?@"4":[(binding[@"defaults"][key]?:@(low)) description]];
    field.frame=NSMakeRect(76,y,216,24);[fields addObject:field];[content addSubview:title];[content addSubview:field];
  }
  panel.accessoryView=content;[panel addButtonWithTitle:@"Insert"];[panel addButtonWithTitle:@"Cancel"];
  while([panel runModal]==NSAlertFirstButtonReturn){
    try{
      for(int i=0;i<fields.count;i++){
        NSString *value=[fields[i] stringValue];
        if(!std::regex_match(value.UTF8String,std::regex(R"(-?([0-9]+(\.[0-9]+)?|\.[0-9]+)(/[0-9]+)?)")))
          throw std::runtime_error("Enter a number or fraction");
        double n=score::Sequence::number(value.UTF8String);
        if(i==2?(n<=0||n>4096):(n<low||n>high))throw std::runtime_error("Value or duration is outside the allowed range");
      }
      input.string=ramp?[NSString stringWithFormat:@"ramp(\\%@, from: %@, to: %@, beats: %@)",key,[fields[0] stringValue],[fields[1] stringValue],[fields[2] stringValue]]:
        [NSString stringWithFormat:@"set(%@: %@)",key,[fields[0] stringValue]];
      [window makeFirstResponder:input];break;
    }catch(const std::exception &error){panel.informativeText=@(error.what());}
  }
}
-(void)inspect:(id)sender{if(sender==inspector)[self refreshControls];[self frame];}
-(void)stageRevision:(int)serial{
  LivePlayer *target=player;
  pendingEdit=nil;waitingRevision=0;
  if(!target||outputConfig.silent||!target.playing||serial==stagingRevision){
    status.stringValue=@"Previous graph retained · restart to apply this change";return;
  }
  stagingRevision=serial;
  App *job=[self renderSnapshot];job->savedWindows=@[];job->recordings=nil;
  job->countIn=NO;job->warmUntil=0;job->playBlock=playbackSize(project,requestedBlock);
  job->livePlan=std::make_shared<score::Plan>();
  status.stringValue=@"Preparing replacement audio graph…";
  dispatch_async(liveQueue,^{
    @autoreleasepool{
      NSString *failure=nil;
      std::shared_ptr<score::Transport::Replacement> next;
      @try{
        try{
          if(![job render])throw std::runtime_error("Cannot compile revised score");
          next=target->engine->stage(job->livePlan,serial);
          job->livePlan=next->plan;
          if(job->livePlan->display.has_value())
            job->events=std::any_cast<const std::vector<score::Event>&>(job->livePlan->display);
        }catch(const std::exception &e){failure=@(e.what());}
      }@catch(NSException *ex){failure=ex.reason;}
      dispatch_async(dispatch_get_main_queue(),^{
        if(self->player!=target||serial!=self->editSerial)return;
        if(failure){self->status.stringValue=[@"Previous score playing · " stringByAppendingString:failure];return;}
        self->pendingEdit=job;self->waitingRevision=serial;
        // Clear the initial in-place rejection before publishing the fallback.
        target->engine->revision.store(0);
        std::atomic_store(&target->engine->replacement,next);
        self->status.stringValue=@"New audio graph ready";
      });
    }
  });
}
-(void)updateLive{
  if(!player){
    if(cancel){[self stopPlayback];[self prepareAudio:nil];}
    return;
  }
  if(queuedFrame){status.stringValue=@"Wait for the queued launch before editing.";return;}
  editedDuringRun=YES;
  LivePlayer *target=player;
  App *job=[self renderSnapshot];
  if(performanceSong){job->project=[job->project mutableCopy];job->project[@"song"]=performanceSong;}
  job->livePlan=std::make_shared<score::Plan>();
  auto current=std::atomic_load(&target->engine->active);
  if(current)job->warmUntil=current->warmUntil;
  auto resources=[](NSArray *cells){
    NSMutableSet *specs=[NSMutableSet set];
    for(NSDictionary *cell in cells){
      NSString *source=cell[@"source"];
      if([source containsString:@"recordAudio"]||[source containsString:@"spectral("]||[source containsString:@"vocode("])
        [specs addObject:cell];
    }
    return specs;
  };
  BOOL structural=current&&(![resources(runInputs[@"cells"]) isEqual:resources(job->project[@"cells"])]||![runEffects isEqual:(job->project[@"effects"]?:@[])]||![runBindings isEqual:job->project[@"bindings"]]||![runHeads isEqual:job->project[@"playheads"]]||
    [runInputs[@"grid"][@"width"] intValue]>cols||[runInputs[@"grid"][@"height"] intValue]>rows||
    ![runInputs[@"regions"] isEqual:job->project[@"regions"]?:@[]]||
    ([runInputs[@"grid"] isEqual:job->project[@"grid"]]&&![runInputs[@"sequences"] isEqual:job->project[@"sequences"]?:@[]]));
  if(structural)job->savedWindows=@[];
  if(!structural&&current&&current->checkpoint.has_value())
    job->stream=std::any_cast<const GridWindow&>(current->checkpoint);
  int serial=++editSerial;
  target->engine->latest=serial;
  pendingEdit=nil;waitingRevision=0;
  status.stringValue=@"Checking edit…";
  dispatch_async(liveQueue,^{
    @autoreleasepool{
      if(target->engine->stop)return;
      NSString *failure=nil;
      @try{
        try{
          if(![job render])failure=@"Unsupported edit";
          else if(structural){
            job->livePlan=score::resumePlan(job->livePlan,current->start,[&]{return target->engine->stop.load();});
            job->livePlan->recompiled=true;
            if(job->livePlan->display.has_value())
              job->events=std::any_cast<const std::vector<score::Event>&>(job->livePlan->display);
          }
        }
        catch(const std::exception &e){failure=@(e.what());}
      }@catch(NSException *exception){failure=exception.reason;}
      dispatch_async(dispatch_get_main_queue(),^{
        if(self->player!=target||self->editSerial!=serial)return;
        if(failure){
          if([failure containsString:@"buffer"]||[failure containsString:@"FFT"]||[failure containsString:@"routing"]||[failure containsString:@"bad any_cast"]){
            [self stageRevision:serial];return;
          }
          self->status.stringValue=[@"Previous score playing · " stringByAppendingString:failure];return;
        }
        self->pendingEdit=job;self->waitingRevision=serial;
        target->engine->edit(job->livePlan,serial);
        self->status.stringValue=@"Edit queued";
      });
    }
  });
}
-(void)commit:(id)sender{
  if(!input.editable)return;
  if(currentView==1){
    if(part<0)return;
    NSMutableDictionary *section=project[@"song"][@"timeline"][choice];
    if(!section[@"overrides"])section[@"overrides"]=[NSMutableDictionary dictionary];
    originalEnabled=enabled.state==NSControlStateValueOn;
    draft=[input.string copy];
    section[@"overrides"][@(part).stringValue]=@{@"enabled":@(originalEnabled),@"source":draft};
    int savedChoice=choice,savedPart=part;
    dirty=YES;[self updateLive];[self refresh];choice=savedChoice;part=savedPart;[self frame];
    if(!player)status.stringValue=@"Saved to this occurrence only";
    return;
  }
  if(![self hasDraft])return;
  [self rememberGrid];
  NSMutableDictionary *c=self.cell;
  if(!c){c=[@{@"x":@(col),@"y":@(row)} mutableCopy];[project[@"cells"] addObject:c];}
  dirty=YES;draft=[input.string copy];c[@"source"]=draft;[self updateLive];[self refresh];[self frame];
}
-(void)switchView:(NSMenuItem*)item{
  tabs.selectedSegment=item.tag;[self change:nil];
}
-(void)menuZoom:(NSMenuItem*)item{
  NSSize size=window.contentView.bounds.size;
  [self zoomBy:(int)item.tag x:(size.width-sidebar)/2 y:(size.height-130)/2];
}
-(BOOL)validateMenuItem:(NSMenuItem*)item{
  if(item.action==@selector(toggleStage:)){
    item.state=stageHeads?NSControlStateValueOn:NSControlStateValueOff;
    return stageHeads||(!printing&&!cancel&&![self hasDraft]&&inspector.numberOfItems);
  }
  if(stageHeads)return item.action==@selector(switchView:)||item.action==@selector(menuZoom:);
  if(item.action==@selector(phraseCommand:)){
    if(!item.tag)return heardUntil>0&&inspector.indexOfSelectedItem>=0;
    if(item.tag==3)return !phraseUndo.empty();
    if(item.tag==4)return !phraseRedo.empty();
    return !clip.notes.empty()&&!(item.tag==8&&printing);
  }
  BOOL editGrid=currentView==0&&!printing&&!player&&![self hasDraft];
  if(item.action==@selector(useTemplate:))return currentView==0&&input.editable;
  if(item.action==@selector(selectGrid:))return currentView==0&&![self hasDraft];

  BOOL liveGrid=currentView==0&&!printing&&!cancel&&!waitingRevision&&![self hasDraft]&&(!player||!project[@"song"]);
  BOOL structure=liveGrid&&(!player||(!player->engine->pause&&(!restoreAudio||player.currentTime*48000>=resumeFrame)));
  if(item.action==@selector(editVoiceDefault:))return structure&&controlPicker.numberOfItems>0;
  if(item.action==@selector(transformDialog:))return liveGrid;
  if(item.action==@selector(configureImported:))return editGrid&&self.currentBinding&&![NSBundle.mainBundle pathForResource:self.currentBinding[@"synthDef"] ofType:@"scsyndef"];
  if(item.action==@selector(saveLibraryVoice:))return self.currentBinding!=nil;
  if(item.action==@selector(manageVoice:))return structure&&self.currentBinding!=nil;
  if(item.action==@selector(areaCommand:))return structure&&(item.tag%10==0||[project[item.tag>=10?@"regions":@"sequences"] count]>0);
  if(item.action==@selector(editPlayhead:))return structure&&inspector.indexOfSelectedItem>=0;
  if(item.action==@selector(manageHead:))return structure&&inspector.indexOfSelectedItem>=0&&(!item.tag||!project[@"song"])&&(item.tag!=2||[project[@"playheads"] count]>1);
  if(item.action==@selector(resizeGrid:))return liveGrid;
  if(item.action==@selector(placeHead:))return structure&&inspector.indexOfSelectedItem>=0&&(!item.tag||!project[@"song"])&&[self areaAtSelection]!=nil;
  if(item.action==@selector(insertSend:))return input.editable;
  if(item.action==@selector(gridEdit:))return currentView==0&&![self hasDraft]&&(item.tag==0?undoGrid.count>0:item.tag==1?redoGrid.count>0:YES);
  if(item.action==@selector(revertCell:)||item.action==@selector(commit:))return [self hasDraft];
  if(item.action==@selector(restartEvolved:))return currentView==0&&!printing&&!cancel&&!waitingRevision&&![self hasDraft]&&(player||lastPlayed);
  if(item.action==@selector(restoreAuthored:))return currentView==0&&authoredGrid&&!printing&&![self hasDraft];
  if(item.action==@selector(editSong:))return currentView==1&&!printing&&![self hasDraft];
  if(item.action==@selector(recoverPerformance:))return !printing&&!cancel&&[NSFileManager.defaultManager fileExistsAtPath:self.recoveryURL.path];
  if(item.action==@selector(relaunchAudio:))return [self canPark]&&!restoreAudio;
  if(item.action==@selector(parkPerformance:))return [self canPark];
  if(item.action==@selector(resumePerformance:))return parked&&!printing&&parked->player->engine->suspended&&!parked->player->engine->done;
  if(item.action==@selector(discardPerformance:))return parked!=nil;
  if(item.action==@selector(toggleRestoreAudio:)){
    item.state=restoreAudio;return !player&&!cancel&&resumeFrame>0&&!outputConfig.silent;
  }
  if(item.action==@selector(startSection:))return currentView==1&&choice>=0&&choice<sections.count&&![self hasDraft];
  if(item.action!=@selector(editSection:))return YES;
  if(item.tag==5)return currentView==1&&![self hasDraft];
  if(item.tag==7)return currentView==1&&choice>=0&&choice<sections.count&&part>=0&&input.editable;
  if(currentView!=1||choice<0||choice>=sections.count||[self hasDraft])return NO;
  switch(item.tag){
    case 6:return YES;
    case 0:return songLength+songedit::duration(project[@"song"][@"timeline"][choice][@"beats"])<=2048;
    case 1:return choice>0;
    case 2:return choice+1<sections.count;
    case 3:return sections.count>1;
    case 4:return part>=0&&project[@"song"][@"timeline"][choice][@"overrides"][@(part).stringValue]!=nil;
  }
  return NO;
}
-(BOOL)writeSection:(NSString*)scene beats:(double)beats add:(BOOL)add{
  if(!scene.length||!(beats>0&&std::isfinite(beats))||currentView!=1||[self hasDraft])return NO;
  if(!add&&(choice<0||choice>=sections.count))return NO;
  NSMutableDictionary *song=project[@"song"];
  double previous=add?0:songedit::duration(song[@"timeline"][choice][@"beats"]);
  if(songLength-previous+beats>2048)return NO;
  if(!song){
    song=[@{@"beatsPerBar":@4,@"timeline":[NSMutableArray array],
            @"scenes":[NSMutableDictionary dictionary],@"entryCells":[NSMutableDictionary dictionary]} mutableCopy];
    project[@"song"]=song;
  }
  if(!song[@"scenes"][scene]){
    NSMutableArray *ids=[NSMutableArray array];
    for(NSDictionary *head in project[@"playheads"])
      if(![head[@"audible"] isEqual:@NO])[ids addObject:head[@"id"]];
    song[@"scenes"][scene]=ids;
  }
  int selected=add?(sections.count?choice+1:0):choice;
  NSMutableDictionary *section=add?[NSMutableDictionary dictionary]:song[@"timeline"][selected];
  section[@"scene"]=scene;section[@"beats"]=@(beats);
  if(add)[song[@"timeline"] insertObject:section atIndex:selected];
  [self finishSection:selected];
  return YES;
}
-(void)editSong:(id)sender{
  if(currentView!=1||printing||[self hasDraft])return;
  NSAlert *panel=[NSAlert new];panel.messageText=@"Edit Song";
  NSMutableArray *heads=[NSMutableArray array];
  for(NSDictionary *h in project[@"playheads"])
    [heads addObject:[NSString stringWithFormat:@"%@ %@",h[@"id"],h[@"instrument"]]];
  panel.informativeText=[NSString stringWithFormat:@"Playheads   %@\nApplying restarts playback at zero. Clear both lists to remove the song.",[heads componentsJoinedByString:@"   "]];
  NSDictionary *song=project[@"song"]?:@{@"beatsPerBar":@4,@"scenes":@{@"Main":[project[@"playheads"] valueForKey:@"id"]},
      @"timeline":@[@{@"scene":@"Main",@"beats":@16}]};
  NSArray *songRows=songedit::format(song);
  NSView *form=[[NSView alloc]initWithFrame:NSMakeRect(0,0,540,354)];
  NSTextField *meter=[NSTextField textFieldWithString:[song[@"beatsPerBar"] stringValue]];
  meter.frame=NSMakeRect(110,326,70,24);[form addSubview:meter];
  NSTextField *title=[NSTextField labelWithString:@"Beats per bar"];
  title.frame=NSMakeRect(0,328,106,20);[form addSubview:title];
  NSTextView *boxes[2];
  for(int j=0;j<2;j++){
    int y=j?0:160;
    NSTextField *label=[NSTextField labelWithString:j?@"Timeline    Scene = bars   |   optional JSON overrides":@"Scenes    Name = playhead IDs"];
    label.frame=NSMakeRect(0,y+134,540,20);[form addSubview:label];
    NSScrollView *sc=[[NSScrollView alloc]initWithFrame:NSMakeRect(0,y,540,130)];
    sc.hasVerticalScroller=YES;sc.borderType=NSBezelBorder;
    NSTextView *box=[[NSTextView alloc]initWithFrame:NSMakeRect(0,0,sc.contentSize.width,130)];
    box.richText=NO;box.allowsUndo=YES;box.automaticQuoteSubstitutionEnabled=NO;
    box.automaticDashSubstitutionEnabled=NO;box.font=[NSFont monospacedSystemFontOfSize:12 weight:NSFontWeightRegular];
    box.string=songRows[j];sc.documentView=box;[form addSubview:sc];boxes[j]=box;
  }
  panel.accessoryView=form;[panel addButtonWithTitle:@"Apply"];[panel addButtonWithTitle:@"Cancel"];
  while([panel runModal]==NSAlertFirstButtonReturn){
    NSString *err=nil;
    NSMutableDictionary *next=songedit::parse(meter.stringValue,boxes[0].string,boxes[1].string,project,&err);
    if(err){panel.informativeText=err;continue;}
    if(next){project[@"song"]=next;[self finishSection:0];}
    else{
      [self stopPlayback];[project removeObjectForKey:@"song"];dirty=YES;
      [self change:nil];status.stringValue=@"Song removed";
    }
    return;
  }
}
-(void)sectionForm:(BOOL)add{
  NSAlert *panel=[NSAlert new];panel.messageText=add?@"Add Section":@"Edit Section";
  panel.informativeText=@"Choose a scene or type a new name. New scenes start with all audible parts. Changes are scheduled during playback when compatible.";
  NSDictionary *song=project[@"song"];
  NSView *form=[[NSView alloc]initWithFrame:NSMakeRect(0,0,320,68)];
  NSComboBox *scene=[[NSComboBox alloc]initWithFrame:NSMakeRect(68,38,248,26)];
  [scene addItemsWithObjectValues:[[song[@"scenes"] allKeys] sortedArrayUsingSelector:@selector(localizedStandardCompare:)]?:@[]];
  scene.stringValue=add?[NSString stringWithFormat:@"Scene %lu",(unsigned long)sections.count+1]:sections[choice][2];
  NSTextField *duration=[NSTextField textFieldWithString:add?@"16":[song[@"timeline"][choice][@"beats"] description]];
  duration.frame=NSMakeRect(68,5,100,24);
  [form addSubview:scene];[form addSubview:duration];
  for(int i=0;i<2;i++){
    NSTextField *label=[NSTextField labelWithString:i?@"Scene":@"Beats"];
    label.frame=NSMakeRect(0,6+i*33,64,24);[form addSubview:label];
  }
  panel.accessoryView=form;
  [panel addButtonWithTitle:add?@"Add":@"Apply"];[panel addButtonWithTitle:@"Cancel"];
  while([panel runModal]==NSAlertFirstButtonReturn){
    NSString *name=[scene.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if([self writeSection:name beats:songedit::duration(duration.stringValue) add:add])return;
    panel.informativeText=@"Enter a scene name and a positive duration. The song can contain up to 2048 beats.";
  }
}
-(void)applySceneCell{
  if(part<0||choice<0||choice>=sections.count)return;
  NSMutableDictionary *song=project[@"song"];
  NSString *scene=sections[choice][2],*key=@(part).stringValue;
  if(!song[@"entryCells"])song[@"entryCells"]=[NSMutableDictionary dictionary];
  if(!song[@"entryCells"][scene])song[@"entryCells"][scene]=[NSMutableDictionary dictionary];
  song[@"entryCells"][scene][key]=[input.string copy];
  NSMutableArray *ids=[song[@"scenes"][scene] mutableCopy];
  [ids removeObject:@(part)];
  if(enabled.state==NSControlStateValueOn)[ids addObject:@(part)];
  song[@"scenes"][scene]=ids;
  [song[@"timeline"][choice][@"overrides"] removeObjectForKey:key];
  int selected=choice;
  [self finishSection:selected];
  status.stringValue=@"Updated scene across the song · Other occurrence overrides preserved";
}
-(void)editSection:(NSMenuItem*)item{
  if(![self validateMenuItem:item])return;
  if(item.tag==5||item.tag==6){[self sectionForm:item.tag==5];return;}
  if(item.tag==7){[self applySceneCell];return;}
  NSMutableArray *timeline=project[@"song"][@"timeline"];
  int selected=choice;
  switch(item.tag){
    case 0:{
      NSData *data=[NSJSONSerialization dataWithJSONObject:timeline[choice] options:0 error:nil];
      id copy=[NSJSONSerialization JSONObjectWithData:data options:NSJSONReadingMutableContainers error:nil];
      [timeline insertObject:copy atIndex:++selected];break;
    }
    case 1:case 2:
      selected+=item.tag==1?-1:1;
      [timeline exchangeObjectAtIndex:choice withObjectAtIndex:selected];break;
    case 3:{
      NSAlert *alert=[NSAlert new];
      alert.messageText=[NSString stringWithFormat:@"Remove section %d (%@)?",choice+1,sections[choice][2]];
      alert.informativeText=@"This removes this occurrence and its overrides. The scene stays available.";
      [alert addButtonWithTitle:@"Cancel"];[alert addButtonWithTitle:@"Remove"];
      if([alert runModal]!=NSAlertSecondButtonReturn)return;
      [timeline removeObjectAtIndex:choice];selected=std::min(choice,(int)timeline.count-1);break;
    }
    case 4:{
      NSMutableDictionary *section=timeline[choice];
      [section[@"overrides"] removeObjectForKey:@(part).stringValue];
      if(![section[@"overrides"] count])[section removeObjectForKey:@"overrides"];
      break;
    }
  }
  [self finishSection:selected];
}
-(void)finishSection:(int)selected{
  dirty=YES;[self updateLive];[self refresh];choice=selected;
  input.editable=NO;enabled.hidden=YES;input.string=sections[choice][2];
  [self layoutCamera];
  double start=[sections[choice][0] doubleValue]*scale;
  double finish=[sections[choice][1] doubleValue]*scale;
  cameras[1].x=std::min(start,std::max(cameras[1].x,finish-(window.contentView.bounds.size.width-sidebar-158)));
  [self frame];
  status.stringValue=[NSString stringWithFormat:@"Section %d of %lu   ·   %@",choice+1,(unsigned long)sections.count,sections[choice][2]];
}
-(void)change:(id)sender{
  if([self hasDraft]){
    tabs.selectedSegment=currentView;
    status.stringValue=@"Commit this cell before changing views.";return;
  }
  currentView=tabs.selectedSegment;showRoutes.hidden=stageHeads||currentView!=0;[self refreshControls];
  enabled.hidden=YES;
  input.editable=currentView==0;
  [self refresh];[self layoutCamera];[self frame];
  if(tabs.selectedSegment==1)input.string=@"Arrangement overview";
  else [self selectX:col y:row];
}
// A silent trace uses the same warped event times as live playback. Keep
// the first visit to each launch so later loop passes never join unrelated paths.
-(void)previewRoutes{
  int serial=++routeSerial;
  routePreview=nil;
  if(player||tabs.selectedSegment!=2||!project)return;
  App *job=[self renderSnapshot];job->traceOnly=YES;job->previewBeats=32;
  dispatch_async(queue,^{
    @autoreleasepool {
      NSMutableDictionary *paths=[NSMutableDictionary dictionary];
      NSMutableArray *ordered=[NSMutableArray array];
      @try{
        try{
          if(![job render])return;
          for(const auto &e:job->events){
            if(e.beat>=32)break;
            if(e.x<0||e.span<=0||e.callerX<0||e.entryX<0)continue;
            NSArray *key=@[@(e.lane),@(e.callerX),@(e.callerY),@(e.entryX),@(e.entryY)];
            NSArray *path=paths[key];
            if(!path){
              if(paths.count>=128)continue;
              NSString *direction=e.dx>0?@"→":e.dx<0?@"←":e.dy>0?@"↓":@"↑";
              path=@[self->contract[@"parts"][e.lane%12],[NSMutableArray array],direction,
                     @[key[1],key[2]],@[key[3],key[4]],@(-1),@(e.lane).stringValue,[NSMutableArray array],@(e.launch)];
              paths[key]=path;[ordered addObject:path];
            }
            NSMutableArray *points=path[1];
            if([path[8] doubleValue]!=e.launch||points.count>=256)continue;
            NSArray *xy=@[@(e.x),@(e.y)];
            if(![points.lastObject isEqual:xy]){
              [points addObject:xy];
              [path[7] addObject:@(std::clamp((e.beat-e.launch)/e.span,0.,1.))];
            }
          }
        }catch(const std::exception&){return;}
      }@catch(NSException *ex){return;}
      dispatch_async(dispatch_get_main_queue(),^{
        if(serial!=self->routeSerial||self->player||self->currentView!=2)return;
        self->routePreview=[ordered copy];[self frame];
      });
    }
  });
}
-(void)refresh{
  [self previewRoutes];
  if(tabs.selectedSegment==1){
    NSMutableArray *parts=[NSMutableArray array],*blocks=[NSMutableArray array];
    for(NSDictionary *h in project[@"playheads"]){
      NSNumber *i=h[@"id"];
      [parts addObject:@[i,i.stringValue,contract[@"parts"][i.unsignedIntegerValue%12],h[@"sequence"]?:h[@"instrument"]]];
    }
    NSDictionary *song=project[@"song"];
    songLength=0;choice=0;part=-1;
    for(NSDictionary *section in song[@"timeline"]){
      NSString *name=section[@"scene"];
      NSMutableArray *entries=[NSMutableArray array];
      for(NSArray *lane in parts){
        NSString *k=[lane[0] stringValue];
        NSDictionary *o=section[@"overrides"][k];
        BOOL on=o?[o[@"enabled"] boolValue]:[song[@"scenes"][name] containsObject:lane[0]];
        [entries addObject:@[@(on),@(o!=nil),o[@"source"]?:song[@"entryCells"][name][k]?:@""]];
      }
      double start=songLength;songLength+=songedit::duration(section[@"beats"]);
      [blocks addObject:@[@(start),@(songLength),name,@(1+start/std::max(1.,[song[@"beatsPerBar"] doubleValue])).stringValue,entries]];
    }
    lanes=parts;sections=blocks;
    sendScene(grid,@{@"view":@"song",@"lanes":lanes,@"sections":sections},1);
    return;
  }
  NSMutableArray *tiles=[NSMutableArray array];
  for(id c in project[@"cells"]){
    NSString *s=c[@"source"];if(!s.length)continue;
    int x=[c[@"x"] intValue],y=[c[@"y"] intValue];
    if(x<0||x>=cols||y<0||y>=rows)continue;
    NSString *hue=@"",*mark=[s substringWithRange:[s rangeOfComposedCharacterSequenceAtIndex:0]];
    NSString *detail=@"";
    int hits=1;
    BOOL slide=NO;
    NSString *compact=[[s componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet] componentsJoinedByString:@""];
    int degree,used=0;
    const char *code=compact.UTF8String;
    if(sscanf(code,"note(%d%n",&degree,&used)==1 && (code[used]==','||code[used]==')') && degree>=-512 && degree<=512){
      static const int major[]={0,2,4,5,7,9,11};
      bool scaleMode=[project[@"bindings"] count]==1 && [project[@"bindings"][0][@"pitch"][@"mode"] isEqual:@"scaleDegree"];
      hue=contract[@"pitch"][scaleMode?major[(degree%7+7)%7]:(degree%12+12)%12];
      mark=@(degree).stringValue;
      s=[@"♪ " stringByAppendingString:mark];
      NSMutableArray *labels=[NSMutableArray array];
      for(NSString *field in [[compact stringByReplacingOccurrencesOfString:@")" withString:@""] componentsSeparatedByString:@","]){
        if([field hasPrefix:@"hits:"])hits=std::clamp([field substringFromIndex:5].intValue,1,256);
        if([field hasPrefix:@"slide:"])slide=[field substringFromIndex:6].doubleValue>0;
        if([field hasPrefix:@"accent:"]&&[field substringFromIndex:7].doubleValue>0)[labels addObject:@"accent"];
        if([field hasPrefix:@"step:"])[labels addObject:[field substringFromIndex:5]];
      }
      if(hits>1)[labels insertObject:[NSString stringWithFormat:@"×%d",hits] atIndex:0];
      if(slide)[labels addObject:@"slide"];
      detail=[labels componentsJoinedByString:@" · "];
    }else if([compact hasPrefix:@"rest("]&&[compact hasSuffix:@")"]){
      mark=@"–";s=[@"rest " stringByAppendingString:[compact substringWithRange:NSMakeRange(5,compact.length-6)]];
    }
    if([s hasPrefix:@"audioSlice("]){
      s=@"Slice";mark=@"≋";hue=contract[@"parts"][y%12];detail=[NSString stringWithFormat:@"Part %d",y+1];
    }
    if([s hasPrefix:@"flow("]){
      mark=[s containsString:@"left"]?@"←":[s containsString:@"down"]?@"↓":[s containsString:@"up"]?@"↑":@"→";
      if(tabs.selectedSegment==2)s=mark;
    }
    [tiles addObject:@{@"idx":@(y*cols+x),@"caption":s,@"mark":mark,@"detail":detail,@"hits":@(hits),@"slide":@(slide),@"kind":[c[@"source"] hasPrefix:@"flow("]?@"flow":@"code",@"hue":hue}];
  }
  NSMutableArray *clocks=[NSMutableArray array];
  for(NSDictionary *a in project[@"regions"])if(a[@"clock"]){
    try{
      auto r=regionClock(a,tempo);
      NSString *label=[NSString stringWithFormat:@"%.4g BPM",r.initial*tempo];
      if(r.initial!=r.target)label=[NSString stringWithFormat:@"%.4g → %.4g BPM",r.initial*tempo,r.target*tempo];
      [clocks addObject:@[@(r.x),@(r.y),@(r.width),@(r.height),label]];
    }catch(const std::exception&){status.stringValue=@"Invalid region clock";}
  }
  sendScene(grid,@{@"clocks":clocks,@"view":tabs.selectedSegment==2?@"flows":@"grid",@"cols":@(cols),@"rows":@(rows),@"tiles":tiles},1);
}
-(void)windowDidResize:(NSNotification*)n{
  if(!project)return;
  NSSize size=window.contentView.bounds.size;
  if(stageHeads){
    stageStrip.frame=NSMakeRect((size.width-1000)*.5,size.height-78,1000,34);
    studio_place(bar,0,0,size.width,40);studio_place(grid,12,83,size.width-24,size.height-130);
    [self layoutCamera];[self frame];return;
  }
  sidebar=std::clamp(sidebar,300.,std::max(300.,size.width-440));
  extra=std::clamp(extra,0.,std::max(0.,size.height-380));
  int width=size.width-sidebar,height=size.height-130;
  CGFloat left=width+25,w=sidebar-40;
  columnDivider.frame=NSMakeRect(width+13,47,10,height);
  rowDivider.frame=NSMakeRect(left,152+extra,w,8);
  editor.frame=NSMakeRect(left,200+extra,w,size.height-283-extra);
  commitButton.frame=NSMakeRect(left-1,161+extra,96,34);
  revert.frame=NSMakeRect(left+93,161+extra,76,34);
  enabled.frame=NSMakeRect(left+w-91,161+extra,94,34);
  inspector.frame=NSMakeRect(left-1,122+extra,w+2,30);
  controlPicker.frame=NSMakeRect(left-1,94+extra,w-140,26);
  setButton.frame=NSMakeRect(left+w-140,93+extra,62,29);
  rampButton.frame=NSMakeRect(left+w-78,93+extra,80,29);
  details.frame=NSMakeRect(left+5,43,w-8,49+extra);
  studio_place(bar,0,0,size.width,40);studio_place(grid,12,83,width,height);
  [self layoutCamera];[self frame];
}
-(void)layoutCamera{
  const double width=window.contentView.bounds.size.width-sidebar,height=window.contentView.bounds.size.height-130;
  auto &cam=cameras[currentView];
  if(currentView==1){
    scale=(width-158)*cam.zoom/std::max(1.,songLength);
    cam.x=std::clamp(cam.x,0.,std::max(0.,songLength*scale-(width-158)));
    cam.y=std::clamp(cam.y,0.,std::max(0.,58.+30.*lanes.count-height));
  }else{
    const double left=currentView==2?34:0,top=currentView==2?22:0;
    const double usableW=width-left,usableH=height-top;
    cw=usableW/cols*cam.zoom;ch=std::min(128.,usableH/rows)*cam.zoom;
    cam.x=std::clamp(cam.x,0.,std::max(0.,cols*cw-usableW));
    cam.y=std::clamp(cam.y,0.,std::max(0.,rows*ch-usableH));
    ox=left-cam.x;oy=top+std::max(0.,(usableH-ch*rows)/2)-cam.y;
  }
}
-(void)zoomBy:(int)direction x:(double)x y:(double)y{
  auto &cam=cameras[currentView];
  double previous=cam.zoom;
  if(!direction)cam=Camera{};
  else {
    cam.zoom=std::clamp(previous*(direction>0?1.25:.8),1.,32.);
    const double ratio=cam.zoom/previous;
    const double anchor=currentView==1?std::max(0.,x-158):currentView==2?std::max(0.,x-34):x;
    cam.x=(anchor+cam.x)*ratio-anchor;
    if(currentView!=1)cam.y=(y-oy)*ratio-y+(currentView==2?22:0);
  }
  [self layoutCamera];[self frame];
}
-(void)zoomView:(NSSegmentedControl*)sender{
  NSSize size=window.contentView.bounds.size;
  [self zoomBy:(int)sender.selectedSegment-1 x:(size.width-sidebar)/2 y:(size.height-130)/2];
  [self frame];
}
-(void)frame{
  double beat=std::max(0.,(player?player.currentTime:resumeFrame/48000.)*tempo/60);
  NSMutableArray *heads=[NSMutableArray array];
  if(stageHeads)[self performanceLabels];
  BOOL motion=player&&!NSWorkspace.sharedWorkspace.accessibilityDisplayShouldReduceMotion;
  NSMutableArray *trace=[NSMutableArray array];
  NSMutableDictionary *routes=[NSMutableDictionary dictionary];
  NSMutableDictionary *levels=[NSMutableDictionary dictionary];
  NSInteger index=inspector.indexOfSelectedItem;
  NSDictionary *head=index>=0?project[@"playheads"][index]:nil;
  const score::Event *last=nullptr;
  if(player&&player->engine->ready&&player.currentTime>=0)for(const auto &e:events){
    if(e.beat>beat)break;
    if(head&&e.lane==[head[@"id"] intValue])last=&e;
    if(e.span>0 && beat<e.launch+e.span){
      NSNumber *lane=@(e.lane);
      NSString *arrow=e.dx>0?@"→":e.dx<0?@"←":e.dy>0?@"↓":@"↑";
      if(!routes[lane])routes[lane]=@[contract[@"parts"][e.lane%12],[NSMutableArray array],arrow,
        @[@(e.callerX),@(e.callerY)],@[@(e.entryX),@(e.entryY)],@((beat-e.launch)/e.span),lane.stringValue,[NSMutableArray array]];
      NSMutableArray *path=routes[lane][1];
      NSArray *point=@[@(e.x),@(e.y)];
      if(![path.lastObject isEqual:point]){
        [path addObject:point];
        [routes[lane][7] addObject:@(std::clamp((e.beat-e.launch)/e.span,0.,1.))];
      }
    }
    if(motion&&currentView!=1&&e.x>=0&&e.y>=0&&e.lane>=0&&beat-e.beat<1.5&&trace.count<256)
      [trace addObject:@[@(e.x),@(e.y),contract[@"parts"][e.lane%12],@(1-(beat-e.beat)/1.5),@(e.dx),@(e.dy)]];
    if(beat>=e.beat+e.duration)continue;
    double phase=std::clamp((beat-e.beat)/e.duration,0.,1.);
    if(currentView==1){
      NSString *key=@(e.lane).stringValue;
      levels[key]=@(std::max([levels[key] doubleValue],1.-phase));continue;
    }
    [heads addObject:@[@(e.x),@(e.y),contract[@"parts"][e.lane%12],[NSString stringWithFormat:@"%d%@",e.lane,e.dx>0?@"→":e.dx<0?@"←":e.dy>0?@"↓":@"↑"],@(phase),@(e.dx),@(e.dy)]];
  }
  NSString *state=player.playing?@"Playing":player?@"Paused":@"Stopped";
  NSString *summary=head?[NSString stringWithFormat:@"%@   ·   %@\nStart (%@, %@)   %@",head[@"instrument"],state,head[@"x"]?:@0,head[@"y"]?:@0,head[@"direction"]?:@"right"]:@"No playheads";
  if(last){
    NSString *direction=last->dx>0?@"→":last->dx<0?@"←":last->dy>0?@"↓":@"↑";
    summary=[NSString stringWithFormat:@"%s   ·   %@\n%@ (%d, %d)   ·   Note %.4g\nBeat %.4g   ·   Hold %.4g",
      last->instrument.c_str(),state,direction,last->x,last->y,last->degree,last->beat+1,last->hold];
    if(extra>=16){
      NSMutableString *expanded=[summary mutableCopy];
      int count=0;
      for(auto &[key,value]:last->controls){
        if(++count>int(extra/16))break;
        [expanded appendFormat:@"\n%-13s %.5g",key.c_str(),value];
      }
      summary=expanded;
    }
  }
  if(![details.stringValue isEqual:summary])details.stringValue=summary;
  double displayBeat=beat+sceneOffset;
  if(player.playing&&follow.state==NSControlStateValueOn){
    if(currentView==1){
      double x=displayBeat*scale;
      if(x<cameras[1].x||x>cameras[1].x+window.contentView.bounds.size.width-sidebar-158)cameras[1].x=x;
    }else if(last)[self revealX:last->x y:last->y];
  }
  if(currentView==0&&showRoutes.state==NSControlStateValueOff)[routes removeAllObjects];
  if(tabs.selectedSegment==1){
    [self layoutCamera];
    sendScene(grid,@{@"left":@158,@"px":@(cameras[1].x),@"py":@(cameras[1].y),@"scale":@(scale),@"choice":@(choice),@"part":@(part),@"beat":@(displayBeat),@"levels":levels,@"running":@(player!=nil)});
  }else sendScene(grid,@{@"w":@(cw),@"h":@(ch),@"x":@(ox),@"y":@(oy),@"heads":heads,@"trace":trace,@"motion":@(motion),@"routes":(!player&&currentView==2&&routePreview)?routePreview:[routes objectsForKeys:[routes.allKeys sortedArrayUsingSelector:@selector(compare:)] notFoundMarker:@[]],@"selection":stageHeads?@[]:@[@(anchorX),@(anchorY),@(col),@(row)]});
  NSMutableDictionary *meter=[NSMutableDictionary dictionary];
  if(player&&motion)meter[@"pulse"]=@(beat-floor(beat));
  NSString *transportLabel=queuedFrame?[NSString stringWithFormat:@"%@   →   %.2f beats",queuedName,std::max(0.,queuedBeat-beat)]:[NSString stringWithFormat:@"%.1f BPM    Beat %.2f    Cell %d, %d",tempo,displayBeat+1,col,row];
  [meter addEntriesFromDictionary:@{@"label":transportLabel,@"running":@(player.playing)}];sendScene(bar,meter);
}
-(NSData*)render{return [self renderMaster:NO];}
-(NSData*)renderMaster:(BOOL)master{
  if(![project[@"playheads"] count]||!(tempo>=30&&tempo<=300))return nil;
  NSMutableDictionary *voices=[NSMutableDictionary dictionary];
  NSMutableDictionary *instruments=[NSMutableDictionary dictionary];
  for(id b in project[@"bindings"])instruments[b[@"id"]]=b;
  std::vector<score::Event> pending;
  NSDictionary *song=project[@"song"];
  bool rolling=!song&&bool(livePlan);
  NSDictionary *layout=project;
  if(rolling)for(NSDictionary *version in savedWindows)
    if(stream.begin<[version[@"until"] doubleValue]){layout=version;break;}
  // Structural edits restart the sequencer from beat zero, while the
  // server keeps sounding. Retain each pre-edit checkpoint for its prefix.
  std::map<int64_t,GridWindow> beforeRestart;
  std::map<int64_t,std::vector<score::Packet>> graphPrefix;
  if(rolling)for(NSUInteger i=0;i<savedWindows.count;++i){
    NSDictionary *v=savedWindows[i];
    if(![v[@"restartGrid"] boolValue]||[v[@"until"] doubleValue]!=stream.begin)continue;
    beforeRestart.emplace([v[@"untilFrame"] longLongValue],stream);
    bool reset=[v[@"rebuildGraph"] boolValue];
    if(reset&&outputConfig.sharedPort)throw std::runtime_error("Graph recovery requires private playback");
    if(!stream.begin){stream=GridWindow{};continue;}
    NSDictionary *next=i+1<savedWindows.count?savedWindows[i+1]:project;
    App *fresh=[self renderSnapshot];fresh->savedWindows=@[];
    NSMutableDictionary *doc=[project mutableCopy];
    for(NSString *key in @[@"cells",@"grid",@"sequences",@"regions",@"playheads"])
      if(next[key])doc[key]=next[key];
    fresh->project=doc;fresh->cols=[doc[@"grid"][@"width"] intValue];fresh->rows=[doc[@"grid"][@"height"] intValue];
    fresh->livePlan=std::make_shared<score::Plan>();
    if(![fresh render])throw std::runtime_error("Cannot replay structural edit");
    auto p=fresh->livePlan;
    while(std::any_cast<const GridWindow&>(p->checkpoint).begin<stream.begin){
      if(!p->more)throw std::runtime_error("Structural edit past grid end");
      if(reset)for(auto &c:p->cues)if(c.restore&&c.frame>=p->start&&c.frame<p->length){
        auto &prefix=graphPrefix[ ([v[@"untilFrame"] longLongValue]) ];
        if(prefix.size()>=2048)throw std::runtime_error("Oversized restore graph");
        prefix.push_back(c.message);
      }
      p=p->more();
    }
    stream=std::any_cast<const GridWindow&>(p->checkpoint);
  }
  NSArray *authoredCells=layout[@"cells"];
  int gridW=layout[@"grid"]?[layout[@"grid"][@"width"] intValue]:cols;
  int gridH=layout[@"grid"]?[layout[@"grid"][@"height"] intValue]:rows;
  bool running=false;
  if(rolling){
    if(!stream.begin)for(NSDictionary *cell in authoredCells){
      std::string text=[cell[@"source"] UTF8String];
      text.erase(std::remove_if(text.begin(),text.end(),[](unsigned char c){return std::isspace(c);}),text.end());
      if(text.find("spectral(")!=text.npos||text.find("vocode(")!=text.npos){
        stream.processing=true;
        int size=score::Processor::reserve(text);
        if(size&&size%playBlock)throw std::runtime_error("Unsupported FFT block size");
        stream.latency=std::max(stream.latency,size-playBlock);
      }
      if(text.rfind("recordAudio(",0)==0){
        auto take=score::Sequence::plannedTake(text);
        if(!take.duration)stream.runtimeTakes=true;
        if(!take.name.empty())stream.authoredTakes.insert(take.name);
        stream.longestTake=std::max(stream.longestTake,int(ceil(take.duration*60*48000/tempo)));
      }else if(text.find("recordAudio(")!=text.npos){
        // A function or a quoted edit may start its first capture in a later window.
        stream.runtimeTakes=true;
      }
    }
    livePlan->checkpoint=stream;
  }
  span=song?0:rolling?stream.begin+8:previewBeats;
  for(id section in song[@"timeline"])span+=songedit::duration(section[@"beats"]);
  if(traceOnly&&auditionEnd>0)span=auditionEnd;
  if(!(span>0&&(rolling||span<=2048||auditionEnd>0)))return nil;
  auto world=std::make_shared<score::World>();
  if(rolling)*world=stream.world;
  double retention=score::Sequence::number([(project[@"retention"]?:@64) description].UTF8String);
  if(!(retention>0))throw std::runtime_error("Expected positive phrase history retention");
  bool relationships=false;
  for(id c in authoredCells)if([c[@"source"] containsString:@"last("]||[c[@"source"] containsString:@"silent("]||[c[@"source"] containsString:@"density("]||[c[@"source"] containsString:@"follow("]||[c[@"source"] containsString:@"playWhenSilent("]||[c[@"source"] containsString:@"when("]||[c[@"source"] containsString:@"capture("])relationships=true;
  for(id section in song[@"timeline"])if([[section description] containsString:@"when("])relationships=true;
  if([[song[@"entryCells"] description] containsString:@"capture("]||[[song[@"entryCells"] description] containsString:@"when("])relationships=true;
  if(song)for(NSString *call in @[@"follow(",@"when(",@"last(",@"density(",@"silent(",@"playWhenSilent("])
    if([[song description] containsString:call]){relationships=true;break;}
  std::vector<score::Sequence::Response> responses;
  auto history=stream.held;
  if(relationships)for(NSDictionary *h in (layout[@"playheads"]?:project[@"playheads"])){
    history.try_emplace(std::to_string([h[@"id"] intValue]));
    if([h[@"sequence"] isKindOfClass:NSString.class])
      history.try_emplace(std::string(1,char(92))+[h[@"sequence"] UTF8String]);
  }
  // Later lanes may publish a take needed by an earlier reader. Repeat
  // only when the selected duration changes, from the same RNG/cursors.
  NSArray *heads=layout[@"playheads"]?:project[@"playheads"];
  bool crossSamples=false;
  if(heads.count>1)for(NSDictionary *cell in authoredCells)
    if([cell[@"source"] containsString:@"replayAudio"]||[cell[@"source"] containsString:@"chop"]){
      crossSamples=true;break;
    }
  bool sharedMusic=false;
  if(heads.count>1){
    NSString *arrangement=[song description];
    for(NSString *command in @[@"evolve",@"mod",@"harmony",@"groove",@".set",@".replace",@".transpose",@"place"]){
      if([arrangement containsString:command]){sharedMusic=true;break;}
      for(NSDictionary *cell in authoredCells)if([cell[@"source"] containsString:command]){sharedMusic=true;break;}
      if(sharedMusic)break;
    }
  }
  bool retryable=crossSamples||relationships||sharedMusic;
  std::shared_ptr<const score::SharedMusic> predicted;
  auto initialLanes=retryable?stream.lanes:decltype(stream.lanes){};
  auto initialHistory=retryable?history:decltype(history){};
  score::Sequence::History triggerForecast;
  auto forecast=world->recordings;
  score::SharedMusic::Stamp resolvedThrough{-INFINITY,0};
  size_t lastAdvance=0;
  for(size_t pass=0;;++pass){
    if(pass){
      if(pass-lastAdvance>2*heads.count+2|| (cancel&&cancel->load()))
        throw std::runtime_error("Unresolved recording, listener or shared score dependencies");
      pending.clear();responses.clear();running=false;
      world=std::make_shared<score::World>();
      if(rolling)*world=stream.world;
      world->recordings=forecast;
      stream.lanes=initialLanes;history=initialHistory;
    }
    world->entryOrder.clear();world->boundaries.clear();
    if(song){
      int order=INT_MIN;
      for(NSDictionary *h in (layout[@"playheads"]?:project[@"playheads"]))
        world->entryOrder[[h[@"id"] intValue]]=order++;
      double boundary=0;
      world->boundaries.insert(0);
      for(NSDictionary *section in song[@"timeline"]){
        boundary+=songedit::duration(section[@"beats"]);
        world->boundaries.insert(score::historyBeat(boundary));
      }
    }
    world->readShared=false;
    world->predicted=predicted;
    std::string missing,missingShared;
    size_t replyCount=0;
    std::set<int> publishedLanes;
    std::set<std::string> requestedTriggers;
    bool pendingCapture=false;
    std::exception_ptr captureError;
    for(NSDictionary *head in heads)try{
  pendingCapture=false;
  NSDictionary *pitch=nil,*defaults=nil;
  int lane=[head[@"id"] intValue];if(lane<0)return nil;
  for(id binding in project[@"bindings"])if([binding[@"id"] isEqual:head[@"instrument"]]){

    pitch=binding[@"pitch"];defaults=binding[@"defaults"];
    voices[@(lane)]=binding;
  }
  if(![@[@"raw",@"midi",@"scaleDegree",@"frequency",@"table",@"ratio",@"variant",@"nTet"] containsObject:pitch[@"mode"]])return nil;
  score::Sequence seq;seq.controlEvents=true;seq.world=world;seq.w=gridW;seq.h=gridH;seq.lane=lane;seq.mode=[pitch[@"mode"] UTF8String];
  for(id area in (layout[@"sequences"]?:project[@"sequences"]))if([area[@"id"] isEqual:head[@"sequence"]]){
    seq.x=[area[@"x"] intValue];seq.y=[area[@"y"] intValue];
    seq.w=[area[@"width"] intValue];seq.h=[area[@"height"] intValue];
  }
  NSDictionary *binding=voices[@(lane)];
  for(NSString *key in binding[@"controls"]){
    NSDictionary *rule=binding[@"controls"][key];
    seq.limits[key.UTF8String]={[(rule[@"min"]?:@(-48000)) doubleValue],[(rule[@"max"]?:@48000) doubleValue]};
  }
  seq.instrument=[head[@"instrument"] UTF8String];
  for(NSDictionary *other in project[@"bindings"]){
    std::string key=[other[@"id"] UTF8String];
    auto &tuning=seq.tunings[key];
    tuning.root=[other[@"pitch"][@"rootHz"] doubleValue];
    tuning.period=[(other[@"pitch"][@"period"]?:@2) doubleValue];
    tuning.divisions=[other[@"pitch"][@"divisions"] doubleValue];
    for(id ratio in other[@"pitch"][@"ratios"])tuning.ratios.push_back([ratio doubleValue]);
    tuning.hold=score::Sequence::number([(other[@"defaults"][@"hold"]?:@0.25) description].UTF8String);
    if([other[@"policy"] isEqual:@"persistent"])seq.persistentVoices.insert(key);
    seq.ranges[key];
    seq.pitchModes[key]=[other[@"pitch"][@"mode"] UTF8String];
    for(NSString *k in other[@"controls"]){
      NSDictionary *spec=other[@"controls"][k];
      if(id v=other[@"defaults"][k])seq.bindingDefaults[key][k.UTF8String]=score::Sequence::number([v description].UTF8String);
      NSString *port=spec[@"control"]?:k;
      if((![other[@"policy"] isEqual:@"persistent"]&&![other[@"policy"] isEqual:@"gated"])||
         [spec[@"rate"] isEqual:@"initial"]||[spec[@"rate"] isEqual:@"trigger"]||[port hasPrefix:@"t_"]||
         [port isEqual:other[@"pitch"][@"control"]]||[port isEqual:other[@"gate"][@"control"]]||
         [port isEqual:other[@"stop"][@"control"]]||[port isEqual:other[@"tempoControl"]]||
         [port isEqual:other[@"durationControl"]])seq.nonContinuous.emplace(key,k.UTF8String);
      seq.ranges[key][k.UTF8String]={[(spec[@"min"]?:@(-48000)) doubleValue],[(spec[@"max"]?:@48000) doubleValue]};
    }
  }
  for(NSDictionary *source in (layout[@"playheads"]?:project[@"playheads"])){
    int idn=[source[@"id"] intValue];seq.audioSources[std::to_string(idn)]=idn;
    if([source[@"sequence"] isKindOfClass:NSString.class]){
      std::string key=std::string("\\")+[source[@"sequence"] UTF8String];
      seq.sourceLanes[key].insert(idn);
      if(!seq.audioSources.emplace(key,idn).second)seq.audioSources[key]=-1;
    }
  }
  for(NSString *key in @[@"sequences",@"regions"])for(NSDictionary *area in (layout[key]?:project[key])){
    int x=[area[@"x"] intValue],y=[area[@"y"] intValue],w=[area[@"width"] intValue],h=[area[@"height"] intValue];
    if(x<0||y<0||w<1||h<1||x>gridW-w||y>gridH-h)throw std::runtime_error("Area outside grid");
    seq.areas[[area[@"id"] UTF8String]]={x,y,w,h};
    if([key isEqual:@"regions"]&&area[@"clock"])seq.clocks.push_back(regionClock(area,tempo));
  }
  seq.worldW=gridW;seq.worldH=gridH;
  if(relationships){
    seq.deferred=&responses;
    seq.triggerForecast=&triggerForecast;
    seq.requestedTriggers=&requestedTriggers;
    seq.pendingCapture=&pendingCapture;
    for(int idn:publishedLanes)seq.publishedParts.insert(std::to_string(idn));
    for(auto &[name,ids]:seq.sourceLanes)
      if(std::includes(publishedLanes.begin(),publishedLanes.end(),ids.begin(),ids.end()))
        seq.publishedParts.insert(name);
  }
  seq.retention=retention;seq.evictedThrough=stream.evictedThrough;seq.donors=history;seq.windowStart=rolling?stream.begin:0;
  seq.seed=[project[@"seed"] unsignedIntValue];
  seq.tick=score::Sequence::number([(project[@"tick"]?:@0.25) description].UTF8String);
  if(seq.tick<=0)return nil;
  seq.step=score::Sequence::number([(project[@"defaultStep"]?:@0.25) description].UTF8String);
  seq.hold=score::Sequence::number([(defaults[@"hold"]?:@0.25) description].UTF8String);
  seq.root=[pitch[@"rootHz"] doubleValue];seq.period=[(pitch[@"period"]?:@2) doubleValue];seq.divisions=[pitch[@"divisions"] doubleValue];
  for(id r in pitch[@"ratios"])seq.ratios.push_back([r doubleValue]);
  for(id c in authoredCells)seq.cells[{[c[@"x"] intValue],[c[@"y"] intValue]}]=[c[@"source"] UTF8String];
  NSString *dir=head[@"direction"];
  seq.dx=[dir isEqual:@"right"]-[dir isEqual:@"left"];seq.dy=[dir isEqual:@"down"]-[dir isEqual:@"up"];
  double start=0,cursor=0;
  bool active=false;
  auto finish=[&](){
    if(!active)return;
    seq.origin=start;
    if(![head[@"sequence"] isKindOfClass:NSString.class])throw std::runtime_error("Missing sequence");
    bool processed=false,wasVoc=false,hasPersistent=[binding[@"policy"] isEqual:@"persistent"];
    for(auto event:seq.run([head[@"x"] intValue],[head[@"y"] intValue],cursor-start,0,rolling?&stream.lanes[lane]:nullptr)){
      NSDictionary *base=event.instrument.empty()?defaults:instruments[@(event.instrument.c_str())][@"defaults"];
      if(event.x>=0&&[instruments[@(event.instrument.c_str())][@"policy"] isEqual:@"persistent"])hasPersistent=true;
      if(event.x>=0)for(NSString *key in base)if(![key isEqual:@"hold"]){
        event.controls.emplace(key.UTF8String,score::Sequence::number([base[key] description].UTF8String));
      }
      if(event.x>=0&&event.amp>=0)event.controls["amp"]=event.amp;
      if(event.processor){
        if(event.processor->mode!="off"){processed=true;wasVoc=event.processor->vocoder;}
        else if(wasVoc==event.processor->vocoder)processed=false;
      }
      event.beat+=start;event.launch+=start;
      event.audible=![head[@"audible"] isEqual:@NO];
      if(relationships&&event.x>=0){
        history[std::string("\\")+[head[@"sequence"] UTF8String]].push_back(event);
        history[std::to_string(lane)].push_back(event);
      }
      if(event.audible)pending.push_back(event);
    }
    bool continuing=rolling&&!stream.lanes[lane].stopped;
    running|=continuing;
    if(processed&&song){
      score::Event bypass{};bypass.beat=cursor;bypass.lane=lane;bypass.x=-10;
      bypass.processor=std::make_shared<score::Processor>();bypass.processor->mode="off";bypass.processor->vocoder=wasVoc;pending.push_back(bypass);
    }
    if(!continuing&&hasPersistent){
      score::Event off{};off.beat=cursor;off.lane=lane;off.x=-1;pending.push_back(off);
    }
    seq.entries.clear();
  };
  // A stage mute suppresses output while the playhead keeps advancing.
  // Otherwise muting the final lane terminates the rolling scheduler.
  if(!song){active=(rolling&&stageClock)||relationships||![head[@"audible"] isEqual:@NO];cursor=span;}
  for(NSDictionary *section in song[@"timeline"]){
    NSString *scene=section[@"scene"],*key=@(lane).stringValue;
    NSDictionary *override=section[@"overrides"][key];
    bool on=override?[override[@"enabled"] boolValue]:[song[@"scenes"][scene] containsObject:@(lane)];
    if(!on)finish();
    if(on&&!active)start=cursor;
    active=on;
    NSString *code=override?override[@"source"]:song[@"entryCells"][scene][key];
    if(on){
      if(seq.sceneSources.empty())for(NSString *parent in song[@"scenes"]){
        NSString *source=song[@"entryCells"][parent][key]?:@"";
        seq.sceneSources[parent.UTF8String]=source.UTF8String;
      }
      seq.sceneNames[cursor-start]=scene.UTF8String;
      seq.entries[cursor-start]=(code?:@"").UTF8String;
      seq.sectionLengths[cursor-start]=songedit::duration(section[@"beats"]);
    }
    cursor+=songedit::duration(section[@"beats"]);
    if(auditionEnd>0&&cursor>=auditionEnd){cursor=auditionEnd;break;}
  }
  finish();
  // Publish each completed lane before evaluating its dependants. Immediate
  // replies stay marked so only later scheduled strokes can trigger again.
  if(!responses.empty()){
    std::vector<score::Event> answers;
    for(auto &respond:responses)respond(history,answers);
    responses.clear();
    replyCount+=answers.size();
    if(replyCount>65536)throw std::runtime_error("Listener event limit");
    if(![head[@"audible"] isEqual:@NO])for(auto &answer:answers){
      NSDictionary *base=instruments[@(answer.instrument.c_str())][@"defaults"];
      for(NSString *key in base)if(![key isEqual:@"hold"])
        answer.controls.emplace(key.UTF8String,score::Sequence::number([base[key] description].UTF8String));
      if(answer.amp>=0)answer.controls["amp"]=answer.amp;
      if(answer.x>=0){
        history[std::to_string(lane)].push_back(answer);
        history[std::string(1,char(92))+[head[@"sequence"] UTF8String]].push_back(answer);
      }
      pending.push_back(std::move(answer));
    }
  }
  publishedLanes.insert(lane);
    }catch(const score::MissingSharedValue &e){
      if(!sharedMusic)throw;
      missingShared=e.what();
    }catch(const score::MissingTake &e){
      responses.clear();
      if(!crossSamples)throw;
      missing=e.what();
    }catch(const std::runtime_error &){
      // Replay rows from a later lane may not exist on this pass. Finish
      // publishing the other lanes, then retry only if history changes.
      if(!pendingCapture||requestedTriggers.empty())throw;
      responses.clear();
      if(!captureError)captureError=std::current_exception();
    }
    // A listener can advance the same pattern or RNG as an ordinary cell.
    // Re-evaluate from the original cursors if a later lane supplied new
    // primary onsets. Never feed replies back into the triggering generation.
    bool changed=false;
    // A later-scheduled lane can publish a shared value at an earlier musical beat.
    // Re-run with its time-stamped writes until the published history agrees.
    if(sharedMusic&&(world->readShared||predicted||!world->writes.empty()||!world->transpositions.empty())){
      if(!predicted||!(*predicted==*world)){
        if(predicted){
          auto next=predicted->firstDifference(*world);
          if(std::isfinite(next.first)&&next>resolvedThrough){
            resolvedThrough=next;
            lastAdvance=pass;
          }
        }
        predicted=std::make_shared<const score::SharedMusic>(*world);
        changed=true;
      }else if(!missingShared.empty())throw score::MissingSharedValue(missingShared);
    }
    world->predicted.reset();
    for(auto &sourcePart:requestedTriggers){
      auto &notes=history.at(sourcePart);
      auto same=[](const score::Event &a,const score::Event &b){
        return a.beat==b.beat&&a.lane==b.lane&&a.replayRow==b.replayRow&&a.audible==b.audible&&a.reply==b.reply&&a.queuedStroke==b.queuedStroke&&
               a.instrument==b.instrument&&a.hz==b.hz&&a.transpose==b.transpose&&
               a.degree==b.degree&&a.hold==b.hold&&a.amp==b.amp&&a.controls==b.controls;
      };
      auto it=triggerForecast.find(sourcePart);
      if(it==triggerForecast.end()||!std::equal(notes.begin(),notes.end(),it->second.begin(),it->second.end(),same)){
        triggerForecast[sourcePart]=notes;changed=true;
      }
    }
    if(captureError&&!changed)std::rethrow_exception(captureError);
    if(!crossSamples){
      if(changed)continue;
      world->sampleDurations.clear();break;
    }
    score::RecordingHistory actual=rolling?stream.world.recordings:score::RecordingHistory{};
    for(auto &event:pending)if(event.x==-4)actual[event.effect][event.beat]=event.duration;
    bool consistent=missing.empty();
    for(auto &[key,at,length]:world->sampleDurations){
      auto observed=score::recordedLength(actual,key,at);
      if(observed>0&&observed!=length){consistent=false;break;}
    }
    if(consistent&&changed){forecast=std::move(actual);continue;}
    if(consistent){
      world->sampleDurations.clear();world->recordings=std::move(actual);break;
    }
    if(actual==forecast)throw std::runtime_error(missing.empty()?"Conflicting recording durations":missing);
    forecast=std::move(actual);
  }
  std::stable_sort(pending.begin(),pending.end(),[](const auto &a,const auto &b){
    if(a.beat!=b.beat)return a.beat<b.beat;
    if(a.queuedStroke!=b.queuedStroke)return a.queuedStroke;
    if(a.reply!=b.reply)return !a.reply;
    return !a.reply&&a.lane<b.lane;
  });
  if(!song&&(!rolling||!running))for(auto &e:pending)if(e.x==-5)span=std::max(span,e.beat+e.duration);
  if(!rolling&&span>2048&&!auditionEnd)return nil;
  if(traceOnly){
    events=std::move(pending);
    return [NSData data];
  }
  if(livePlan)for(NSDictionary *cell in authoredCells){
    NSString *source=cell[@"source"];
    if([source containsString:@"ramp"]||[source containsString:@"modulate"]){livePlan->trackGates=true;break;}
  }
  if(livePlan){livePlan->stockReady=!outputConfig.silent;livePlan->warmUntil=warmUntil;livePlan->useSamples=recordings.count&&warmUntil>0;}
  std::vector<double> oscStarts;
  NSData *result=renderSC(pending,tempo,voices,instruments,project[@"effects"],span,master?printBlock:playBlock,master,cancel,livePlan.get(),rolling?&stream:nullptr,livePlan&&outputConfig.sharedPort&&sharedSlots?sharedSlots:recording::Arena::count,livePlan&&outputConfig.sharedPort,nil,livePlan&&outputConfig.enabled?&oscStarts:nullptr,project[@"audioFiles"],portableRoot?:documentURL.URLByDeletingLastPathComponent);
  if(livePlan&&result){
    int beatsInBar=song?std::clamp([song[@"beatsPerBar"] intValue],1,32):4;
    if(countIn&&!stream.begin)for(int i=beatsInBar;i>0;--i){
      score::Packet m;m.text("/s_new");m.text(",siiisf");m.text("boustroCountIn");
      m.integer(-1);m.integer(1);m.integer(0);m.text("freq");m.real(i==beatsInBar?1600:1050);
      livePlan->cues.push_back({-llround(i*60.*48000/tempo),m,false});
    }
    if(outputConfig.enabled){
      double spb=60./tempo;
      std::map<int,std::string> sequences;
      for(NSDictionary *h in project[@"playheads"])sequences[[h[@"id"] intValue]]=[h[@"sequence"] UTF8String];
      size_t rampIndex=0;
      for(auto &e:pending){
        int kind=e.x>=0?0:e.x==-9?1:e.x==-6?2:e.x==-3?3:e.x==-8?4:e.x==-2?5:e.x==-1?6:-1;
        if(kind<0)continue;
        double initial=(kind==3||kind==5)?oscStarts.at(rampIndex++):e.degree;
        if(e.instrument.empty()&&voices[@(e.lane)])e.instrument=[voices[@(e.lane)][@"id"] UTF8String];
        auto packet=outputConfig.encode(kind,e,spb,sequences[e.lane],initial);
        if(!packet.bytes.empty())livePlan->external.push_back({llround(e.beat*spb*48000),std::move(packet),false});
      }
      livePlan->silence=outputConfig.encode(7,score::Event{},spb);
    }
    if(warmUntil){
      // Keep output muted to the first complete processing block after the
      // saved frame, including the score's spectral alignment latency.
      int64_t reveal=((warmUntil+livePlan->latency+playBlock-1)/playBlock)*playBlock;
      if(reveal>=livePlan->start&&reveal<livePlan->length){
        score::Packet gate;gate.text("/n_free");gate.text(",i");gate.integer(901);
        livePlan->cues.push_back({reveal,gate,true,0,{},false});
        if(outputConfig.sharedPort){
          score::Packet prior;prior.text("/n_free");prior.text(",i");prior.integer(902);
          livePlan->cues.push_back({reveal,prior,true,0,{},false});
        }
      }
    }
    livePlan->seal();
    if(rolling&&savedWindows.count){
      // An edit changes the future of the current window. Keep its already
      // dispatched audio prefix while carrying the final revision forward.
      const auto &initial=std::any_cast<const GridWindow&>(livePlan->checkpoint);
      for(NSDictionary *version in [savedWindows reverseObjectEnumerator]){
        if(!version[@"untilFrame"]||[version[@"until"] doubleValue]!=initial.begin)continue;
        App *prior=[self renderSnapshot];
        prior->savedWindows=@[];prior->stream=initial;
        auto checkpoint=beforeRestart.lower_bound([version[@"untilFrame"] longLongValue]);
        if(checkpoint!=beforeRestart.end())prior->stream=checkpoint->second;
        NSMutableDictionary *doc=[project mutableCopy];
        for(NSString *key in @[@"cells",@"grid",@"sequences",@"regions",@"playheads"])
          if(version[key])doc[key]=version[key];
        prior->project=doc;prior->cols=[doc[@"grid"][@"width"] intValue];
        prior->rows=[doc[@"grid"][@"height"] intValue];
        prior->livePlan=std::make_shared<score::Plan>();
        if(![prior renderMaster:NO])throw std::runtime_error("Cannot restore prior grid revision");
        auto cut=[version[@"untilFrame"] longLongValue];
        bool reset=[version[@"rebuildGraph"] boolValue];
        if(reset&&(![version[@"restartGrid"] boolValue]||outputConfig.sharedPort))throw std::runtime_error("Invalid grid graph reset");
        score::Timeline::retainPlayed(prior->livePlan,livePlan,cut,reset?&graphPrefix[cut]:nullptr);
      }
    }
    // Retain cell histories only. Scheduling and graphics never share mutable state.
    score::World gridHistory;
    gridHistory.writes=world->writes;gridHistory.edits=world->edits;gridHistory.transpositions=world->transpositions;
    livePlan->evolution=std::move(gridHistory);
    if(rolling){
      std::stable_sort(livePlan->external.begin(),livePlan->external.end(),[](auto &a,auto &b){return a.frame<b.frame;});
      for(auto &e:pending)if(e.x>=0)stream.visible.push_back(e);
      livePlan->display=stream.visible;
      if(running){
        // Retain enough of the preceding window for pause inside the send horizon.
        auto tail=[&](auto &dest,const auto &src){
          dest.clear();
          for(auto &c:src)if(c.frame>=livePlan->length-48000)dest.push_back(c);
        };
        tail(stream.overlap,livePlan->cues);
        tail(stream.external,livePlan->external);
        auto &v=stream.visible;
        v.erase(std::remove_if(v.begin(),v.end(),[&](auto &e){return e.beat+e.duration<span-3;}),v.end());
        auto prune=[&](auto &timeline){
          auto i=timeline.lower_bound(span);
          if(i!=timeline.begin())timeline.erase(timeline.begin(),std::prev(i));
        };
        for(auto &it:world->recordings)prune(it.second);
        auto pruneShared=[&](auto &bank){
          for(auto &[name,history]:bank){
            auto next=history.lower_bound({score::historyBeat(span),INT_MIN});
            if(next!=history.begin())history.erase(history.begin(),std::prev(next));
          }
        };
        pruneShared(world->evolution);
        pruneShared(world->modulators);
        pruneShared(world->harmony);
        pruneShared(world->grooves);
        pruneShared(world->transpositions);
        pruneShared(world->writes);
        for(auto &cell:world->edits)for(auto &field:cell.second)prune(field.second);
        if(relationships){
          std::vector<double> onsets;
          for(auto &[key,notes]:history)if(!key.empty()&&key.front()!=char(92))
            for(auto &e:notes)if(e.beat>=span-retention&&e.beat<span)onsets.push_back(e.beat);
          if(onsets.size()>65536){
            auto cut=onsets.end()-65537;
            std::nth_element(onsets.begin(),cut,onsets.end());
            stream.evictedThrough=*cut;
          }
          for(auto &[name,notes]:history){
            notes.erase(std::remove_if(notes.begin(),notes.end(),[&](auto &e){
              return e.beat<=stream.evictedThrough||e.beat<span-retention-1e-9;
            }),notes.end());
          }
          stream.held=std::move(history);
        }
        stream.world=*world;stream.begin=span;
        App *templateJob=[self renderSnapshot];
        templateJob->stream=std::move(stream);
        livePlan->more=[templateJob](){
          App *next=[templateJob renderSnapshot];
          next->stream=templateJob->stream;
          next->livePlan=std::make_shared<score::Plan>();
          if(![next render])throw std::runtime_error("Cannot schedule next grid window");
          return next->livePlan;
        };
      }else livePlan->length+=48000+livePlan->latency;
    }
  }
  if(!master && result){
    pending.erase(std::remove_if(pending.begin(),pending.end(),[](auto &e){return e.x<0;}),pending.end());
    events=std::move(pending);
  }
  return result;
}
-(void)testOSC{
  int receiver=socket(AF_INET,SOCK_DGRAM,0);
  sockaddr_in addr{};addr.sin_family=AF_INET;addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
  socklen_t length=sizeof(addr);
  if(receiver<0||bind(receiver,(sockaddr*)&addr,length)||getsockname(receiver,(sockaddr*)&addr,&length))exit(75);
  outputConfig=score::Output{};
  outputConfig.enabled=outputConfig.silent=true;outputConfig.port=ntohs(addr.sin_port);
  outputConfig.routes[0]={"note","/test/live","head degree param:amp beat"};
  outputConfig.validate();countIn=NO;
  [self prepareAudio:nil];
  __block int count=0,ticks=0;
  __block double start=0;
  [NSTimer scheduledTimerWithTimeInterval:.01 repeats:YES block:^(NSTimer *timer){
    if(++ticks>850)exit(76);
    char bytes[1024]={};
    auto n=recv(receiver,bytes,sizeof(bytes),MSG_DONTWAIT);
    if(n<=0)return;
    if(count==3){
      if(strcmp(bytes,"/boustro/stop"))exit(77);
      close(receiver);[timer invalidate];self->dirty=NO;
      puts("OSC receiver verified custom note fields, beat timing, live edit and stop");
      [NSApp terminate:nil];return;
    }
    if(!count){
      start=score::monotonic();
      [self selectX:2 y:0];self->input.string=@"note(5)";[self commit:nil];
    }
    score::Packet expected;
    expected.text("/test/live");expected.text(",ifff");expected.integer(0);
    expected.real(count==0?0:count==1?2:5);expected.real(.12);expected.real(count);
    if(n!=expected.bytes.size()||memcmp(bytes,expected.bytes.data(),n))exit(78);
    if(fabs(score::monotonic()-start-count*60./self->tempo)>.08)exit(79);
    if(++count==3)[self stopPlayback];
  }];
}
-(void)runLiveTest{
  if([NSProcessInfo.processInfo.arguments containsObject:@"--test-meter"]){
    NSString *name=NSProcessInfo.processInfo.arguments.lastObject;
    NSString *testDoc=NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_DOCUMENT"];
    [self load:testDoc?[NSURL fileURLWithPath:testDoc]:[NSBundle.mainBundle URLForResource:name withExtension:@"json"]];
    if(![window.title hasSuffix:[name stringByAppendingString:@".json"]])exit(69);
    NSString *testPort=NSProcessInfo.processInfo.environment[@"BOUSTRO_ISOLATED_TEST_PORT"];
    if(testPort){
      outputConfig.sharedPort=testPort.intValue;
      int block=[NSProcessInfo.processInfo.environment[@"BOUSTRO_SHARED_TEST_BLOCK"] intValue]?:64;
      if(block!=32&&block!=64&&block!=128&&block!=256)exit(249);
      requestedBlock=block;
    }
    if([NSProcessInfo.processInfo.arguments containsObject:@"--resume-test"])resumeFrame=llround(19.25*2880000/tempo);
    BOOL archiveTest=[NSProcessInfo.processInfo.arguments containsObject:@"--archive-test"];
    NSString *restartPath=NSProcessInfo.processInfo.environment[@"BOUSTRO_RESTART_TEST"];
    __block int archiveStage=0;
    BOOL archiveWriter=[NSProcessInfo.processInfo.arguments containsObject:@"--archive-writer"];
    __block NSData *savedTake=nil;
    __block size_t savedSlot=0;
    if(archiveTest&&restartPath&&[NSProcessInfo.processInfo.arguments containsObject:@"--read-checkpoint"]){
      [self load:[NSURL fileURLWithPath:restartPath]];
      if(!recordings.count||!resumeFrame)exit(231);
      restoreAudio=!testPort;archiveStage=2;
    }
    BOOL rebuild=[NSProcessInfo.processInfo.arguments containsObject:@"--rebuild-test"];
    BOOL sharedTails=[NSProcessInfo.processInfo.arguments containsObject:@"--shared-tails"];
    BOOL parkTest=[NSProcessInfo.processInfo.arguments containsObject:@"--park-test"];
    BOOL restartDSP=[NSProcessInfo.processInfo.arguments containsObject:@"--dsp-restart"];
    BOOL compare=[NSProcessInfo.processInfo.arguments containsObject:@"--mix-test"];
    BOOL whole=compare&&[NSProcessInfo.processInfo.arguments containsObject:@"--whole-mix"];
    BOOL gridHistory=whole&&[NSProcessInfo.processInfo.arguments containsObject:@"--grid-history-test"];
    BOOL handoffMix=whole&&[NSProcessInfo.processInfo.arguments containsObject:@"--handoff-mix"];
    BOOL historyTest=(gridHistory&&!handoffMix)||(whole&&[NSProcessInfo.processInfo.arguments containsObject:@"--history-test"]);
    BOOL reference=compare&&[NSProcessInfo.processInfo.arguments containsObject:@"--reference"];
    NSString *testDir=NSProcessInfo.processInfo.environment[@"BOUSTRO_RECOVERY_TEST"];
    NSString *external=[testDir stringByAppendingPathComponent:@"testRoom.scsyndef"];
    BOOL externalRoom=compare&&[NSFileManager.defaultManager fileExistsAtPath:external];
    if(externalRoom){
      // A temporary, process-local entry exercises the normal import loader.
      NSUserDefaults *defaults=NSUserDefaults.standardUserDefaults;
      NSMutableDictionary *args=[[defaults volatileDomainForName:NSArgumentDomain] mutableCopy]?:[NSMutableDictionary dictionary];
      args[@"ImportedFiles"]=@{external:@"testRoom"};
      [defaults setVolatileDomain:args forName:NSArgumentDomain];
    }
    BOOL diffuseTest=[NSProcessInfo.processInfo.arguments containsObject:@"--diffuse-state"];
    BOOL fftTest=[NSProcessInfo.processInfo.arguments containsObject:@"--fft-state"];
    BOOL hallTest=[NSProcessInfo.processInfo.arguments containsObject:@"--hall-state"];
    BOOL roomTest=[NSProcessInfo.processInfo.arguments containsObject:@"--room-state"];
    BOOL echoTest=[NSProcessInfo.processInfo.arguments containsObject:@"--echo-state"];
    BOOL modalTest=[NSProcessInfo.processInfo.arguments containsObject:@"--modal-state"];
    BOOL tapeTest=fftTest||hallTest||roomTest||echoTest||modalTest||[NSProcessInfo.processInfo.arguments containsObject:@"--tape-state"];
    BOOL gutterTest=[NSProcessInfo.processInfo.arguments containsObject:@"--gutter-state"];
    BOOL unitTest=diffuseTest||tapeTest||gutterTest||[NSProcessInfo.processInfo.arguments containsObject:@"--unit-test"];
    BOOL crash=[NSProcessInfo.processInfo.arguments containsObject:@"--crash-test"];
    BOOL disk=[NSProcessInfo.processInfo.arguments containsObject:@"--recovery-test"];
    if(disk){
      [self recoverPerformance:nil];
      if(!resumeFrame||!restoreAudio)exit(237);
      if(handoffMix&&reference){resumeFrame=serverStart;unitArchive=nil;}
      if(historyTest&&reference){resumeFrame=0;restoreAudio=NO;unitArchive=nil;}
    }
    BOOL chain=[NSProcessInfo.processInfo.arguments containsObject:@"--chain-test"];
    BOOL tailCrash=[NSProcessInfo.processInfo.arguments containsObject:@"--tail-crash"];
    BOOL tailPause=[NSProcessInfo.processInfo.arguments containsObject:@"--tail-pause"];
    BOOL longTail=tailPause||tailCrash||[NSProcessInfo.processInfo.arguments containsObject:@"--long-tail"];
    BOOL tails=longTail||[NSProcessInfo.processInfo.arguments containsObject:@"--tail-test"];
    BOOL restartReplay=restartDSP&&[NSProcessInfo.processInfo.arguments containsObject:@"--private-replay"];
    BOOL continued=restartDSP&&[self acceptContinuation];
    if(restartDSP&&!continued&&NSProcessInfo.processInfo.environment[@"BOUSTRO_CONTINUE"])exit(236);
    if(longTail||(chain&&!disk)||(handoffMix&&crash)){
      NSMutableDictionary *defaults=project[@"effects"][0][@"defaults"];
      defaults[@"midDecay"]=@21;defaults[@"bassDecay"]=@21;
    }
    if(tapeTest&&!fftTest&&crash){
      for(NSDictionary *item in stockLibrary()[@"returns"]){
        if([item[@"binding"][@"synthDef"] isEqual:(hallTest?@"boustroLongHall":roomTest?@"boustroSharedRoom":echoTest?@"boustroEcho":modalTest?@"boustroTunedBody":@"boustroTapeDamage")]){
          NSMutableDictionary *fx=[item[@"binding"] mutableCopy];fx[@"id"]=@"smallHall";
          if(externalRoom&&roomTest){fx[@"synthDef"]=@"testRoom";fx[@"file"]=external;}
          project[@"effects"]=@[fx];break;
        }
      }
    }
    if(unitTest&&!diffuseTest&&!tapeTest&&crash){
      [self assignVoice:gutterTest?stockLibrary()[@"banks"][@"GutterSynth"][@"gutterBody"]:stockLibrary()[@"banks"][@"Galdr"][@"galdrWhiteout"]];
      dirty=NO;
    }
    if(chain&&!disk){
      for(NSMutableDictionary *c in project[@"cells"])
        c[@"source"]=[c[@"x"] intValue]%3?@"note(49, step:1)":@"send(\\smallHall, 0.85)";
      [self selectX:0 y:0];
    }
    if(whole&&(echoTest||externalRoom)&&crash)project[@"song"]=@{@"beatsPerBar":@4,@"scenes":@{@"Pulse":@[@0],@"Tail":@[]},@"timeline":@[@{@"scene":@"Pulse",@"beats":@8},@{@"scene":@"Tail",@"beats":@2},@{@"scene":@"Pulse",@"beats":@6}]};
    if((handoffMix&&crash)||parkTest||tails||(crash&&(!whole||echoTest||externalRoom))||(restartDSP&&!continued&&!restartReplay)){
      NSArray *src=@[@"send(\\smallHall, 0.85)",unitTest?@"note(49, hold:6, step:7)":tailCrash?@"note(49, step:10)":tails?@"note(49, step:60)":@"note(49, step:7)",tailCrash?@"note(49, step:20)":@"stop()"];
      for(NSMutableDictionary *c in project[@"cells"]){
        int x=[c[@"x"] intValue];
        if(handoffMix){
          NSArray *hits=@[@"send(\\smallHall, 0.85)",@"note(49, step:10)",@"note(49, step:5)",@"note(49, step:5)",@"note(49, step:8)",@"stop()"];
          c[@"source"]=hits[x];continue;
        }
        c[@"source"]=fftTest&&x==0?@"vocode(\\fft,size:2048,freeze:3/2)":tapeTest&&x>0?@"note(49, step:1/2)":x<3?src[x]:@"stop()";
      }
      [self selectX:0 y:0];
    }
    if(rebuild){
      NSURL *file=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString]];
      if([name isEqual:@"first-reverb"]){
        NSArray *src=@[@"send(\\smallHall, 0.85)",@"note(49, step:7)",@"stop()"];
        for(NSMutableDictionary *c in project[@"cells"]){
          int x=[c[@"x"] intValue];c[@"source"]=x<3?src[x]:@"stop()";
        }
      }
      if(testPort)playBlock=requestedBlock; // fixture is saved before the first Play
      int64_t target=llround(2.1*2880000/tempo);
      if(sharedTails){
        // Two old graphs each excite a different hall before their cut.
        // The active graph stays dry until beat four.
        NSMutableArray *history=[NSMutableArray array];
        for(int i=0;i<3;i++){
          NSArray *notes=@[@"send(\\smallHall, 0.85)",i==0?@"note(49,step:7)":i==1?@"wait(1)":@"wait(4)",
                           i?@"note(49,step:7)":@"stop()",@"stop()"];
          for(NSMutableDictionary *cell in project[@"cells"]){
            int x=[cell[@"x"] intValue];cell[@"source"]=x<4?notes[x]:@"stop()";
          }
          if(i<2){
            int64_t cut=i?48000:24000;
            [history addObject:@{@"project":[self renderSnapshot]->project,@"start":@(serverStart),
              @"cut":@(cut),@"block":@(playBlock),@"seed":@1,@"windows":@[]}];
            serverStart=cut;
          }
        }
        wetHistory=@{@"graphs":history};
        project[@"effects"]=@[];
        for(NSMutableDictionary *cell in project[@"cells"])
          if([cell[@"x"] intValue]==0)cell[@"source"]=@"n=0";
      }
      if(![self writeSnapshot:file frame:target])exit(213);
      [self load:file];[NSFileManager.defaultManager removeItemAtURL:file error:nil];
      if(testPort&&!restoreAudio)[self toggleRestoreAudio:nil];
      if(!restoreAudio||resumeFrame!=target)exit(214);
    }
    BOOL dynamicBank=[NSProcessInfo.processInfo.arguments containsObject:@"--dynamic-bank"];
    if(dynamicBank){
      NSArray *sources=@[@"n=1+((beat/8)%2)",@"recordAudio(\\swell,beats:n)",@"note(0,step:3)",
                         @"replayAudio(\\swell,speed:2)",@"note(4,step:5-n/2)"];
      for(NSMutableDictionary *cell in project[@"cells"]){
        int x=[cell[@"x"] intValue];
        cell[@"source"]=x<sources.count?sources[x]:@"unused=0";
      }
    }
    if([NSProcessInfo.processInfo.arguments containsObject:@"--reader-first"]){
      project[@"sequences"]=@[@{@"id":@"melody",@"x":@0,@"y":@0,@"width":@4,@"height":@1},
                              @{@"id":@"answer",@"x":@4,@"y":@0,@"width":@4,@"height":@1}];
      NSMutableDictionary *head=[project[@"playheads"][0] mutableCopy];
      head[@"id"]=@1;head[@"sequence"]=@"answer";head[@"x"]=@4;
      [project[@"playheads"] insertObject:head atIndex:0];
      NSArray *sources=@[@"n=1+((beat/8)%2)",@"recordAudio(\\swell,beats:n)",@"note(0,step:3)",@"note(4,step:5)",
                         @"rest(3)",@"replayAudio(\\swell,speed:2)",@"rest(8-(beat%8))",@"unused=0"];
      for(NSMutableDictionary *cell in project[@"cells"])cell[@"source"]=sources[[cell[@"x"] intValue]];
    }
    BOOL growth=[NSProcessInfo.processInfo.arguments containsObject:@"--grow-bank"];
    if(growth&&!disk){
      for(NSMutableDictionary *cell in project[@"cells"]){
        int x=[cell[@"x"] intValue];
        cell[@"source"]=x%2?(x==1?@"note(0,step:8)":@"note(4,step:1)"):@"recordAudio(\\swell,beats:1)";
      }
    }
    BOOL shortBank=[NSProcessInfo.processInfo.arguments containsObject:@"--short-bank"];
    if(shortBank&&!disk){
      cols=3;project[@"grid"][@"width"]=@3;project[@"sequences"][0][@"width"]=@3;
      project[@"cells"]=[[project[@"cells"] subarrayWithRange:NSMakeRange(0,3)] mutableCopy];
      project[@"cells"][1][@"source"]=@"note(2, step:1/2)";
      project[@"cells"][2][@"source"]=@"note(4, step:1/2)";
      if([NSProcessInfo.processInfo.arguments containsObject:@"--window-bank"]){
        // Place a fresh attack inside the final 5% of the take so a
        // missing continuation cannot pass as the gap between notes.
        project[@"cells"][1][@"source"]=@"note(2, step:24/25)";
        project[@"cells"][2][@"source"]=@"note(4, step:1/25)";
      }
    }
    BOOL wetBank=[NSProcessInfo.processInfo.arguments containsObject:@"--wet-bank"];
    BOOL fallingBank=[NSProcessInfo.processInfo.arguments containsObject:@"--falling-bank"];
    if(!disk&&(wetBank||fallingBank)){
      if(wetBank){
        for(NSDictionary *item in stockLibrary()[@"returns"])if([item[@"binding"][@"synthDef"] isEqual:@"boustroDiffuseHall"]){
          NSMutableDictionary *fx=[item[@"binding"] mutableCopy];fx[@"id"]=@"smallHall";
          NSMutableDictionary *parameters=[fx[@"defaults"] mutableCopy];parameters[@"midDecay"]=@18;
          fx[@"defaults"]=parameters;project[@"effects"]=@[fx];break;
        }
      }
      for(NSMutableDictionary *c in project[@"cells"])if([c[@"x"] intValue]==3)
        c[@"source"]=wetBank?@"send(\\smallHall, 0.85)":@"vocode(\\fft,source:0,size:2048,amount:0)";
    }
    BOOL privateReplay=!testPort&&compare&&testDir&&[NSProcessInfo.processInfo.arguments containsObject:@"--private-replay"];
    if(privateReplay){
      int n=[NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_REPLAY_BLOCK"] intValue];
      if(n!=0&&n!=64&&n!=128)exit(249);
      requestedBlock=n;
    }
    BOOL replaySwap=(testPort||privateReplay)&&[NSProcessInfo.processInfo.arguments containsObject:@"--replay-swap"];
    BOOL reverseSwap=replaySwap&&[NSProcessInfo.processInfo.arguments containsObject:@"--reverse-swap"];
    BOOL dualReplay=replaySwap&&[NSProcessInfo.processInfo.arguments containsObject:@"--dual-replay"];
    BOOL captureReplay=replaySwap&&[NSProcessInfo.processInfo.arguments containsObject:@"--capture-replay"];
    BOOL lateCapture=privateReplay&&captureReplay&&[NSProcessInfo.processInfo.arguments containsObject:@"--late-capture"];
    BOOL repeatSwap=captureReplay&&testPort&&[NSProcessInfo.processInfo.arguments containsObject:@"--repeat-swap"];
    if(dualReplay&&!continued){
      NSMutableDictionary *second=[project[@"playheads"][0] mutableCopy];
      second[@"id"]=@1;second[@"x"]=captureReplay?@4:@3;
      [project[@"playheads"] addObject:second];
    }
    if(replaySwap&&!continued)for(NSMutableDictionary *cell in project[@"cells"]){
      int x=[cell[@"x"] intValue];
      if(x==0)cell[@"source"]=@"recordAudio(\\long,beats:2)";
      if(x==1)cell[@"source"]=@"note(0,step:2,hold:2)";
      if(captureReplay&&x==1)cell[@"source"]=@"note(0,step:2,hold:7/4)";
      if(captureReplay&&x>=2&&x<=6){
        NSArray *commands=@[@"recordAudio(\\print,beats:11)",@"replayAudio(\\long,duration:20)",
          @"recordAudio(\\mirror,beats:2)",@"rest(2)",@"replayAudio(\\mirror,duration:16,reverse:true)"];
        cell[@"source"]=(repeatSwap||lateCapture)&&x==2?@"recordAudio(\\print,beats:20)":commands[x-2];continue;
      }
      if(dualReplay&&x==3)cell[@"source"]=@"recordAudio(\\mirror,beats:2)";
      if(dualReplay&&x==4)cell[@"source"]=@"rest(2)";
      if(dualReplay&&x==5)cell[@"source"]=@"replayAudio(\\mirror,duration:16,reverse:true)";
      if(x==7&&reverseSwap)cell[@"source"]=@"vocode(\\fft,source:0,size:2048,amount:0)";
      if(x==2)cell[@"source"]=@"replayAudio(\\long,duration:20)";
    }
    if(testPort&&[NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"]){
      for(NSMutableDictionary *cell in project[@"cells"]){
        int x=[cell[@"x"] intValue];
        if(x==1)cell[@"source"]=@"note(2,step:1,hold:7/8)";
        if(x==6)cell[@"source"]=@"note(1,step:1,hold:7/8)";
      }
    }
    BOOL tinyBank=testPort&&[NSProcessInfo.processInfo.arguments containsObject:@"--tiny-bank"];
    if(tinyBank)for(NSMutableDictionary *cell in project[@"cells"]){
      int x=[cell[@"x"] intValue];
      cell[@"source"]=x%2||x==6?(x==6?@"replayAudio(\\roll,duration:1/2)":@"note(0,step:1/2)"):@"recordAudio(\\roll,beats:1/4)";
    }
    BOOL customReturn=testPort&&[NSProcessInfo.processInfo.arguments containsObject:@"--custom-return"];
    BOOL wetReplay=testPort&&replaySwap&&[NSProcessInfo.processInfo.arguments containsObject:@"--wet-replay"];
    if(customReturn||wetReplay){
      NSString *path=NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_RETURN"];
      NSData *data=[NSData dataWithContentsOfFile:path];
      if(!data)exit(236);
      score::SynthDef def(data.bytes,data.length);
      auto fx=importedReturn(def,path,@"srcIn",@"destFX");
      [NSUserDefaults.standardUserDefaults setVolatileDomain:@{@"ImportedFiles":@{path:fx[@"synthDef"]}} forName:NSArgumentDomain];
      project[@"effects"]=@[fx];
      for(NSMutableDictionary *cell in project[@"cells"]){
        int x=[cell[@"x"] intValue];
        if(x==0)cell[@"source"]=wetReplay?@"send(\\returnFx, 1)":@"send(\\returnFx, 0.5)";
        if(!wetReplay)continue;
        if(x==1)cell[@"source"]=@"recordAudio(\\long,beats:2)";
        if(x==2)cell[@"source"]=@"note(0,step:2,hold:2)";
        if(x==3)cell[@"source"]=@"replayAudio(\\long,duration:20)";
      }
    }
    if([NSProcessInfo.processInfo.arguments containsObject:@"--tempo-live"]){
      [self selectX:0 y:0];col=3;
      if(![self defineArea:@"regions" name:@"quick" replacing:NO])exit(181);
      [self setClock:@{@"bpm":@80,@"target":@190,@"beats":@20} region:0];
    }
    BOOL stageTest=[NSProcessInfo.processInfo.arguments containsObject:@"--stage-live"];
    BOOL quantTest=[NSProcessInfo.processInfo.arguments containsObject:@"--test-quantised"];
    BOOL stageLaunch=[NSProcessInfo.processInfo.arguments containsObject:@"--stage-launch"];
    countIn=NO;previewBeats=64;
    if(stageTest||stageLaunch||quantTest)[self toggleStage:nil];
    if(stageLaunch){
      if(stageScene.numberOfItems<2)exit(164);
      [stageScene selectItemAtIndex:1];[self performanceLaunch:nil];
      if(resumeFrame<=0)exit(165);
      NSLog(@"Performance section 2 at frame %lld",resumeFrame);
    }else if(!continued)[self prepareAudio:nil];
    BOOL switchTest=[NSProcessInfo.processInfo.arguments containsObject:@"--switch-test"];
    BOOL continuous=[NSProcessInfo.processInfo.arguments containsObject:@"--continuous-bank"];
    BOOL interruptedBank=[NSProcessInfo.processInfo.arguments containsObject:@"--bank-crash"];
    BOOL retireBank=[NSProcessInfo.processInfo.arguments containsObject:@"--retire-bank"];
    BOOL resizeBank=[NSProcessInfo.processInfo.arguments containsObject:@"--resize-bank"];
    BOOL structuralTest=[NSProcessInfo.processInfo.arguments containsObject:@"--structural-test"];
    BOOL stress=[NSProcessInfo.processInfo.arguments containsObject:@"--stress"];
    __block int ticks=0,edits=0,parkStage=0,parkReports=0,parkStarts=0;
    __block double since=0;
    __block std::shared_ptr<score::AudioArchive> heldAudio;
    __block NSArray *heldPCM=nil;
    __block double heldTime=0;
    __block BOOL heardResume=NO;
    BOOL checkPause=[NSProcessInfo.processInfo.arguments containsObject:@"--pause-bank"];
    [NSTimer scheduledTimerWithTimeInterval:.05 repeats:YES block:^(NSTimer *timer){
      ++ticks;
      // After the live writer has finished, inspect that slot through an
      // independent OSC socket, before the next bank reuse.
      if(growth&&self->player&&self->player->engine->ready){
        auto t=self->player->engine;
        if(!disk&&!testPort&&!parkStage&&t->seconds>12.5){
          self->nextRecovery=0;[self saveRecoveryPoint];self->nextRecovery=DBL_MAX;parkStage=1;
        }
        if(!parkStarts&&t->seconds>14.0){
          auto active=std::atomic_load(&t->active);
          auto src=std::atomic_load(&t->source);
          auto sizes=score::bufferSizes(*active);
          if(!src||sizes.size()<8||score::bufferSizes(*src->layout)!=sizes||t->switches||t->heldTransfers)exit(246);
          score::Server probe;probe.fd=socket(AF_INET,SOCK_DGRAM,0);
          if(probe.fd<0||connect(probe.fd,(sockaddr*)&src->endpoint,sizeof(src->endpoint)))exit(247);
          score::BankFile file;
          NSMutableData *audio=[NSMutableData data];
          for(int id:{2,3,4,5,6,7}){
            auto key=active->takesAt(int64_t(t->seconds*48000.)-1).at(id);
            if(key.empty())exit(248);
            int count=std::stoi(key.substr(key.rfind('/')+1));
            int slot=testPort?src->space.buf(id):id;
            NSData *d=[[NSData alloc]initWithBase64EncodedString:file.read(probe,slot,2*(count+1)) options:0];
            auto data=(const uint8_t*)d.bytes+8;
            if(!std::any_of(data,data+8*count,[](auto x){return x!=0;}))exit(249);
            [audio appendBytes:data length:8*count];
          }
          if(!testPort&&!archiveTest){
            NSString *path=[testDir stringByAppendingPathComponent:@"grown.raw"];
            if(disk){
              if(![audio isEqual:[NSData dataWithContentsOfFile:path]])exit(250);
            }else if(![audio writeToFile:path atomically:YES])exit(251);
          }
          NSLog(@"Verified six grown slots · %lu stereo frames",(unsigned long)audio.length/8);
          ++parkStarts;
        }
      }
      if(interruptedBank&&self->recoveryAttempted&&self->player){
        auto t=self->player->engine;
        if(t->done||ticks>1500)exit(247);
        if(parkStarts&&t->seconds>self->serverStart/48000.+6.5){
          if(!t->ready||t->late||t->left<=0||t->right<=0||self->waitingRevision||self->editedDuringRun)exit(249);
          NSLog(@"Recovered interrupted recording · stereo peaks %.6f %.6f · late %d",t->left.load(),t->right.load(),t->late.load());
          [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
        }
      }
      if(continuous&&self->player&&ticks%40==0){
        auto t=self->player->engine;
        auto b=t->bank();
        if(b&&b->large.bank)NSLog(@"Meter %.2f %d DSP %.2f",self->player.currentTime,t->reports.load(),
          (self->serverStart+__atomic_load_n(&b->large.bank->rendered,__ATOMIC_ACQUIRE))/48000.);
      }
      if(continuous&&self->player&&self->handoffPCM.count&&!parkStarts){
        auto t=self->player->engine;
        auto src=std::atomic_load(&t->source);
        auto cut=self->serverStart;
        if(src&&t->ready&&t->seconds>cut/48000.+4.5){
          auto keys=src->layout->takesAt(cut-1);
          auto sizes=score::bufferSizes(*src->layout);
          for(size_t k=0;k<keys.size();++k){
            auto &key=keys[k];if(key.find("liveTake@")==std::string::npos)continue;
            auto from=std::stoll(key.substr(key.rfind('@')+1));
            auto count=std::stoll(key.substr(key.rfind('/')+1));
            if(from>=cut||from+count<=cut)continue;
            score::Server reader;reader.fd=socket(AF_INET,SOCK_DGRAM,0);
            if(reader.fd<0||connect(reader.fd,(sockaddr*)&src->endpoint,sizeof(src->endpoint)))exit(242);
            score::BankFile tmp;
            NSData *take=[[NSData alloc]initWithBase64EncodedString:tmp.read(reader,int(k),sizes.at(k)) options:0];
            NSData *bank=[[NSData alloc]initWithBase64EncodedString:self->handoffPCM[k] options:0];
            size_t prefix=8*(cut-from);
            if(take.length<8*(count+1)||bank.length!=take.length||
               memcmp((const char*)take.bytes+8,(const char*)bank.bytes+8,prefix))exit(243);
            auto samples=(const uint8_t*)take.bytes+8;
            if(!std::any_of(samples+prefix,samples+8*count,[](auto c){return c!=0;}))exit(244);
            NSData *completed=[NSData dataWithBytes:samples length:8*count];
            NSString *path=[testDir stringByAppendingPathComponent:@"completed.raw"];
            if(disk){
              if(![completed isEqual:[NSData dataWithContentsOfFile:path]])exit(245);
            }else if(![completed writeToFile:path atomically:YES])exit(246);
            NSLog(@"Verified partial take · prefix %zu · continued %lld · slot %zu",prefix/8,count-(long long)prefix/8,k);
            ++parkStarts;
          }
          if(!parkStarts)exit(247);
        }
      }
      if(chain){
        if(ticks>1200){NSLog(@"Chain timeout %@",self->status.stringValue);exit(237);}
        if(!self->player||!self->player->engine->ready)return;
        auto t=self->player->engine;
        if(t->late||t->done)exit(241);
        if(disk){
          if(t->seconds<self->resumeFrame/48000.+1.4)return;
          if(whole&&(t->ringingCount!=2||t->tailL<=0||t->tailR<=0||t->left<=0)&&ticks<1050)return;
          NSLog(@"Cold overlapping tails %d · peak %.8f · late %d",t->ringingCount.load(),t->tailL.load(),t->late.load());
          if(t->ringingCount!=2||t->tailL<=0||t->tailR<=0||t->left<=0)exit(242);
        }else{
          if(self->waitingRevision||self->editedDuringRun)return;
          if(!edits&&t->seconds>.45){
            NSMutableArray *heads=[self->project[@"playheads"] mutableCopy];
            NSMutableDictionary *head=[heads[0] mutableCopy];head[@"x"]=@3;heads[0]=head;
            self->project[@"playheads"]=heads;[self updateLive];++edits;return;
          }
          if((edits==1&&t->seconds>1.4)||(edits==2&&t->switches==1&&t->seconds>self->serverStart/48000.+1.6)){
            NSMutableDictionary *fx=[self->project[@"effects"][0] mutableCopy];
            NSMutableDictionary *settings=[fx[@"defaults"] mutableCopy];
            settings[@"midDecay"]=edits==1?@18:@15;fx[@"defaults"]=settings;self->project[@"effects"]=@[fx];
            [self updateLive];++edits;return;
          }
          if(t->switches!=2||t->seconds<self->serverStart/48000.+1.2)return;
          if(whole&&!parkStage){
            self->nextRecovery=0;[self saveRecoveryPoint];self->nextRecovery=DBL_MAX;
            parkStage=1;since=t->seconds;return;
          }
          if(whole&&t->seconds<since+1.4)return;
          NSLog(@"Live overlapping tails %d · late %d",t->ringingCount.load(),t->late.load());
          if(t->ringingCount!=2)exit(243);
        }
        if(whole){
          NSDictionary *snapshot=[NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:[testDir stringByAppendingPathComponent:@"performance.json"]] options:0 error:nil];
          NSArray *graphs=snapshot[@"wetHistory"][@"graphs"];
          if(graphs.count!=2)exit(244);
          for(int i=0;i<2;i++){
            auto j=std::atomic_load(&t->chainProbe[i]);
            if(!j||!j->large.bank)exit(245);
            auto b=j->large.bank;
            int64_t block=[graphs[i][@"block"] longLongValue];
            auto start=[graphs[i][@"start"] longLongValue];
            auto frame=[snapshot[@"frame"] longLongValue];
            auto offset=((frame-start+block-1)/block)*block;
            auto end=__atomic_load_n(&b->recorded,__ATOMIC_ACQUIRE);
            if(end<offset+48000)return;
            if(end-offset>=largeDSP::mixFrames){
              NSLog(@"Invalid capture %d %lld %d",i,offset,end);exit(246);
            }
            NSMutableData *result=[NSMutableData dataWithLength:48000*8];
            for(int n=0;n<48000;n++)
              memcpy((char*)result.mutableBytes+8*n,b->samples+2*((offset+n)%largeDSP::mixFrames),8);
            if(__atomic_load_n(&b->recorded,__ATOMIC_ACQUIRE)-offset>=largeDSP::mixFrames)exit(247);
            NSString *file=[NSString stringWithFormat:@"%@-%d.raw",disk?@"cold":@"live",i];
            if(![result writeToFile:[testDir stringByAppendingPathComponent:file] atomically:YES])exit(248);
          }
        }
        [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
      }
      if(crash||disk){
        if(ticks>(whole?30000:([NSProcessInfo.processInfo.arguments containsObject:@"--bank-restart"]?1300:500))){NSLog(@"Recovery timeout %@",self->status.stringValue);exit(238);}
        if(!self->player)return;
        auto engine=self->player->engine;
        if(reference){
          if(whole?!engine->bank()->complete:engine->seconds<4.5)return;
          if(engine->late||![[engine->bank()->mix() copy] writeToFile:[testDir stringByAppendingPathComponent:@"reference.raw"] atomically:YES])exit(247);
          [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
        }
        if(handoffMix&&crash&&!edits&&engine->ready&&engine->seconds>.48){
          for(NSDictionary *item in stockLibrary()[@"returns"])if([item[@"binding"][@"synthDef"] isEqual:@"boustroEcho"]){
            NSMutableDictionary *fx=[item[@"binding"] mutableCopy];fx[@"id"]=@"smallHall";
            self->project[@"effects"]=@[fx];[self updateLive];++edits;return;
          }
          exit(251);
        }
        if(historyTest&&crash&&!parkStage&&engine->ready&&edits<(gridHistory?3:2)&&engine->seconds>1.+edits*2.){
          if(self->waitingRevision||self->editedDuringRun)return;
          if([NSProcessInfo.processInfo.arguments containsObject:@"--structural-history"]&&edits==(gridHistory?2:1)){
            NSMutableArray *heads=[self->project[@"playheads"] mutableCopy];
            NSMutableDictionary *head=[heads[0] mutableCopy];head[@"x"]=@2;
            if([NSProcessInfo.processInfo.arguments containsObject:@"--duplicate-history"]){
              head[@"id"]=@1;[heads addObject:head];
            }else heads[0]=head;
            self->project[@"playheads"]=heads;[self updateLive];++edits;return;
          }
          if(gridHistory){
            self->tabs.selectedSegment=0;[self change:nil];[self selectX:edits y:0];
            self->input.string=edits==0?@"note(7)":edits==1?@"note(8)":@"note(9)";
          }else if(!edits){
            self->tabs.selectedSegment=0;[self change:nil];[self selectX:0 y:0];
            self->input.string=@"note(1,step:1,amp:0.035)";
          }else{
            self->tabs.selectedSegment=1;[self change:nil];
            self->choice=1;self->part=1;self->input.editable=YES;self->enabled.state=NSControlStateValueOn;
            self->input.string=@"set(amp:0.11)";
          }
          [self commit:nil];++edits;return;
        }
        if(handoffMix&&crash&&!parkStage&&edits==1&&engine->seconds>6.15){
          self->nextRecovery=0;[self saveRecoveryPoint];++edits;return;
        }
        if(crash&&!parkStage&&engine->seconds>(whole?std::max(1.,[NSProcessInfo.processInfo.environment[@"BOUSTRO_CRASH_AT"] doubleValue]):unitTest?1.4:.75)){
          if(handoffMix&&(!self->serverStart||self->waitingRevision||engine->switches!=1))exit(252);
          if(historyTest&&(self->runWindows.count!=(gridHistory?3:2)||engine->switches||self->editedDuringRun)){
            NSLog(@"Edit history incomplete %lu · %@",(unsigned long)self->runWindows.count,self->status.stringValue);exit(252);
          }
          if(unitTest)NSLog(@"Captured %lu",(unsigned long)[engine->bank()->snapshot()[@"units"] count]);
          if(historyTest)self->input.string=@"set(amp:";
          parkStage=1;engine->testServerExit=true;return;
        }
        if((handoffMix&&crash&&!self->recoveryAttempted)||!self->resumeFrame||(whole?!engine->bank()->complete:engine->seconds<self->resumeFrame/48000.+1.2))return;
        if((continuous||growth)&&!parkStarts)return;
        if(handoffMix){
          auto probe=engine->measuredTail;
          if(!probe||!probe->complete||![[probe->mix() copy] writeToFile:[testDir stringByAppendingPathComponent:disk?@"cold-wet.raw":@"live-wet.raw"] atomically:YES])exit(245);
        }
        if(handoffMix&&disk){
          NSLog(@"Cold wet return · reports %d · peaks %.9f %.9f",engine->tailReports.load(),engine->tailL.load(),engine->tailR.load());
          if(engine->tailReports<10||engine->tailL<=0||engine->tailR<=0)exit(250);
        }
        if(compare){
          if(![engine->bank()->mix() writeToFile:[testDir stringByAppendingPathComponent:disk?@"disk.raw":@"server.raw"] atomically:YES])exit(248);
        }
        if(diffuseTest){
          NSLog(@"NHHall histories %d",engine->bank()->restoredLarge(16));
          if(!engine->bank()->restoredLarge(16))exit(246);
        }else if(fftTest){
          auto bank=engine->bank();
          NSLog(@"Spectral histories %d %d %d",bank->restoredLarge(12),bank->restoredLarge(13),bank->restoredLarge(14));
          if(!bank->restoredLarge(12)||!bank->restoredLarge(13)||!bank->restoredLarge(14))exit(244);
        }else if(hallTest){
          NSLog(@"JPverb histories %d",engine->bank()->restoredLarge(15));
          if(!engine->bank()->restoredLarge(15))exit(245);
        }else if(roomTest||echoTest){
          int matches=engine->bank()->restoredLarge();
          NSLog(@"Large buffers restored %d",matches);
          if(matches<(roomTest?3:2)||(externalRoom&&!engine->bank()->restoredLarge(17)))exit(243);
          if(whole&&externalRoom){
            for(int type=33;type<=49;++type){
              if(engine->bank()->restoredLarge(type)<(type==33?2:1)){
                NSLog(@"Missing restored processor %d",type);exit(251);
              }
            }
            NSLog(@"All mixed processor histories restored");
          }
        }else if(unitTest){
          NSLog(@"%@ exact %d · differences %d",modalTest?@"Resonator":tapeTest?@"Tape":gutterTest?@"Gutter":@"Galdr",engine->bank()->matched.load(),engine->bank()->different.load());
          NSLog(@"Filter matches %d",engine->bank()->filters.load());
          if(tapeTest&&!engine->bank()->filters)exit(242);
          if(engine->bank()->matched<((gutterTest||modalTest)?1:2)||engine->bank()->different)exit(241);
        }
        if(historyTest&&crash){
          if(![self->input.string isEqual:@"set(amp:"]||![self hasDraft])exit(253);
          self->input.string=self->draft;
        }
        if((crash&&!whole&&!self->recoveryAttempted)||!engine->ready||engine->left<=0||engine->right<=0||engine->late)exit(239);
        NSLog(@"%@ recovered at frame %lld · peaks %.7f %.7f · late 0",crash?@"Server":@"Disk",self->resumeFrame,engine->left.load(),engine->right.load());
        [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
      }
      if(restartReplay&&!continued){
        if(ticks>400)exit(234);
        if(!parkStage&&self->player&&self->player.currentTime>1.32){
          parkStage=1;[self relaunchAudio:nil];
        }
        return;
      }
      if((restartDSP&&!restartReplay)||tails){
        if(ticks>500)exit(232);
        if(!self->player)return;
        auto engine=self->player->engine;
        if(tailPause&&parkStage==2){
          if(!engine->suspended)return;
          if(!since)since=score::monotonic();
          if(score::monotonic()-since<.55)return;
          engine->tailReports=0;engine->tailL=0;engine->tailR=0;
          [self->player play];parkStage=3;return;
        }
        if(tailPause&&parkStage==3){
          if(engine->seconds<engine->changeAt/48000.+2.)return;
          if(engine->tailReports<10||engine->tailL<=0||engine->tailR<=0||engine->late||engine->retiredTails)exit(251);
          NSLog(@"Resumed outgoing return · %.9f %.9f · late 0",engine->tailL.load(),engine->tailR.load());
          [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
        }
        if(tailCrash&&parkStage==2){
          if(!self->recoveryAttempted||!engine->ready)return;
          if(!parkReports&&engine->seconds>self->resumeFrame/48000.+.3){
            if(engine->seconds>=5.9||engine->left>1e-6||engine->right>1e-6){NSLog(@"Unexpected recovered audio before hit %.4f",engine->seconds.load());exit(249);}
            parkReports=1;engine->tailReports=0;engine->tailL=0;engine->tailR=0;
          }
          if(engine->seconds<6.8)return;
          NSLog(@"Recovery diagnostics · origin %lld · resume %lld · active %.9f %.9f · tail %.9f %.9f · reports %d · late %d",
            self->serverStart,self->resumeFrame,engine->left.load(),engine->right.load(),engine->tailL.load(),engine->tailR.load(),engine->tailReports.load(),engine->late.load());
          if(!parkReports)exit(250);
          if(engine->tailReports<10||engine->tailL<=0||engine->tailR<=0||engine->late||
             !self->serverStart||self->serverStart>=self->resumeFrame||engine->left<=0||engine->right<=0)exit(251);
          NSLog(@"Recovered return at %lld from handoff %lld · %d tail reports · stereo %.9f %.9f · late 0",
            self->resumeFrame,self->serverStart,engine->tailReports.load(),engine->tailL.load(),engine->tailR.load());
          [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
        }
        if(engine->done){NSLog(@"DSP check stopped %s",engine->error.c_str());exit(233);}
        if(!continued&&!parkStage&&engine->seconds>.48){
          parkStage=1;
          if(tailCrash){
            for(NSDictionary *item in stockLibrary()[@"returns"])if([item[@"binding"][@"synthDef"] isEqual:@"boustroEcho"]){
              NSMutableDictionary *fx=[item[@"binding"] mutableCopy];fx[@"id"]=@"smallHall";
              self->project[@"effects"]=@[fx];[self updateLive];break;
            }
          }else if(restartDSP)[self relaunchAudio:nil];
          else{engine->latest=++self->editSerial;[self stageRevision:self->editSerial];}
        }
        if(tailPause&&parkStage==1&&engine->switches&&engine->seconds>engine->changeAt/48000.+.5){
          [self->player pause];parkStage=2;return;
        }
        if(tailCrash&&parkStage==1&&engine->switches&&!self->waitingRevision&&engine->seconds>engine->changeAt/48000.+.6){
          parkStage=2;engine->testServerExit=true;return;
        }
        if(continued&&engine->seconds>2.2){
          NSLog(@"Inherited DSP · %d new nodes · peaks %.7f %.7f · late %d",engine->starts.load(),engine->left.load(),engine->right.load(),engine->late.load());
          if(engine->starts||engine->left<=0||engine->right<=0||engine->late)exit(234);
        }else if(tails&&engine->switches&&engine->seconds>engine->changeAt/48000.+(longTail?9.:.25)){
          if(parkStage==1){engine->tailL=0;engine->tailR=0;engine->tailReports=0;parkStage=2;return;}
          if(engine->tailReports<10)return;
          if(!longTail&&!engine->retiredTails)return;
          if(longTail&&engine->retiredTails)exit(240);
          NSLog(@"Retiring return · peaks %.8f %.8f · late %d",engine->tailL.load(),engine->tailR.load(),engine->late.load());
          if(engine->tailL<=0||engine->tailR<=0||engine->late)exit(235);
        }else return;
        [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
      }
      if(parkTest){
        if(ticks>500)exit(223);
        if(!parkStage&&self->player&&self->player.currentTime>.48){
          [self parkPerformance:nil];if(!self->parked)exit(224);
          [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
          parkStage=1;return;
        }
        if(parkStage==1||parkStage==2){
          auto frozen=self->parked->player->engine;
          if(frozen->done)exit(225);
          if(!frozen->suspended)return;
          if(parkStage==1){
            since=score::monotonic();parkReports=frozen->reports;parkStarts=frozen->starts;parkStage=2;return;
          }
          if(score::monotonic()-since<4)return;
          if(parkReports!=frozen->reports)exit(226);
          frozen->left=0;frozen->right=0;
          [self resumePerformance:nil];
          if(!self->player||self->player->engine!=frozen)exit(227);
          parkStage=3;return;
        }
        if(parkStage==3&&self->player.currentTime>2.2){
          auto restored=self->player->engine;
          if(restored->starts!=parkStarts||restored->left<=0||restored->right<=0||restored->late)exit(228);
          NSLog(@"In-memory tail resumed with no new nodes, peaks %.6f %.6f",restored->left.load(),restored->right.load());
          [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
        }
      }
      if(testPort&&self->recoveryAttempted&&[NSProcessInfo.processInfo.arguments containsObject:@"--shared-restart"]){
        if(self->cancel&&ticks<800)return;
        if(!self->player){NSLog(@"Shared recovery failed %@",self->status.stringValue);exit(70);}
        auto restored=self->player->engine;
        if(restored->done){NSLog(@"Shared recovery failed %s",restored->error.c_str());exit(70);}
        if(!restored->ready||restored->seconds<self->resumeFrame/48000.+2)return;
        if(restored->late||restored->left<=0||restored->right<=0)exit(71);
        auto origin=std::atomic_load(&restored->source);
        if(!origin||!restored->recordings.count)exit(72);
        score::Server reader;
        reader.fd=socket(AF_INET,SOCK_DGRAM,0);
        if(reader.fd<0||connect(reader.fd,(sockaddr*)&origin->endpoint,sizeof(origin->endpoint)))exit(73);
        // The saved bank ends at frame-1. The resumed writer may start
        // on the very next frame, with no prefix to preserve.
        int64_t cursor=self->resumeFrame,end=cursor+48000;
        auto current=std::atomic_load(&restored->active);
        int pieces=0;
        bool changed=false,signal=false;
        while(cursor<end){
          auto layout=cursor<origin->layout->length?origin->layout:current;
          if(!layout||cursor<layout->start||cursor>=layout->length)exit(76);
          auto keys=layout->takesAt(cursor);
          bool found=false;
          for(size_t i=0;i<keys.size();++i){
            auto &key=keys[i];
            if(key.rfind("liveTake@",0)!=0)continue;
            int64_t begin=std::stoll(key.substr(key.rfind('@')+1));
            int64_t length=std::stoll(key.substr(key.rfind('/')+1));
            int64_t elapsed=cursor-begin;
            if(elapsed<0||elapsed>=length)continue;
            auto count=std::min(end-cursor,length-elapsed);
            score::BankFile file;
            NSData *before=[[NSData alloc] initWithBase64EncodedString:restored->recordings[i] options:0];
            NSData *after=[[NSData alloc] initWithBase64EncodedString:file.read(reader,origin->space.buf(int(i)),2*(elapsed+count+1)) options:0];
            auto prefix=8ULL*(elapsed+1);
            if(before.length<after.length||after.length!=prefix+count*8)exit(74);
            auto a=(const uint8_t*)before.bytes,b=(const uint8_t*)after.bytes;
            if(memcmp(a+8,b+8,prefix-8))exit(75);
            bool different=memcmp(a+prefix,b+prefix,count*8)!=0;
            bool audible=std::any_of(b+prefix,b+after.length,[](uint8_t value){return value!=0;});
            if([NSProcessInfo.processInfo.arguments containsObject:@"--cross-take"]&&
               (!audible||(!pieces&&!different)))exit(78);
            changed|=different;signal|=audible;
            NSLog(@"Verified take segment · %lld preserved · %lld new frames",(long long)elapsed,(long long)count);
            ++pieces;cursor+=count;found=true;break;
          }
          if(!found)exit(76);
        }
        if(!changed||!signal)exit(77);
        NSLog(@"Verified continued shared take · 48000 new frames across %d takes",pieces);
        NSLog(@"Shared recovery resumed at %lld · stereo %.6f %.6f · late 0",self->resumeFrame,restored->left.load(),restored->right.load());
        [timer invalidate];[self stopPlayback];self->dirty=NO;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW,NSEC_PER_SEC),dispatch_get_main_queue(),^{[NSApp terminate:nil];});return;
      }
      if(!self->player){
        if(self->cancel&&ticks<800)return;
        NSLog(@"Meter test failed %@",self->status.stringValue);exit(70);
      }
      auto session=self->player->engine;
      if(checkPause&&parkStage<4){
        if(!parkStage&&session->ready&&session->seconds>4.72){
          [self->player pause];parkStage=1;return;
        }
        if(parkStage){
          if(!session->suspended)return;
          if(parkStage==1||(parkStage==3&&score::monotonic()-since>.25&&!heldAudio)){
            heldAudio=std::make_shared<score::AudioArchive>();
            std::atomic_store(&session->download,heldAudio);
            if(parkStage==1){heldTime=session->seconds;parkStage=2;}
            return;
          }
          if(!heldAudio||!heldAudio->complete)return;
          if(!heldAudio->failure.empty()||!heldAudio->buffers.count||heldTime!=session->seconds)exit(244);
          if(parkStage==2){
            if(heldTime<4.62||heldTime>5.76)exit(245);
            auto pausedPlan=std::atomic_load(&session->active);
            if(!pausedPlan||pausedPlan->writers.empty()||pausedPlan->replays.empty())exit(247);
            auto &writer=pausedPlan->writers.front();
            auto slot=pausedPlan->replays.front().slot;
            auto count=llround(heldTime*48000)-writer.start;
            if(count<=0||count>=writer.frames||slot<0||slot>=heldAudio->buffers.count)exit(248);
            NSData *data=[[NSData alloc] initWithBase64EncodedString:heldAudio->buffers[slot] options:0];
            if(data.length<8*(count+1))exit(249);
            auto bytes=(const uint8_t*)data.bytes;
            if(std::none_of(bytes+8,bytes+8*(count+1),[](uint8_t b){return b!=0;}))exit(250);
            heldPCM=heldAudio->buffers;heldAudio.reset();since=score::monotonic();parkStage=3;return;
          }
          if(![heldPCM isEqual:heldAudio->buffers])exit(246);
          NSLog(@"Shared pause held recording unchanged at %.6f",heldTime);
          [self->player play];parkStage=4;return;
        }
      }
      if(privateReplay&&[NSProcessInfo.processInfo.arguments containsObject:@"--replay-pause"]){
        if(!parkStage&&session->ready&&session->seconds>1.32){
          [self->player pause];parkStage=1;return;
        }
        if(parkStage==1){
          if(!session->suspended)return;
          since=score::monotonic();parkStage=2;
        }
        if(parkStage==2){
          if(score::monotonic()-since<.33)return;
          [self->player play];parkStage=3;return;
        }
      }
      if(replaySwap&&session->ready&&session->seconds>(lateCapture?4.6:restartReplay?2.7:privateReplay?1.75:3.)&&!edits){
        self->tabs.selectedSegment=0;[self change:nil];[self selectX:7 y:0];
        self->input.string=reverseSwap?@"note(0)":@"vocode(\\fft,source:0,size:2048,amount:0)";
        [self commit:nil];++edits;
      }
      if(repeatSwap&&edits==1&&session->switches==1&&!self->waitingRevision&&session->seconds>7){
        NSLog(@"First capture cut %lld",session->changeAt.load());
        self->tabs.selectedSegment=0;[self change:nil];[self selectX:7 y:0];
        self->input.string=reverseSwap?@"vocode(\\fft,source:0,size:2048,amount:0)":@"note(0)";
        [self commit:nil];++edits;
      }
      if(replaySwap&&session->ready&&session->seconds>((repeatSwap||lateCapture)?13.5:8)){
        auto src=std::atomic_load(&session->source);
        if(!src||session->switches!=(repeatSwap?2:1)||session->heldTransfers||session->late||
           src->layout->replays.empty()||src->layout->latency!=((reverseSwap!=repeatSwap)?0:2048-src->layout->block)){
          NSLog(@"Replay switch failed · %@",self->status.stringValue);exit(242);
        }
        auto r=src->layout->replays.front();
        if(dualReplay&&r.reverse)r=src->layout->replays.back();
        auto cut=session->changeAt.load();
        if(!r.active(cut))exit(243);
        score::Server probe;probe.fd=socket(AF_INET,SOCK_DGRAM,0);
        if(probe.fd<0||connect(probe.fd,(sockaddr*)&src->endpoint,sizeof(src->endpoint)))exit(244);
        auto id=testPort?src->space.node(r.node):r.node;
        score::Packet q;q.text("/s_get");q.text(",iss");q.integer(id);q.text("elapsed");q.text("buf");
        probe.send(q);
        if(!probe.reply("/n_set",2000))exit(245);
        score::SharedSpace::Reader reply{probe.response.data(),probe.response.data()+probe.response.size()};
        if(reply.text()!="/n_set"||reply.text()!=",isfsf"||int(reply.word())!=id||reply.text()!="elapsed"||
           reply.real()!=cut-r.start||reply.text()!="buf"||reply.real()!=(testPort?src->space.buf(r.slot):r.slot))exit(246);
        NSString *takeFile=NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_TAKE"];
        if(takeFile){
          score::BankFile file;
          NSData *data=[[NSData alloc] initWithBase64EncodedString:file.read(probe,(testPort?src->space.buf(r.slot):r.slot),2*(r.first+r.length)) options:0];
          if(dualReplay){
            const auto &pair=src->layout->replays;
            if(pair.size()!=2||r.reverse)exit(240);
            auto mirror=pair.front().reverse?pair.front():pair.back();
            if(!mirror.reverse||!mirror.active(cut)||mirror.slot==r.slot||mirror.start!=r.start||
               mirror.length!=r.length||mirror.first!=r.first||mirror.frames==r.frames)exit(241);
            NSData *other=[[NSData alloc] initWithBase64EncodedString:file.read(probe,
              testPort?src->space.buf(mirror.slot):mirror.slot,2*(mirror.first+mirror.length)) options:0];
            if(![data isEqual:other])exit(239);
            NSLog(@"Mirror duration %lld",mirror.frames);
          }
          NSMutableData *samples=[[data subdataWithRange:NSMakeRange(8*r.first,8*r.length)] mutableCopy];
          score::BankFile::swap32((uint8_t*)samples.mutableBytes,samples.length);
          if(![samples writeToFile:takeFile atomically:YES])exit(247);
          if(captureReplay){
            auto keys=src->layout->takesAt(cut-1);
            bool found=false;
            for(int slot=0;slot<int(keys.size());++slot){
              auto &key=keys[slot];
              if(key.rfind("print@",0)!=0)continue;
              auto begin=std::stoll(key.substr(6)),length=std::stoll(key.substr(key.rfind('/')+1));
              if(begin!=r.start||begin>=cut||begin+length<=cut||found)exit(237);
              NSData *recorded=[[NSData alloc]initWithBase64EncodedString:file.read(probe,
                testPort?src->space.buf(slot):slot,2*(length+1)) options:0];
              if(recorded.length!=8*(length+1))exit(238);
              NSMutableData *pcm=[[recorded subdataWithRange:NSMakeRange(8,8*length)] mutableCopy];
              score::BankFile::swap32((uint8_t*)pcm.mutableBytes,pcm.length);
              if(![pcm writeToFile:[takeFile stringByAppendingString:@".capture"] atomically:YES])exit(235);
              found=true;
            }
            if(!found)exit(234);
          }
          NSLog(@"Replay timing %lld %lld %lld",r.start,r.frames,(long long)cut);
        }
        if(privateReplay){
          auto outgoing=std::atomic_load(&session->replayOutgoing);
          auto incoming=session->bank();
          if(!outgoing||!incoming||!outgoing->large.bank||!incoming->large.bank)exit(248);
          auto firstOut=__atomic_load_n(&outgoing->large.bank->deviceOrigin,__ATOMIC_ACQUIRE);
          auto firstIn=__atomic_load_n(&incoming->large.bank->deviceOrigin,__ATOMIC_ACQUIRE);
          if(![outgoing->mix() writeToFile:[testDir stringByAppendingPathComponent:@"out.raw"] atomically:YES]||
             ![incoming->mix() writeToFile:[testDir stringByAppendingPathComponent:@"in.raw"] atomically:YES])exit(249);
          NSLog(@"Host origins %lld %lld",outgoing->large.bank->hostOrigin,incoming->large.bank->hostOrigin);
          NSLog(@"Device delay %d",incoming->large.bank->outputShift);
          NSLog(@"Device origins %lld %lld",firstOut,firstIn);
        }
        NSLog(@"Verified active replay at %lld frames with latency %d · late 0",(long long)(cut-r.start),src->layout->latency);
        [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
      }
      if(tinyBank&&session->ready&&session->seconds>10){
        auto src=std::atomic_load(&session->source);
        auto active=std::atomic_load(&session->active);
        if(!src||src->space.buffers!=4||!active||active->start<1||
           active->priorTakes.size()>4||active->writers.size()<=4||active->sampleReads.empty()||
           session->reports<175||session->left<=0||session->right<=0||session->late||session->dropped)exit(241);
        NSLog(@"Small partition · %zu recordings · %zu slots · %zu replays · late 0",
          active->writers.size(),active->priorTakes.size(),active->sampleReads.size());
        [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
      }
      if(customReturn&&session->ready&&session->seconds>2){
        auto src=std::atomic_load(&session->source);
        if(!src||src->space.returnPorts.size()!=1||!session->reports||session->late)exit(237);
        score::Server probe;probe.fd=socket(AF_INET,SOCK_DGRAM,0);
        if(probe.fd<0||connect(probe.fd,(sockaddr*)&src->endpoint,sizeof(src->endpoint)))exit(238);
        int id=src->space.node(src->space.returnPorts.begin()->first);
        score::Packet q;q.text("/s_get");q.text(",iss");q.integer(id);q.text("srcIn");q.text("destFX");
        probe.send(q);
        if(!probe.reply("/n_set",2000))exit(239);
        score::SharedSpace::Reader r{probe.response.data(),probe.response.data()+probe.response.size()};
        if(r.text()!="/n_set"||r.text()!=",isfsf"||int(r.word())!=id||r.text()!="srcIn"||
           r.real()!=src->space.bus(6)||r.text()!="destFX"||r.real()!=0)exit(240);
        NSLog(@"Verified imported return input %d output 0",src->space.bus(6));
        [self stopPlayback];self->dirty=NO;[timer invalidate];[NSApp terminate:nil];return;
      }
      if(interruptedBank&&self->recoveryAttempted)return;
      if(archiveWriter&&archiveStage==2&&session->ready&&session->seconds>1.3){
        [self->player pause];archiveStage=3;return;
      }
      if(archiveWriter&&archiveStage==3){
        if(!session->suspended)return;
        if(!heldAudio){
          heldAudio=std::make_shared<score::AudioArchive>();
          std::atomic_store(&session->download,heldAudio);return;
        }
        if(!heldAudio->complete)return;
        if(!heldAudio->failure.empty()||heldAudio->buffers.count<=savedSlot)exit(222);
        NSData *completed=[[NSData alloc] initWithBase64EncodedString:heldAudio->buffers[savedSlot] options:0];
        auto cut=self->resumeFrame;
        size_t prefix=8*cut;
        if(cut<=0||cut>=48000||completed.length!=savedTake.length||completed.length<=prefix+8)exit(223);
        auto original=(const uint8_t*)savedTake.bytes;
        auto restored=(const uint8_t*)completed.bytes;
        auto nonzero=[](uint8_t b){return b!=0;};
        if(memcmp(original+8,restored+8,prefix)||!std::any_of(original+8,original+8+prefix,nonzero))exit(224);
        // The fourth note starts at beat one, after the snapshot.
        size_t suffix=8*(1+std::max<int64_t>(cut,27693));
        if(std::any_of(original+suffix,original+savedTake.length,nonzero)||
           !std::any_of(restored+suffix,restored+completed.length,nonzero))exit(225);
        NSLog(@"Restored writer preserved %lld frames and recorded new audio",(long long)cut);
        archiveStage=4;[self->player play];return;
      }
      if(archiveTest&&!archiveWriter&&archiveStage==2&&testPort&&[name isEqual:@"three-speeds"]&&!heardResume){
        // Only the in-flight sample can sound between restore and beat four.
        if(self->restoreAudio&&session->seconds<self->resumeFrame/48000.-.1&&
           (session->left>0||session->right>0))exit(215);
        if(session->seconds>=4*60./104.){NSLog(@"Missing restored replay before beat four");exit(218);}
        if(session->ready&&session->left>0&&session->right>0){
          heardResume=YES;
          NSLog(@"Heard restored replay at %.6f before beat four",session->seconds.load());
        }
      }
      if(archiveTest&&archiveStage<2){
        if(session->done||ticks>500)exit(219);
        if(!archiveStage&&session->seconds>(growth?6.45:archiveWriter?.07:1.25)){
          if(archiveWriter){
            auto activePlan=std::atomic_load(&session->active);
            if(!activePlan||activePlan->scheduledTakes.empty())exit(226);
            savedSlot=activePlan->scheduledTakes.front().slot;
          }
          archiveStage=1;
          NSURL *url=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString]];
          if(restartPath)url=[NSURL fileURLWithPath:restartPath];
          [self captureAudioAt:url finished:^(BOOL ok){
            if(!ok)exit(220);
            if(restartPath){
              [timer invalidate];[self stopPlayback];self->dirty=NO;
              NSLog(@"Checkpoint saved for relaunch");[NSApp terminate:nil];return;
            }
            [self stopPlayback];[self load:url];[NSFileManager.defaultManager removeItemAtURL:url error:nil];
            if(!self->recordings.count)exit(221);
            if(archiveWriter)savedTake=[[NSData alloc] initWithBase64EncodedString:self->recordings[savedSlot] options:0];
            self->restoreAudio=[NSProcessInfo.processInfo.arguments containsObject:@"--archive-warm"];archiveStage=2;
            [self prepareAudio:nil];
          }];
        }
        return;
      }
      if(sharedTails&&session->ready&&session->seconds<2.3&&
         (session->left>0||session->right>0)){
        NSLog(@"Unexpected current graph signal %.9g %.9g at %.6f",session->left.load(),session->right.load(),session->seconds.load());
        exit(217);
      }
      if(sharedTails&&session->ready&&!heardResume){
        const double delta=session->seconds-self->resumeFrame/48000.;
        if(delta<-.06&&(session->tailL>0||session->tailR>0))exit(215);
        if(delta>.85)exit(216);
        if(delta>=0&&session->ringingCount>=2&&session->tailL>0&&session->tailR>0){
          heardResume=YES;
          NSLog(@"Reconstructed two overlapping shared hall tails");
        }
      }
      if(rebuild&&!sharedTails&&testPort&&session->ready&&[name isEqual:@"first-reverb"]&&!heardResume){
        const double delta=session->seconds-self->resumeFrame/48000.;
        if(delta<-.06&&(session->left>0||session->right>0))exit(215);
        if(delta>.65)exit(216);
        if(delta>=0&&session->left>0&&session->right>0){
          heardResume=YES;
          NSLog(@"Reconstructed isolated hall tail after %.6f seconds of preroll",self->resumeFrame/48000.);
        }
      }
      if(rebuild&&session->ready&&session->seconds<self->resumeFrame/48000.-.12&&
         (session->left>0||session->right>0)){NSLog(@"Audio escaped during rebuild");exit(215);}
      if(ticks%4==0){
        self->tabs.selectedSegment=(ticks/4)%3;[self change:nil];
        [self zoomBy:ticks%8?1:0 x:210 y:120];
      }
      if(switchTest&&session->ready&&!edits&&session->seconds>.55){
        self->tabs.selectedSegment=0;[self change:nil];[self selectX:0 y:0];
        self->input.string=shortBank?@"recordAudio(\\liveTake, beats: 1)":(wetBank||fallingBank)?@"recordAudio(\\liveTake, beats: 6)":(continuous||retireBank)?@"recordAudio(\\liveTake, beats: 7)":@"recordAudio(\\liveTake, beats: 1)";
        [self commit:nil];++edits;
      }
      if(switchTest&&session->ready&&edits==1&&session->seconds>([NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"]?10.75:8.9)){
        if(session->switches!=1||self->editedDuringRun||self->waitingRevision){NSLog(@"First replacement failed · %@",self->status.stringValue);exit(230);}
        self->tabs.selectedSegment=0;[self change:nil];
        // Append a zero-duration instruction without changing the existing
        // record clock. Commit the layout and new cell as a single revision.
        self->cols=shortBank?4:9;self->project[@"grid"][@"width"]=@(self->cols);
        self->project[@"sequences"][0][@"width"]=@(self->cols);
        [self selectX:self->cols-1 y:0];
        if([NSProcessInfo.processInfo.arguments containsObject:@"--duration-bank"])
          for(NSMutableDictionary *c in self->project[@"cells"])
            if([c[@"x"] intValue]==0)c[@"source"]=[NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"]?
              @"recordAudio(\\liveTake, beats: 1)":[NSProcessInfo.processInfo.arguments containsObject:@"--trim-bank"]?
              @"recordAudio(\\liveTake, beats: 3)":[NSProcessInfo.processInfo.arguments containsObject:@"--shrink-bank"]?
              @"recordAudio(\\liveTake, beats: 6)":@"recordAudio(\\liveTake, beats: 8)";
        if([NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"])
          for(NSMutableDictionary *c in self->project[@"cells"])
            if([c[@"x"] intValue]==6)c[@"source"]=@"replayAudio(\\liveTake,duration:1)";
        if(retireBank)for(NSMutableDictionary *c in self->project[@"cells"])
          if([c[@"x"] intValue]==0)c[@"source"]=@"recordAudio(\\newTake, beats: 1)";
        if(fallingBank)for(NSMutableDictionary *c in self->project[@"cells"])if([c[@"x"] intValue]==3)c[@"source"]=@"";
        self->input.string=resizeBank?@"recordAudio(\\secondTake, beats: 2)":@"vocode(\\fft,source:0,size:2048,amount:0)";
        [self commit:nil];++edits;
      }
      if(switchTest&&edits==2&&session->delayedTestRevision.load()){
        if(session->delayedTestRevision!=self->editSerial||session->switches!=1)exit(237);
        self->tabs.selectedSegment=0;[self change:nil];
        [self selectX:self->cols-1 y:0];
        self->input.string=@"recordAudio(\\replacementTake, beats: 2)";
        [self commit:nil];++edits;
        if(self->editSerial==session->delayedTestRevision)exit(238);
      }
      if(stageTest&&session->ready&&edits==1&&!parkStage&&session->seconds>2.6){
        NSString *capture=NSProcessInfo.processInfo.environment[@"BOUSTRO_STAGE_PREVIEW"];
        if(capture.length)studio_preview(self->grid,capture.fileSystemRepresentation);
        parkStage=1;
      }
      if(quantTest&&session->ready){
        BOOL alternate=[NSProcessInfo.processInfo.arguments containsObject:@"--alternate-quantum"];
        if((parkStage==0&&session->seconds>.3)||(parkStage==2&&session->seconds>3.6)){
          int n=parkStage==0?1:0;
          if([NSProcessInfo.processInfo.arguments containsObject:@"--launch-pressure"]){
            if(self->stageScene.numberOfItems<7)exit(195);
            n=parkStage==0?6:1;
          }
          [self->stageScene selectItemAtIndex:n];[self->stageQuantum selectItemAtIndex:alternate?(parkStage==0?0:3):(parkStage==0?1:2)];
          [self performanceLaunch:nil];
          if(!self->queuedFrame||fmod(self->queuedBeat,alternate?(parkStage==0?1.:16.):(parkStage==0?4.:8.))!=0)exit(191);
          heldTime=self->queuedFrame;parkStage++;
        }else if((parkStage==1||parkStage==3)&&!self->queuedFrame){
          auto launched=std::atomic_load(&session->active);
          if(!launched||std::none_of(launched->cues.begin(),launched->cues.end(),[expected=int64_t(heldTime)](const auto &c){return c.frame==expected;}))exit(194);
          NSLog(@"Launch %d at %lld expected %.0f · %@",parkStage,session->changeAt.load(),heldTime,self->status.stringValue);
          if(session->changeAt!=int64_t(heldTime)||session->revision!=self->editSerial||session->switches||self->waitingRevision||!self->performanceSong)exit(192);
          ++parkStage;
        }
      }
      if(stageLaunch&&session->ready&&parkStage<2){
        if(!parkStage&&session->seconds-self->resumeFrame/48000.>2){
          [self performanceFreeze:nil];parkStage=1;since=score::monotonic();
        }else if(parkStage==1&&score::monotonic()-since>.9){
          if(self->player.playing)exit(168);
          [self performanceFreeze:nil];parkStage=2;NSLog(@"Performance freeze and resume passed");
        }
      }
      if(structuralTest&&session->ready&&edits<6&&session->seconds>edits*2.6+.5){
        self->tabs.selectedSegment=0;[self change:nil];
        if(edits&&session->revision!=self->editSerial)exit(216);
        if(stageTest){
          if(edits==0||edits==3)[self performFromX:edits==0?2:4 y:0];
          if(edits==1||edits==2)[self performanceMute:nil];
          if(edits==4)[self stageReset:nil];
          if(edits==5)[self toggleStage:nil];
          NSLog(@"Performance action %d revision %d",edits,self->editSerial);
        }else if(edits==0||edits==2){
          NSMenuItem *item=[[NSMenuItem alloc]initWithTitle:@"Test" action:@selector(manageHead:) keyEquivalent:@""];
          item.tag=edits==0?1:2;[self manageHead:item];
        }else if(edits==1){
          NSDictionary *h=self->project[@"playheads"][1];
          if(![self updateHead:1 x:5 y:0 direction:@"left" sequence:h[@"sequence"] instrument:h[@"instrument"] audible:YES])exit(217);
        }else if(edits==3){
          if(![self applyWidth:10 height:2])exit(218);
        }else if(edits==4){
          [self appendReturn:stockLibrary()[@"returns"][2][@"binding"]];
        }else{
          [self assignVoice:stockLibrary()[@"banks"][@"Acid"][@"slide303"]];
        }
        ++edits;
      }
      if(stress&&session->ready&&ticks%6==0){
        self->columnDivider.resize(ticks%12?380:300,NO);
        self->rowDivider.resize(ticks%12?80:0,NO);
        [self->window setContentSize:NSMakeSize(ticks%12?1080:1150,ticks%12?640:700)];
        if(([name isEqual:@"cover-charge"]||[name isEqual:@"first-steps"])&&session->seconds>edits*3.+.2&&edits<4){
          self->tabs.selectedSegment=0;[self change:nil];[self selectX:1 y:0];
          self->input.string=[name isEqual:@"first-steps"]?(edits%2?@"note(2)":@"note(5)"):[NSString stringWithFormat:@"note(%d, hold: 5/6, amp: 0.7700, step: 1)",edits%2?41:42];
          [self commit:nil];++edits;
        }
      }
      auto active=std::atomic_load(&session->active);
      BOOL fullScore=[NSProcessInfo.processInfo.arguments containsObject:@"--full-song"];
      const double windowLength=fullScore?self->span*60./self->tempo:switchTest?([NSProcessInfo.processInfo.arguments containsObject:@"--long-bank"]?50.:26.):[name isEqual:@"first-steps"]?18.:active&&active->more?10.:std::min(stress?18.:10.,self->span*60./self->tempo);
      double elapsed=session->seconds-self->resumeFrame/48000.;
      if(elapsed<windowLength-((rebuild||archiveTest)?self->resumeFrame/48000.:0)&&ticks<(fullScore?int(windowLength*50)+1100:1100))return;
      if([name isEqual:@"first-steps"]&&self->visibleStart<3*8*60*48000/104)exit(98);
      if(growth&&!parkStarts)exit(252);
      if(dynamicBank){
        if(!active||active->writers.size()!=1||active->replays.size()!=1)exit(242);
        auto &w=active->writers.front();auto &r=active->replays.front();
        auto cycle=llround(w.start*104./(48000*60*8));
        auto expected=48000.*60/104*(1+cycle%2);
        if(cycle<3||fabs(w.frames-expected)>1||fabs(r.frames-expected/2)>1||r.length!=w.frames)exit(243);
        NSLog(@"Variable take %lld frames replayed over %lld frames",w.frames,r.frames);
      }
      if([name isEqual:@"first-steps"]&&!dynamicBank&&!growth&&!stress&&!structuralTest&&!switchTest){
        if(self->heard.size()<21||self->heardUntil<24)exit(158);
        NSLog(@"Retained %zu live notes across scheduling boundaries",self->heard.size());
      }
      if(stress||structuralTest)NSLog(@"Stress applied %d edits, revision %d, outstanding %d",edits,session->revision.load(),self->waitingRevision);
      if(switchTest){
        NSLog(@"Server swaps %d · %@",session->switches.load(),self->status.stringValue);
        if(retireBank){
          if(session->heldTransfers||session->splitTransfers)exit(247);
          NSLog(@"Retired writer without recording hold");
        }
        if(continuous){
          NSLog(@"Continuous recording holds %d",session->heldTransfers.load());
          int expectedSplits=[NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"]?0:1;
          if(session->heldTransfers||session->splitTransfers!=expectedSplits)exit(247);
          if(wetBank){
            NSLog(@"Recording tail reports %d peak %.7f",session->tailReports.load(),session->tailL.load());
            if(!session->tailReports||session->tailL<=0)exit(248);
          }
        }
        if((!testPort&&!session->bank()->seed)||!session->transfers||session->switches!=2||!active||score::bufferSizes(*active).empty()||(resizeBank?score::bufferSizes(*active).size()!=(shortBank?32:8):active->latency<=0)||
           self->editedDuringRun||self->waitingRevision||self->playBlock!=active->block)exit(229);
      }
      if(quantTest&&parkStage!=4)exit(193);
      if(stageLaunch&&parkStage!=2)exit(169);
      if(structuralTest&&edits!=6)exit(222);
      bool applied=!edits||(session->revision>0&&session->revision==self->editSerial&&!self->waitingRevision);
      [timer invalidate];[self stopPlayback];self->dirty=NO;
      if(!applied)exit(81);
      for(int i=0;i<1000&&!session->done;++i)usleep(3000);
      NSLog(@"%@ · %.2fs · starts %d · meter %d · stereo peaks %.5f %.5f · late %d · %s",name,session->seconds.load(),session->starts.load(),session->reports.load(),session->left.load(),session->right.load(),session->late.load(),session->error.c_str());
      if(!session->done||elapsed<windowLength-((rebuild||archiveTest)?self->resumeFrame/48000.:0)||session->reports<18*(windowLength-(archiveTest?self->resumeFrame/48000.:sharedTails?self->serverStart/48000.:0))||session->left<=0||session->right<=0||session->late||!session->error.empty())exit(71);
      [NSApp terminate:nil];
    }];return;
  }
  BOOL silentCheck=[NSProcessInfo.processInfo.arguments containsObject:@"--test-silent"];
  if(silentCheck)outputConfig.silent=true;
  // First Steps, with no audible output and no count-in.
  countIn=NO;project[@"bindings"][0][@"defaults"][@"amp"]=@0;
  [self prepareAudio:nil];
  __block int phase=0,ticks=0;
  __block double pausedAt=0;
  __block std::shared_ptr<score::Transport> session;
  [NSTimer scheduledTimerWithTimeInterval:0.05 repeats:YES block:^(NSTimer *timer){
    auto fail=^(int code){
      if(session){
        NSLog(@"Test %d failed at phase %d, starts %d revision %d late %d, degree %.2f, %@",code,phase,session->starts.load(),session->revision.load(),session->late.load(),self->events.size()>2?self->events[2].degree:-1,self->status.stringValue);
        session->stop=true;
        for(int i=0;i<1000&&!session->done;++i)usleep(3000);
      }
      exit(code);
    };
    if(++ticks>350||(!self->player&&!self->cancel&&phase<5)){
      NSLog(@"Live test failed at phase %d · %@ · %d starts",phase,self->status.stringValue,session?session->starts.load():0);
      fail(61);
    }
    if(!self->player&&phase<5)return;
    if(!session)session=self->player->engine;
    if(phase<5&&session!=self->player->engine)fail(62);
    switch(phase){
      case 0:
        if(session->seconds<.15)return;
        [self selectX:2 y:0];
        if(![self applyBlock:@[@[@"note(5, hits: 3)",@"rest(1)"]]])fail(66);
        [self restoreGrid:NO];[self restoreGrid:YES];phase++;break;
      case 1:
        if(session->seconds<1.35)return;
        if(self->events.at(2).degree!=5||session->revision<=0||(!silentCheck&&session->starts<6))fail(63);
        [self->player pause];phase++;break;
      case 2:pausedAt=session->seconds;phase++;break;
      case 3:
        if(session->seconds!=pausedAt)fail(64);
        [self->player play];phase++;break;
      case 4:
        if(session->seconds<2.65)return;
        if(session->late||(!silentCheck&&session->starts<9))fail(65);
        [self stopPlayback];phase++;break;
      case 5:
        if(!session->done)return;
        NSLog(@"%@ test passed · %d starts · %d late · edit revision %d",silentCheck?@"Silent transport":@"Live",session->starts.load(),session->late.load(),session->revision.load());
        self->dirty=NO;[timer invalidate];[NSApp terminate:nil];break;
    }
  }];
}
-(void)tick:(NSTimer*)timer{
  if(checking){
    NSArray *argv=NSProcessInfo.processInfo.arguments;
    if(![argv containsObject:@"--trace-files"]&&studio_paints(grid)<1){
      static int attempts=0;
      if(++attempts>400){fprintf(stderr,"No iPlug2 paint after 400 ticks\n");exit(44);}
      return;
    }
    if([argv containsObject:@"--test-menus"]){
      // Standard Edit commands resolve through the key window's responder chain.
      if(!window.isKeyWindow){
        static int focusAttempts=0;
        if(++focusAttempts>200)exit(199);
        [window makeKeyAndOrderFront:nil];
        return;
      }
      [self load:[NSBundle.mainBundle URLForResource:@"copper-return-crosscurrents" withExtension:@"json"]];
      [window makeFirstResponder:input];
      [self menuNeedsUpdate:sendMenu];
      [self menuNeedsUpdate:fxMenu];
      NSMutableArray<NSMenu *> *pending=[NSMutableArray arrayWithObject:NSApp.mainMenu];
      NSInteger commands=0,examples=0;
      while(pending.count){
        NSMenu *menu=pending.lastObject;
        [pending removeLastObject];
        [menu update];
        for(NSMenuItem *item in menu.itemArray){
          if(item.separatorItem||item.hidden)continue;
          if(item.submenu){[pending addObject:item.submenu];continue;}
          if(item.action==@selector(chooseExample:)){
            NSString *file=[item.representedObject[1] lastPathComponent];
            if(![NSBundle.mainBundle URLForResource:file withExtension:nil]){
              NSLog(@"Missing example %@",file);exit(196);
            }
            ++examples;
          }
          id target=item.target?:[NSApp targetForAction:item.action to:nil from:item];
          if(!target||![target respondsToSelector:item.action]){
            NSLog(@"Unresolved command %@ / %@",menu.title,item.title);exit(197);
          }
          ++commands;
        }
      }
      if(!examples||!sendMenu.numberOfItems||!fxMenu.numberOfItems)exit(198);
      NSLog(@"Verified %ld menu commands including %ld examples",(long)commands,(long)examples);
      exit(0);
    }
    if([argv containsObject:@"--test-flow-preview"]){
      static int wait=0,paint=0;
      if(++wait>500)exit(210);
      if(wait==1){
        [self load:[NSBundle.mainBundle URLForResource:@"compass-rose" withExtension:@"json"]];
        tabs.selectedSegment=2;[self change:nil];return;
      }
      if(!routePreview)return;
      NSMutableSet *directions=[NSMutableSet set];
      for(NSArray *route in routePreview){
        [directions addObject:route[2]];
        if(![route[1] count]||[route[1] count]!=[route[7] count])exit(211);
      }
      if(directions.count!=4||player)exit(212);
      if(!paint){
        paint=studio_paints(grid);
        NSString *capture=NSProcessInfo.processInfo.environment[@"BOUSTRO_FLOW_PREVIEW"];
        if(capture.length)studio_preview(grid,capture.fileSystemRepresentation);
        [self frame];return;
      }
      if(studio_paints(grid)<=paint)return;
      NSLog(@"Silent four-direction flow preview passed");exit(0);
    }
    if([argv containsObject:@"--test-phrase"]){
      try{
        traceOnly=YES;previewBeats=8;if(![self render])exit(147);
        [self retainNotesUntil:2.5];[self retainNotesUntil:8];if(heard.size()!=7)exit(148);
        clip=score::Clip::capture(heard,0,0,8,1);originalClip=clip;
        [self changeClip:clip.edit(0,4,true,2)];
        if(clip.notes.size()!=6||clip.notes[0].beat!=1||clip.notes[0].degree!=4||clip.notes[3].beat!=5)exit(149);
        NSMenuItem *menuItem=[NSMenuItem new];menuItem.tag=3;[self phraseCommand:menuItem];if(clip.notes.size()!=7)exit(150);
        menuItem.tag=4;[self phraseCommand:menuItem];if(clip.notes.size()!=6)exit(151);
        App *roundtrip=[self renderSnapshot];roundtrip->project=[[self clipDocument] mutableCopy];
        roundtrip->cols=[roundtrip->project[@"cells"] count];roundtrip->rows=1;roundtrip->traceOnly=YES;
        if(![roundtrip render]||roundtrip->events.size()!=clip.notes.size())exit(156);
        for(size_t i=0;i<clip.notes.size();++i){
          auto &e=roundtrip->events[i],&original=clip.notes[i];
          if(e.degree!=original.degree||fabs(e.beat-original.beat)>1e-9||fabs(e.hz-original.hz)>1e-6||e.controls!=original.controls)exit(157);
        }
        score::Plan preview;[self renderClip:clip plan:&preview];if(preview.cues.empty())exit(152);
        NSData *pcm=[self renderClip:clip plan:nullptr];auto bytes=(const uint8_t*)pcm.bytes;
        if(pcm.length<48000||bytes[34]!=24||bytes[22]!=2||bytes[24]!=128||bytes[25]!=187)exit(153);
        bool signal=false;
        for(NSUInteger i=512;i<pcm.length;i++)if(bytes[i]>4&&bytes[i]<251){signal=true;break;}
        if(!signal)exit(154);
        NSLog(@"Capture, mirror, copies, undo/redo, audition plan and stereo 48/24 phrase export passed");exit(0);
      }catch(const std::exception &e){NSLog(@"Phrase error %s",e.what());exit(155);}
    }
    if([argv containsObject:@"--test-audition-queue"]){
      tempo=300;playBlock=64;
      NSMutableDictionary *all=[NSMutableDictionary dictionary];
      for(NSDictionary *group in [stockLibrary()[@"banks"] allValues])[all addEntriesFromDictionary:group];
      NSArray *names=[self voiceMatches:all query:@"  guttersynth "];
      if(names.count!=2||[self voiceMatches:all query:@"acid"].count!=13||
         [self voiceMatches:all query:@""].count!=42||[self voiceMatches:all query:@"no_such_voice_"].count)exit(237);
      NSPopUpButton *menu=[NSPopUpButton new];[menu addItemsWithTitles:names];
      if([self auditionQueue:names bank:all picker:menu silent:YES opened:nil]!=2||![menu.titleOfSelectedItem isEqual:names.lastObject])exit(238);
      __block NSInteger actions=0;
      NSTimer *testTimer=[NSTimer timerWithTimeInterval:.1 repeats:YES block:^(NSTimer *timer){
        if(!NSApp.modalWindow)return;
        [NSApp stopModalWithCode:actions++==0?NSAlertSecondButtonReturn:NSAlertFirstButtonReturn];
      }];
      [NSRunLoop.mainRunLoop addTimer:testTimer forMode:NSModalPanelRunLoopMode];
      NSInteger completed=[self auditionQueue:names bank:all picker:menu silent:YES opened:nil];
      [testTimer invalidate];
      if(completed!=1||actions!=2||![menu.titleOfSelectedItem isEqual:names.lastObject])exit(239);
      NSLog(@"Voice filter, silent queue, next and stop passed");exit(0);
    }
    if([argv containsObject:@"--test-voice-phrases"]){
      tempo=120;playBlock=64;
      for(NSDictionary *bank in [stockLibrary()[@"banks"] allValues])for(NSDictionary *b in bank.allValues)@autoreleasepool{
        NSString *pitchMode=b[@"pitch"][@"mode"];
        NSString *value=[pitchMode isEqual:@"midi"]?@"60":[pitchMode isEqual:@"frequency"]?@"220":[pitchMode isEqual:@"ratio"]?@"3/2":@"1";
        auto custom=[self instrumentPhrase:b primary:value];
        NSArray *draftCells=[self previewCells:b primary:value explicitVoice:YES];
        auto explicitNotes=[self tracePreview:draftCells binding:b];
        for(auto *eventsToCheck:{&custom,&explicitNotes}){
          int sounding=0;
          for(auto &e:*eventsToCheck)if(e.x>=0){
            ++sounding;
            if(e.degree!=score::Sequence::number(value.UTF8String)||e.hold!=2||e.instrument!=[b[@"id"] UTF8String]){
              NSLog(@"Wrong preview %@ degree %g hold %g voice %s",b[@"id"],e.degree,e.hold,e.instrument.c_str());exit(235);
            }
          }
          if(sounding!=1){NSLog(@"Wrong count %@ %d",b[@"id"],sounding);exit(236);}
        }
        auto notes=[self instrumentPhrase:b primary:@""];
        for(auto &e:notes)if(e.x>=0){
          printf("%s %.12g %.12g %.12g %.12g",[b[@"id"] UTF8String],e.beat,e.degree,e.hold,e.hz);
          for(auto &[k,v]:e.controls)printf(" %s=%.12g",k.c_str(),v);
          printf("\n");
        }
        NSData *wav=renderSC(notes,tempo,@{@0:b},@{b[@"id"]:b},@[],4,64,false,nullptr,nullptr);
        const int16_t *pcm=(const int16_t*)wav.bytes;
        int peak=0;
        for(NSUInteger i=128;i<wav.length/2;i++)peak=std::max(peak,abs(int(pcm[i])));
        if(wav.length<384000||peak<2){NSLog(@"Silent phrase %@",b[@"id"]);exit(234);}
      }
      exit(0);
    }
    if([argv containsObject:@"--test-stock"]){
      try{
        if([self applyWidth:2 height:1]||![self applyWidth:12 height:4]||[project[@"sequences"][0][@"height"] intValue]!=4)exit(128);
        [self restoreGrid:NO];if(cols!=8||rows!=1)exit(129);
        [self selectX:3 y:0];
        NSMenuItem *place=[[NSMenuItem alloc]initWithTitle:@"Left" action:@selector(placeHead:) keyEquivalent:@""];
        place.tag=1;place.representedObject=@"left";[self placeHead:place];
        if([project[@"playheads"] count]!=2||![project[@"playheads"][1][@"x"] isEqual:@3])exit(125);
        [self restoreGrid:NO];if([project[@"playheads"] count]!=1)exit(126);
        [self restoreGrid:YES];if(inspector.indexOfSelectedItem!=1)exit(127);
        [self restoreGrid:NO];
        NSURL *copyURL=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:[NSUUID.UUID.UUIDString stringByAppendingString:@".json"]]];
        if(documentURL||![self saveDocument:copyURL]||![documentURL isEqual:copyURL])exit(164);
        [self load:copyURL];if(![documentURL isEqual:copyURL]||dirty)exit(165);
        [NSFileManager.defaultManager removeItemAtURL:copyURL error:nil];
        [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
        if(documentURL)exit(166);
        if([stockLibrary()[@"templates"] count]<8)exit(134);
        [self selectX:0 y:0];[self moveX:1 y:0 extend:YES];
        if(![self defineArea:@"regions" name:@"intro" replacing:NO]||[self defineArea:@"sequences" name:@"intro" replacing:NO])exit(135);
        [self restoreGrid:NO];if([project[@"regions"] count])exit(136);
        if(![self defineArea:@"sequences" name:@"intro" replacing:NO])exit(137);
        [self selectArea:[project[@"sequences"] lastObject]];
        if([[self rectangle][0] count]!=2)exit(138);
        NSArray *source=[self rectangle];
        if(![self copyArea:[project[@"sequences"] lastObject] name:@"introCopy"]||
           ![[self rectangle] isEqual:source]||[project[@"sequences"] count]!=3)exit(162);
        [self restoreGrid:NO];
        if([project[@"sequences"] count]!=2||![[self rectangle] isEqual:source])exit(163);
        [self restoreGrid:NO];
        NSMutableDictionary *clone=[self.currentBinding mutableCopy];clone[@"id"]=@"copyVoice";
        [self assignVoice:clone];if(![self.currentBinding[@"id"] isEqual:@"copyVoice"])exit(139);
        [self restoreGrid:NO];if([project[@"bindings"] count]!=1)exit(140);
        NSDictionary *oldHead=project[@"playheads"][0];
        if([self updateHead:0 x:cols y:0 direction:@"left" sequence:oldHead[@"sequence"] instrument:oldHead[@"instrument"] audible:NO])exit(174);
        if(![self updateHead:0 x:1 y:0 direction:@"left" sequence:oldHead[@"sequence"] instrument:oldHead[@"instrument"] audible:NO])exit(175);
        if(![project[@"playheads"][0][@"direction"] isEqual:@"left"]||![project[@"playheads"][0][@"id"] isEqual:oldHead[@"id"]])exit(176);
        [self restoreGrid:NO];if(![project[@"playheads"][0] isEqual:oldHead])exit(177);
        NSMenuItem *headAction=[NSMenuItem new];headAction.tag=1;[self manageHead:headAction];
        headAction.tag=0;[self manageHead:headAction];
        if(![project[@"playheads"][1][@"audible"] isEqual:@NO])exit(141);
        headAction.tag=2;[self manageHead:headAction];if([project[@"playheads"] count]!=1)exit(142);
        if([self changeDefault:@"amp" value:@"2"]||![self changeDefault:@"amp" value:@"1/8"])exit(143);
        if(![self.currentBinding[@"defaults"][@"amp"] isEqual:@"1/8"])exit(144);
        [self restoreGrid:NO];
        [self selectX:0 y:0];[self moveX:1 y:0 extend:YES];
        NSArray *original=[self rectangle];
        if(![self transformSelection:@"mirror(axis:\\x).repeat(x:2)"]||![[self rectangle][0][2] isEqual:original[0][1]])exit(145);
        [self restoreGrid:NO];if(![[self rectangle] isEqual:original])exit(146);
        auto excerpt=[self barForAudition];
        if(excerpt.notes.size()!=3||excerpt.beats()!=4)exit(159);
        int voices=0,returns=0;
        for(NSDictionary *bank in [stockLibrary()[@"banks"] allValues])for(NSDictionary *b in bank.allValues)@autoreleasepool{
          if(!voices){
            GridWindow testWindow;
            NSDictionary *fx=[stockLibrary()[@"returns"] firstObject][@"binding"];
            score::Event send{};send.x=-3;send.effect=[fx[@"id"] UTF8String];send.amp=.5;send.duration=8;
            score::Event gain{};gain.x=-2;gain.amp=-12;gain.duration=4;
            for(int i=0;i<3;++i){
              score::Plan graphPlan;
              std::vector<double> starts;
              send.beat=gain.beat=testWindow.begin=2*i;
              if(i){send.amp=.75;send.duration=4;gain.amp=-9;gain.duration=1;}
              if(!renderSC({gain,send},120,@{@0:b},@{b[@"id"]:b},@[fx],testWindow.begin+2,64,false,nullptr,
                           &graphPlan,&testWindow,recording::Arena::count,false,nil,&starts))exit(238);
              double expected=i==0?0:i==1?-6:-9;
              if(starts.size()!=2||starts.front()!=expected)exit(238);
              score::Output osc;
              score::Packet reference;reference.text("/boustro/part/gain");reference.text(",ifff");
              reference.integer(0);reference.real(expected);reference.real(gain.amp);reference.real(gain.duration*.5);
              if(osc.encode(5,gain,.5,"",starts.front()).bytes!=reference.bytes)exit(238);
              double wet=i==0?0:i==1?.125:.4375;
              score::Packet aux;aux.text("/boustro/part/send");aux.text(",isfff");
              aux.integer(0);aux.text(send.effect);aux.real(wet);aux.real(send.amp);aux.real(send.duration*.5);
              if(starts.back()!=wet||osc.encode(3,send,.5,"",starts.back()).bytes!=aux.bytes)exit(239);
            }
            NSLog(@"Rolling OSC gain and send matched initial, interrupted and completed ramps");
          }
          auto barNotes=revoiceBar(excerpt,project[@"bindings"],b);
          if(barNotes.size()!=3||barNotes[2].beat!=2||barNotes[0].instrument!=[b[@"id"] UTF8String])exit(160);
          if(score::Sequence::pitched([b[@"pitch"][@"mode"] UTF8String])&&barNotes[1].hz!=excerpt.notes[1].hz)exit(161);
          if(!score::Sequence::pitched([b[@"pitch"][@"mode"] UTF8String])&&barNotes[0].hz!=auditionEvent(b).hz)exit(161);
          if([b[@"id"] isEqual:@"hat"]&&auditionEvent(b).hz!=4010)exit(161);
          auto plan=auditionPlan(b,64);
          if(plan->cues.empty()||plan->setup.empty())exit(115);
          NSData *wav=renderSC({auditionEvent(b)},120,@{@0:b},@{b[@"id"]:b},@[],2,64,false,nullptr,nullptr);
          const int16_t *pcm=(const int16_t*)wav.bytes;
          int peak=0;
          for(NSUInteger i=128;i<wav.length/2;i++)peak=std::max(peak,abs(int(pcm[i])));
          if([b[@"policy"] isEqual:@"persistent"]){
            // Primary plus two replay rows. Check the actual scheduled OSC
            // destinations for note updates, shared sweep and gate release.
            std::vector<score::Event> poly;
            for(int pass=0;pass<2;++pass)for(int partRow=-1;partRow<=1;++partRow){
              auto hit=auditionEvent(b);
              hit.replayRow=partRow;hit.beat=pass;hit.hz=200+partRow*40+pass*5;
              hit.controls["accent"]=partRow==pass;
              hit.controls["slide"]=partRow==0?.03:0;
              poly.push_back(hit);
            }
            auto sweep=poly.front();sweep.x=-6;sweep.beat=1.5;sweep.effect="amp";
            sweep.degree=.06;sweep.amp=.03;sweep.duration=.25;poly.push_back(sweep);
            auto stop=sweep;stop.x=-1;stop.beat=2;poly.push_back(stop);
            score::Plan schedule;
            if(!renderSC(poly,120,@{@0:b},@{b[@"id"]:b},@[],3,64,false,nullptr,&schedule))exit(236);
            std::map<int,int> pitches;
            std::set<int> changed,swept,closed,accents,slides;
            std::string accentPort=[(b[@"controls"][@"accent"][@"control"]?:@"accent") UTF8String];
            std::string port=[b[@"pitch"][@"control"] UTF8String];
            for(const auto &cue:schedule.cues){
              const auto &bytes=cue.message.bytes;
              score::SharedSpace::Reader r{bytes.data(),bytes.data()+bytes.size()};
              auto op=r.text();r.text();
              if(op=="/s_new"&&r.text()==[b[@"synthDef"] UTF8String]){
                int node=r.word();r.word();r.word();
                while(r.p<r.end){auto key=r.text();auto value=r.real();if(key==port)pitches[node]=int(value);}
              }else if(op=="/n_set"){
                int node=r.word();
                if(!pitches.count(node))continue;
                if(cue.frame==36000){swept.insert(node);continue;}
                while(r.p<r.end){
                  auto key=r.text();auto value=r.real();
                  if(cue.frame==24000){
                    if(key==port&&value==pitches.at(node)+5)changed.insert(node);
                    if(key==accentPort&&value==(pitches.at(node)==240?1.f:0.f))accents.insert(node);
                    if(key=="slide"&&value==(pitches.at(node)==200?.03f:0.f))slides.insert(node);
                  }
                  if(cue.frame==48000&&key=="gate"&&value==0)closed.insert(node);
                }
              }
            }
            NSLog(@"%@ persistent rows %zu updated %zu swept %zu closed %zu",b[@"id"],pitches.size(),changed.size(),swept.size(),closed.size());
            if(pitches.size()!=3||changed.size()!=3||swept.size()!=3||closed.size()!=3||slides.size()!=3||accents.size()!=3)exit(237);
          }
          NSLog(@"Voice %@ peak %d · %lu WAV bytes",b[@"id"],peak,(unsigned long)wav.length);
          if(wav.length<192000||peak<2)exit(124);
          voices++;
        }
        if(voices!=42)exit(116);
        tempo=90;previewBeats=3;
        for(NSDictionary *stockEntry in stockLibrary()[@"returns"])@autoreleasepool{
          NSDictionary *effect=stockEntry[@"binding"];
          NSString *alias=effect[@"id"];
          NSURL *url=[NSBundle.mainBundle URLForResource:effect[@"synthDef"] withExtension:@"scsyndef"];
          NSData *data=[NSData dataWithContentsOfURL:url];
          score::SynthDef def(data.bytes,data.length);
          auto imported=importedReturn(def,url.path,@"inBus",@"outBus");
          for(NSString *key in effect[@"controls"]){
            NSString *port=effect[@"controls"][key][@"control"]?:key;
            if(!imported[@"controls"][port])throw std::runtime_error("Missing effect port "+std::string(port.UTF8String));
          }
          project[@"effects"]=@[effect];
          project[@"cells"]=@[@{@"x":@0,@"y":@0,@"source":[NSString stringWithFormat:@"send(\\%@,1)",alias]},
                              @{@"x":@1,@"y":@0,@"source":@"note(0,hold:1/8,step:3)"}];
          NSData *dataOut=[self render];
          if(dataOut.length<200000)exit(117);
          [self menuNeedsUpdate:fxMenu];
          if(fxMenu.itemArray.firstObject.submenu.numberOfItems!=[effect[@"controls"] count])exit(130);
          if([alias isEqual:@"dub"]){
            auto params=returnParams(effect,8,tempo);
            if(fabs([params[@"delaySeconds"] doubleValue]-.5)>1e-8||params[@"time"])exit(118);
            const int16_t *samples=(const int16_t*)dataOut.bytes;
            int quiet=0,echo=0;
            for(int i=0;i<4800;i++){
              quiet=std::max(quiet,abs(int(samples[36000+i])));
              echo=std::max(echo,abs(int(samples[48000+i])));
            }
            NSLog(@"Tempo delay at 90 BPM · former offset %d · half-second echo %d",quiet,echo);
            if(echo<50||quiet>echo/4)exit(119);
            NSMutableArray *many=[NSMutableArray array],*commands=[NSMutableArray array];
            for(int j=0;j<12;j++){
              NSMutableDictionary *copy=[effect mutableCopy];
              copy[@"id"]=[NSString stringWithFormat:@"echo%d",j];
              [many addObject:copy];
              [commands addObject:@{@"x":@(j),@"y":@0,@"source":[NSString stringWithFormat:@"send(\\echo%d, 1/12)",j]}];
            }
            [commands addObject:@{@"x":@12,@"y":@0,@"source":@"fx(\\echo3, time:1/2)"}];
            [commands addObject:@{@"x":@13,@"y":@0,@"source":@"note(0,hold:1/8,step:3)"}];
            project[@"effects"]=many;project[@"cells"]=commands;
            if(![self applyWidth:14 height:1])exit(131);
            NSData *stacked=[self render];
            const int16_t *mix=(const int16_t*)stacked.bytes;
            if(stacked.length<200000)exit(132);
            int early=0,late=0;
            for(int j=0;j<4800;j++){
              early=std::max(early,abs(int(mix[32000+j])));
              late=std::max(late,abs(int(mix[48000+j])));
            }
            NSLog(@"Twelve sends · automated echo %d · other echoes %d",early,late);
            if(early<10||late<early*3)exit(133);
            double invalid=-1;
            bool refused=false;
            try{effectPort(effect,@"time",invalid,tempo);}catch(const std::exception&){refused=true;}
            if(!refused)exit(120);
          }
          ++returns;NSLog(@"Rendered %@",alias);
        }
        if(returns!=11)exit(121);
        [self menuNeedsUpdate:sendMenu];
        if(sendMenu.numberOfItems!=1)exit(122);
        NSLog(@"%d voice renders and %d effect renders passed",voices,returns);
        exit(0);
      }catch(const std::exception &e){NSLog(@"Stock failed %s",e.what());exit(123);}
    }
    if([argv containsObject:@"--test-sections"]){
      tabs.selectedSegment=1;[self change:nil];
      if(![self writeSection:@"A" beats:4 add:YES]||![self writeSection:@"A" beats:4 add:YES])exit(111);
      part=0;input.editable=YES;input.string=@"set(amp: 0.09)";enabled.state=NSControlStateValueOn;
      [self applySceneCell];
      if(![sections[0][4][0][2] isEqual:sections[1][4][0][2]]||![sections[0][4][0][2] isEqual:@"set(amp: 0.09)"])exit(112);
      if(![self writeSection:@"B" beats:2 add:NO]||songLength!=6||[self writeSection:@"C" beats:0 add:YES])exit(113);
      if([self render].length<48000||events.empty())exit(114);
      NSString *err=nil;
      NSArray *songRows=songedit::format(project[@"song"]);
      id roundtrip=songedit::parse(@"4",songRows[0],songRows[1],project,&err);
      if(err||![roundtrip isEqual:project[@"song"]])exit(115);
      if(songedit::parse(@"3",@"A = 0 0",@"A = 1",project,&err)||!err)exit(116);
      if(songedit::parse(@"3",@"A = 0",@"B = 1",project,&err)||!err)exit(117);
      if(songedit::parse(@"3",@"A = 0",@"A = 1/0",project,&err)||!err)exit(118);
      id revised=songedit::parse(@"3",@"A = 0",@"A = 1/2 | {\"0\":{\"enabled\":true,\"source\":\"set(amp: 0.1)\"}}",project,&err);
      if(err||!revised)exit(119);
      if([revised[@"timeline"][0][@"beats"] doubleValue]!=1.5)exit(122);
      revised[@"timeline"][0][@"beats"]=@"3/2";
      project[@"song"]=revised;[self finishSection:0];
      if(songLength!=1.5||![sections[0][4][0][2] isEqual:@"set(amp: 0.1)"]||[self render].length<48000)exit(120);
      if(songedit::parse(@"3",@"",@"",project,&err)||err)exit(121);
      NSLog(@"Song editing, section authoring and shared scene cells passed");exit(0);
    }
    if([argv containsObject:@"--test-bar-audition"]){
      [self load:[NSBundle.mainBundle URLForResource:@"copper-return" withExtension:@"json"]];
      tabs.selectedSegment=1;[self change:nil];
      choice=4;
      if(sections.count<5||[sections[choice][0] doubleValue]!=80)exit(221);
      [inspector selectItemAtIndex:0];part=1;
      if([self auditionIndex]!=1)exit(226);
      auto excerpt=[self barForAudition];
      NSDictionary *voice=stockLibrary()[@"banks"][@"Acid"][@"slide303"];
      auto notes=revoiceBar(excerpt,project[@"bindings"],voice);
      if(notes.size()!=9||excerpt.beats()!=4)exit(222);
      double onsets[]={0,1,2,2.25,2.5,2.75,3.25,3.5,3.75};
      double accents[]={.7,0,.65,0,1,0,0,1,0};
      double slides[]={0,.1,0,0,.1,0,.1,0,0};
      for(int i=0;i<9;i++){
        auto &e=notes[i];
        if(e.beat!=onsets[i]||e.hold!=(i==0?2:i==1?1:.25)||e.hz!=excerpt.notes[i].hz||
           std::abs(e.controls.at("accent")-accents[i])>1e-8||std::abs(e.controls.at("slide")-slides[i])>1e-8)exit(223);
      }
      auto last=excerpt.notes.front();last.lane=1;last.beat=10.5;last.hold=3;
      heard={last};heardFrom=8;heardUntil=12;
      auto recent=[self barForAudition];
      auto clipped=revoiceBar(recent,project[@"bindings"],voice);
      if(clipped.size()!=1||clipped[0].beat!=2.5||clipped[0].hold!=1.5)exit(224);
      heardFrom=8.25;
      if([self barForAudition].notes.size()!=9)exit(225);
      NSString *original=project[@"playheads"][0][@"instrument"];
      NSMutableDictionary *clone=[voice mutableCopy];clone[@"id"]=@"auditionTest";
      NSDictionary *before=[project copy];
      NSUInteger depth=undoGrid.count;
      NSString *issue=[self checkBrowserVoice:clone target:[self auditionIndex]];
      if(![issue containsString:@"open"]||!issue||![before isEqual:project]||undoGrid.count!=depth)exit(231);
      if(![self addBrowserVoice:clone]||[self addBrowserVoice:clone]||
         ![before[@"playheads"] isEqual:project[@"playheads"]]||undoGrid.count!=depth+1)exit(232);
      for(NSDictionary *source in before[@"bindings"])
        if([source[@"id"] isEqual:before[@"playheads"][1][@"instrument"]]){
          clone=[source mutableCopy];clone[@"id"]=@"compatibleTest";break;
        }
      if([self checkBrowserVoice:clone target:[self auditionIndex]])exit(233);
      [self assignVoice:clone atIndex:[self auditionIndex]];
      if(![original isEqual:project[@"playheads"][0][@"instrument"]]||
         ![project[@"playheads"][1][@"instrument"] isEqual:@"compatibleTest"]||
         choice!=4||part!=1)exit(227);
      part=-1;if([self auditionIndex]!=0)exit(228);
      [self load:[NSBundle.mainBundle URLForResource:@"copper-return" withExtension:@"json"]];
      tabs.selectedSegment=1;[self change:nil];choice=4;
      NSMutableDictionary *longSong=[project[@"song"] mutableCopy];
      NSMutableArray *timeline=[longSong[@"timeline"] mutableCopy];
      NSMutableDictionary *later=[timeline.lastObject mutableCopy];
      later[@"beats"]=@4096;[timeline addObject:later];
      longSong[@"timeline"]=timeline;project[@"song"]=longSong;
      part=1;
      if([self barForAudition].notes.size()!=9)exit(229);
      [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
      tabs.selectedSegment=0;[self change:nil];
      NSMutableArray *cells=[project[@"cells"] mutableCopy];
      for(NSUInteger i=0;i<cells.count;i++)if([cells[i][@"x"] intValue]==0){
        NSMutableDictionary *c=[cells[i] mutableCopy];c[@"source"]=@"rest(10)";cells[i]=c;
      }
      project[@"cells"]=cells;
      auto delayed=[self barForAudition];
      if(delayed.notes.empty()||delayed.notes.front().beat!=2)exit(230);
      NSLog(@"Copper Return Pressure bar, articulation, recent history and hold clipping passed");exit(0);
    }
    if([argv containsObject:@"--test-instrument-form"]){
      NSString *file=[NSBundle.mainBundle pathForResource:@"boustroAccent303" ofType:@"scsyndef"];
      NSData *raw=[NSData dataWithContentsOfFile:file];
      score::SynthDef d(raw.bytes,raw.length);
      for(int n=0;n<48;++n)d.controls["macro"+std::to_string(n)]={.25f,false};
      NSDictionary *voice=makeBinding(d,file,@"acidLead",@"freq",@"midi",@"gate");
      InstrumentForm form(voice,d);
      NSAlert *panel=form.alert;
      [panel layout];[panel.window.contentView layoutSubtreeIfNeeded];
      [form.text.layoutManager ensureLayoutForTextContainer:form.text.textContainer];
      [form.text scrollRangeToVisible:NSMakeRange(form.text.string.length,0)];
      if(form.scroll.contentView.bounds.origin.y<=0||![form.binding(voice,d,file)[@"controls"] isEqual:voice[@"controls"]])exit(212);
      [form.text scrollRangeToVisible:NSMakeRange(0,0)];
      if(form.mode.rootHz.enabled)exit(215);
      [form.mode selectItemWithTitle:@"nTet"];
      form.mode.rootHz.stringValue=@"432";form.mode.divisions.stringValue=@"19";form.mode.period.stringValue=@"3";
      auto equal=form.binding(voice,d,file);
      if(auditionEvent(equal).hz!=432||[equal[@"pitch"][@"divisions"] intValue]!=19||form.mode.ratios.enabled)exit(216);
      form.mode.divisions.stringValue=@"2.5";
      bool refused=false;try{form.binding(voice,d,file);}catch(const std::exception &){refused=true;}
      if(!refused)exit(217);
      form.mode.divisions.stringValue=@"19";
      [form.mode selectItemWithTitle:@"table"];
      form.mode.ratios.stringValue=@"1, 5/4, 3/2";
      auto table=form.binding(voice,d,file);
      NSData *json=[NSJSONSerialization dataWithJSONObject:table options:0 error:nil];
      NSDictionary *back=[NSJSONSerialization JSONObjectWithData:json options:0 error:nil];
      InstrumentForm reopened(back,d);
      auto copy=reopened.binding(back,d,file);
      if(![copy[@"pitch"] isEqual:table[@"pitch"]]||![table[@"pitch"][@"ratios"] isEqual:@[@1,@1.25,@1.5]]||
         auditionEvent(copy).hz!=432||!form.mode.ratios.enabled||form.mode.divisions.enabled)exit(218);
      NSLog(@"Tuning fields, fractions, JSON reopen and audition pitch passed");
      if(NSString *dest=NSProcessInfo.processInfo.environment[@"BOUSTRO_FORM_PREVIEW"]){
        NSView *view=panel.window.contentView;
        [panel.window orderFront:nil];
        [panel.window displayIfNeeded];
        [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.15]];
        [CATransaction flush];
        auto rep=[view bitmapImageRepForCachingDisplayInRect:view.bounds];
        [NSGraphicsContext saveGraphicsState];
        NSGraphicsContext.currentContext=[NSGraphicsContext graphicsContextWithBitmapImageRep:rep];
        CGContextRef context=NSGraphicsContext.currentContext.CGContext;
        [NSColor.windowBackgroundColor setFill];NSRectFill(view.bounds);
        [view.layer renderInContext:context];
        [NSGraphicsContext restoreGraphicsState];
        [panel.window orderOut:nil];
        if(![[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}] writeToFile:dest atomically:YES])exit(213);
      }
      form.text.string=@"tone=cutoff, shape\nmacro47\nlevel=amp";
      if(!d.controls.count("amp"))form.text.string=@"tone=cutoff, shape\nmacro47";
      [form.mode selectItemWithTitle:@"raw"];[form.policy selectItemWithTitle:@"persistent"];
      auto edited=form.binding(voice,d,file);
      if(![edited[@"controls"][@"tone"][@"control"] isEqual:@"cutoff"]||!edited[@"controls"][@"shape"]||
         !edited[@"controls"][@"macro47"]||![edited[@"pitch"][@"mode"] isEqual:@"raw"]||
         ![edited[@"stop"][@"control"] isEqual:@"gate"])exit(214);
      NSLog(@"Instrument editor scroll, aliases, mode and release passed");exit(0);
    }
    if([argv containsObject:@"--check-clip"]||[argv containsObject:@"--check-score"]){
      [self load:[NSURL fileURLWithPath:argv.lastObject]];
      if(![window.title hasSuffix:[argv.lastObject lastPathComponent]]||([argv containsObject:@"--check-clip"]&&!project[@"audioFiles"]))exit(166);
      try{
        NSData *mix=[self renderMaster:YES];
        if(!mix||![mix writeToFile:NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_WAV"] atomically:YES])exit(167);
        NSLog(@"Score export %lu bytes",(unsigned long)mix.length);exit(0);
      }catch(const std::exception &ex){NSLog(@"Score export failed %s",ex.what());exit(168);}
    }
    if([argv containsObject:@"--test-polytempo"]){
      [self selectX:0 y:0];col=1;
      if(![self defineArea:@"regions" name:@"quick" replacing:NO])exit(181);
      [self setClock:@{@"subdivisions":@2} region:0];
      auto timed=[self renderSnapshot];timed->previewBeats=8;
      if(![timed render]||timed->events.size()<3||fabs(timed->events[1].beat-.5)>1e-8||fabs(timed->events[2].beat-1)>1e-8)exit(182);
      if([timed renderMaster:YES].length<96000)exit(183);
      [self setClock:nil region:0];if(project[@"regions"][0][@"clock"])exit(184);
      [self restoreGrid:NO];if(!project[@"regions"][0][@"clock"])exit(185);
      NSURL *url=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:[NSUUID.UUID.UUIDString stringByAppendingString:@".json"]]];
      if(![self saveDocument:url])exit(186);
      [self load:url];[NSFileManager.defaultManager removeItemAtURL:url error:nil];
      if([project[@"regions"][0][@"clock"][@"subdivisions"] intValue]!=2)exit(187);
      NSLog(@"Region tempo timing, WAV export, reset, undo and save/reopen passed");exit(0);
    }
    if([argv containsObject:@"--test-performance"]){
      CGFloat width=sidebar;
      NSArray *authored=[project[@"playheads"] copy];
      [self toggleStage:nil];
      if(!stageHeads||!editor.hidden||!tabs.hidden||sidebar!=24||!stageStrip.superview)exit(171);
      [self performanceMute:nil];
      App *copy=[self renderSnapshot];
      if([copy->project[@"playheads"] isEqual:authored]||copy->countIn)exit(172);
      [self stageReset:nil];if(![stageHeads isEqual:authored])exit(173);
      for(int v:{1,2,0}){tabs.selectedSegment=v;[self change:nil];if(!showRoutes.hidden)exit(174);}
      [self toggleStage:nil];
      if(stageHeads||editor.hidden||tabs.hidden||sidebar!=width||![authored isEqual:project[@"playheads"]])exit(175);
      NSLog(@"Performance layout, session mute, reset, view switching and exit passed");exit(0);
    }
    if([argv containsObject:@"--test-panes"]){
      for(int view=0;view<3;view++){
        tabs.selectedSegment=view;[self change:nil];
        for(int i=0;i<16;i++){
          columnDivider.resize(300+i*40,NO);rowDivider.resize(i*30,NO);
          if(view==2&&(ox<33.99||oy<21.99||ox+cols*cw>window.contentView.bounds.size.width-sidebar+.1||
                       oy+rows*ch>window.contentView.bounds.size.height-129.9))exit(111);
          if(editor.frame.size.height<96||editor.frame.size.width<260||
             NSMaxX(columnDivider.frame)>=NSMinX(editor.frame)||
             NSMaxY(rowDivider.frame)>NSMinY(commitButton.frame)||
             NSMaxY(inspector.frame)>NSMinY(rowDivider.frame)||
             NSMaxY(details.frame)>NSMinY(controlPicker.frame))exit(109);
        }
      }
      columnDivider.resize(0,YES);rowDivider.resize(0,YES);
      if(sidebar!=300||extra!=0)exit(110);
      NSLog(@"All pane layouts passed");exit(0);
    }
    if([argv containsObject:@"--test-package"]){
      NSURL *folder=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:[NSUUID.UUID.UUIDString stringByAppendingPathExtension:@"boustro"]] isDirectory:YES];
      int result=0;
      @try{
        try{
          [self load:[NSBundle.mainBundle URLForResource:@"first-reverb" withExtension:@"json"]];
          savePortable(project,folder);
          bool refused=false;
          try{savePortable(project,folder);}catch(const std::exception&){refused=true;}
          if(!refused)result=103;
          [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
          [self load:folder];
          if(![project[@"effects"] count]||[self render].length<48000)result=104;
          for(NSDictionary *asset in assetsFor(project))
            if(![NSFileManager.defaultManager fileExistsAtPath:[folder URLByAppendingPathComponent:asset[@"file"]].path])result=105;
          NSURL *parent=[folder.URLByDeletingLastPathComponent URLByAppendingPathComponent:NSUUID.UUID.UUIDString isDirectory:YES];
          NSFileManager *fm=NSFileManager.defaultManager;
          if(![fm createDirectoryAtURL:parent withIntermediateDirectories:NO attributes:nil error:nil])exit(107);
          @try{
            if([self movePortableTo:folder])result=108;
            NSURL *next=[parent URLByAppendingPathComponent:folder.lastPathComponent isDirectory:YES];
            [fm createDirectoryAtURL:next withIntermediateDirectories:NO attributes:nil error:nil];
            if([self movePortableTo:parent])result=109;
            [fm removeItemAtURL:next error:nil];
            if(![self movePortableTo:parent]||[fm fileExistsAtPath:folder.path]||
               ![fm fileExistsAtPath:[next URLByAppendingPathComponent:@"project.json"].path])result=110;
            [self load:next];
            if(![portableRoot.path isEqual:next.URLByResolvingSymlinksInPath.path]||[self render].length<48000)result=111;
          }@finally{[fm removeItemAtURL:parent error:nil];}
        }catch(const std::exception &e){NSLog(@"%s",e.what());result=106;}
      }@finally{[NSFileManager.defaultManager removeItemAtURL:folder error:nil];}
      NSLog(@"Portable project result %d",result);exit(result);
    }
    if([argv containsObject:@"--test-library"]){
      [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
      NSString *key=@"NativeVoiceLibrary";NSUserDefaults *defaults=NSUserDefaults.standardUserDefaults;
      NSData *previous=[defaults dataForKey:key];int result=0;
      @try{
        NSString *name=[@"test" stringByAppendingString:[NSUUID.UUID.UUIDString stringByReplacingOccurrencesOfString:@"-" withString:@""]];
        if(![self storeBinding:self.currentBinding as:name]||[self storeBinding:self.currentBinding as:name]||
           [self storeBinding:self.currentBinding as:@"not valid"])result=187;
        NSDictionary *voice=[self voiceLibrary][name];
        NSMutableDictionary *custom=[voice mutableCopy];
        custom[@"controls"]=@{@"sc_hold":@{@"control":@"hold",@"rate":@"control"},
                              @"i_decay":@{@"control":@"i_decay",@"rate":@"initial"}};
        custom[@"defaults"]=@{@"sc_hold":@0.75,@"i_decay":@0.125};
        custom[@"pitch"]=@{@"mode":@"nTet",@"control":@"frequency",@"rootHz":@432,@"period":@2,@"divisions":@19};
        NSString *second=[name stringByAppendingString:@"Alias"];
        if(![self storeBinding:custom as:second])result=191;
        NSDictionary *loaded=[self voiceLibrary][second];
        for(NSString *k in @[@"controls",@"defaults",@"pitch"])
          if(![custom[k] isEqual:loaded[k]])result=192;
        if(![voice[@"controls"] isEqual:self.currentBinding[@"controls"]])result=188;
        if(voice){[self assignVoice:voice];if(![self.currentBinding[@"id"] isEqual:name])result=189;
          [self restoreGrid:NO];if([project[@"bindings"] count]!=1)result=190;}
      }@finally{if(previous)[defaults setObject:previous forKey:key];else [defaults removeObjectForKey:key];}
      NSLog(@"Library roundtrip and assignment result %d",result);exit(result);
    }
    if([argv containsObject:@"--test-legacy"]){
      [self load:[NSURL fileURLWithPath:argv.lastObject]];
      if(documentURL||![window.title hasSuffix:[argv.lastObject lastPathComponent]])exit(198);
      if([argv containsObject:@"--legacy-grid"]){
        if(resumeFrame||!authoredGrid||[project[@"cells"] count]!=8)exit(199);
      }else if(resumeFrame!=llround(10.*2880000/104)+1)exit(200);
      App *job=[self renderSnapshot];job->livePlan=std::make_shared<score::Plan>();
      if(![job render])exit(201);
      auto plan=score::resumePlan(job->livePlan,resumeFrame);
      if(plan->resume!=resumeFrame)exit(202);
      NSLog(@"Original snapshot import passed");exit(0);
    }
    if([argv containsObject:@"--test-snapshot"]){
      [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
      NSURL *url=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:[NSUUID.UUID.UUIDString stringByAppendingPathExtension:@"json"]]];
      int64_t at=llround(19.25*2880000/tempo);
      // The first window had a different note and wrote a persistent grid edit.
      NSMutableArray *old=[project[@"cells"] mutableCopy];
      NSMutableDictionary *cell=[old[0] mutableCopy];
      cell[@"source"]=@"world.cell(1,0).replace({note(5)})";old[0]=cell;
      playBlock=32;
      NSMutableDictionary *priorLayout=[windowInputs(project) mutableCopy];
      priorLayout[@"until"]=@8;priorLayout[@"cells"]=old;
      savedWindows=@[priorLayout];
      if(![self applyWidth:12 height:2])exit(198);
      if(![self writeSnapshot:url frame:at])exit(181);
      [self load:url];[NSFileManager.defaultManager removeItemAtURL:url error:nil];
      if(resumeFrame!=at||documentURL||snapshotBlock!=32||cols!=12||[savedWindows[0][@"grid"][@"width"] intValue]!=8)exit(182);
      App *job=[self renderSnapshot];job->livePlan=std::make_shared<score::Plan>();
      if(![job render])exit(183);
      auto plan=score::resumePlan(job->livePlan,at);
      if(plan->resume!=at||plan->start!=llround(16*2880000/tempo)||plan->bootstrap.empty())exit(184);
      auto &state=std::any_cast<const GridWindow&>(plan->checkpoint);
      auto prior=state.world.writes.find({1,0});
      if(prior==state.world.writes.end()||prior->second.rbegin()->second!="note(5)")exit(191);
      score::Timeline line(plan);line.rewindTo(at);
      if(line.next>=plan->cues.size()||plan->cues[line.next].frame<at)exit(185);
      lastPlayed=plan;lastPlayedBeat=19.25;
      [self restartEvolved:nil];
      [self selectX:1 y:0];if(![self.cell[@"source"] isEqual:@"note(5)"])exit(195);
      [self restoreAuthored:nil];if(![self.cell[@"source"] isEqual:@"note(2)"])exit(196);
      score::World edits;edits.edits[{1,0}]["degree"][2]=4;edits.transpositions[{1,0}][{3,0}]=7;
      edits.writes[{1,0}][{5,0}]="note(9)";
      auto editedCells=evolvedGrid(project[@"cells"],edits,4);
      if(![editedCells[1][@"source"] isEqual:@"transpose(7,{note(4)})"])exit(197);
      edits.writes[{1,0}][{1,0}]="mask([1,0],{transpose(-2,{emit(1,params:(amp:0.8))})})";
      edits.edits[{1,0}]["amp"][3]=.25;
      auto nested=evolvedGrid(project[@"cells"],edits,4);
      if(![nested[1][@"source"] isEqual:@"transpose(7,{mask([1,0],{transpose(-2,{emit(4,params:(amp:0.25))})})})"])exit(254);
      auto replaced=evolvedGrid(project[@"cells"],edits,6);
      if(![replaced[1][@"source"] isEqual:@"note(9)"])exit(255);
      [self clearSnapshot:nil];if(resumeFrame)exit(186);
      NSLog(@"Native snapshot file and third-window resume passed");exit(0);
    }
    if([argv containsObject:@"--test-stream"]){
      if(playbackSize(@{},0)!=1||playbackSize(@{@"bindings":@[@{@"synthDef":@"galdrBass"}]},0)!=64||
         playbackSize(@{@"effects":@[@{@"synthDef":@"boustroLongHall"}]},0)!=64||
         playbackSize(@{@"song":@{@"command":@"vocode()"}},0)!=64||
         playbackSize(@{@"cells":@[@"spectral()"]},8)!=8)exit(179);
      App *job=[self renderSnapshot];
      job->livePlan=std::make_shared<score::Plan>();
      job->countIn=YES;
      job->tempo=137;
      job->project=[job->project mutableCopy];
      job->project[@"defaultStep"]=@"3/4";
      if(![job render])exit(93);
      auto plan=job->livePlan;
      size_t notes=0;
      for(int i=0;i<1000;i++){
        @autoreleasepool{
          if(!plan->more||plan->start!=llround(i*8.*60*48000/137)||
            plan->length!=llround((i+1)*8.*60*48000/137)||plan->cues.size()>100)exit(94);
          for(auto &cue:plan->cues){
            if(i&&cue.frame<0)exit(95);
            if(cue.frame<plan->start||!cue.nodeOffset)continue;
            if(cue.frame>=plan->length)exit(96);
            ++notes;
          }
          plan=plan->more();
        }
      }
      NSLog(@"1000 continuous windows · %zu notes · %.2f simulated minutes",notes,plan->start/2880000.);
      if(notes!=8960)exit(97);
      exit(0);
    }
    if([argv containsObject:@"--test-processors"]){
      tempo=120;previewBeats=2;
      project=[project mutableCopy];
      project[@"defaultStep"]=@1;
      std::vector<int16_t> dry;
      for(NSString *command in @[@"",@"spectral(\\envelope)",@"spectral(\\morph)",@"spectral(\\freeze)",@"spectral(\\memory)",@"vocode(\\classic)",@"vocode(\\fft,size:1024)",@"vocode(\\fft,size:1024,amount:0)"]){
        NSMutableArray *cells=[NSMutableArray array];
        if(command.length)[cells addObject:@{@"x":@0,@"y":@0,@"source":command}];
        for(int i=0;i<4;i++)[cells addObject:@{@"x":@(i+int(command.length>0)),@"y":@0,@"source":i%2?@"note(4)":@"note(0)"}];
        project[@"cells"]=cells;
        NSData *wav=[self render];
        if(wav.length<192000)exit(90);
        auto pcm=(const int16_t*)wav.bytes;
        int i=0;while(i<512&&memcmp(pcm+i,"data",4))++i;
        if(i>=512)exit(91);
        pcm+=i+4;
        if(dry.empty())dry.assign(pcm,pcm+90000);
        int peak=0,onset=-1,diff=0;
        for(i=0;i<90000;++i){
          peak=std::max(peak,abs(int(pcm[i])));
          if(onset<0&&abs(pcm[i])>8)onset=i/2;
          diff=std::max(diff,abs(pcm[i]-dry[i]));
        }
        NSLog(@"%@ peak %d onset %d difference %d",command,peak,onset,diff);
        if(peak<20||([command containsString:@"amount:0"]&&(onset>128||diff>2)))exit(92);
      }
      // A dynamic window chosen in the third chunk cannot change the
      // processing clock once the first chunk has been handed to audio.
      project[@"cells"]=@[@{@"x":@0,@"y":@0,@"source":@"wait(17)"},
                          @{@"x":@1,@"y":@0,@"source":@"patchVoice(\\fft,2048)"},
                          @{@"x":@2,@"y":@0,@"source":@"note(0)"},
                          @{@"x":@3,@"y":@0,@"source":@"stop()"},
                          @{@"x":@4,@"y":@0,@"source":@"def patchVoice(m,n){vocode(m,size:n)}"}];
      App *delayed=[self renderSnapshot];
      delayed->livePlan=std::make_shared<score::Plan>();
      if(![delayed render])exit(103);
      auto plan=delayed->livePlan;
      for(int k=0;k<3;k++){
        if(!plan)exit(104);
        auto &state=std::any_cast<const GridWindow&>(plan->checkpoint);
        if(!state.processing||state.latency!=4096-delayed->playBlock)exit(105);
        if(k<2)plan=plan->more();
      }
      NSLog(@"Delayed FFT retained the same clock across three scheduling windows");
      // Use a second sequence with a distinct pitch and rhythm for cross-synthesis.
      rows=2;cols=8;project[@"grid"]=@{@"width":@8,@"height":@2};
      NSMutableDictionary *carrier=[project[@"playheads"][0] mutableCopy];
      carrier[@"sequence"]=@"lead";
      NSMutableDictionary *donor=[carrier mutableCopy];donor[@"sequence"]=@"beat";donor[@"id"]=@1;donor[@"y"]=@1;
      project[@"playheads"]=@[carrier,donor];
      project[@"sequences"]=@[@{@"id":@"lead",@"x":@0,@"y":@0,@"width":@8,@"height":@1},
                               @{@"id":@"beat",@"x":@0,@"y":@1,@"width":@8,@"height":@1}];
      for(NSString *cmd in @[@"spectral(\\morph,source:\\beat)",@"vocode(\\classic,source:1,alternate:0,bands:32)",@"vocode(\\fft,source:1,size:2048)"]){
        auto render=[&](NSString *processor){
          project[@"cells"]=@[@{@"x":@0,@"y":@0,@"source":processor},
                                @{@"x":@1,@"y":@0,@"source":@"note(0,step:1,hold:1)"},
                                @{@"x":@2,@"y":@0,@"source":@"vocode(\\off)"},
                                @{@"x":@3,@"y":@0,@"source":@"spectral(\\off)"},
                                @{@"x":@4,@"y":@0,@"source":@"note(2,step:1)"},
                                @{@"x":@0,@"y":@1,@"source":@"note(11,step:1,hold:1/2)"},
                                @{@"x":@1,@"y":@1,@"source":@"wait(1)"}];
          return [self render];
        };
        NSData *dry=render(@"spectral(\\off)"),*wet=render(cmd);
        if(dry.length<180000||wet.length<180000)exit(101);
        int changed=0;
        for(int i=512;i<44000;i++)
          changed+=abs(((const int16_t*)dry.bytes)[i]-((const int16_t*)wet.bytes)[i])>4;
        NSLog(@"%@ changed %d samples",cmd,changed);
        if(changed<1000)exit(102);
        NSString *body=[cmd stringByReplacingOccurrencesOfString:@"\\morph" withString:@"m"];
        body=[body stringByReplacingOccurrencesOfString:@"\\classic" withString:@"m"];
        body=[body stringByReplacingOccurrencesOfString:@"\\fft" withString:@"m"];
        body=[body stringByReplacingOccurrencesOfString:@"source:1" withString:@"source:src"];
        body=[body stringByReplacingOccurrencesOfString:@"source:\\beat" withString:@"source:src"];
        NSString *mode=[cmd containsString:@"morph"]?@"morph":[cmd containsString:@"classic"]?@"classic":@"fft";
        NSMutableArray *indirect=[project[@"cells"] mutableCopy];
        indirect[0]=@{@"x":@0,@"y":@0,@"source":[NSString stringWithFormat:@"patchVoice(\\%@,\\beat)",mode]};
        [indirect addObject:@{@"x":@7,@"y":@0,@"source":[NSString stringWithFormat:@"def patchVoice(m,src){%@}",body]}];
        project[@"cells"]=indirect;
        NSData *routed=[self render];
        auto audio=[](NSData *wav){
          const auto *bytes=(const uint8_t*)wav.bytes;
          for(size_t at=12;at+8<=wav.length;){
            uint32_t length=0;
            memcpy(&length,bytes+at+4,4);
            if(length>wav.length-at-8)break;
            if(!memcmp(bytes+at,"data",4))return [wav subdataWithRange:NSMakeRange(at+8,length)];
            at+=8+size_t(length)+(length&1);
          }
          return (NSData *)nil;
        };
        NSData *payload=audio(wet);
        if(!payload.length||![payload isEqualToData:audio(routed)])exit(106);
        NSLog(@"%@ function routing matched direct PCM",mode);
      }
      exit(0);
    }
    if([argv containsObject:@"--test-portable-update"]){
      NSFileManager *fm=NSFileManager.defaultManager;
      NSURL *root=[[NSURL fileURLWithPath:NSTemporaryDirectory() isDirectory:YES] URLByAppendingPathComponent:NSUUID.UUID.UUIDString isDirectory:YES];
      NSURL *folder=[root URLByAppendingPathComponent:@"Test.boustro" isDirectory:YES];
      NSURL *source=[root URLByAppendingPathComponent:@"renamed.scsyndef"];
      int result=0;
      @try{
        [fm createDirectoryAtURL:root withIntermediateDirectories:NO attributes:nil error:nil];
        NSData *bytes=[NSData dataWithContentsOfFile:argv.lastObject];
        if(![bytes writeToURL:source atomically:YES])throw std::runtime_error("Fixture write failed");
        auto initial=openedVoice(source,@[],[NSMutableDictionary dictionary]);
        score::SynthDef def(bytes.bytes,bytes.length);
        InstrumentForm mapping(initial,def,@"customTone");
        [mapping.mode selectItemWithTitle:@"nTet"];
        mapping.mode.rootHz.stringValue=@"432";mapping.mode.divisions.stringValue=@"19";
        mapping.mode.period.stringValue=@"2";mapping.text.string=@"level=amp";
        auto voice=mapping.binding(initial,def,source.path);
        NSString *local=[folder URLByAppendingPathComponent:@"synthdefs/boustroTone-2.scsyndef"].URLByStandardizingPath.path;
        auto defaults=NSUserDefaults.standardUserDefaults;
        [defaults setVolatileDomain:@{@"ImportedFiles":@{source.path:@"boustroTone",local:@"boustroTone"}} forName:NSArgumentDomain];
        [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
        project=savePortable(project,folder,false,true);portableRoot=folder.URLByResolvingSymlinksInPath;
        NSURL *collision=[folder URLByAppendingPathComponent:@"synthdefs/boustroTone.scsyndef"];
        NSData *sentinel=[@"reserved" dataUsingEncoding:NSUTF8StringEncoding];
        [sentinel writeToURL:collision atomically:YES];
        [self addBrowserVoice:voice];
        [self rememberGrid];
        NSMutableDictionary *adjusted=[voice mutableCopy];
        adjusted[@"defaults"]=@{@"level":@0.07};
        project[@"bindings"]=@[project[@"bindings"][0],adjusted];
        [self save:nil];
        if(dirty||![[project[@"bindings"] lastObject][@"file"] isEqual:local])result=251;
        [fm removeItemAtURL:source error:nil];
        [self restoreGrid:NO];
        NSDictionary *prior=[project[@"bindings"] lastObject];
        if(![prior[@"file"] isEqual:local]||![prior[@"defaults"] isEqual:voice[@"defaults"]])result=246;
        [self restoreGrid:YES];
        NSDictionary *redone=[project[@"bindings"] lastObject][@"defaults"];
        NSLog(@"Redo defaults %@ expected %@, level %.17g",redone,adjusted[@"defaults"],[redone[@"level"] doubleValue]);
        if(redone.count!=1||![redone[@"level"] isKindOfClass:NSNumber.class]||
           fabs([redone[@"level"] doubleValue]-.07)>1e-12)result=247;
        [self save:nil];
        if(![sentinel isEqualToData:[NSData dataWithContentsOfURL:collision]])result=252;
        NSURL *parent=[root URLByAppendingPathComponent:@"moved" isDirectory:YES];
        [fm createDirectoryAtURL:parent withIntermediateDirectories:NO attributes:nil error:nil];
        NSString *moved=[parent URLByAppendingPathComponent:@"Test.boustro/synthdefs/boustroTone-2.scsyndef"].path;
        [defaults setVolatileDomain:@{@"ImportedFiles":@{local:@"boustroTone",moved:@"boustroTone"}} forName:NSArgumentDomain];
        if(![self movePortableTo:parent])result=248;
        [self restoreGrid:NO];
        if(![[project[@"bindings"] lastObject][@"file"] isEqual:moved])result=249;
        [self restoreGrid:YES];[self save:nil];
        local=moved;
        [self load:portableRoot];
        NSDictionary *restored=[project[@"bindings"] lastObject];
        if(![restored[@"file"] isEqual:local]||auditionPlan(restored,64)->cues.empty())result=253;
        auto notes=[self instrumentPhrase:restored primary:@"19"];
        if(notes.empty()||fabs(notes.front().hz-864)>1e-6||![restored[@"controls"][@"level"][@"control"] isEqual:@"amp"])result=254;
        NSData *wav=renderSC(notes,tempo,@{@0:restored},@{@"customTone":restored},@[],4,64,false,nullptr,nullptr);
        int peak=0;
        for(NSUInteger i=128;i<wav.length/2;i++)peak=std::max(peak,abs(int(((const int16_t*)wav.bytes)[i])));
        if(peak<2200||peak>2400)result=255;
        NSLog(@"Portable update, custom tuning, missing original and filename collision · %d · peak %d",result,peak);
      }@finally{[fm removeItemAtURL:root error:nil];}
      exit(result);
    }
    if([argv containsObject:@"--test-open-preview"]){
      tempo=120;playBlock=64;
      [NSUserDefaults.standardUserDefaults setVolatileDomain:@{@"ImportedFiles":@{}} forName:NSArgumentDomain];
      NSDictionary *before=[project copy];
      NSMutableDictionary *opened=[NSMutableDictionary dictionary];
      NSURL *url=[NSURL fileURLWithPath:argv.lastObject];
      NSDictionary *b=openedVoice(url,project[@"bindings"],opened);
      if(![b[@"pitch"][@"mode"] isEqual:@"midi"]||![b[@"policy"] isEqual:@"gated"])exit(240);
      auto notes=[self instrumentPhrase:b primary:@""];
      NSData *wav=renderSC(notes,tempo,@{@0:b},@{b[@"id"]:b},@[],4,64,false,nullptr,nullptr,nullptr,recording::Arena::count,false,opened);
      int peak=0;
      for(NSUInteger i=128;i<wav.length/2;i++)peak=std::max(peak,abs(int(((const int16_t*)wav.bytes)[i])));
      if(peak<2||notes.size()<4||auditionPlan(b,64,opened)->cues.empty())exit(241);
      NSDictionary *stock=stockLibrary()[@"banks"][@"Acid"][@"slide303"];
      NSURL *known=[NSBundle.mainBundle URLForResource:stock[@"synthDef"] withExtension:@"scsyndef"];
      if(![openedVoice(known,@[],opened) isEqual:stock])exit(242);
      NSDictionary *alias=openedVoice(known,@[@{@"id":stock[@"id"]}],opened);
      if([alias[@"id"] isEqual:stock[@"id"]]||![alias[@"pitch"] isEqual:stock[@"pitch"]])exit(245);
      if(![openedVoice(url,@[b],opened) isEqual:b])exit(246);
      if(![project isEqual:before]||[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"].count)exit(243);
      NSData *source=opened[url.path];score::SynthDef def(source.bytes,source.length);
      InstrumentForm previewForm(b,def,@"alternateTone");
      [previewForm.mode selectItemWithTitle:@"nTet"];
      previewForm.mode.rootHz.stringValue=@"432";previewForm.mode.divisions.stringValue=@"19";
      previewForm.mode.period.stringValue=@"2";previewForm.text.string=@"level=amp";
      auto revised=previewForm.binding(b,def,url.path);
      auto tuned=[self instrumentPhrase:revised primary:@"19"];
      if(![revised[@"id"] isEqual:@"alternateTone"]||![revised[@"controls"][@"level"][@"control"] isEqual:@"amp"]||
         tuned.empty()||fabs(tuned.front().hz-864)>1e-6||![b[@"pitch"][@"mode"] isEqual:@"midi"])exit(247);
      if(auditionPlan(revised,64,opened)->cues.empty())exit(248);
      previewForm.alias.stringValue=@"bad name";
      try{previewForm.binding(b,def,url.path);exit(249);}catch(const std::runtime_error &){}
      if(![project isEqual:before]||[NSUserDefaults.standardUserDefaults dictionaryForKey:@"ImportedFiles"].count)exit(250);
      opened[url.path]=[NSData data];
      try{auditionPlan(b,64,opened);exit(244);}catch(const std::exception &e){}
      NSLog(@"Temporary SynthDef preview, stock mapping, changed file and untouched project passed · peak %d",peak);exit(0);
    }
    if([argv containsObject:@"--test-import"]){
      NSString *path=argv.lastObject;
      NSData *bytes=[NSData dataWithContentsOfFile:path];
      score::SynthDef def(bytes.bytes,bytes.length);
      if(def.name!="boustroTone"||!def.controls.count("gate"))exit(83);
      NSDictionary *binding=makeBinding(def,path,@"testTone",@"freq",@"midi",@"gate");
      [NSUserDefaults.standardUserDefaults setVolatileDomain:@{@"ImportedFiles":@{path:@"boustroTone"}} forName:NSArgumentDomain];
      if(![suggestPitch(def) isEqual:@"freq"])exit(192);
      {
        // Use an independent copy so the bundled-name shortcut cannot apply.
        for(bool legacy:{false,true}){
        NSString *src=[NSBundle.mainBundle pathForResource:@"galdrBlastFurnace" ofType:@"scsyndef"];
        NSMutableData *data=[NSMutableData dataWithContentsOfFile:src];
        if(data.length<28||memcmp((char*)data.bytes+11,"galdrBlastFurnace",17))exit(240);
        ((char*)data.mutableBytes)[11]='x';
        if(legacy){
          auto range=[data rangeOfData:[@"i_boustroHold" dataUsingEncoding:NSUTF8StringEncoding] options:0 range:NSMakeRange(0,data.length)];
          if(range.location==NSNotFound||!range.location)exit(240);
          [data replaceBytesInRange:NSMakeRange(range.location-1,range.length+1) withBytes:"\012i_wendHold" length:11];
        }
        NSString *tmp=[NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        if(![data writeToFile:tmp options:NSDataWritingWithoutOverwriting error:nil])exit(240);
        auto run=[&]{
          score::SynthDef importedDef(data.bytes,data.length);
          auto timed=makeBinding(importedDef,tmp,@"timed",@"freq",@"midi",@"gate");
          if(timed[@"controls"][@"i_boustroHold"]||timed[@"controls"][@"i_wendHold"])return false;
          NSMutableDictionary *manual=[timed mutableCopy];
          manual[@"id"]=@"manual";manual[@"gate"]=@{@"control":@"gate",@"start":@1,@"release":@(-1)};
          auto hit=auditionEvent(timed);hit.instrument="timed";hit.hold=137./24000;
          auto other=hit;other.instrument="manual";other.beat=1;
          score::Plan check;
          if(!renderSC({hit,other},120,@{@0:timed},@{@"timed":timed,@"manual":manual},@[],2,64,false,nullptr,
                       &check,nullptr,recording::Arena::count,false,@{tmp:data}))return false;
          int nodes=0,holds=0,releases=0,manualNode=-1;
          for(auto &cue:check.cues){
            auto &buf=cue.message.bytes;score::SharedSpace::Reader r{buf.data(),buf.data()+buf.size()};
            auto op=r.text();r.text();
            if(op=="/s_new"&&r.text()==importedDef.name){
              auto node=r.word();r.word();r.word();++nodes;
              if(cue.frame==24000)manualNode=node;
              while(r.p<r.end){
                auto key=r.text();float value=r.real();
                if(key==(legacy?"i_wendHold":"i_boustroHold")){
                  if(cue.frame!=0||value!=137.f/48000)return false;
                  ++holds;
                }
              }
            }else if(op=="/n_set"){
              if(r.word()!=manualNode||cue.frame!=24137||r.text()!="gate"||r.real()!=-1)return false;
              ++releases;
            }
          }
          return nodes==2&&holds==1&&releases==1;
        };
        bool passed=false;
        try{passed=run();}catch(...){[NSFileManager.defaultManager removeItemAtPath:tmp error:nil];throw;}
        [NSFileManager.defaultManager removeItemAtPath:tmp error:nil];
        if(!passed)exit(241);
        printf("%s timed hold and manual gate shared one definition at 137 frames\n",legacy?"Legacy":"Imported");
        }
      }
      {
        auto ports=def;
        for(auto name:{"hold","i_decay","3-rate","3_rate","outBus","Bus","in","my-boustro"})
          ports.controls[name]={.25f,std::string(name)=="i_decay"};
        ports.controls["boustroTo_depth"]={0,false};
        ports.controls["i_boustroHold"]={0,true};
        auto test=makeBinding(ports,path,@"testTone",@"freq",@"midi",@"gate");
        if(!test[@"controls"][@"boustroTo_depth"]||!test[@"controls"][@"i_boustroHold"]||
           test[@"controls"][@"boustroTo_amp"])exit(246);
        auto roundtrip=mapVoice(test,ports,mappingText(test));
        if(![importKey(@"101 lead",@"voice") isEqual:@"voice_101_lead"]||
           ![roundtrip[@"controls"][@"sc_hold"][@"control"] isEqual:@"hold"]||
           ![roundtrip[@"controls"][@"i_decay"][@"rate"] isEqual:@"initial"]||
           ![roundtrip[@"controls"][@"param_3_rate"][@"control"] isEqual:@"3-rate"]||
           ![roundtrip[@"controls"][@"sc_param_3_rate"][@"control"] isEqual:@"3_rate"]||
           roundtrip[@"controls"][@"outBus"]||roundtrip[@"controls"][@"Bus"]||roundtrip[@"controls"][@"in"]||
           ![roundtrip[@"controls"][@"my_boustro"][@"control"] isEqual:@"my-boustro"])exit(236);
        NSMutableDictionary *swapped=[test mutableCopy];
        swapped[@"pitch"]=pitchSpec(@"amp",@"raw",nil);
        auto remapped=mapVoice(swapped,ports,mappingForRoles(swapped));
        if(remapped[@"controls"][@"amp"]||!remapped[@"controls"][@"sc_hold"])exit(238);
        auto old=@{@"mode":@"nTet",@"control":@"freq",@"rootHz":@432,@"divisions":@19,@"period":@2};
        auto revised=pitchSpec(@"tone",@"nTet",old);
        if(![revised[@"divisions"] isEqual:@19]||![revised[@"control"] isEqual:@"tone"]||
           ![revised[@"rootHz"] isEqual:@432]||pitchSpec(@"freq",@"midi",old)[@"divisions"])exit(237);
        printf("Imported aliases, initial ports and custom pitch tuning passed\n");
      }
      auto mapped=mapVoice(binding,def,@"level=amp");
      if(![mappingText(mapped) isEqual:@"level=amp"]||![mapped[@"defaults"][@"level"] isEqual:binding[@"defaults"][@"amp"]])exit(193);
      for(NSString *bad in @[@"a=amp,b=amp",@"hold=amp",@"a=freq",@"missing"]){
        bool rejected=false;try{mapVoice(binding,def,bad);}catch(const std::exception&){rejected=true;}
        if(!rejected)exit(194);
      }
      auto preview=auditionPlan(binding,64);
      bool hasRelease=false;
      for(auto &cue:preview->cues)if(cue.frame==12000&&!strcmp((const char*)cue.message.bytes.data(),"/n_set"))hasRelease=true;
      if(!hasRelease)exit(84);
      score::Event e{};e.hz=440;e.hold=.5;e.duration=1;e.instrument="testTone";
      NSData *wav=renderSC({e},120,@{@0:binding},@{@"testTone":binding},@[],2,64,false,nullptr,nullptr);
      if(wav.length<192000)exit(85);
      const int16_t *pcm=(const int16_t*)wav.bytes;
      int before=0,after=0;
      for(int i=4800;i<9600;i++){
        before=std::max(before,abs(pcm[i*2]));after=std::max(after,abs(pcm[(i+24000)*2]));
      }
      printf("Imported gate test · before %d after %d\n",before,after);
      if(before<100||after>2)exit(86);
      {
        NSMutableDictionary *second=[mapped mutableCopy];second[@"id"]=@"softTone";
        NSDictionary *doc=@{@"bindings":@[binding]};
        checkVoiceImport(doc,second);
        for(NSString *role in @[@"pitch",@"gate",@"stop",@"tempoControl",@"durationControl",@"controls"]){
          NSMutableDictionary *broken=[second mutableCopy];
          NSDictionary *missing=@{@"control":@"absentPort"};
          broken[role]=[role isEqual:@"controls"]?@{@"level":missing}:([role hasSuffix:@"Control"]?(id)@"absentPort":missing);
          auto other=e;other.instrument="softTone";
          score::Plan invalid;
          bool refused=false;
          try{renderSC({e,other},120,@{@0:binding},@{@"testTone":binding,@"softTone":broken},@[],2,64,false,nullptr,&invalid);}
          catch(const std::exception &error){refused=strstr(error.what(),"absentPort")&&strstr(error.what(),"softTone");}
          if(!refused)exit(247);
        }
        printf("Rejected missing pitch, gate, stop, tempo, duration and alias ports on shared definition\n");
        NSMutableDictionary *conflict=[second mutableCopy];conflict[@"file"]=[path stringByAppendingString:@".other"];
        bool refused=false;
        try{checkVoiceImport(doc,binding);}catch(const std::exception&){refused=true;}
        if(!refused)exit(240);
        // Same internal name, different physical amplitude port.
        NSMutableData *revision=[bytes mutableCopy];
        auto range=[revision rangeOfData:[@"amp" dataUsingEncoding:NSUTF8StringEncoding] options:0 range:NSMakeRange(0,revision.length)];
        if(range.location==NSNotFound||static_cast<const uint8_t*>(revision.bytes)[range.location-1]!=3)exit(248);
        [revision replaceBytesInRange:range withBytes:"lvl" length:3];
        NSString *otherPath=[NSTemporaryDirectory() stringByAppendingPathComponent:[NSUUID.UUID.UUIDString stringByAppendingPathExtension:@"scsyndef"]];
        if(![revision writeToFile:otherPath options:NSDataWritingWithoutOverwriting error:nil])exit(248);
        @try{
          conflict[@"file"]=otherPath;
          conflict[@"controls"]=@{@"level":@{@"control":@"lvl"}};
          checkVoiceImport(doc,conflict);
          auto loud=e,soft=e;loud.controls["amp"]=.2;soft.controls["level"]=.05;
          soft.instrument="softTone";soft.beat=1;
          auto renderPair=[&](score::Plan *target){
            return renderSC({loud,soft},120,@{@0:binding},@{@"testTone":binding,@"softTone":conflict},@[],2,64,false,nullptr,
                            target,nullptr,recording::Arena::count,false,@{otherPath:revision});
          };
          score::Plan one,two;
          if(!renderPair(&one)||!renderPair(&two)||one.imports.size()!=2||one.imports!=two.imports||
             one.revisionFiles.size()!=2||one.revisionFiles!=two.revisionFiles)exit(249);
          NSData *mix=renderPair(nullptr);
          if(mix.length<192000)exit(250);
          auto samples=static_cast<const int16_t*>(mix.bytes);
          int high=0,low=0;
          for(int i=4800;i<9600;i++){
            high=std::max(high,abs(samples[i*2]));low=std::max(low,abs(samples[(i+24000)*2]));
          }
          printf("Distinct same-name SynthDefs · peaks %d %d\n",high,low);
          if(low<50||high<3.9*low||high>4.1*low||![revision isEqualToData:[NSData dataWithContentsOfFile:otherPath]])exit(251);
          NSURL *package=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString] isDirectory:YES];
          auto defaults=NSUserDefaults.standardUserDefaults;
          auto prior=[defaults volatileDomainForName:NSArgumentDomain];
          @try{
            NSMutableDictionary *trusted=[@{path:@"boustroTone",otherPath:@"boustroTone"} mutableCopy];
            [defaults setVolatileDomain:@{@"ImportedFiles":trusted} forName:NSArgumentDomain];
            savePortable(@{@"bindings":@[binding,conflict]},package);
            NSData *manifest=[NSData dataWithContentsOfURL:[package URLByAppendingPathComponent:@"project.json"]];
            NSDictionary *reopened=[NSJSONSerialization JSONObjectWithData:manifest options:NSJSONReadingMutableContainers error:nil];
            NSArray *versions=reopened[@"bindings"];
            if(versions.count!=2||[versions[0][@"file"] isEqual:versions[1][@"file"]])exit(252);
            for(NSDictionary *v in versions)
              trusted[[package URLByAppendingPathComponent:v[@"file"]].URLByResolvingSymlinksInPath.path]=@"boustroTone";
            [defaults setVolatileDomain:@{@"ImportedFiles":trusted} forName:NSArgumentDomain];
            if(!resolvePortable(reopened,package))exit(253);
            score::Plan restoredPlan;
            if(!renderSC({loud,soft},120,@{@0:versions[0]},@{@"testTone":versions[0],@"softTone":versions[1]},
                         @[],2,64,false,nullptr,&restoredPlan)||restoredPlan.imports!=one.imports)exit(254);
            printf("Both same-name revisions retained after portable roundtrip\n");
          }@finally{
            [defaults setVolatileDomain:prior forName:NSArgumentDomain];
            [NSFileManager.defaultManager removeItemAtURL:package error:nil];
          }
        }@finally{[NSFileManager.defaultManager removeItemAtPath:otherPath error:nil];}
        NSURL *folder=[NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString] isDirectory:YES];
        @try{
          savePortable(@{@"bindings":@[binding,second]},folder);
          NSData *json=[NSData dataWithContentsOfURL:[folder URLByAppendingPathComponent:@"project.json"]];
          NSDictionary *restored=[NSJSONSerialization JSONObjectWithData:json options:NSJSONReadingMutableContainers error:nil];
          NSString *file=restored[@"bindings"][0][@"file"];
          if(![file isEqual:restored[@"bindings"][1][@"file"]])exit(241);
          NSString *local=[folder URLByAppendingPathComponent:file].URLByResolvingSymlinksInPath.path;
          [NSUserDefaults.standardUserDefaults setVolatileDomain:@{@"ImportedFiles":@{path:@"boustroTone",local:@"boustroTone"}} forName:NSArgumentDomain];
          if(!resolvePortable(restored,folder))exit(242);
          NSDictionary *a=restored[@"bindings"][0],*b=restored[@"bindings"][1];
          auto loud=e,soft=e;loud.controls["amp"]=0.2;soft.controls["level"]=0.05;
          soft.instrument="softTone";soft.beat=1;
          NSData *mix=renderSC({loud,soft},120,@{@0:a},@{@"testTone":a,@"softTone":b},@[],2,64,false,nullptr,nullptr);
          if(mix.length<192000)exit(243);
          const int16_t *samples=(const int16_t*)mix.bytes;
          int high=0,low=0;
          for(int i=4800;i<9600;++i){
            high=std::max(high,abs(samples[i*2]));low=std::max(low,abs(samples[(i+24000)*2]));
          }
          printf("Shared SynthDef after portable roundtrip · peaks %d %d\n",high,low);
          if(low<50||high<3.9*low||high>4.1*low)exit(244);
        }@finally{
          [NSFileManager.defaultManager removeItemAtURL:folder error:nil];
          [NSUserDefaults.standardUserDefaults setVolatileDomain:@{@"ImportedFiles":@{path:@"boustroTone"}} forName:NSArgumentDomain];
        }
      }
      if([argv containsObject:@"--large-shared-bank"]||[argv containsObject:@"--large-private-bank"]){
        score::Output out;
        out.sharedPort=[NSProcessInfo.processInfo.environment[@"BOUSTRO_ISOLATED_TEST_PORT"] intValue];
        bool shared=[argv containsObject:@"--large-shared-bank"];
        std::shared_ptr<score::Server> connection;
        int limit=recording::Arena::count;
        const int bankBlock=shared?([NSProcessInfo.processInfo.environment[@"BOUSTRO_SHARED_TEST_BLOCK"] intValue]?:64):64;
        if(bankBlock!=32&&bankBlock!=64&&bankBlock!=128&&bankBlock!=256)exit(249);
        if(shared&&!getenv("BOUSTRO_COMPARE_GROWTH")){
          if(!out.sharedPort)exit(201);
          score::Plan scratch;
          std::vector<int> ids;
          for(int i=0;i<520;++i){
            score::Packet alloc;alloc.text("/b_alloc");alloc.text(",iii");
            alloc.integer(i);alloc.integer(8);alloc.integer(2);
            scratch.setup.push_back(alloc);ids.push_back(i);
          }
          std::atomic<bool> cancelled{false};
          score::Server src,dst;
          scratch.block=bankBlock;
          src.connectShared(scratch,out.sharedPort,cancelled);
          dst.connectShared(scratch,out.sharedPort,cancelled);
          src.bankCommands(ids,[&](int i,int &count){
            count=8;
            score::Packet set;set.text("/b_set");set.text(",iifif");
            set.integer(src.space.buf(i));set.integer(2);set.real(i+1);
            set.integer(15);set.real(-i-1);return set;
          });
          double start=score::monotonic();
          dst.bankCommands(ids,[&](int i,int &count){
            count=8;
            return score::Server::copyCommand(src.space.buf(i),dst.space.buf(519-i),count);
          });
          double elapsed=score::monotonic()-start;
          for(int i:ids){
            score::Packet get;get.text("/b_getn");get.text(",iii");
            get.integer(dst.space.buf(519-i));get.integer(0);get.integer(16);
            dst.send(get);
            if(!dst.reply("/b_setn",2000))exit(211);
            score::SharedSpace::Reader r{dst.response.data(),dst.response.data()+dst.response.size()};
            r.text();r.text();
            if(r.word()!=unsigned(dst.space.buf(519-i))||r.word()!=0||r.word()!=16)exit(212);
            for(int j=0;j<16;++j)if(r.real()!=(j==2?i+1:j==15?-i-1:0))exit(213);
          }
          NSLog(@"Verified 520 remapped shared copies in %.4fs",elapsed);
        }
        if(shared){
          if(!out.sharedPort)exit(201);
          connection=std::make_shared<score::Server>();
          connection->negotiateShared(out.sharedPort,bankBlock);
          limit=connection->space.buffers;
        }else out.sharedPort=0;
        if(limit<520)exit(201);
        const bool growing=[argv containsObject:@"--grow-large"];
        const bool measureGrowth=getenv("BOUSTRO_COMPARE_GROWTH")!=nullptr;
        std::vector<score::Event> testEvents;
        for(int i=0;i<520;++i){
          score::Event take{};take.x=-4;take.effect="take"+std::to_string(i);
          take.beat=i/128.;take.duration=1./256;
          if(measureGrowth&&i==0){
            take.duration=1.25;
            auto sustained=e;sustained.beat=0;sustained.hold=1.75;
            testEvents.push_back(sustained);
          }
          if(!measureGrowth&&growing&&i==16){
            auto sustained=e;sustained.beat=take.beat;sustained.hold=1.25;
            testEvents.push_back(sustained);
          }
          if(i==519){e.beat=take.beat;testEvents.push_back(e);}
          testEvents.push_back(take);
        }
        auto replay=testEvents.back();replay.x=-5;replay.beat=5;replay.duration=.5;
        if(!shared)for(int i=0;i<519;++i){
          auto later=replay;later.effect="take"+std::to_string(i);
          later.beat=4.25+i/128.;later.duration=1./256;
          testEvents.push_back(later);
        }
        if(!shared)replay.beat=8.5;
        testEvents.push_back(replay);
        auto plan=std::make_shared<score::Plan>();
        if(!renderSC(testEvents,60,@{@0:binding},@{@"testTone":binding},@[],shared?7:10,bankBlock,false,nullptr,plan.get(),nullptr,limit,shared)||
           plan->priorTakes.size()!=520||plan->replays.empty()||plan->replays.back().slot!=519)exit(202);
        plan->seal();
        auto initial=plan;
        if(growing){
          initial=std::make_shared<score::Plan>(*plan);
          initial->length=plan->start=48000;
          initial->setup.erase(std::remove_if(initial->setup.begin(),initial->setup.end(),[](const auto &packet){
            score::SharedSpace::Reader r{packet.bytes.data(),packet.bytes.data()+packet.bytes.size()};
            if(r.text()!="/b_alloc")return false;
            r.text();return r.word()>=128;
          }),initial->setup.end());
          initial->priorTakes.resize(128);
          initial->scheduledTakes.resize(128);
          initial->writers.resize(128);
          initial->replays.clear();initial->sampleReads.clear();
          initial->cues.erase(std::lower_bound(initial->cues.begin(),initial->cues.end(),48000,
            [](const auto &cue,int frame){return cue.frame<frame;}),initial->cues.end());
          // The engine prepares 400 ms before frame zero. Deliver the
          // second window during the tone and before the 600 ms deadline.
          initial->more=[plan]{
            std::this_thread::sleep_for(std::chrono::milliseconds(
              getenv("BOUSTRO_DELAY_BANK")?1020:690));
            return plan;
          };
        }
        LivePlayer *testPlayer=[[LivePlayer alloc] initWithPlan:initial output:out recordings:nil previous:nullptr negotiated:connection];
        connection.reset();
        auto t=testPlayer->engine;
        double deadline=score::monotonic()+25;
        bool pauseGrowth=[argv containsObject:@"--pause-growth"];
        bool resumedGrowth=false;
        bool checked=false;
        std::shared_ptr<recording::Arena> retained;
        NSMutableData *expected=nil;
        while(!t->done&&score::monotonic()<deadline){
          [NSThread sleepForTimeInterval:.01];
          if(pauseGrowth&&!resumedGrowth&&t->ready&&t->seconds>.665){
            [testPlayer pause];
            while(!t->suspended&&!t->done&&score::monotonic()<deadline)
              [NSThread sleepForTimeInterval:.005];
            auto at=llround(t->seconds*48000);
            if(!t->suspended||at<=48000||at>=60000)exit(216);
            [NSThread sleepForTimeInterval:.28];
            if(at!=llround(t->seconds*48000)||![testPlayer play])exit(217);
            NSLog(@"Paused growing capture at frame %lld",at);
            resumedGrowth=true;
          }
          if(checked||!t->ready||t->seconds<(shared?5.7:8.4))continue;
          auto src=std::atomic_load(&t->source);
          if(!src||src->layout->priorTakes.size()!=520)exit(203);
          score::Server reader;reader.fd=socket(AF_INET,SOCK_DGRAM,0);
          if(reader.fd<0||connect(reader.fd,(sockaddr*)&src->endpoint,sizeof(src->endpoint)))exit(204);
          score::BankFile file;
          if(measureGrowth){
            constexpr int frames=60000;
            if(plan->writers.front().frames!=frames)exit(211);
            NSData *capture=[[NSData alloc] initWithBase64EncodedString:
              file.read(reader,shared?src->space.buf(0):0,2*(frames+1)) options:0];
            if(capture.length!=8*(frames+1))exit(212);
            NSData *stereo=[capture subdataWithRange:NSMakeRange(8,8*frames)];
            if(pauseGrowth){
              for(int slot:{148,152,156}){
                auto &writer=plan->writers.at(slot);
                auto takePCM=[[NSData alloc] initWithBase64EncodedString:
                  file.read(reader,src->space.buf(slot),2*(writer.frames+1)) options:0];
                if(takePCM.length!=8*(writer.frames+1))exit(218);
                auto fragment=[takePCM subdataWithRange:NSMakeRange(8,8*writer.frames)];
                auto match=[stereo rangeOfData:fragment options:0 range:
                  NSMakeRange(8*(writer.start-512),8*(1024+writer.frames))];
                auto offset=match.location==NSNotFound?INT64_MAX:int64_t(match.location/8)-writer.start;
                NSLog(@"Post-resume slot %d offset %lld",slot,(long long)offset);
              }
            }
            if(shared)expected=[stereo mutableCopy];
            if(!shared){
              NSMutableData *native=[stereo mutableCopy];
              score::BankFile::swap32((uint8_t*)native.mutableBytes,native.length);
              NSData *mix=t->bank()->mix();
              if(!mix||mix.length<native.length)exit(213);
              NSRange matchedRange=[mix rangeOfData:native options:0 range:NSMakeRange(0,mix.length)];
              if(matchedRange.location==NSNotFound||matchedRange.location%8)exit(214);
              NSLog(@"Private output matched continuous growth capture");
            }
            printf("GrowthPCM %s\n",[stereo base64EncodedStringWithOptions:0].UTF8String);
          }
          if(growing){
            for(int slot:{127,128}){
              int words=2*(int(plan->writers.at(slot).frames)+1);
              auto pcm=[[NSData alloc] initWithBase64EncodedString:
                file.read(reader,shared?src->space.buf(slot):slot,words) options:0];
              auto samples=(const uint8_t*)pcm.bytes;
              if(pcm.length!=4*words||!std::any_of(samples+8,samples+pcm.length,[](auto x){return x!=0;}))exit(210);
            }
            NSLog(@"Verified captures on both sides of live growth");
          }
          int frames=plan->writers.back().frames;
          NSData *pcm=[[NSData alloc] initWithBase64EncodedString:file.read(reader,shared?src->space.buf(519):519,2*(frames+1)) options:0];
          auto data=(const uint8_t*)pcm.bytes;
          if(pcm.length!=8*(frames+1)||!std::any_of(data+8,data+pcm.length,[](auto x){return x!=0;}))exit(205);
          if(!shared){
            retained=src->bankMemory.lock();
            expected=[pcm mutableCopy];
            score::BankFile::swap32((uint8_t*)expected.mutableBytes,expected.length);
            // The tone has ended. Only the final retained take has signal.
            t->left=0;t->right=0;
          }
          checked=true;
        }
        NSLog(@"Large recording bank · %d slots · verified %d · %d late · %d dropped · %s",limit,checked,t->late.load(),t->dropped.load(),t->error.c_str());
        if(!t->done||!checked||t->late||t->dropped||!t->error.empty()||t->left<=0||t->right<=0)exit(206);
        if(shared&&measureGrowth){
          auto saved=t->measuredCheckpoint;
          if(!saved||!saved->samples.count)exit(215);
          NSData *prefix=saved->samples[0];
          if(prefix.length!=expected.length+8||memcmp((const uint8_t*)prefix.bytes+8,expected.bytes,prefix.length-8))exit(216);
          for(size_t i=0;i<saved->keys.size();++i)
            if(saved->keys[i].empty()&&[saved->samples[i] length])exit(217);
          NSLog(@"Verified dense checkpoint at %lld",(long long)saved->frame);
        }
        if(!shared){
          auto mapped=retained?retained->read(519,int(expected.length/8)):nullptr;
          if(!mapped||memcmp(mapped,expected.bytes,expected.length))exit(207);
          NSData *offline=renderSC(testEvents,60,@{@0:binding},@{@"testTone":binding},@[],10,64,false,nullptr,nullptr);
          if(offline.length<9*48000*4)exit(208);
          auto samples=(const int16_t*)offline.bytes;
          int replayPeak=0;
          for(int i=408000*2;i<432000*2;++i)replayPeak=std::max(replayPeak,abs(int(samples[i])));
          if(replayPeak<10)exit(209);
          NSLog(@"Slot 519 matched recovery memory, live stereo %.6f %.6f, offline peak %d",t->left.load(),t->right.load(),replayPeak);
        }
        [testPlayer stop];[NSApp terminate:nil];return;
      }
      if([argv containsObject:@"--finite-bank"]){
        e.beat=18.5;
        std::vector<score::Event> many;
        score::Event take{};take.x=-4;take.effect="loop";take.duration=1./64;
        for(int i=0;i<600;++i){
          take.beat=i/32.;
          if(i==599)take.duration=.25;
          many.push_back(take);
        }
        many.insert(many.begin()+592,e);
        auto replay=take;replay.x=-5;replay.beat=20;
        many.push_back(replay);
        NSDictionary *v=@{@0:binding},*bank=@{@"testTone":binding};
        {
          auto root=e;root.beat=0;root.hold=3;root.amp=.05;
          auto fifth=root;fifth.hz=660;
          score::Event fade{};fade.instrument="testTone";fade.x=-6;fade.effect="amp";
          fade.beat=.5;fade.duration=.5;fade.degree=.05;fade.amp=0;
          NSData *audio=renderSC({root,fifth,fade},120,v,bank,@[],4,64,false,nullptr,nullptr);
          if(audio.length<42000*4)exit(230);
          auto samples=(const int16_t*)audio.bytes;
          int initial=0,residual=0;
          for(int i=4000;i<10000;++i)initial=std::max(initial,abs(samples[i*2]));
          for(int i=31000;i<42000;++i)residual=std::max(residual,abs(samples[i*2]));
          printf("Held chord ramp peaks %d -> %d\n",initial,residual);
          if(initial<100||residual>2)exit(231);
        }
        {
          auto test=e;test.beat=0;test.hold=1.5;test.amp=-1;
          auto renderAlias=[&](NSString *key){
            auto alias=mapVoice(binding,def,[key stringByAppendingString:@"=amp"]);
            auto note=test;note.controls[key.UTF8String]=.06;
            score::Event sweep{};sweep.instrument="testTone";sweep.x=-6;
            sweep.effect=key.UTF8String;sweep.beat=.5;sweep.duration=.5;sweep.degree=.06;sweep.amp=.01;
            auto second=note;second.hz=660;second.beat=.75;
            return renderSC({note,sweep,second},120,@{@0:alias},@{@"testTone":alias},@[],3,64,false,nullptr,nullptr);
          };
          NSData *reference=renderAlias(@"amp");
          if(reference.length<72000*4)exit(231);
          for(NSString *key in @[@"level",@"freq",@"gate",@"boustroTime_amp"]){
            NSData *actual=renderAlias(key);
            if(actual.length!=reference.length||
               memcmp((const char*)reference.bytes+512,(const char*)actual.bytes+512,reference.length-512)){
              fprintf(stderr,"Alias %s changed the imported tone\n",key.UTF8String);exit(232);
            }
          }
          printf("Four control aliases preserved imported pitch, gate and sweep audio\n");
          NSMutableDictionary *fixed=[binding mutableCopy];
          fixed[@"policy"]=@"persistent";fixed[@"controls"]=@{@"level":@{@"control":@"amp",@"rate":@"initial"}};
          auto a=test;a.controls["level"]=.04;
          auto b=a;b.hz=550;b.beat=1;b.controls["level"]=.08;
          score::Plan check;
          if(!renderSC({a,b},120,@{@0:fixed},@{@"testTone":fixed},@[],3,64,false,nullptr,&check))exit(233);
          int node=-1;bool created=false,changed=false;
          for(auto &cue:check.cues){
            auto &bytes=cue.message.bytes;
            score::SharedSpace::Reader r{bytes.data(),bytes.data()+bytes.size()};
            auto op=r.text(),tags=r.text();
            if(op=="/s_new"&&r.text()=="boustroTone"){
              node=r.word();r.word();r.word();
              while(r.p<r.end){auto k=r.text();auto value=r.real();if(k=="amp"&&value==.04f)created=true;}
            }else if(op=="/n_set"&&cue.frame==24000&&int(r.word())==node){
              while(r.p<r.end){auto k=r.text();auto value=r.real();
                if(k=="amp")exit(234);
                if(k=="freq"&&value==550)changed=true;
              }
            }
          }
          if(!created||!changed)exit(235);
          // Verify that all three persistent rows sound at once in the
          // mixed PCM, independently of the scheduled packet checks.
          std::vector<score::Event> tones;
          for(int index=0;index<3;++index){
            auto tone=a;tone.replayRow=index-1;tone.hz=300+index*100;tones.push_back(tone);
          }
          NSData *mix=renderSC(tones,120,@{@0:fixed},@{@"testTone":fixed},@[],2,64,false,nullptr,nullptr);
          if(mix.length<16000*4)exit(238);
          const int16_t *samples=static_cast<const int16_t*>(mix.bytes);
          for(const auto &tone:tones){
            double re=0,im=0;
            for(int n=4800;n<14400;++n){
              double angle=2*M_PI*tone.hz*n/48000.;
              re+=samples[n*2]*cos(angle);im+=samples[n*2]*sin(angle);
            }
            double magnitude=hypot(re,im)/4800.;
            printf("Persistent row %d %.0f Hz amplitude %.1f\n",tone.replayRow,tone.hz,magnitude);
            if(magnitude<50)exit(239);
          }
          printf("Persistent note updates preserved initial controls\n");
        }
        if(!def.supportsRamp("amp")){
          const bool audioRate=def.controls.at("amp").audio;
          auto hit=e;hit.beat=0;hit.hold=1;hit.amp=.06;
          score::Event ramp{};ramp.instrument="testTone";ramp.x=-6;ramp.effect="amp";
          ramp.beat=.25;ramp.duration=.5;ramp.degree=.06;ramp.amp=.04;
          auto later=ramp;later.beat=1.01;later.degree=.8;later.amp=.9;
          score::Plan plan;
          if(!renderSC({hit,ramp,later},120,v,bank,@[],3,64,false,nullptr,&plan))exit(236);
          int busIndex=-1;bool bound=false,detached=false;
          for(auto &cue:plan.cues){
            auto &data=cue.message.bytes;
            score::SharedSpace::Reader r{data.data(),data.data()+data.size()};
            auto op=r.text(),tags=r.text();
            if(cue.frame==6000&&op=="/s_new"&&r.text()==(audioRate?"boustroAudioLine":"boustroControlLine")){
              r.word();r.word();r.word();
              while(r.p<r.end){auto key=r.text();float value=r.real();if(key=="bus")busIndex=int(value);}
            }else if(op=="/n_set"){
              r.word();
              if(tags==",iss"&&cue.frame==6000&&r.text()=="amp")
                bound=busIndex>=0&&r.text()==(audioRate?"a":"c")+std::to_string(busIndex);
              if(tags==",isf"&&cue.frame==24000&&r.text()=="amp"&&r.real()==.04f)detached=true;
            }
          }
          if(!bound||!detached)exit(237);
          NSData *plain=renderSC({hit,ramp},120,v,bank,@[],3,64,false,nullptr,nullptr);
          NSData *again=renderSC({hit,ramp,later},120,v,bank,@[],3,64,false,nullptr,nullptr);
          if(plain.length<28000*4||again.length!=plain.length)exit(238);
          auto tail=(const int16_t*)plain.bytes;
          int peak=0;
          for(int i=24500;i<27000;++i)peak=std::max(peak,abs(tail[2*i]));
          if(peak<10||memcmp(tail+24500*2,(const int16_t*)again.bytes+24500*2,2500*4))exit(239);
          printf("%s-rate OSC mapping verified, unchanged release peak %d\n",audioRate?"Audio":"Control",peak);
        }
        for(double hold:{0.,1e-7,.125}){
          auto strike=e;strike.beat=.25;strike.hold=hold;
          score::Plan gates;
          if(!renderSC({strike},120,v,bank,@[],2,64,false,nullptr,&gates))exit(232);
          bool started=false,closed=false;
          for(auto &cue:gates.cues){
            auto address=(const char*)cue.message.bytes.data();
            if(!strcmp(address,"/s_new")&&cue.frame==6000)started=true;
            if(!strcmp(address,"/n_set")&&cue.frame==6000+(hold==0?0:hold<.001?1:3000)){
              if(!started)exit(233);
              closed=true;
            }
          }
          if(!closed)exit(234);
        }
        score::Plan live;
        if(!renderSC(many,120,v,bank,@[],21,64,false,nullptr,&live)||
           live.writers.size()!=600||live.priorTakes.size()!=1||
           live.takesAt(450000).at(0)!="loop@449250/6000")exit(221);
        NSData *full=renderSC(many,120,v,bank,@[],21,64,false,nullptr,nullptr);
        NSData *one=renderSC({e,take,replay},120,v,bank,@[],21,64,false,nullptr,nullptr);
        auto identical=[](NSData *a,NSData *b){
          if(a.length<500000*4||a.length!=b.length)return false;
          auto x=(const char*)a.bytes,y=(const char*)b.bytes;
          size_t i=12;
          while(i<512&&memcmp(x+i,"data",4))++i;
          return i<512&&!memcmp(x+i,y+i,a.length-i);
        };
        if(!identical(full,one))exit(222);
        int peak=0;
        for(int i=481000;i<485000;++i)peak=std::max(peak,abs(((const int16_t*)full.bytes)[2*i]));
        if(peak<100)exit(223);
        printf("600 captures, one physical buffer, matching replay peak %d\n",peak);
        auto first=many.at(594);
        auto slow=first;slow.x=-5;slow.beat+=.0234375;slow.duration=1.25;
        many.insert(many.begin()+595,slow);
        score::Plan overlapping;
        if(!renderSC(many,120,v,bank,@[],21,64,false,nullptr,&overlapping)||
           overlapping.priorTakes.size()!=2)exit(224);
        NSData *overlap=renderSC(many,120,v,bank,@[],21,64,true,nullptr,nullptr);
        NSData *reference=renderSC({e,first,slow,take,replay},120,v,bank,@[],21,64,true,nullptr,nullptr);
        if(!identical(overlap,reference))exit(225);
        printf("Overlapping slow replay matches independent 24-bit master with two buffers\n");
        {
          // Retain every take until the last writer has finished. Only
          // the last capture contains a tone, so compare with it in isolation.
          std::vector<score::Event> archive;
          auto tone=e;auto tap=take;
          tap.duration=1./64;
          for(int i=0;i<1100;++i){
            tap.effect="tap"+std::to_string(i);tap.beat=i/32.;
            if(i==1099){tone.beat=tap.beat;archive.push_back(tone);}
            archive.push_back(tap);
          }
          auto play=tap;play.x=-5;
          for(int i=0;i<1100;++i){
            play.beat=37+i/32.;play.effect="tap"+std::to_string(i);
            archive.push_back(play);
          }
          score::Plan retained;
          if(!renderSC(archive,120,v,bank,@[],72,64,false,nullptr,&retained)||
             retained.priorTakes.size()!=1100||retained.replays.size()!=1100)exit(226);
          auto all=renderSC(archive,120,v,bank,@[],72,64,true,nullptr,nullptr);
          auto single=renderSC({tone,tap,play},120,v,bank,@[],72,64,true,nullptr,nullptr);
          if(!identical(all,single))exit(227);
          auto samples=static_cast<const uint8_t*>(all.bytes);
          size_t offset=12;
          while(offset<512&&memcmp(samples+offset,"data",4))++offset;
          auto tail=samples+offset+8+6*size_t(play.beat*24000);
          if(offset==512||tail+375*6>samples+all.length||
             !std::any_of(tail,tail+375*6,[](uint8_t b){return b!=0;}))exit(228);
          printf("1100 retained takes matched isolated 24-bit replay with reused recording clocks\n");
        }
        {
          auto tone=e;tone.beat=.125;
          std::vector<score::Event> group{tone};
          for(int i=0;i<80;++i){
            auto tap=take;tap.effect="layer"+std::to_string(i);
            tap.beat=tone.beat;tap.duration=(i+1)/128.;
            group.push_back(tap);
          }
          auto play=group.back();play.x=-5;play.beat=2;
          group.push_back(play);
          auto simultaneous=std::make_shared<score::Plan>();
          if(!renderSC(group,120,v,bank,@[],21,64,false,nullptr,simultaneous.get())||
              simultaneous->writers.size()!=80)exit(226);
          for(auto &w:simultaneous->writers)
            if(w.clock.bytes!=simultaneous->writers.front().clock.bytes)exit(227);
          score::Plan pending;
          score::resumePlan(simultaneous,10500,{},true,&pending);
          if(pending.writers.size()!=40||!pending.writers.front().emitClock||
             std::count_if(pending.writers.begin(),pending.writers.end(),[](auto &w){return w.emitClock;})!=1)exit(228);
          auto mix=renderSC(group,120,v,bank,@[],21,64,true,nullptr,nullptr);
          auto solo=renderSC({tone,group[80],play},120,v,bank,@[],21,64,true,nullptr,nullptr);
          if(!identical(mix,solo))exit(229);
          printf("80 simultaneous takes matched isolated replay, one clock for 40 surviving writers\n");
        }
        for(auto code:{R"(chop(\loop,4,[2,1,3,0],1))",R"(replayAudio(\loop,beats:4,hits:4))"}){
          score::Sequence tape;tape.mode="midi";tape.w=4;
          tape.cells={{{0,0},R"(recordAudio(\loop,beats:1))"},{{1,0},"note(60,step:1)"},
                      {{2,0},code},{{3,0},"stop()"}};
          auto fragments=tape.run(0,0,6);
          if(fragments.size()!=6||fragments[2].x!=-5)exit(231);
          auto original=renderSC(fragments,120,v,bank,@[],21,64,true,nullptr,nullptr);
          auto replacement=fragments.front();replacement.beat=1.5;replacement.duration=2;
          fragments.insert(fragments.begin()+3,replacement);
          auto changed=renderSC(fragments,120,v,bank,@[],21,64,true,nullptr,nullptr);
          if(!identical(original,changed))exit(232);
          auto fresh=fragments.back();fresh.replayGroup.reset();fresh.beat=6;
          fragments.push_back(fresh);
          score::Plan liveGroup;
          if(!renderSC(fragments,120,v,bank,@[],21,64,false,nullptr,&liveGroup)||
             liveGroup.replays.size()!=5||liveGroup.writers.size()!=2)exit(233);
          for(size_t i=0;i<5;++i)if(liveGroup.replays[i].slot!=(i==4?1:0))exit(234);
        }
        for(bool slowFirst:{true,false}){
          score::Sequence tape;tape.mode="midi";tape.w=tape.worldW=5;tape.h=tape.worldH=2;
          tape.cells={{{0,0},std::string(R"(flow(from:world.cell(0,1),direction:\right,beats:8,curve:[)")+
                                (slowFirst?"3,1])":"1,3])")},
                      {{1,0},"stop()"},{{0,1},"wait(1)"},{{1,1},R"(recordAudio(\loop,1))"},
                      {{2,1},"note(60,step:2)"},{{3,1},R"(replayAudio(\loop,hits:4,beats:2))"},
                      {{4,1},"stop()"}};
          auto played=tape.run(0,0,9);
          if(played.size()!=6||played[0].x!=-4||played[1].x<0)exit(235);
          auto expected=played;
          expected[0].beat=slowFirst?1.5:.5;
          expected[0].duration=1;
          for(int i=0;i<4;++i){
            expected[i+2].beat=(slowFirst?4.5:1.5)+i*.5;
            expected[i+2].duration=.5;
          }
          auto mix=renderSC(played,120,v,bank,@[],21,64,true,nullptr,nullptr);
          auto reference=renderSC(expected,120,v,bank,@[],21,64,true,nullptr,nullptr);
          auto dry=renderSC({expected[1]},120,v,bank,@[],21,64,true,nullptr,nullptr);
          if(!identical(mix,reference)||!dry||dry.length!=mix.length||identical(mix,dry))exit(236);
        }
        printf("Both curved flow replays matched fixed-time PCM and differed from dry audio\n");
        printf("Chops and repeated hits kept the original take through re-recording\n");
        std::vector<std::shared_ptr<score::Plan>> windows;
        GridWindow burstWindow;
        burstWindow.longestTake=188;
        burstWindow.authoredTakes.insert("loop");
        for(int w=0;w<4;++w){
          burstWindow.begin=8*w;
          std::vector<score::Event> burst;
          take.duration=1./256;
          for(int i=0;i<600;++i){
            take.beat=burstWindow.begin+i/128.;
            burst.push_back(take);
            if(i==5){
              slow.beat=take.beat+1./256;slow.duration=2;
              burst.push_back(slow);
            }
          }
          if(!w){
            auto tone=e;tone.beat=0;
            auto captured=burst.at(5);
            burst.insert(burst.begin(),tone);
            GridWindow offlineWindow=burstWindow;
            NSData *dense=renderSC(burst,60,v,bank,@[],8,64,true,nullptr,nullptr,&offlineWindow);
            NSData *isolated=renderSC({tone,captured,slow},60,v,bank,@[],8,64,true,nullptr,nullptr);
            NSData *dry=renderSC({tone},60,v,bank,@[],8,64,true,nullptr,nullptr);
            if(!identical(dense,isolated)||!dry||identical(dense,dry))exit(228);
            printf("Rolling 24-bit replay matches isolated take and differs from dry signal\n");
          }
          if(w){
            auto tone=e;tone.beat=burstWindow.begin;
            burst.insert(burst.begin(),tone);
          }
          score::Plan burstPlan;
          if(!renderSC(burst,60,v,bank,@[],burstWindow.begin+8,64,false,nullptr,&burstPlan,&burstWindow)||
             burstPlan.writers.size()!=600||burstPlan.sampleReads.size()!=1||
             burstPlan.scheduledTakes.at(5).slot==burstPlan.scheduledTakes.at(6).slot||
             burstPlan.priorTakes.size()>8)exit(226);
          auto protectedSlot=burstPlan.scheduledTakes.at(5).slot;
          for(int j=6;j<=261;++j)if(burstPlan.scheduledTakes.at(j).slot==protectedSlot)exit(227);
          burstPlan.seal();
          auto next=std::make_shared<score::Plan>(std::move(burstPlan));
          if(!windows.empty())windows.back()->more=[next]{return next;};
          windows.push_back(next);
        }
        printf("2400 rolling captures with stretched readers in %zu slots\n",burstWindow.capacities.size());
        if([argv containsObject:@"--test-meter"]){
          score::Output target;
          target.sharedPort=[NSProcessInfo.processInfo.environment[@"BOUSTRO_ISOLATED_TEST_PORT"] intValue];
          LivePlayer *session=[[LivePlayer alloc] initWithPlan:windows.front() output:target];
          auto t=session->engine;
          int checked=0;
          NSData *referenceTake=nil;
          double timeout=score::monotonic()+50;
          while(!t->done&&score::monotonic()<timeout){
            [NSThread sleepForTimeInterval:.01];
            if(!t->ready||checked>=4||t->seconds<8*checked+.75)continue;
            auto src=std::atomic_load(&t->source);
            if(!src||t->seconds>=8*checked+2)exit(229);
            score::Server probe;probe.fd=socket(AF_INET,SOCK_DGRAM,0);
            if(probe.fd<0||connect(probe.fd,(sockaddr*)&src->endpoint,sizeof(src->endpoint)))exit(230);
            score::BankFile file;
            auto slot=windows[checked]->scheduledTakes.at(5).slot;
            int frames=windows[checked]->writers.at(5).frames;
            int physical=target.sharedPort?src->space.buf(slot):int(slot);
            NSData *readback=[[NSData alloc]initWithBase64EncodedString:file.read(probe,physical,2*(frames+1)) options:0];
            if(frames!=188||readback.length!=(frames+1)*8)exit(231);
            readback=[readback subdataWithRange:NSMakeRange(8,frames*8)];
            auto bytes=(const uint8_t*)readback.bytes;
            if(!std::any_of(bytes,bytes+readback.length,[](auto x){return x!=0;}))exit(232);
            if(referenceTake&&![referenceTake isEqual:readback])exit(233);
            referenceTake=readback;
            ++checked;
          }
          [session stop];
          if(!t->done)exit(234);
          NSLog(@"Dense playback · %d reads · %d starts · %d reports · %d late · %d dropped · %s",
            checked,t->starts.load(),t->reports.load(),t->late.load(),t->dropped.load(),t->error.c_str());
          if(checked!=4||!t->error.empty()||t->late||t->dropped||t->starts<4808||
             t->reports<600||t->left<=0||t->right<=0)exit(235);
        }
      }
      [NSApp terminate:nil];return;
    }
    if([argv containsObject:@"--test-osc"]){
      checking=NO;
      [self testOSC];return;
    }
    if([argv containsObject:@"--test-live"]){
      checking=NO;
      [self runLiveTest];return;
    }
    for(int size:{1,8,16,32,64,128,256}){
      score::Packet clock;clock.block=size;
      printf("clock %d %llu\n",size,(unsigned long long)clock.timetag(48000*600+17));
    }
    NSUInteger marker=[argv indexOfObject:@"--trace-files"];
    if(marker!=NSNotFound){
      traceOnly=YES;previewBeats=32;
      bool failed=false;
      for(NSUInteger i=marker+1;i<argv.count;++i)@autoreleasepool{
        NSString *path=argv[i],*name=path.lastPathComponent.stringByDeletingPathExtension;
        try{
          window.title=@"";
          [self load:[NSURL fileURLWithPath:path]];
          if(![window.title hasSuffix:path.lastPathComponent]||![self render])throw std::runtime_error("Unsupported project");
          if([argv containsObject:@"--trace-stream"]&&!project[@"song"]){
            App *job=[self renderSnapshot];
            job->livePlan=std::make_shared<score::Plan>();
            if(![job render])throw std::runtime_error("Cannot start continuous plan");
            auto plan=job->livePlan;
            events.clear();
            for(int pass=0;pass<4;pass++){
              auto &windowEvents=std::any_cast<const std::vector<score::Event>&>(plan->display);
              for(auto &e:windowEvents)if(e.beat>=8*pass-1e-9&&e.beat<8*(pass+1)-1e-9)
                events.push_back(e);
              if(pass==3||!plan->more)break;
              plan=plan->more();
            }
          }
          int count=0;
          for(auto &e:events)if(e.x>=0){
            ++count;
            printf("%s %d %.10f %.10f %.10f %.12f",name.UTF8String,e.lane,e.beat,e.degree,e.hold,e.transpose);
            if([argv containsObject:@"--trace-instruments"]){
              NSString *voice=@(e.instrument.c_str());
              if(!voice.length)for(NSDictionary *head in project[@"playheads"])
                if([head[@"id"] intValue]==e.lane){voice=head[@"instrument"];break;}
              printf(" %s %.17g",voice.UTF8String,e.hz);
            }
            for(auto &kv:e.controls)printf(" %s=%.10f",kv.first.c_str(),kv.second);
            puts("");
          }
          fprintf(stderr,"%s %d notes\n",name.UTF8String,count);
        }catch(const std::exception &error){failed=true;fprintf(stderr,"%s failed %s\n",name.UTF8String,error.what());}
      }
      if(failed)exit(EXIT_FAILURE);
      [NSApp terminate:nil];return;
    }
    [self zoomBy:1 x:220 y:110];
    if(fabs((220-ox)/cw-220*cols/(window.contentView.bounds.size.width-sidebar))>1e-6)exit(41);
    [self zoomBy:0 x:0 y:0];
    if(ox!=0||cameras[0].zoom!=1)exit(42);
    [self moveX:1 y:0 extend:YES];NSArray *pair=[self rectangle];
    if(![self applyBlock:@[@[@"note(5)",@"note(6)"]]])exit(87);
    [self restoreGrid:NO];if(![[self rectangle] isEqual:pair])exit(88);
    [self restoreGrid:YES];if(![[self rectangle][0][1] isEqual:@"note(6)"])exit(89);
    [self restoreGrid:NO];[self moveX:0 y:0 extend:NO];
    auto preview=auditionPlan(self.currentBinding,playBlock);
    if(preview->cues.empty()||preview->setup.empty())exit(82);
    if([controlPicker indexOfItemWithTitle:@"amp"]<0||!rampButton.enabled)exit(80);
    [self moveX:3 y:0 extend:YES];if(col!=3||anchorX!=0)exit(51);
    [self moveX:0 y:0 extend:NO];
    input.string=@"draft";[self moveX:3 y:0 extend:NO];
    if(col!=0||![self hasDraft])exit(52);
    [self revertCell:nil];
    dispatch_suspend(liveQueue);
    [self prepareAudio:nil];
    auto first=cancel;
    [self stopPlayback];
    if(!first||!first->load()||cancel||player)exit(22);
    [self prepareAudio:nil];
    auto second=cancel;
    [self load:[NSBundle.mainBundle URLForResource:@"first-steps" withExtension:@"json"]];
    dispatch_resume(liveQueue);
    if(!second||!second->load()||cancel||player)exit(23);
    puts("Queued playback cancelled on Stop and load");
    auto data=[self render];
    if(data.length<4*round(48000*480./104)||events.size()!=7)exit(2);
    int peak=0;auto samples=(const int16_t*)data.bytes;
    for(size_t i=512;i<data.length/2;i++)peak=std::max(peak,abs(int(samples[i])));
    printf("Stereo peak %d\n",peak);
    if(peak<100)exit(4);
    NSData *master=[self renderMaster:YES];
    if(master.length<48000)exit(10);
    auto bytes=(const unsigned char*)master.bytes;
    if(memcmp(bytes,"RIFF",4)||memcmp(bytes+8,"WAVE",4)||bytes[22]!=2||bytes[24]!=128||bytes[25]!=187||bytes[34]!=24)exit(11);
    unsigned signal[2]={};
    for(size_t i=0;i<master.length/2;i+=3)signal[(i/3)%2]|=bytes[master.length-i-1];
    if(!signal[0]||!signal[1])exit(12);
    puts("Stereo 48 kHz / 24-bit WAV verified");
    int degrees[]={0,2,4,4,2,1,0};
    for(int i=0;i<7;i++)if(events[i].degree!=degrees[i]||events[i].beat!=i+(i>=3))exit(3);
    [self load:[NSBundle.mainBundle URLForResource:@"overlap" withExtension:@"json"]];
    if(![self render]||events.size()!=15||events[0].hold!=1.5)exit(5);
    for(NSArray *group in catalog)for(NSArray *example in group[1])@autoreleasepool{
      NSString *name=[[example[1] lastPathComponent] stringByDeletingPathExtension];
      NSUInteger only=[argv indexOfObject:@"--only"];
      if(only!=NSNotFound&&![argv containsObject:name])continue;
      [self loadExample:example];
      if(![(@[@"grid",@"arrangement",@"flows"])[currentView] isEqual:example[2]])exit(24);
      if(![window.title hasSuffix:[name stringByAppendingString:@".json"]])exit(14);
      NSLog(@"Checking %@",name);
      NSData *wav=nil;
      try{wav=[self render];}catch(const std::exception& e){NSLog(@"%s",e.what());exit(13);}
      if(wav.length<48000)exit(7);
      int peak[2]={};
      auto pcm=(const int16_t*)wav.bytes;
      for(size_t i=512;i<wav.length/2;i++)peak[i%2]=std::max(peak[i%2],abs(int(pcm[i])));
      if([name isEqual:@"three-speeds"]||[name isEqual:@"study-01-splice"]){
        int step=[name isEqual:@"three-speeds"]?1:4;
        for(int b=0;b<int(span);b+=step){
          int top=0;
          for(size_t i=size_t(b*60.*96000/tempo)+64;i<size_t((b+step)*60.*96000/tempo)&&i<wav.length/2;i++)
            top=std::max(top,abs(int(pcm[i])));
          NSLog(@"%@ beat %d peak %d",name,b,top);
          if(top<100)exit(18);
        }
      }
      if([name isEqual:@"three-speeds"]){
        if(span!=9)exit(19);
        auto frameAt=[&](int beat){return llround(beat*60.*48000/tempo);};
        int start=6;
        while(start<int(wav.length/2)-4&&memcmp(pcm+start,"data",4))++start;
        start+=4;
        if(start+2*frameAt(9)>wav.length/2)exit(20);
        for(auto range:std::vector<std::pair<int,int>>{{2,4},{4,5},{5,9}}){
          int first=frameAt(range.first),n=frameAt(range.second)-first;
          double ab=0,aa=0,bb=0;
          for(int i=0;i<n-1;++i){
            double at=double(i)*frameAt(2)/n;
            int idx=int(at);
            double a=pcm[start+2*idx]*(1-(at-idx))+pcm[start+2*idx+2]*(at-idx);
            double b=pcm[start+2*(first+i)];
            aa+=a*a;bb+=b*b;ab+=a*b;
          }
          double corr=ab/sqrt(aa*bb);
          NSLog(@"Replay at beat %d correlation %.6f",range.first,corr);
          if(!(corr>0.98))exit(21);
        }
      }
      if([name isEqual:@"first-reverb"]){
        auto energy=[&](double t){
          double power=0;
          size_t start=size_t(t*48000)*2;
          if(start+24000>=wav.length/2)exit(16);
          for(size_t i=start;i<start+24000;i++)power+=double(pcm[i])*pcm[i];
          return sqrt(power/24000);
        };
        double dry=energy(1.35),wet=energy(3.75);
        NSLog(@"Reverb tails dry %.3f wet %.3f",dry,wet);
        if(wet<=dry+1)exit(17);
      }
      if(std::min(peak[0],peak[1])<100)exit(8);
      for(auto &e:events){
        printf("%s %d %.10f %.10f %.10f",name.UTF8String,e.lane,e.beat,e.degree,e.hold);
        printf(" %.12f",e.transpose);
        for(auto &kv:e.controls)printf(" %s=%.10f",kv.first.c_str(),kv.second);
        puts("");
      }
    }
    [self load:[NSBundle.mainBundle URLForResource:@"acid-song" withExtension:@"json"]];
    tabs.selectedSegment=1;[self change:nil];if(sections.count!=5||lanes.count!=8)exit(6);
    if(inspector.numberOfItems!=8||setButton.enabled)exit(45);
    double before=scale;
    [self zoomBy:1 x:310 y:80];
    if(fabs((310-158+cameras[1].x)/scale-152/before)>1e-6)exit(43);
    [self zoomBy:0 x:0 y:0];
    choice=1;part=[lanes[0][0] intValue];input.editable=YES;input.string=@"set(amp: 0.2)";
    enabled.state=NSControlStateValueOn;
    draft=@"set(amp: 0.2)";input.string=@"uncommitted";originalEnabled=YES;
    [self revertCell:nil];if([self hasDraft])exit(46);
    [self commit:nil];
    if(![sections[1][4][0][2] isEqual:@"set(amp: 0.2)"] || [self hasDraft])exit(9);
    NSMenuItem *edit=[[NSMenuItem alloc]initWithTitle:@"Test" action:@selector(editSection:) keyEquivalent:@""];
    edit.tag=0;[self editSection:edit];
    if(choice!=2||sections.count!=6)exit(47);
    part=[lanes[0][0] intValue];edit.tag=4;[self editSection:edit];
    if([sections[2][4][0][1] boolValue]||![sections[1][4][0][1] boolValue])exit(48);
    edit.tag=1;[self editSection:edit];
    if(choice!=1||![sections[2][4][0][1] boolValue])exit(49);
    edit.tag=2;[self editSection:edit];
    if(choice!=2||![sections[1][4][0][1] boolValue])exit(50);
    [self newScore:nil];if(cols!=16||rows!=8||[project[@"cells"] count])exit(90);
    [self applyBlock:@[@[@"note(0)",@"note(2)"],@[@"note(4)",@"note(6)"]]];
    if(![self render]||events.empty())exit(91);
    puts("Native grid, multi-part audio and arrangement override verified");[NSApp terminate:nil];return;
  }
  Action a;
  while(studio_next(grid,&a)){
    if(a.kind==4){[self zoomBy:a.flag x:a.x y:a.y];continue;}
    if(a.kind==3){
      auto &cam=cameras[currentView];cam.x+=a.x;cam.y+=a.y;
      [self layoutCamera];[self frame];continue;
    }
    if(a.kind!=1&&a.kind!=2)continue;
    [window makeFirstResponder:nil];
    if([self hasDraft]){status.stringValue=@"Commit the draft before moving.";continue;}
    if(tabs.selectedSegment==1){
      int r=a.y<58?-1:floor((a.y-58+cameras[1].y)/30);
      for(int j=0;j<(int)sections.count;j++){
        NSArray *sec=sections[j];
        if(a.x<158 || a.x+cameras[1].x>=158+scale*[sec[1] doubleValue])continue;
        if(stageHeads){[stageScene selectItemAtIndex:j];[self performanceLaunch:nil];break;}
        choice=j;part=-1;
        input.editable=NO;enabled.hidden=YES;input.string=sec[2];
        if(r>=0&&r<(int)lanes.count){
          part=[lanes[r][0] intValue];
          draft=sec[4][r][2];input.string=draft;input.editable=YES;
          [input.undoManager removeAllActions];
          enabled.hidden=NO;originalEnabled=[sec[4][r][0] boolValue];
          enabled.state=originalEnabled?NSControlStateValueOn:NSControlStateValueOff;
          status.stringValue=[NSString stringWithFormat:@"%@ · %@ · Editing this occurrence",sec[2],lanes[r][3]];
        }
        [self frame];break;
      }
      continue;
    }
    if([self hasDraft]){status.stringValue=@"Commit the draft before moving.";continue;}
    if(currentView==2&&(a.x<34||a.y<22))continue;
    int x=floor((a.x-ox)/cw),y=floor((a.y-oy)/ch);
    if(x>=0&&x<cols&&y>=0&&y<rows){if(stageHeads&&currentView==0){[self performFromX:x y:y];continue;}[self moveX:x y:y extend:a.flag!=0];}
  }
  while(studio_next(bar,&a))if(a.kind==5){
    if(a.flag==0){
      if(player){
        status.stringValue=[player play]?@"Playing":@"Cannot resume";
      }else [self prepareAudio:nil];
    }else if(a.flag==1&&player){
      [player pause];status.stringValue=@"Paused";
    }else [self stopPlayback];
    [self frame];
  }
  if(clipPreview&&clipPreview->engine->done){
    auto previewEngine=clipPreview->engine;
    status.stringValue=previewEngine->error.empty()?@"Phrase finished":@(previewEngine->error.c_str());
    [clipPreview stop];clipPreview=nil;
  }
  if(player){
    auto engine=player->engine;
    if(engine->ready)[self retainNotesUntil:std::max(0.,player.currentTime*tempo/60)];
    if(engine->done){
      if(engine->serverLost&&waitingRevision&&pendingEdit&&engine->revision==waitingRevision&&
         engine->swappedRevision==waitingRevision&&engine->lostFrame>=engine->changeAt&&
         pendingEdit->livePlan){
        // The scheduler can commit before the next UI refresh. Never
        // associate the new score with an earlier revision's recordings.
        bool confirmed=pendingEdit->livePlan->handoffPCM.has_value();
        if(outputConfig.sharedPort){
          auto bank=engine->sharedSaved;
          auto last=std::atomic_load(&engine->active);
          confirmed=engine->latest==waitingRevision&&waitingRevision==editSerial&&
            ((bank&&bank->revision==waitingRevision&&bank->frame>=engine->changeAt&&
              bank->frame<=engine->lostFrame)||(last&&last->priorTakes.empty()&&!bank));
        }
        if(confirmed){
          [self recordWindowChange:pendingEdit];playBlock=pendingEdit->playBlock;
          if(outputConfig.sharedPort&&engine->reports)
            NSLog(@"Recovered committed shared revision %d before UI acknowledgement",waitingRevision);
          waitingRevision=0;pendingEdit=nil;
        }
      }
      if(engine->serverLost&&outputConfig.sharedPort&&!recoveryAttempted&&!engine->pause&&!engine->stop&&
         !waitingRevision&&!editedDuringRun&&!outputConfig.enabled&&committedScore&&engine->lostFrame>0){
        auto last=std::atomic_load(&engine->active);
        auto checkpoint=engine->sharedSaved;
        if(checkpoint||(last&&last->priorTakes.empty())){
          int64_t at=checkpoint?checkpoint->frame:engine->lostFrame;
          [self stopPlayback];lostTransport=engine;recoveryAttempted=YES;
          savedWindows=runWindows?:@[];resumeFrame=at;restoreAudio=NO;snapshotBlock=playBlock;
          serverStart=0;recordings=nil;handoffPCM=nil;unitArchive=nil;
          [self prepareAudio:nil recovering:YES];
          status.stringValue=@"Shared audio lost · reconnecting from checkpoint…";
          return;
        }
      }
      bool recover=engine->serverLost&&!recoveryAttempted&&!engine->pause&&!engine->stop&&
        !waitingRevision&&!editedDuringRun&&!outputConfig.enabled&&!outputConfig.sharedPort&&
        committedScore&&player.currentTime>0;
      if(recover){
        int64_t frame=std::max<int64_t>(resumeFrame,llround(player.currentTime*48000));
        if(engine->lostFrame>=resumeFrame)frame=engine->lostFrame;
        if(engine->bank()->whole){
          NSData *prefix=engine->bank()->mix();
          NSString *dir=NSProcessInfo.processInfo.environment[@"BOUSTRO_RECOVERY_TEST"];
          if(engine->late||![prefix writeToFile:[dir stringByAppendingPathComponent:@"prefix.raw"] atomically:YES])exit(249);
          NSLog(@"Private clock %lld, probe %lu",engine->lostFrame,(unsigned long)prefix.length/8);
          if(engine->lostFrame<0)exit(250);
        }
        unitArchive=engine->bank()->snapshot();
        [self stopPlayback];lostTransport=engine;recoveryAttempted=YES;
        savedWindows=runWindows?:@[];resumeFrame=frame;restoreAudio=YES;snapshotBlock=playBlock;recordings=nil;
        [self prepareAudio:nil recovering:YES];status.stringValue=@"Audio server lost · rebuilding performance…";
        return;
      }
      NSString *reason=engine->error.empty()?@"Finished":@(engine->error.c_str());
      [self stopPlayback];status.stringValue=reason;[self frame];
    }else{
      if(recoveryAttempted&&player.currentTime*48000>resumeFrame+480000)recoveryAttempted=NO;
      [self saveRecoveryPoint];
      if(queuedFrame&&waitingRevision&&engine->revision==-waitingRevision){
        waitingRevision=0;pendingEdit=nil;queuedFrame=0;
        status.stringValue=@"Missed launch boundary · previous song still playing";
      }else if(waitingRevision&&engine->revision==-waitingRevision){
        [self stageRevision:waitingRevision];
      }else if(waitingRevision&&engine->revision==waitingRevision&&player.currentTime*48000>=engine->changeAt){
        if(engine->switches>=2&&engine->reports&&
           [NSProcessInfo.processInfo.arguments containsObject:@"--shared-restart"]&&
           [NSProcessInfo.processInfo.arguments containsObject:@"--delay-edit-ack"])return;
        [self recordWindowChange:pendingEdit];playBlock=pendingEdit->playBlock;
        events=std::move(pendingEdit->events);span=pendingEdit->span;
        visibleStart=-1;
        if(queuedFrame){
          performanceSong=pendingEdit->project[@"song"];sceneOffset=queuedSource-queuedBeat;
          status.stringValue=[NSString stringWithFormat:@"Launched %@ · beat %.0f",queuedName,queuedBeat+1];
          queuedFrame=0;
        }else status.stringValue=@"Edit live";
        pendingEdit=nil;waitingRevision=0;
      }
      if(player.playing&&engine->ready){
        auto current=std::atomic_load(&engine->active);
        if(current&&current->start!=visibleStart&&current->display.has_value()&&!waitingRevision){
          events=std::any_cast<const std::vector<score::Event>&>(current->display);
          visibleStart=current->start;
        }
        if(engine->late||engine->dropped)status.stringValue=[NSString stringWithFormat:@"Late sends %d   ·   Dropped OSC %d",engine->late.load(),engine->dropped.load()];
        if(current&&current->warmUntil>player.currentTime*48000&&current->warmUntil>0)
          status.stringValue=[NSString stringWithFormat:@"Rebuilding recordings and effects · %.1f s remaining",current->warmUntil/48000.-player.currentTime];
        else if(player.currentTime<0)status.stringValue=[NSString stringWithFormat:@"Count-in  %d",int(ceil(-player.currentTime*tempo/60))];
        else if([status.stringValue hasPrefix:@"Rebuilding"]||[status.stringValue hasPrefix:@"Count-in"]||[status.stringValue hasPrefix:@"Starting"])status.stringValue=outputConfig.silent?@"Playing · Silent":@"Playing · scsynth";
        [self frame];
      }
    }
  }
}
-(BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication*)app{return YES;}
-(void)applicationWillTerminate:(NSNotification*)n{
  [self stopPlayback];if(parked){[parked->player stop];parked=nil;}
  dispatch_group_wait(playbackWorkers(),dispatch_time(DISPATCH_TIME_NOW,6*NSEC_PER_SEC));
  if(keyboard)[NSEvent removeMonitor:keyboard];studio_close(grid);studio_close(bar);}
@end
int main(){@autoreleasepool{
  NSArray *args=NSProcessInfo.processInfo.arguments;
  if(args.count>1&&[args[1] isEqual:@"--audio-host"])return audioHost();
  NSApplication *app=NSApplication.sharedApplication;
  App *delegate=[App new];app.delegate=delegate;
  [app setActivationPolicy:NSApplicationActivationPolicyRegular];[app run];
  (void)delegate;
}return 0;}
