#pragma once
namespace songedit {
inline NSString *trim(NSString *s){
  return [s stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
}
inline double number(NSString *s){
  NSScanner *scan=[NSScanner scannerWithString:s];
  double n=0;
  return [scan scanDouble:&n]&&scan.isAtEnd&&std::isfinite(n)?n:-1;
}
inline double duration(id value){
  NSArray *terms=[[value description] componentsSeparatedByString:@"/"];
  double d=terms.count==2?number(terms[1]):1;
  return terms.count<=2&&d>0?number(terms[0])/d:-1;
}
inline NSArray *format(NSDictionary *song){
  NSMutableString *a=[NSMutableString string],*b=[NSMutableString string];
  for(NSString *name in [[song[@"scenes"] allKeys] sortedArrayUsingSelector:@selector(localizedStandardCompare:)])
    [a appendFormat:@"%@ = %@\n",name,[song[@"scenes"][name] componentsJoinedByString:@" "]];
  for(NSDictionary *block in song[@"timeline"]){
    [b appendFormat:@"%@ = %.17g",block[@"scene"],duration(block[@"beats"])/[song[@"beatsPerBar"] doubleValue]];
    if(block[@"overrides"]){
      NSData *data=[NSJSONSerialization dataWithJSONObject:block[@"overrides"] options:NSJSONWritingSortedKeys error:nil];
      [b appendFormat:@" | %@",[[NSString alloc]initWithData:data encoding:NSUTF8StringEncoding]];
    }
    [b appendString:@"\n"];
  }
  return @[a,b];
}
inline NSMutableDictionary *parse(NSString *meter, NSString *a, NSString *b, NSDictionary *project, NSString **error){
  *error=nil;
  if(!trim(a).length&&!trim(b).length)return nil;
  double m=number(meter);
  if(m<1||m>INT_MAX||floor(m)!=m){*error=@"Enter a positive whole number of beats per bar.";return nil;}
  NSMutableDictionary *scenes=[NSMutableDictionary dictionary],*entries=[NSMutableDictionary dictionary];
  NSMutableArray *timeline=[NSMutableArray array];
  NSArray *ids=[project[@"playheads"] valueForKey:@"id"];
  double total=0;
  for(int stage=0;stage<2;stage++){
    int line=0;
    for(NSString *raw in [(stage?b:a) componentsSeparatedByString:@"\n"]){
      line++;
      if(!trim(raw).length)continue;
      *error=[NSString stringWithFormat:@"%@ line %d needs a scene name followed by = and a value.",stage?@"Timeline":@"Scenes",line];
      NSRange eq=[raw rangeOfString:@"="];
      if(eq.location==NSNotFound)return nil;
      NSString *name=trim([raw substringToIndex:eq.location]),*v=trim([raw substringFromIndex:NSMaxRange(eq)]);
      if(!name.length)return nil;
      if(!stage){
        *error=[NSString stringWithFormat:@"Check scene %@ for a duplicate name, repeated or unknown playhead.",name];
        if(scenes[name])return nil;
        NSMutableArray *parts=[NSMutableArray array];
        for(NSString *s in [v componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceCharacterSet]){
          if(!s.length)continue;
          NSNumber *pid=@(s.integerValue);
          if(![pid.stringValue isEqual:s]||![ids containsObject:pid]||[parts containsObject:pid])return nil;
          [parts addObject:pid];
        }
        scenes[name]=parts;
        id old=project[@"song"][@"entryCells"][name];
        if(old)entries[name]=old;
      }else{
        *error=[NSString stringWithFormat:@"Timeline line %d needs a known scene and positive bar count. Maximum song length is 2048 beats.",line];
        NSRange pipe=[v rangeOfString:@"|"];
        double beats=m*duration(pipe.location==NSNotFound?v:[v substringToIndex:pipe.location]);
        total+=beats;
        if(!scenes[name]||!(beats>0)||total>2048)return nil;
        NSMutableDictionary *block=[@{@"scene":name,@"beats":@(beats)} mutableCopy];
        if(pipe.location!=NSNotFound){
          *error=[NSString stringWithFormat:@"Check override JSON and playhead IDs on timeline line %d.",line];
          NSData *data=[[v substringFromIndex:NSMaxRange(pipe)] dataUsingEncoding:NSUTF8StringEncoding];
          id cells=[NSJSONSerialization JSONObjectWithData:data options:NSJSONReadingMutableContainers error:nil];
          if(![cells isKindOfClass:NSDictionary.class])return nil;
          for(NSString *key in cells){
            NSDictionary *cell=cells[key];
            if(![[ids valueForKey:@"stringValue"] containsObject:key]||![cell isKindOfClass:NSDictionary.class]||cell.count!=2||
               ![cell[@"source"] isKindOfClass:NSString.class]||!cell[@"enabled"]||
               CFGetTypeID((__bridge CFTypeRef)cell[@"enabled"])!=CFBooleanGetTypeID())return nil;
          }
          block[@"overrides"]=cells;
        }
        [timeline addObject:block];
      }
    }
  }
  if(!timeline.count){*error=@"Add a timeline section or clear both lists.";return nil;}
  *error=nil;
  return [@{@"beatsPerBar":@((int)m),@"scenes":scenes,@"timeline":timeline,@"entryCells":entries} mutableCopy];
}
}
