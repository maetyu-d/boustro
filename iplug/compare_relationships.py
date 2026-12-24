"""Compare long waits, replacements and captures to the reference trace."""
import json
from pathlib import Path
from fractions import Fraction
from tempfile import TemporaryDirectory
import subprocess

native = 'dist/boustro Native.app/Contents/MacOS/boustro'
original = 'dist/boustro.app/Contents/MacOS/boustro'
doc = json.loads(Path('examples/first-steps.json').read_text())
doc['grid'] = dict(width=6,height=2)
doc['sequences'] = [dict(id=name,x=0,y=i,width=6,height=1) for i,name in enumerate(('lead','answer'))]
doc['playheads'] = [dict(doc['playheads'][0],id=i,y=i,sequence=seq['id']) for i,seq in enumerate(doc['sequences'])]
doc['bindings'][0]['file'] = str(Path('examples',doc['bindings'][0]['file']).resolve())
cases = {
    'listen':[r'when(\lead,\onset,{note(triggerDegree+2,hold:triggerHold,amp:triggerAmp)})','wait(17)',r'follow(\off)','wait(18)'],
    'rhythm':[r'follow(\lead,transpose:7)','wait(18)',r'follow(\off)','wait(18)'],
    'pitch':[r'follow(\lead,rhythm:false,transpose:7)','note(0,step:2)','note(1,step:3)','note(2,step:5)','note(3,step:7)','note(4,step:1)'],
    'recall':['wait(17)','a=capture(lead,start:0,end:4)','play(a)','wait(18)'],
}
for key,options in {
    'pitch_swap':r'target:\pitch,amount:75,seed:17',
    'hold_pick':r'target:\hold,method:\replace,values:[1/4,1/2,1],seed:4',
    'column_swap':r'target:\columns,seed:3',
    'bundle_swap':r'target:\bundles,seed:5',
    'amp_pick':r'target:\parameter,param:\amp,method:\replace,min:1/10,max:3/10,step:1/10,seed:7',
}.items():
    cases[key]=['wait(4)','a=capture(lead,start:0,end:4)',f'play(a.randomise({options}))','wait(28)']
for key,expr in {
    'nested_weave':r'[a.sliceX(0,4),a.sliceX(4,8).mirror(axis:\x)].interleaveX(strip:1)',
    'nested_pool':r'a.randomise(target:\columns,strip:2,method:\replace,values:[a.sliceX(0,2),b.mirror(axis:\x)],seed:3)',
    'strip_swap':r'a.randomise(target:\columns,strip:3,seed:7)',
    'strip_replace':r'a.randomise(target:\columns,strip:2,method:\replace,values:[b],seed:3)',
    'bundle_replace':r'a.randomise(target:\bundles,method:\replace,values:[c],amount:50,seed:9)',
    'row_replace':r'a.repeat(y:2).randomise(target:\rows,method:\replace,values:[a],seed:7).sliceY(1,2)',
    'row_mix':r'a.repeat(y:2).mirror(axis:\y).randomise(target:\bundles,seed:13)',
    'instrument_pool':r'a.randomise(target:\instrument,method:\replace,values:[\glass],seed:9)',
}.items():
    cases[key]=['wait(4)','a=capture(lead,start:0,end:4)','b=a.sliceX(0,2)','c=a.sliceX(0,1)',f'play({expr})','wait(28)']
cases['weave']=['wait(4)','a=capture(lead,start:0,end:4,lanes:[0])','b=a.sliceX(width:3)','c=b.interleaveX(strip:1)','play(c)','wait(28)']
cases['woven_rows']=['wait(4)','a=capture(lead,start:0,end:4,column:1)','b=a.mirror(axis:\\x)','c=[a,b].interleaveY()','play(c.sliceY(1,2))','wait(28)']
cases['choose_strip']=['wait(4)','a=capture(lead,start:0,end:4)','b=a.sliceX(width:3)','play(b[1])','wait(28)']
cases['reverse']=cases['listen']
cases['gaps']=[r'playWhenSilent(0,{note(2,step:1/2)})']*6
cases['replace']=[r'when(0,\onset,{note(triggerDegree+2)})','wait(10)',r'when(0,\onset,{note(triggerDegree+4)})','wait(9)',r'follow(\off)','wait(20)']
cases['read']=[r'note(last(0,\degree)+density(0,beats:2)*2,step:1)', 'wait(2)',r'note(last(\lead,\degree)+1)','wait(1)','wait(1)','wait(2)']
cases['retune']=['wait(4)','a=capture(lead,start:0,end:4)',r'scale(\major)',r'play(a.sliceX(0,8).mirror(axis:\x).reharmonise(\I,amount:1/2).repeat(x:2))','wait(28)']
cases['boundary'] = ['wait(32)']
with TemporaryDirectory() as folder:
    for name,answer in cases.items():
        doc.pop('song', None)
        if name == 'boundary':
            doc['song'] = dict(
                beatsPerBar=4, scenes={'A':[0,1], 'B':[0,1]},
                entryCells={'A':{'1':r'when(\lead,\onset,{note(triggerDegree+2)})'},
                            'B':{'1':r'follow(\off)'}},
                timeline=[dict(scene='A',beats=8), dict(scene='B',beats=24)])
        doc['cells'] = [dict(x=x,y=y,source=s) for y,row in enumerate(([f'note({i},hold:1/2)' for i in range(6)],answer)) for x,s in enumerate(row)]
        doc['playheads'].sort(key=lambda h:h['id'],reverse=name=='reverse')
        path=Path(folder,name+'.json')
        path.write_text(json.dumps(doc))
        ref=subprocess.check_output([original,'trace',path,'--beats','32'],text=True)
        expected=sorted((v['lane'][0],*[float(Fraction(v.get(k,0))) for k in ('beat','degree','hold','semitones')],float(Fraction(dict(v['controls'])['amp']))) for v in map(json.loads,ref.splitlines()))
        for flags in ([],['--trace-stream']):
            raw=subprocess.check_output([native,'--check',*flags,'--trace-files',path],text=True)
            actual=sorted(tuple(map(float,line.split()[1:6]))+(float(dict(item.split('=') for item in line.split()[6:])['amp']),) for line in raw.splitlines() if line.startswith(name+' '))
            if not expected or len(actual)!=len(expected) or any(abs(a-b)>1e-7 for pair in zip(actual,expected) for a,b in zip(*pair)):
                print(name,len(actual),len(expected),next(((a,b) for a,b in zip(actual,expected) if a!=b),None))
                raise SystemExit(1)
            print(name,'rolling' if flags else 'finite',len(actual),'events matched')
