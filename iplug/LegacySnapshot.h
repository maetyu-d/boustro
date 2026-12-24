#pragma once
// Decode only the score's data representation. Never instantiate serialized classes.
namespace legacy {
inline void require(bool ok){
  if(!ok)throw std::runtime_error("Invalid original boustro snapshot");
}
inline NSArray *array(id v,NSUInteger count=NSNotFound){
  require([v isKindOfClass:NSArray.class]&&(count==NSNotFound||[v count]==count));
  return v;
}
inline NSString *text(id v){require([v isKindOfClass:NSString.class]);return v;}
inline NSArray *tagged(id v,NSString *name=@"tuple"){
  NSArray *pair=array(v,2);require([pair[0] isEqual:name]);return array(pair[1]);
}
inline NSString *fraction(id v){
  if([v isKindOfClass:NSNumber.class])return [v stringValue];
  NSArray *pair=array(v,2);require([pair[0] isEqual:@"fraction"]);
  auto s=text(pair[1]);
  static const std::regex form("-?[0-9]+(/[1-9][0-9]*)?");
  require(s.length<256&&std::regex_match(s.UTF8String,form));return s;
}
inline NSString *source(id v,int depth=0){
  require(depth<=64);
  auto ast=array(v,3);require([ast[0] isEqual:@"ast"]);
  NSString *op=text(ast[1]);NSArray *a=tagged(ast[2]);
  auto sub=[&](NSUInteger i){require(i<a.count);return source(a[i],depth+1);};
  if([op isEqual:@"empty"])return @"";
  if([op isEqual:@"entry_list"]||[op isEqual:@"array"]){
    NSMutableArray *items=[NSMutableArray array];
    for(id item in a)[items addObject:source(item,depth+1)];
    if([op isEqual:@"entry_list"])return [items componentsJoinedByString:@"; "];
    return [NSString stringWithFormat:@"[%@]",[items componentsJoinedByString:@", "]];
  }
  require(a.count>0);
  if([op isEqual:@"number"]){
    NSString *s=fraction(a[0]);
    return [s containsString:@"/"]?[NSString stringWithFormat:@"(%@)",s]:s;
  }
  if([op isEqual:@"id"]||[op isEqual:@"dir"])return text(a[0]);
  if([op isEqual:@"symbol"])return [@"\\" stringByAppendingString:text(a[0])];
  if([op isEqual:@"bool"]){require([a[0] isKindOfClass:NSNumber.class]);return [a[0] boolValue]?@"true":@"false";}
  if([op isEqual:@"string"]){
    NSData *bytes=[NSJSONSerialization dataWithJSONObject:text(a[0]) options:NSJSONWritingFragmentsAllowed error:nil];
    require(bytes!=nil);return [[NSString alloc]initWithData:bytes encoding:NSUTF8StringEncoding];
  }
  if([op isEqual:@"binary"])return [NSString stringWithFormat:@"(%@ %@ %@)",sub(1),text(a[0]),sub(2)];
  if([op isEqual:@"unary"])return [NSString stringWithFormat:@"%@(%@)",text(a[0]),sub(1)];
  if([op isEqual:@"assign"])return [NSString stringWithFormat:@"%@ = %@",text(a[0]),sub(1)];
  if([op isEqual:@"index"])return [NSString stringWithFormat:@"%@[%@]",sub(0),sub(1)];
  if([op isEqual:@"quote"])return [NSString stringWithFormat:@"{ %@ }",sub(0)];
  if([op isEqual:@"definition"]){
    require(a.count==3);auto args=tagged(a[1]);for(id arg in args)text(arg);
    return [NSString stringWithFormat:@"def %@(%@) { %@ }",text(a[0]),[args componentsJoinedByString:@", "],sub(2)];
  }
  if([op isEqual:@"transpose"]||[op isEqual:@"mask"]){
    NSString *rotate=@"";
    if([op isEqual:@"mask"]&&a.count==3&&a[2]!=NSNull.null)rotate=[@", rotate: " stringByAppendingString:sub(2)];
    return [NSString stringWithFormat:@"%@(%@, { %@ }%@)",op,sub(0),sub(1),rotate];
  }
  require([op isEqual:@"record"]||[op isEqual:@"call"]||[op isEqual:@"invoke"]||[op isEqual:@"method"]);
  NSMutableArray *args=[NSMutableArray array];
  for(id field in tagged(a.lastObject)){
    auto pair=tagged(field);require(pair.count==2);
    NSString *key=text(pair[0]),*value=source(pair[1],depth+1);
    [args addObject:key.length?[NSString stringWithFormat:@"%@: %@",key,value]:value];
  }
  NSString *prefix=@"";
  if(![op isEqual:@"record"]){
    require(a.count>=2);prefix=text(a[a.count-2]);
    if([op isEqual:@"method"])prefix=[NSString stringWithFormat:@"%@.%@",sub(0),prefix];
  }
  return [NSString stringWithFormat:@"%@(%@)",prefix,[args componentsJoinedByString:@", "]];
}
inline NSMutableArray *cells(NSDictionary *state,int w,int h){
  NSMutableArray *result=[NSMutableArray array];
  std::set<std::pair<int,int>> seen;
  for(id item in tagged(state[@"grid"],@"map")){
    auto pair=array(item,2);auto pos=tagged(pair[0]);
    require(pos.count==2&&[pos[0] isKindOfClass:NSNumber.class]&&[pos[1] isKindOfClass:NSNumber.class]);
    int x=[pos[0] intValue],y=[pos[1] intValue];
    require(x>=0&&x<w&&y>=0&&y<h&&seen.emplace(x,y).second);
    NSString *code=source(pair[1]);
    if(code.length)[result addObject:[@{@"x":@(x),@"y":@(y),@"source":code} mutableCopy]];
  }
  return result;
}
}
