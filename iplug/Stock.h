#pragma once
// Metadata is produced by the packaging step from the reference banks.
static NSDictionary *stockLibrary(){
  static NSDictionary *library;
  static dispatch_once_t once;
  dispatch_once(&once,^{
    NSURL *url=[NSBundle.mainBundle URLForResource:@"Stock" withExtension:@"json"];
    if(url)library=[NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfURL:url] options:0 error:nil];
  });
  return library;
}
static NSString *freeAlias(NSArray *bank,NSString *base){
  NSSet *names=[NSSet setWithArray:[bank valueForKey:@"id"]?:@[]];
  NSString *alias=base;
  for(int n=2;[names containsObject:alias];++n)alias=[base stringByAppendingFormat:@"%d",n];
  return alias;
}
static NSString *effectPort(NSDictionary *effect,NSString *alias,double &value,double tempo){
  NSDictionary *spec=effect[@"controls"][alias];
  auto numeric=[](id n){return score::Sequence::number([n description].UTF8String);};
  if(!spec||!std::isfinite(value)||(spec[@"min"]&&value<numeric(spec[@"min"]))||
     (spec[@"max"]&&value>numeric(spec[@"max"])))
    throw std::runtime_error("Unknown or out-of-range effect parameter: "+std::string(alias.UTF8String));
  if([spec[@"unit"] isEqual:@"beats"])value*=60./tempo;
  NSString *port=spec[@"control"]?:alias;
  if(!port.length||[port isEqual:(effect[@"input"]?:@"inBus")]||[port isEqual:(effect[@"output"]?:@"outBus")])
    throw std::runtime_error("Effect control overlaps routing");
  return port;
}
static NSMutableDictionary *returnParams(NSDictionary *effect,int bus,double tempo){
  NSMutableDictionary *params=[NSMutableDictionary dictionary];
  for(NSString *alias in effect[@"defaults"]){
    double v=score::Sequence::number([effect[@"defaults"][alias] description].UTF8String);
    NSString *port=effectPort(effect,alias,v,tempo);
    params[port]=@(v);
  }
  NSString *inPort=effect[@"input"]?:@"inBus",*outPort=effect[@"output"]?:@"outBus";
  if([inPort isEqual:outPort])throw std::runtime_error("Effect needs distinct input and output buses");
  params[inPort]=@(bus);params[outPort]=@0;
  return params;
}
static NSDictionary *importedReturn(const score::SynthDef &def,NSString *path,NSString *inPort,NSString *outPort){
  if(!inPort.length||!outPort.length||[inPort isEqual:outPort]||
     !def.controls.count(inPort.UTF8String)||!def.controls.count(outPort.UTF8String))
    throw std::runtime_error("Choose two different bus controls");
  NSMutableDictionary *controls=[NSMutableDictionary dictionary];
  for(auto &[name,param]:def.controls){
    NSString *key=@(name.c_str());
    if(!param.initial&&![key isEqual:inPort]&&![key isEqual:outPort]&&
       std::regex_match(name,std::regex("[A-Za-z_][A-Za-z_0-9]*"))&&![key isEqual:@"effect"])controls[key]=@{};
  }
  return @{@"id":@"returnFx",@"file":path,@"synthDef":@(def.name.c_str()),@"input":inPort,@"output":outPort,@"controls":controls};
}
