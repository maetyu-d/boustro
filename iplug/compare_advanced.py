"""Compare structural edits, seeded pattern cycles and tonal transformations."""
import json
import math

from fractions import Fraction
from pathlib import Path
import subprocess
import tempfile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from boustro.core import mapped_pitch

native = sys.argv[1] if len(sys.argv)>1 else 'dist/boustro Native.app/Contents/MacOS/boustro'
original = 'dist/boustro.app/Contents/MacOS/boustro'
cases = {
    'recap_remote':['wait(2)','p=capture(melody,1,2)','play(p.sliceY(2,3))','play(p.sliceY(3,4))','stop()'],
    'recap_remote_rev':['wait(2)','p=capture(melody,1,2)','play(p.sliceY(2,3))','play(p.sliceY(3,4))','stop()'],
    'recap_remote_late':['wait(17)','p=capture(melody,1,2)','play(p.sliceY(2,3))','play(p.sliceY(3,4))','stop()'],
    'recap_row':['note(1)','p=capture(melody,0,1)','play(p)','q=capture(melody,1,2)','play(q.sliceY(1,2))','stop()'],
    'recap_select':['note(1)','p=capture(melody,0,1)','play(p)','q=capture(melody,1,2,lanes:[0])','play(q)','note(3)','stop()'],
    'recap_rows':['note(1)','p=capture(melody,0,1)','play(p.repeat(y:2))','q=capture(melody,1,2)','play(q.sliceY(2,3))','stop()'],
    'recap_late':['note(1)','p=capture(melody,0,1)','wait(14)','play(p.repeat(y:2))','q=capture(melody,15,16)','play(q.sliceY(1,2))','stop()'],
    'recap_split':[r'splitFlow([\right,\left],beats:3,from:world.cell(0,1))','p=capture(melody,0,3)','play(p)','stop()'],
    'recap_split_merge':[r'splitFlow([\right,\left],beats:3,from:world.cell(0,1),collision:\merge)','p=capture(melody,0,3)','play(p)','stop()'],
    'switch_lanes_fraction':['wait(3/10)','note(1,step:7/10)','p=capture(melody,0,1,lanes:[1,0])','play(p.repeat(x:2))','stop()'],
    'switch_lanes_chord':['note([2,4,6])','note(2)','p=capture(melody,0,2,lanes:[1,0])','play(p)','stop()'],
    'switch_lanes_late':['note(1)','note(2)','wait(15)','p=capture(melody,0,2,lanes:[1,0])','play(p)','stop()'],
    'switch_lanes_single':['note(1)','note(2)','v=[1]','p=capture(melody,0,2,lanes:v)','play(p)','stop()'],
    'switch_lanes_default':['note(1)','note(2)','p=capture(melody,0,2)','play(p)','stop()'],
    'switch_lanes_reverse':['note(1)','note(2)','p=capture(melody,0,2,lanes:[1,0])','play(p)','stop()'],
    'switch_lanes_variable':['note(1)','note(2)','v=[1,0]','p=capture(melody,0,2,lanes:v)','play(p)','stop()'],
    'switch_lanes_pattern':['note(1)','note(2)','v=pattern([[1,0],[0,1]])','p=capture(melody,0,2,lanes:v.next())','play(p)','play(capture(melody,0,2,lanes:v.next()))','stop()'],
    'switch_lanes_interleave':['note(1)','note(2)','p=capture(melody,0,2,lanes:[1,0])','q=p.sliceY(height:1)','play(q.interleaveY(strip:1))','stop()'],
    'switch_lanes_repeat':['note(1)','note(2)','p=capture(melody,0,2,lanes:[1,0])','v=pattern([2,1,3])','play(p.repeat(y:v.next(),x:v.next()))','note(v.next())','stop()'],
    'switch_lanes_follow':['note(1,amp:0.3)','note(2,amp:0.2)','p=capture(melody,0,2,lanes:[1,0])',r'play(p.follow([3,4],from:\amp,to:\amp))','stop()'],
    'switch_answer_reharm_label':['note(1)',r'note(3,instrument:\alt)','p=capture(melody,0,2)',r'scale(\major)',r'c=\vi7','play(p.reharmonise(c,amount:0.8))','stop()'],
    'switch_answer_reharm_order':['note(1)',r'note(3,instrument:\alt)','p=capture(melody,0,2)',r'scale(\dorian,root:D3)',r'play(p.reharmonise(amount:1/2,chord:\V7))','stop()'],
    'switch_answer_reharm_pattern':['note(1)','p=capture(melody,0,1)',r'scale(\major)',r'v=pattern([1/2,\V7,3])','play(p.reharmonise(amount:v.next(),chord:v.next()))','note(v.next())','stop()'],
    'switch_answer_reharm_fn':['note(1)','p=capture(melody,0,1)',r'scale(\major)',r'answer(p,\V7)','stop()','def answer(q,c){play(q.reharmonise(c))}'],
    'switch_answer_reharm_shared':['note(1)','p=capture(melody,0,1)',r'harmony(\band,60,\major)',r'followHarmony(\band)',r'q=p.reharmonise(\V7)','play(q)','stop()'],
    'switch_answer_reharm_change':['note(1)','p=capture(melody,0,1)',r'harmony(\band,60,\major)',r'followHarmony(\band)',r'harmony(\band,57,\minor)',r'q=p.reharmonise(\I)','play(q)','stop()'],
    'switch_answer_reharm_attract':[r'harmony(\band,60,\major)',r'followHarmony(\band)',r'm=attract(62,\I)',r'followHarmony(\off)','note(m-60)','stop()'],
    'switch_answer_slice_inline':['note(1)',r'note(3,instrument:\alt)','p=capture(melody,0,2)',r'play(p.randomise(target:\columns,method:\replace,values:p.sliceX(width:4),strip:4,seed:7))','stop()'],
    'switch_answer_slice_named':['note(1)',r'note(3,instrument:\alt)','p=capture(melody,0,2)','v=p.sliceX(width:4)',r'play(p.randomise(target:\columns,method:\replace,values:v,strip:4,seed:7))','stop()'],
    'switch_answer_slice_function':['note(1)','note(3)','p=capture(melody,0,2)','mix(p,p.sliceX(width:4))','stop()',r'def mix(q,v){play(q.randomise(target:\columns,method:\replace,values:v,strip:4,seed:7))}'],
    'switch_answer_slice_pattern':['note(1)','note(3)','p=capture(melody,0,2)','v=pattern([[3,4],[5,6]])',r'play(p.randomise(target:\pitch,method:\replace,values:v.next(),seed:7))','note(v.next())','stop()'],
    'switch_answer_pool_pitch':['note(1)',r'note(3,instrument:\alt)','p=capture(melody,0,2)','v=[2,4,5]',r'play(p.randomise(target:\pitch,method:\replace,values:v,seed:7))','stop()'],
    'switch_answer_pool_voice':['transpose(7,{note(1)})','note(3)','p=capture(melody,0,2)',r'v=[\alt,\glass]',r'play(p.randomise(target:\instrument,method:\replace,values:v,seed:7))','stop()'],
    'switch_answer_pool_default':['note(1)',r'note(3,instrument:\alt)','p=capture(melody,0,2)',r'play(p.randomise(target:\parameter,param:\amp,method:\replace,values:[0.3],seed:7))','stop()'],
    'switch_answer_pool_rebind':['note(1)','note(3)','p=capture(melody,0,2)',r'play(p.randomise(target:\instrument,method:\replace,values:[\alt],seed:7))','stop()'],
    'switch_answer_pool_follow':['note(1)','note(3)','p=capture(melody,0,2)',r'play(p.follow([1,2]).randomise(target:\parameter,param:\cutoff,method:\replace,values:[1100],seed:7))','stop()'],
    'switch_answer_late':['note(3,hits:2,step:1,amp:[0.3,0.6])','a=capture(melody,0,1)',r'use(\alt)',r'b=a.follow([1,2],to:\amp,from:\amp)',r'use(\glass)','wait(17)','play(b)','stop()'],
    'switch_answer_controls':['note(3,amp:0.4)','a=capture(melody,0,1)','set(amp:0.3,params:(cutoff:910))',r'k=\amp',r'play(a.follow([2],from:k,to:k))','stop()'],
    'switch_answer_pattern':['note(3,hits:2,step:1)','a=capture(melody,0,1)','p=pattern([[1,4],[3,6]])','play(a.follow(p.next()))','play(a.follow(p.next()))','stop()'],
    'switch_answer_silent':['rest(1)','a=capture(melody,0,1)','play(a.sustain(2))','note(1)','stop()'],
    'switch_answer_group':['note([1,2],step:1,hits:3)','a=capture(melody,0,1)','play(a.follow([3,4,5],hold:1/8))','stop()'],
    'switch_answer_plain':['note(1,hits:3,step:1)','a=capture(melody,0,1)','play(a.follow([3,4]))','stop()'],
    'switch_answer_hold':['note(1,hits:3,step:1)','a=capture(melody,0,1)','d=[2,4]','play(a.follow(hold:1/3,degrees:d))','stop()'],
    'switch_answer_map':['note(1,hits:2,amp:[0.4,0.6],step:1)','a=capture(melody,0,1)',r'play(a.follow([3],from:\amp,to:\amp))','stop()'],
    'switch_answer_sustain':['transpose(7,{note(1,hold:2)})','a=capture(melody,0,1)',r'use(\alt)','set(amp:0.3)','play(a.sustain(degree:5))','stop()'],
    'switch_answer_voice':['note(1,hits:2,step:1)','a=capture(melody,0,1)',r'use(\alt)','set(amp:0.3,hold:1/2)','b=a.follow([0,1])',r'use(\glass)','play(b)','stop()'],
    'switch_answer_function':['note(1,hits:2,step:1)','a=capture(melody,0,1)','answer(a,[3,4])','stop()','def answer(p,v){play(p.follow(v))}'],
    'switch_answer_nested':['note(1,hits:3,step:1)','a=capture(melody,0,1)',r'play(a.follow([3,4],hold:1/2).mirror(axis:\x).sustain(2))','stop()'],
    'switch_held_released':['note(1,amp:[0.2,0.4],hold:1/2,hits:2,step:1)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_overlap':['note(1,amp:0.5,hold:3)','note(2,amp:0.3,hold:1/2)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_restart':[r'ramp(\amp,from:0.1,to:0.5,beats:1/4)','note(1,amp:[0.2,0.4],hold:2,hits:2,step:1)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_filter':['note(1,cutoff:[800,1400],hold:3/4,hits:2,step:1)',r'ramp(\cutoff,to:2400,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_mask':['note(1,amp:0.5,hold:3)','mask([0],{note(2,amp:0.3,hold:2)})',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_capture':['note([1,4],amp:0.4,hold:3/2)','a=capture(melody,0,1)','play(a)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_strokes':['note(1,amp:[0.2,0.4],hold:3/4,hits:2,step:1)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_chord':['note([1,4],amp:[0.3,0.6],hold:2,hits:2,step:1)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_alt':[r'note(1,instrument:\alt,amp:0.6,hold:3/2)','a=capture(melody,0,1)','play(a)',r'use(\alt)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_held_late':['wait(15)','note(1,amp:[0.2,0.4],hold:3/4,hits:2,step:1)',r'ramp(\amp,to:0.8,beats:2)','note(2)','note(3)','stop()'],
    'switch_poly_boundary':[r'note([1,4],instrument:\alt,hits:4,step:1,hold:1/3)','a=capture(melody,0,1)','wait(29/2)',r'groove(\g,offsets:[0,0.02,-0.01,0.03],division:1/4)',r'useGroove(\g)','play(a)','note(2)','stop()'],
    'switch_poly_regroove':[r'groove(\g,swing:0.6)',r'useGroove(\g)',r'note([1,4],instrument:\alt,hits:4,step:1,hold:1/3)','a=capture(melody,0,1)','play(a)','note(2)','stop()'],
    'switch_replay_section_fraction':['note([1,4],hits:4,step:1)','a=capture(melody,0,1)','wait(3)','play(a.repeat(x:3))','note(2)','stop()'],
    'switch_replay_section_emit':['note(1,step:1)','a=capture(melody,0,1)','wait(3)','emit(4)','play(a)','stop()'],
    'switch_replay_section_note_mask':['note(1,step:1)','a=capture(melody,0,1)','wait(3)','mask([0],{note(2,hits:3,step:1)})','play(a.repeat(x:3))','note(2)','stop()'],
    'switch_replay_section_mask':['note(1,step:1)','a=capture(melody,0,1)','wait(3)','mask([0],{play(a)})','play(a.repeat(x:3))','note(2)','stop()'],
    'timed_evolve_grid':['evolve(light:[0,4],over:2)','note(light)','note(light)','note(light)','note(light)','stop()'],
    'timed_evolve_roll':['wait(1)','evolve(light:[1,7],over:18)','note(light)','wait(8)','note(light)','wait(9)','note(light)','stop()'],
    'timed_evolve_pattern':['p=pattern([[1,5],[5,1]])','evolve(light:p.next(),shade:p.next(),over:2)','note([light,shade])','note([light,shade])','note([light,shade])','stop()'],
    'timed_evolve_pair':['v=[1,5]','evolve(light:v,over:2,shade:[5,1])','note([light,shade])','note([light,shade])','note([light,shade])','stop()'],
    'timed_evolve_replace':['evolve(light:[0,4],over:4)','note(light)','evolve(light:[light,5],over:2)','note(light)','note(light)','note(light)','stop()'],
    'evolanes_fraction':['wait(1)','note(1,amp:light/10)','wait(8)','note(2,amp:light/10)','stop()'],
    'evolanes_reset':[r'mod(\light,triangle(4))','note(1,amp:light)','note(1,amp:light)','note(1,amp:light)','note(1,amp:light)','stop()'],
    'evolanes_same':['note(light)','note(light)','note(light)','stop()'],
    'evolanes_reverse':['wait(1)','note(light)','note(light)','stop()'],
    'evolanes_roll':['wait(1)','note(light)','wait(9)','note(light)','wait(10)','note(light)','stop()'],
    'evolanes_local':['light=3','note(light)','note(light)','stop()'],
    'evolanes_section':['note(light)','note(light)','note(light)','note(light)','stop()'],
    'evolanes_entry':['note(light)','note(light)','note(light)','note(light)','stop()'],
    'clocktail_nested':[r'resetCounter(\flowStep,every:2)',r'flow(world.cell(0,1),\right,6)','note(1)','stop()'],
    'clocktail_parent':[r'flow(world.cell(0,1),\right,6)','note(1)','stop()'],
    'clocktail_mix':['n=7',r'resetCounter(\n,every:2,chance:1/3)',r'resetCounter(\flowStep,every:1,chance:1/2)',r'flow(world.cell(0,1),\right,5)','note(n)','note(rand(7))','stop()'],
    'clocktail_step':[r'resetCounter(\flowStep,every:1,chance:1/3)',r'flow(world.cell(0,1),\right,5)','note(rand(7))','note(rand(7))','stop()'],
    'clocktail_progress':[r'resetCounter(\flowProgress,every:1/2,chance:2/5)',r'flow(world.cell(0,1),\right,5)','note(rand(7))','note(rand(7))','stop()'],
    'clocktail_stop':[r'resetCounter(\flowProgress,every:1,chance:1/3)',r'flow(world.cell(0,1),\right,5)','note(rand(7))','note(rand(7))','stop()'],
    'clocktail_curve':[r'resetCounter(\flowStep,every:1,chance:1/3)',r'flow(world.cell(0,1),\right,5,curve:[3,2,1])','note(rand(7))','note(rand(7))','stop()'],
    'clocktail_entry':[r'resetCounter(\flowStep,every:1,chance:1/3)','note(1)','note(rand(7))','note(rand(7))','stop()'],
    'entryarg_cell':['note(1)','note(2)','stop()'],
    'entryarg_pattern':['p=pattern([2,4,1])','note(1)','note(2)','stop()'],
    'entryarg_reverse':['p=pattern([1,2,4])','note(1)','note(2)','stop()'],
    'clockarg_pos':['n=1',r'rampCounter(\n,5,4,true)','wait(3)','note(n)','wait(5)','note(n)','stop()'],
    'clockarg_key':['n=7',r'k=\n','resetCounter(k,every:2)','wait(17)','note(n)','stop()'],
    'clockarg_order':['n=0',r'rampCounter(beats:4,to:4,counter:\n)','wait(2)','note(n)','stop()'],
    'clockarg_cancel':['n=7',r'k=\n','resetCounter(k,2,1)','wait(1)','cancelReset(k)','wait(8)','note(n)','stop()'],
    'clockarg_pattern':['n=1',r'p=pattern([4,\n,5,2])','rampCounter(beats:p.next(),counter:p.next(),to:p.next())','wait(2)','note(n)','note(p.next())','stop()'],
    'clockarg_rare':['n=5',r'resetCounter(\n,every:1,chance:1/8191)','wait(17)','note(n)','note(rand(7))','note(rand(7))','stop()'],
    'clockarg_clock':['n=5',r'resetCounter(\sectionBeat,every:1,chance:1/3)','wait(17)','note(n)','note(rand(7))','note(rand(7))','stop()'],
    'randsec_ramp':['note(light)','note(light)','note(rand(7))','note(rand(7))','stop()'],
    'randsec_parent':['note(light)','note(light)','note(rand(7))','note(rand(7))','stop()'],
    'randsec_density':['note(1,hits:3,step:1)','note(2,hits:3,step:1)','note(rand(7))','note(rand(7))','stop()'],
    'randsec_chord':['note([rand(7),rand(7)],hits:3,step:1)','note([rand(7),rand(7)],hits:3,step:1)','note(rand(7))','note(rand(7))','stop()'],
    'redirect_parent_fixed':[r'p=\A','note(1,hits:6,step:6)','stop()'],
    'redirect_parent_var':[r'p=\A','note(1,hits:6,step:6)','stop()'],
    'redirect_parent_pattern':[r'p=pattern([\A,\C])','note(1,hits:6,step:6)','stop()'],
    'redirect_parent_keep':[r'p=\C','note(1,hits:6,step:6)','stop()'],
    'inherit_positional':['note(light,step:1)','note(light,step:1)','note(light,step:1)','note(light,step:1)','stop()'],
    'inherit_chain':['note(light,step:1)','note(light,step:1)','note(light,step:1)','note(light,step:1)','stop()'],
    'inherit_over':['note(light,step:1)','note(light,step:1)','note(light,step:1)','note(light,step:1)','stop()'],
    'inherit_space':['note(light,step:1)','note(light,step:1)','note(light,step:1)','note(light,step:1)','stop()'],
    'switch_replay_flow':['note([1,4],hits:2,step:1)','a=capture(melody,0,1)',r'flow(world.cell(5,0),\right,2,transpose:7)','note(2)','stop()','transpose(5,{play(a)})','stop()'],
    'switch_replay_section':['note([1,4],hits:2,step:1)','a=capture(melody,0,1)','wait(3)','transpose(5,{play(a)})','note(2)','stop()'],
    'switch_replay_section_mixed':[r'note(1,instrument:\alt,step:1/4)','note(4,step:3/4)','a=capture(melody,0,1)','wait(3)','play(a.repeat(x:2))','note(2)','stop()'],
    'switch_replay_section_flow':['note(1,hits:3,step:1)','a=capture(melody,0,1)','wait(3)',r'flow(world.cell(6,0),\right,2,transpose:7,curve:[1,2,3])','note(2)','stop()','play(a)','stop()'],
    'switch_poly_flow':[r'note([1,4],instrument:\alt,hits:4,step:1,hold:1/3)','a=capture(melody,0,1)',r'groove(\g,swing:0.6)',r'useGroove(\g)',r'flow(world.cell(7,0),\right,2,curve:[1,2,4])','note(2)','stop()','play(a)','stop()'],
    'switch_poly_play':[r'note([1,4],instrument:\alt,hits:4,step:1,hold:1/3)','a=capture(melody,0,1)',r'groove(\g,swing:0.6)',r'useGroove(\g)','play(a)','note(2)','stop()'],
    'switch_poly_mirror':[r'note([1,4],instrument:\alt,hits:4,step:1,hold:1/3)','a=capture(melody,0,1)',r'play(a.mirror(axis:\x))','note(2)','stop()'],
    'switch_poly_layer':[r'note([1,4],instrument:\alt,hits:4,step:1,hold:1/3)','a=capture(melody,0,1)',r'groove(\g,swing:0.6)',r'useGroove(\g)','transpose(5,{play(a)})','note(2)','stop()'],
    'switch_poly_voice':[r'v=pattern([\alt,\glass])','note([1,3,5],instrument:v.next(),hits:3,step:1,amp:[0.5,0.2,0.3])','note(2,instrument:v.next())','stop()'],
    'switch_poly_chord':[r'scale(\minor)',r'chord(1,instrument:\alt,hits:3,step:1,amp:[0.5,0.2,0.3])','note(2)','stop()'],
    'switch_poly_late':['wait(15)',r'note([1,3,5],instrument:\alt,hits:5,step:3,amp:[0.5,0.2,0.3,0.6,0.1])','note(2)','stop()'],
    'switch_poly_capture':[r'note([1,3,5],instrument:\alt,hits:3,step:1,amp:[0.5,0.2,0.3])','a=capture(melody,0,1)','play(a)','stop()'],
    'switch_poly_groove':[r'groove(\g,swing:0.6)',r'useGroove(\g)',r'note([1,4],instrument:\alt,hits:4,step:1,hold:1/3)','note(3)','stop()'],
    'switch_write_fraction':['wait(1/10)','wait(1/5)','note(1)','stop()'],
    'switch_write_fraction_first':['wait(3/10)','note(1)','stop()'],
    'switch_write_fraction_before':['wait(1/10)','wait(1/5)','note(1)','stop()'],
    'switch_write_fraction_after_first':['wait(3/10)','note(1)','stop()'],
    'switch_write_multi_relay':['wait(13)','note(1)','note(2)','stop()'],
    'switch_write_multi_shift':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_multi_reset':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_multi_copy':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_multi_voice':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_note':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_same':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_same_first':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_same_rev':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_shift':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_place':['wait(1)','note(1)','note(2)','stop()'],
    'switch_write_late':['wait(17)','note(1)','note(2)','stop()'],
    'shared_clock_fraction_harmony':[r'followHarmony(\song)','wait(1/10)','wait(1/5)','chord(0)','chord(0)','stop()'],
    'shared_clock_fraction_groove':['wait(1/10)','wait(1/5)',r'useGroove(\g)','note(1,hits:4,step:1)','note(2,hits:4,step:1)','stop()'],
    'shared_clock_pull':['note(1)','p=capture(melody,0,1)',r'followHarmony(\song)','wait(2)',r'q=p.reharmonise(\I)','play(q)','stop()'],
    'shared_clock_pull_first':['note(1)','p=capture(melody,0,1)',r'followHarmony(\song)','wait(1)',r'q=p.reharmonise(\I)','play(q)','stop()'],
    'shared_clock_pull_same':['note(1)','p=capture(melody,0,1)',r'followHarmony(\song)','wait(1)',r'q=p.reharmonise(\I)','play(q)','stop()'],
    'shared_clock_pull_late':['note(1)','p=capture(melody,0,1)',r'followHarmony(\song)','wait(16)',r'q=p.reharmonise(\I)','play(q)','stop()'],
    'shared_clock_expr':[r'followHarmony(\song)','wait(3)',r'm=attract(62,\I)',r'followHarmony(\off)','note(m-60)','stop()'],
    'shared_clock_entry_harmony':[r'followHarmony(\song)','chord(0)','chord(0)','chord(0)','stop()'],
    'shared_clock_entry_harmony_rev':[r'followHarmony(\song)','chord(0)','chord(0)','chord(0)','stop()'],
    'shared_clock_entry_wave':['note(1,amp:l)','note(2,amp:l)','note(3,amp:l)','stop()'],
    'shared_clock_entry_groove':[r'useGroove(\g)','note(1,hits:4,step:1)','note(2,hits:4,step:1)','note(3,hits:4,step:1)','stop()'],
    'shared_clock_entry_groove_off':[r'useGroove(\g)','note(1,hits:4,step:1)','note(2,hits:4,step:1)','note(3,hits:4,step:1)','stop()'],
    'shared_clock_harmony_first':[r'followHarmony(\song)','wait(1)','chord(0)','chord(0)','chord(0)','stop()'],
    'shared_clock_groove_first':['wait(1)',r'useGroove(\g)','note(1,hits:4,step:1)','note(2,hits:4,step:1)','note(3,hits:4,step:1)','stop()'],
    'shared_clock_harmony':[r'followHarmony(\song)','wait(1)','chord(0)','chord(0)','chord(0)','stop()'],
    'shared_clock_harmony_rev':[r'followHarmony(\song)','wait(1)','chord(0)','chord(0)','chord(0)','stop()'],
    'shared_clock_groove':['wait(1)',r'useGroove(\g)','note(1,hits:4,step:1)','note(2,hits:4,step:1)','note(3,hits:4,step:1)','stop()'],
    'shared_clock_groove_rev':['wait(1)',r'useGroove(\g)','note(1,hits:4,step:1)','note(2,hits:4,step:1)','note(3,hits:4,step:1)','stop()'],
    'shared_clock_late':['wait(17)',r'followHarmony(\song)','chord(0)','stop()'],
    'wave_arg_shared':['wait(1)','note(1,amp:l,step:2)','note(2,amp:l)','stop()'],
    'wave_arg_swap':['wait(1)','note(1,amp:l,step:2)','note(2,amp:l)','stop()'],
    'wave_arg_controls':['wait(1)',r'modulate(\amp,\l,0,1)','note(1,step:2)','note(2)','stop()'],
    'wave_arg_phase':['shape=triangle(4)','wait(1)',r'mod(\l,shape)','note(1,amp:l)','note(2,amp:l)','stop()'],
    'wave_arg_fn':[r'install(\l,sine(4))','wait(1)','note(2,amp:l)','stop()','def install(k,w){mod(k,w)}'],
    'wave_arg_shadow':[r'mod(\l,triangle(4))','l=0.3','note(2,amp:l)','note(3,amp:l)','stop()'],
    'wave_arg_window':['w=sine(4)','wait(17)',r'mod(\l,w)','note(1,amp:l)','stop()'],
    'wave_arg_order':[r'p=pattern([4,\l,5])','mod(wave:triangle(p.next()),name:p.next())','wait(1)','note(p.next(),amp:l)','stop()'],
    'wave_arg_seed':[r'mod(\l,smoothRandom(seed:7,period:4))','note(1,amp:l)','note(2,amp:l)','stop()'],
    'grid_fn_inline':['a=region(2,0,2,1).duplicate()','place(a,into:region(4,0,2,1))','note(4)','note(2)','','','stop()'],
    'transform_arg_collision':['riff=[3,5]','a=riff[0]','b=riff','note(a)','note(b[1])','stop()'],
    'transform_arg_branch':[r'p=pattern([\right,4])','branch(no:p.next(),yes:p.next(),condition:1==1)','note(p.next())','stop()'],
    'transform_arg_function':[r'chooseWay(false,\left,\right)','note(4)','stop()','def chooseWay(flag,a,b){branch(flag,a,b)}'],
    'transform_arg_turn':[r'p=pattern([\right,3])','turn(direction:p.next())','note(p.next())','stop()'],
    'transform_arg_index':[r'd=[\left,\right]','p=pattern([1,4])','branch(false,d[p.next()],d[p.next()])','note(p.next())','stop()'],
    'transform_arg_axis':[r'flip(\x)','note(0)','note(0)','note(0)','note(0)','stop()','def flip(a){place(riff.mirror(axis:a),into:region(1,0,4,1))}'],
    'transform_arg_slice':['p=pattern([3,1,5])','place(riff.sliceX(end:p.next(),start:p.next()),into:region(2,0,2,1))','','','note(p.next())','stop()'],
    'transform_arg_clear':['install(true)','note(5)','note(6)','note(7)','stop()','def install(c){place(riff.sliceX(0,1),into:region(1,0,2,1),clear:c)}'],
    'transform_arg_grid_rng':[r'p=pattern([\columns,\shuffle,3,5])','place(riff.randomise(p.next(),p.next(),seed:p.next()),into:region(2,0,4,1))','','','','','note(p.next())','stop()'],
    'transform_arg_phrase':[r'p=pattern([\x,8,0,5])','note(1)','note(2)','a=capture(melody,0,2)','play(a.mirror(p.next()).sliceX(end:p.next(),start:p.next()))','note(p.next())','stop()'],
    'transform_arg_phrase_rng':[r'p=pattern([\columns,\shuffle,3,5])','note(1)','note(2)','a=capture(melody,0,2)','play(a.randomise(p.next(),p.next(),seed:p.next()))','note(p.next())','stop()'],
    'grid_fn_snapshot':['src=world.region(0,1,2,1)','saved=src.duplicate()','world.cell(0,1).replace({note(7)})','place(saved,into:region(4,0,2,1))','','','stop()'],
    'grid_fn_late':['src=world.region(0,1,2,1)','wait(17)','world.cell(0,1).replace({note(7)})','place(src,into:region(4,0,2,1))','','','stop()'],
    'grid_fn_shift_restore':['world.cell(0,1).transpose(5)','saved=riff.sliceX(0,1)','world.cell(0,1).transpose(2)','place(saved,into:region(4,0,1,1))','','stop()'],
    'grid_fn_pass':[r'install(riff,region(1,0,4,1))','','','','','stop()',r'def install(src,dst){place(src.mirror(axis:\x),into:dst)}'],
    'grid_fn_patch':[r'install(riff.mirror(axis:\x),region(1,0,4,1))','','','','','stop()',r'def install(src,dst){place(src,into:dst)}'],
    'grid_fn_parts':['install(riff.sliceX(width:2))','','','','','stop()','def install(parts){place(parts.interleaveX(strip:1),into:region(1,0,4,1))}'],
    'grid_fn_live':['r=world.region(0,1,2,1)','world.cell(0,1).replace({note(7)})','place(r,into:region(3,0,2,1))','','','stop()'],
    'grid_fn_named':['dst=region(height:1,width:2,y:0,x:2)','place(into:dst,patch:riff.sliceX(0,2))','','','stop()'],
    'grid_fn_shift':['world.cell(0,1).transpose(5)','cell(3,0).transpose(7)','place(riff.sliceX(0,1),into:region(3,0,1,1))','','stop()'],
    'switch_material_inline':[r'note(3,instrument:\alt)','perform(capture(melody,0,1))','stop()','def perform(p){play(p)}'],
    'switch_material_direct':['note(2)','note(3)',r'play(capture(melody,0,2).mirror(axis:\x))','stop()'],
    'switch_material_late':['note(2)','a=capture(melody,0,1)','wait(17)','perform(a)','stop()','def perform(p){play(p)}'],
    'switch_material_index':['note(2)','note(4)','s=capture(melody,0,2).sliceX(width:4)','perform(s[1])','stop()','def perform(p){play(p)}'],
    'switch_material_pass':[r'note(1,instrument:\alt,amp:0.45)','note(3)','a=capture(melody,0,2)','perform(a)','stop()','def perform(p){play(p)}'],
    'switch_material_nested':[r'note(2,instrument:\alt)','a=capture(melody,0,1)','echoPart(a,5)','stop()','def echoPart(p,n){transpose(n,{answer(p)})}','def answer(q){play(phrase:q)}'],
    'switch_material_array':['note(1)','note(2)','a=capture(melody,0,2)','perform(a.sliceX(width:4))','stop()','def perform(parts){play(parts[1])}'],
    'switch_material_transform':['note(1)','note(2)','a=capture(melody,0,2)',r'perform(a.mirror(axis:\x))','stop()','def perform(p){play(p.repeat(x:2))}'],
    'switch_material_swap':['note(1)','note(2)','a=capture(melody,0,1)','b=capture(melody,1,2)','duet(b,a)','play(a)','stop()','def duet(a,b){play([a,b].interleaveX(strip:1))}'],
    'switch_material_groove':['note(1,step:5/16)','note(2,step:11/16)','a=capture(melody,0,1)','borrow(a)',r'useGroove(\g)','note(3,hits:4,step:1)','stop()',r'def borrow(p){groove(\g,phrase:p)}'],
    'feel_replay':['note(1,step:5/16,amp:0.2)','note(2,step:11/16)','a=capture(melody,start:0,end:1)','play(a)','stop()'],
    'feel_cross':['wait(15)','note(1,step:5/16)','note(2,step:11/16)','a=capture(melody,start:15,end:16)',r'groove(\g,phrase:a)',r'useGroove(\g)','note(3,hits:4,step:1)','stop()'],
    'feel_window':[r'groove(\g,offsets:[0,1/16])',r'useGroove(\g)','wait(17)','note(2,hits:4,step:1)','stop()'],
    'feel_offsets':[r'groove(\g,offsets:[0,1/16,-1/32,0])',r'useGroove(\g)','note(1,hits:8,step:1,hold:1/8)','note(2)','stop()'],
    'feel_named':[r'groove(division:1/2,name:\g,swing:2/3)',r'useGroove(amount:1/2,name:\g)','note(1,hits:4,step:1)','stop()'],
    'feel_draw':[r'p=pattern([\g,[0,1/16],\g,1/2,4])','groove(p.next(),offsets:p.next())','useGroove(p.next(),p.next())','note(p.next(),hits:4,step:1)','stop()'],
    'feel_change':[r'groove(\g,swing:2/3)',r'useGroove(\g)','note(1,hits:4,step:1)',r'groove(\g,swing:1/3)','note(2,hits:4,step:1)','stop()'],
    'feel_phrase':['note(1,step:5/16)','note(2,step:11/16)','a=capture(melody,start:0,end:1)',r'groove(\g,phrase:a)',r'useGroove(\g)','note(3,hits:4,step:1)','stop()'],
    'processor_arg_fn':[r'patchVoice(\classic,\melody,\reverse)','note(2)','stop()','def patchVoice(m,src,layout){vocode(m,source:src,mapping:layout)}'],
    'processor_arg_voice':[r'p=pattern([\classic,\melody,\random,4])','vocode(p.next(),source:p.next(),mapping:p.next())','note(p.next())','stop()'],
    'processor_arg_dsp':[r'p=pattern([\memory,0,1/2,4,5])','spectral(p.next(),p.next(),p.next(),p.next())','note(p.next())','stop()'],
    'processor_arg_order':[r'p=pattern([8,1/2,5])',r'vocode(\classic,bands:p.next(),amount:p.next())','note(p.next())','stop()'],
    'processor_arg_fft':[r'm=\fft','size=512','wait(17)','vocode(m,size:size)','note(3)','stop()'],
    'tape_fn_symbol':[r'bank=\print','recordAudio(bank,1)','note(2,step:1)','replayAudio(bank,speed:2)','note(4)','stop()'],
    'tape_fn_bank':[r'captureTo(\print)','note(2,step:1)',r'listenTo(\print,true)','note(4)','stop()','def captureTo(bank){recordAudio(bank,1)}','def listenTo(bank,rev){replayAudio(bank,reverse:rev,speed:2)}'],
    'tape_fn_window':[r'bank=\print','wait(17)','recordAudio(bank,1)','note(2,step:1)','replayAudio(bank,speed:2)','note(4)','stop()'],
    'tape_fn_draw':[r'p=pattern([\print,\print])','recordAudio(p.next(),1)','note(2,step:1)','replayAudio(p.next(),speed:2)','note(4)','stop()'],
    'tape_fn_order':[r'recordAudio(\print,1)','note(2,step:1)','p=pattern([[2,0,3],[1,0]])',r'chop(\print,slices:4,order:p.next(),step:1/4)','note(4)','stop()'],
    'tape_fn_mixed':[r'recordAudio(\print,1)','note(2,step:1)',r'p=pattern([2,\print,5])','replayAudio(speed:p.next(),name:p.next())','note(p.next())','stop()'],
    'switch_wrap_edit':[r'cell(1,0).set(\degree,6)',r'mask(instruction:{note(2,instrument:\alt)},pattern:[1])','note(3)','stop()'],
    'switch_wrap_shift_edit':[r'cell(1,0).set(\amp,0.35)',r'transpose(instruction:{mask([1],{note(2,instrument:\alt)})},semitones:7)','note(3)','stop()'],
    'switch_wrap_fn':[r'transpose(5,{strike(\alt,3)})','note(2)','stop()','def strike(v,n){note(n,instrument:v)}'],
    'switch_wrap_inner':[r'transpose(2,{outer(\alt,3)})','note(2)','stop()','def outer(v,n){transpose(n,{strike(v,n)})}','def strike(v,n){note(n,instrument:v)}'],
    'switch_wrap_named':[r'transpose(instruction:{note(3,instrument:\alt)},semitones:7)','note(2)','stop()'],
    'switch_wrap_mask':[r'mask(instruction:{note(1,instrument:\alt)},rotate:1,pattern:[0,1])','note(2)','stop()'],
    'switch_wrap_draw':[r'p=pattern([[1,0],[0,1]])',r'mask(p.next(),{note(1,instrument:\alt)})','note(2)','stop()'],
    'switch_wrap_use':[r'transpose(5,{selectVoice(\alt)})','note(2)','stop()','def selectVoice(v){use(v)}'],
    'copy_cell_saved':['saved=cell(5,0).instruction()','cell(5,0).replace({note(1)})','cell(3,0).replace(saved)','note(2)','stop()','note(4)'],
    'copy_cell_saved_flow':['saved=world.cell(2,1).instruction()','wait(17)','cell(3,0).replace(saved)','note(2)','stop()'],
    'copy_cell_argument':['install(cell(1,0),world.cell(3,1).instruction())','note(1)','stop()','def install(dst,body){dst.replace(body)}'],
    'copy_cell_direct':['cell(1,0).replace(world.cell(2,1).instruction())','note(1)','stop()'],
    'copy_cell_shift':['cell(3,0).transpose(7)','cell(2,0).replace(cell(3,0).instruction())','note(1)','note(5)','stop()'],
    'copy_cell_late':['x=2','cell(3,0).replace(cell(5,0).instruction())','x=4','note(1)','stop()','note(x)'],
    'copy_cell_field':[r'cell(1,0).replace(cell(4,0).get(\instruction))','note(1)','note(6)','stop()',r'when(0,\onset,{note(4)})'],
    'copy_cell_fn':['duplicateAt(world.cell(1,1),cell(1,0))','note(1)','stop()','def duplicateAt(src,dst){dst.replace(src.instruction())}'],
    'edit_field_flow':[r'cell(1,0).set(\beats,3)',r'flow(world.cell(0,1),\right,1)','note(6)','stop()'],
    'edit_field_route':[r'cell(1,0).set(\direction,\left)',r'flow(world.cell(3,1),\right,3)','note(6)','stop()'],
    'edit_field_curve':[r'cell(1,0).set(\curve,[1,2,4])',r'flow(world.cell(0,1),\right,3)','note(6)','stop()'],
    'edit_field_ramp':[r'cell(1,0).set(\to,0.6)',r'ramp(\amp,from:0.1,to:0.8,beats:2)','note(1)','note(2)','note(3)','stop()'],
    'edit_field_tape':[r'cell(4,0).set(\speed,2)',r'recordAudio(\loop,1)','note(2,step:1)','wait(1)',r'replayAudio(\loop,speed:1)','note(4)','stop()'],
    'edit_field_cut':[r'cell(4,0).set(\step,1/4)',r'recordAudio(\loop,1)','note(2,step:1)','wait(1)',r'chop(\loop,slices:4,order:[2,0,3,1],step:1/2)','note(4)','stop()'],
    'edit_field_scale':[r'cell(1,0).set(\mode,\minor)',r'scale(\major)','chord(0)','stop()'],
    'function_cell_step':[r'edit(cell(1,0),\step,1/3)','note(1,1)','note(2)','stop()','def edit(dst,k,n){dst.set(k,n)}'],
    'function_cell_hold':[r'cell(1,0).set(value:1/5,field:\hold)','transpose(3,{note(1,1,1/2)})','note(2)','stop()'],
    'function_cell_hits':[r'cell(1,0).set(\hits,3)','note(1,step:1)','note(2)','stop()'],
    'function_cell_rewrite':['p=pattern([2,4,6])',r'cell(2,0).set(\degree,1)','note(p.next())','note(p.next())','stop()'],
    'switch_fn_cell_voice':[r'edit(cell(1,0),\alt)','note(1)','note(2)','stop()',r'def edit(dst,v){dst.set(\instrument,v)}'],
    'function_cell_direct':['lift(cell(1,0),7)','note(1)','stop()','def lift(dst,n){dst.transpose(n)}'],
    'function_cell_swap':['dst=world.cell(3,0)','lift(here.offset(1,0))','note(1)','note(2)','stop()','def lift(dst){adjust(dst,5)}','def adjust(placeAt,n){placeAt.transpose(n)}'],
    'function_cell_relative':['paint(here.offset(dy:0,dx:1))','note(1)','stop()','def paint(dst){dst.replace({note(4)})}'],
    'function_cell_alias':['pt=world.cell(y:0,x:3)','lift(pt)','pt.transpose(2)','note(1)','stop()','def lift(pt){pt.transpose(5)}'],
    'function_cell_pattern':['p=pattern([0,2,4])','lift(cell(y:p.next(),x:p.next()),p.next())','note(1)','stop()','def lift(dst,n){dst.transpose(n)}'],
    'function_cell_flow':[r'sendTo(world.cell(0,1),\right)','note(5)','stop()','def sendTo(dst,d){flow(dst,d,2)}'],
    'function_local_replace':['p=pattern([1,3,5])','note(p.next())','localize()','note(p.next())','stop()','def localize(){p=pattern([7,6])}'],
    'function_local_draw':['p=pattern([1,3,5])','localize(p)','note(p.next())','stop()','def localize(q){p=q.next()}'],
    'function_local_copy':['p=pattern([1,3,5])','q=pattern([7,6])','localize(q)','note(p.next())','stop()','def localize(a){p=a.reverse()}'],
    'function_local_fold':['p=pattern([1,3,5])','localize()','note(p.next())','stop()','def localize(){p=pattern([p.next(),p.next()])}'],
    'switch_fn_stream_swap':['p=pattern([1,3,5])','q=pattern([2,4,6])','outer(p,q)','note(p.next()+q.next())','stop()','def outer(q,p){inner(p,q)}','def inner(p,q){note(p.next()-q.next())}'],
    'switch_fn_stream_shared':['p=pattern([1,3,5])','strike(p,p)','note(p.next())','stop()','def strike(a,b){note(a.next()+b.next())}'],
    'switch_fn_stream':['p=pattern([1,3,5])','strike(p)','note(p.next())','stop()','def strike(q){note(q.next()+q.next())}'],
    'switch_fn_stream_voice':[r'p=pattern([\alt,\glass])','strike(p)','note(2,instrument:p.next())','stop()','def strike(q){note(1,instrument:q.next())}'],
    'switch_fn_filter':[r'lead(\alt,(amp:0.45,cutoff:1340))','note(2)','stop()','def lead(v,c){strike(v,c)}','def strike(v,c){note(1,instrument:v,params:c)}'],
    'switch_fn_use':[r'v=\glass',r'selectVoice(\alt)','note(1)','use(v)','note(2)','stop()','def selectVoice(v){use(v)}'],
    'switch_fn_record':[r'strike(\alt,(amp:0.45))','note(2)','stop()','def strike(v,c){note(1,instrument:v,params:c)}'],
    'switch_fn_defaults':[r'use(\alt)','configure((amp:0.4))','note(1)',r'use(\glass)','note(2)','stop()','def configure(c){set(params:c)}'],
    'switch_fn_pattern':[r'p=pattern([\alt,\glass])','strike(p.next(),1)','strike(p.next(),2)','stop()','def strike(v,x){note(x,instrument:v)}'],
    'switch_fn_chord':[r'strike(\alt,[1,3,5])','note(2)','stop()','def strike(v,x){note(x,instrument:v)}'],
    'switch_fn_forward':[r'lead(\alt,(amp:0.45))','note(2)','stop()','def lead(v,c){strike(v,c)}','def strike(v,c){note(1,instrument:v,params:c)}'],
    'function_inline':['def hit(){note(3)}','hit()','stop()'],
    'function_shadow':['p=pattern([1,3,5])','line(p.next())','note(p.next())','stop()','def line(p){note(p+p)}'],
    'function_scope':['x=2','line(4,1/3)','note(x)','stop()', 'def line(x,timing) {note(x+1,step:timing)}'],
    'function_nested':['x=2','outer(y:3,x:5)','note(x)','stop()','def outer(x,y){inner(y,x)}','def inner(x,y){note(x-y)}'],
    'function_order':['p=pattern([1,3,5])','line(y:p.next(),x:p.next())','note(p.next())','stop()','def line(x,y){note(x+x-y)}'],
    'function_list':['line([1,5,7])','stop()','def line(xs){note(xs[1])}'],
    'function_symbol':[r'line(\right)','note(1)','stop()','def line(d){turn(d)}','stop()'],
    'chain_cascade':[r'when(1,\onset,{note(triggerDegree+2,amp:triggerAmp)})','rest(16)','stop()'],
    'chain_cascade_reverse':[r'when(1,\onset,{note(triggerDegree+2,amp:triggerAmp)})','rest(16)','stop()'],
    'chain_cascade_song':[r'when(1,\onset,{note(triggerDegree+2,amp:triggerAmp)})','rest(16)','stop()'],
    'listen_wrap_quiet':['rest(2)',r'playWhenSilent(1,{transpose(5,{note(2)})})','stop()'],
    'listen_wrap_quiet_mask':['rest(2)',r'playWhenSilent(1,{mask([0,1],{note(2)})})','stop()'],
    'listen_edit_replace':[r'when(1,\onset,{note(triggerDegree)})','wait(4)','cell(0,0).replace({note(3)})','wait(8)','stop()'],
    'listen_edit_shift':[r'when(1,\onset,{note(triggerDegree)})','wait(4)','cell(0,0).transpose(5)','wait(8)','stop()'],
    'listen_edit_install':[r'cell(1,0).replace({when(1,\onset,{note(3)})})','note(1)','wait(12)','stop()'],
    'listen_wrap_shift':[r'when(1,\onset,{transpose(7,{note(triggerDegree)})})','rest(12)','stop()'],
    'listen_wrap_mask':[r'when(1,\onset,{mask([1,0],{note(3)})})','rest(4)','rest(8)','stop()'],
    'listen_wrap_pattern':['p=pattern([2,5,7])',r'when(1,\onset,{transpose(p.next(),{note(triggerDegree)})})','rest(4)','note(p.next())','rest(8)','stop()'],
    'listen_wrap_nested':[r'when(1,\onset,{transpose(5,{mask([0,1],{transpose(-2,{note(3)})})})})','rest(4)','rest(8)','stop()'],
    'listen_wrap_function':[r'enable(1)','rest(12)','stop()',r'def enable(n){when(n,\onset,{transpose(7,{note(triggerDegree)})})}'],
    'listen_wrap_rotate':[r'when(1,\onset,{mask([1,0],{note(3)},rotate:1)})','rest(4)','rest(8)','stop()'],
    'listen_clock_ramp':['n=0',r'rampCounter(\n,to:12,beats:12)',r'when(1,\onset,{note(n)})','rest(12)','note(n)','stop()'],
    'listen_clock_reset':['n=7',r'resetCounter(\n,every:4)',r'when(1,\onset,{note(n)})','rest(12)','note(n)','stop()'],
    'listen_clock_section':[r'when(1,\onset,{note(sectionBeat)})','rest(12)','stop()'],
    'listen_clock_beat':[r'when(1,\onset,{note(beat)})','rest(12)','stop()'],
    'listen_clock_tick':[r'when(1,\onset,{note(t/4)})','rest(12)','stop()'],
    'listen_clock_late':['n=0',r'rampCounter(\n,to:12,beats:24)',r'when(1,\onset,{note(2,amp:n/16)})','rest(24)','note(n)','stop()'],
    'listen_clock_stepped':['n=0',r'rampCounter(\n,to:7,beats:12,stepped:true)',r'when(1,\onset,{note(n)})','rest(12)','note(n)','stop()'],
    'listen_clock_random':['n=7',r'resetCounter(\n,every:2,chance:1/3)',r'when(1,\onset,{note(n)})','rest(12)','note(n)','stop()'],
    'listen_clock_origin':[r'resetCounter(\beat,every:4)',r'when(1,\onset,{note(beat)})','rest(12)','note(beat)','stop()'],
    'listen_clock_end':['n=0',r'rampCounter(\n,to:4,beats:4)',r'when(1,\onset,{note(n)})','rest(12)','note(n)','stop()'],
    'listen_harmony_conductor':[r'followHarmony(\song)',r'when(1,\onset,{note(2)})','rest(12)','stop()'],
    'listen_harmony_conductor_rev':[r'followHarmony(\song)',r'when(1,\onset,{note(2,instrument:\alt)})','rest(12)','stop()'],
    'listen_harmony_conductor_song':[r'followHarmony(\song)',r'when(1,\onset,{chord(2,inversion:1)})','rest(12)','stop()'],
    'listen_harmony_follow':[r'followHarmony(\song)',r'when(1,\onset,{note(2)})','rest(12)','stop()'],
    'listen_harmony_alt':[r'followHarmony(\song)',r'when(1,\onset,{note(2,instrument:\alt)})','rest(12)','stop()'],
    'listen_harmony_chord':[r'followHarmony(\song)',r'when(1,\onset,{chord(1)})','rest(12)','stop()'],
    'listen_harmony_off':[r'followHarmony(\song)',r'when(1,\onset,{note(2)})','rest(4)',r'followHarmony(\off)','rest(8)','stop()'],
    'listen_harmony_late':[r'followHarmony(\song)',r'when(1,\onset,{note(2)})','rest(24)','stop()'],
    'listen_auto_end':[r'ramp(\amp,from:0.1,to:0.9,beats:4)',r'when(1,\onset,{note(2)})','rest(12)','stop()'],
    'listen_auto_long':[r'ramp(\amp,from:0.1,to:0.9,beats:16)',r'when(1,\onset,{note(2,hits:4,step:2)})','rest(20)','stop()'],
    'listen_auto_sweep':[r'ramp(\amp,from:0.1,to:0.9,beats:4)',r'when(1,\onset,{note(2,amp:0.5)})','rest(6)','stop()'],
    'listen_auto_held':[r'when(1,\onset,{note(2,amp:0.5,hold:3)})','rest(2)',r'ramp(\amp,to:0.9,beats:4)','note(3)','note(4)','stop()'],
    'listen_auto_roll':[r'ramp(\cutoff,from:500,to:2500,beats:4)',r'when(1,\onset,{note(2,hits:4,step:2)})','rest(6)','stop()'],
    'listen_auto_mod':[r'mod(\l,triangle(2))',r'modulate(\amp,\l,0.1,0.9)',r'when(1,\onset,{note(2)})','rest(6)','stop()'],
    'listen_auto_groove':[r'groove(\g,swing:0.6)',r'useGroove(\g)',r'when(1,\onset,{note(2,hits:4,step:1)})','rest(6)','stop()'],
    'listen_rollreply':[r'when(1,\onset,{note(triggerDegree,step:10,hits:5,amp:[0.1,0.2,0.3,0.4,0.5])})','rest(23)','stop()'],
    'listen_rollreply_short':[r'when(1,\onset,{note(2,step:1,hits:4)})','rest(16)','stop()'],
    'chain_unison':[r'when(\melody,\onset,{note(triggerDegree+1)})','rest(12)','stop()'],
    'chain_unison_last':[r'when(\melody,\onset,{note(last(\melody,\degree,1))})','rest(12)','stop()'],
    'chain_unison_order':['p=pattern([1,3,5])',r'when(\melody,\onset,{note(triggerDegree+p.next())})','rest(12)','stop()'],
    'listen_query_last':[r'when(1,\onset,{note(last(1,\degree,2))})','rest(16)','stop()'],
    'listen_query_density':[r'when(1,\onset,{note(4*density(1,4))})','rest(16)','stop()'],
    'listen_query_self':['note(6,step:1/2)',r'when(1,\onset,{note(last(0,\degree,2)+1)})','rest(16)','stop()'],
    'listen_query_age':[r'when(1,\onset,{note(last(1,\age,2))})','rest(16)','stop()'],
    'chain_last':['rest(2)',r'note(last(1,\degree,1))','rest(6)',r'note(last(1,\degree,1))','stop()'],
    'chain_rate':['rest(2)','note(2*density(1,2))','stop()'],
    'chain_same':['rest(1)',r'note(last(1,\degree,1))','stop()'],
    'chain_once':[r'when(1,\onset,{note(6)})','rest(12)','stop()'],
    'chain_hold':['rest(3/2)',r'playWhenSilent(1,{note(6)})','note(4)','stop()'],
    'listen_lookup':['rest(2)',r'note(last(1,\degree,2))','rest(7)',r'note(last(1,\degree,2))','stop()'],
    'listen_loud':['rest(9/8)',r'playWhenSilent(1,{note(5)})','note(3)','stop()'],
    'listen_rate':['rest(2)','note(density(1,2)*2)','stop()'],
    'listen_pitch':['follow(1,true,false,2)','rest(2)','note(2)','rest(7)','note(1)','stop()'],
    'listen_atbeat':['rest(1)',r'note(last(1,\degree,2))','stop()'],
    'listen_interleave':['p=pattern([2,5,7])',r'when(1,\onset,{note(p.next())})','rest(4)','note(p.next())','rest(11)','stop()'],
    'listen_reassign':['p=pattern([2,5,7])',r'when(1,\onset,{note(p.next())})','rest(4)','p=pattern([3,6])','rest(12)','stop()'],
    'listen_pattern':['p=pattern([2,5,7])',r'when(1,\onset,{note(p.next())})','rest(16)','stop()'],
    'listen_defaults':['set(amp:0.4,hold:1/2)',r'when(1,\onset,{note(triggerDegree)})','rest(16)','stop()'],
    'listen_array':['a=[2,5,7]',r'when(1,\onset,{note(a[1])})','rest(16)','stop()'],
    'listen_record':['r=(amp:0.45)',r'when(1,\onset,{note(1,params:r)})','rest(16)','stop()'],
    'listen_changed':['n=2',r'when(1,\onset,{note(n)})','rest(4)','n=6','rest(12)','stop()'],
    'listen_self_quiet':['note(3,hold:3,step:1/2)',r'playWhenSilent(0,{note(5)})','rest(2)',r'playWhenSilent(0,{note(6)})','stop()'],
    'listen_self_pitch':['note(3,step:1/2)',r'follow(0,true,false,2)','note(6)','stop()'],
    'listen_part':[r'v=1',r'follow(v,true,true,5)','rest(16)','stop()'],
    'listen_order':[r'p=pattern([7,1])',r'follow(transpose:p.next(),part:p.next(),pitch:false)','rest(16)','stop()'],
    'listen_off':[r'follow(1)','rest(5)',r'v=\off','follow(v)','rest(10)','stop()'],
    'listen_when':[r'v=1',r'tr=\onset',r'when(trigger:tr,part:v,instruction:{note(triggerDegree+2,hold:triggerHold)})','rest(16)','stop()'],
    'listen_quiet':[r'v=1','rest(2)',r'playWhenSilent(instruction:{note(3)},part:v)','stop()'],
    'history_named':[r'note(3)',r'note(last(field:\degree,part:0,default:5))','stop()'],
    'history_sequence':['note(4)',r'note(last(\melody,\degree,2))','stop()'],
    'history_variable':[r'v=\melody',r'f=\degree','note(5)','note(last(v,f,1))','stop()'],
    'history_draw':[r'p=pattern([7,\degree,0,2])','n=last(default:p.next(),field:p.next(),part:p.next())','note(n)','note(p.next())','stop()'],
    'history_density':['p=pattern([4,0])','note(3)','note(4*density(beats:p.next(),part:p.next()))','stop()'],
    'history_window':['note(2,step:7)','note(4,step:7)',r'note(last(\melody,\degree,0))',r'note(last(0,\age))','stop()'],
    'history_attract':[r'scale(\major)',r'p=pattern([1/2,\I,62])','note(attract(amount:p.next(),chord:p.next(),midi:p.next())-60)','stop()'],
    'switch_compose_named':[r'v=\reverse','p=pattern(values:[1,2,3]).rotate(n:1).stutter(n:2).every(action:v,n:1)','note(p.next())','note(p.next())','note(p.next())','stop()'],
    'switch_compose_order':[r'a=pattern([\reverse,1])','p=pattern([1,2]).every(action:a.next(),n:a.next())','note(p.next())','note(p.next())','stop()'],
    'switch_compose_source':['a=pattern([[1,3,5],[2,4]])','p=pattern(a.next())','note(p.next())','note(p.next())','stop()'],
    'switch_compose_voices':[r'p=pattern([\alt,\glass])','q=pattern([p.next(),p.next()]).reverse()','note(1,instrument:q.next())','note(2,instrument:q.next())','stop()'],
    'switch_compose_controls':['p=pattern([(amp:0.3),(amp:0.7)])','q=pattern([p.next(),p.next()])','note(1,params:q.next())','note(2,params:q.next())','stop()'],
    'switch_compose_groups':['p=pattern([[1,2],[3,4]])','q=pattern([p.next(),p.next()])','a=q.next()','note(a[0])','b=q.next()','note(b[1])','stop()'],
    'switch_compose_window':[r'p=pattern([\alt,\glass,\glass])','q=pattern([p.next(),p.next(),p.next()]).every(2,\\reverse)','note(1,instrument:q.next(),step:7)','note(2,instrument:q.next(),step:7)','note(3,instrument:q.next(),step:7)','note(4,instrument:q.next(),step:7)','note(5,instrument:q.next())','stop()'],
    'switch_draw_voices':[r'p=pattern([\alt,\glass])','a=[p.next(),p.next()]','use(a[0])','note(1)','use(a[1])','note(2)','stop()'],
    'switch_draw_groups':['p=pattern([[2,3],[5,6]])','a=[p.next(),p.next()]','note(a[0][1])','note(a[1][0])','stop()'],
    'switch_draw_records':['p=pattern([(amp:0.3),(amp:0.5)])','a=[p.next(),p.next()]','note(1,params:a[1])','note(2,params:a[0])','stop()'],
    'switch_draw_mixed':[r'p=pattern([2,\alt,3,(amp:0.4)])','a=[p.next(),p.next(),p.next(),p.next()]','use(a[1])','note(a[0],params:a[3])','note(a[2])','stop()'],
    'switch_draw_numeric':['p=pattern([1,2,3])','a=[p.next(),p.next()]','note(a[1]+p.next())','stop()'],
    'snapshot_nested':['n=3','a=[[n,n+1],[n+2,1]]','n=8','note(a[0][1])','note(a[1][0])','stop()'],
    'snapshot_alias':['n=[2,4]','a=[n,[1,3]]','n=[7,9]','note(a[0][1])','stop()'],
    'snapshot_record':['n=1/4','a=[(amp:n),(amp:1/2)]','n=3/4','note(2,params:a[0])','stop()'],
    'snapshot_pattern':['p=pattern([1,3,5])','a=[[p.next(),p.next()],[2,4]]','note(p.next())','note(a[0][0])','note(a[0][0])','stop()'],
    'snapshot_mixed':[r'v=\glass',r'a=[v,3,[4,5]]','use(a[0])','note(a[1])','note(a[2][1])','stop()'],
    'numeric':[r'a=riff.randomise(target:\numeric,method:\replace,min:1,max:7,step:2,seed:18)','place(a,into:region(2,0,4,1))'],
    'numeric_pool':[r'a=riff.randomise(target:\numeric,method:\replace,values:[1,3,6],amount:50,seed:5)','place(a,into:region(2,0,4,1))'],
    'partial':[r'a=riff.randomise(target:\cells,amount:75,seed:17)','place(a,into:region(2,0,4,1))'],
    'strip':[r'a=riff.randomise(target:\columns,strip:3,seed:3)','place(a,into:region(2,0,4,1))'],
    'partition':['a=riff.sliceX(width:3)','b=a.interleaveX(strip:1)','place(b,into:region(3,0,4,1))'],
    'indexed':['a=riff.sliceX(width:3)','b=a[1].repeat(x:4)','place(b,into:region(3,0,4,1))'],
    'replace_cells':[r'a=riff.randomise(target:\cells,method:\replace,values:[world.cell(2,1).instruction(),world.cell(0,1).instruction()],seed:7)','place(a,into:region(2,0,4,1))'],
    'replace_columns':[r'a=riff.randomise(target:\columns,method:\replace,values:[riff.sliceX(0,2),riff.sliceX(2,4)],strip:2,seed:11)','place(a,into:region(2,0,4,1))'],
    'interleave':['a=riff.sliceX(0,2)',r'b=world.region(2,1,2,1).mirror(axis:\x)',
                  'c=[a,b].interleaveX(strip:1)','place(c,into:region(4,0,4,1))'],
    'shuffle':[r'p=pattern([1,2,3,4]).shuffle().every(2,\shuffle)']+['note(p.next())']*7,
    'randomise':[r'a=riff.randomise(target:\columns,seed:11)','place(a,into:region(2,0,4,1))'],
    'attraction':[r'scale(\major)',r'm=attract(62,\I)', 'note(m-60)',r'n=attract(63,\I)', 'note(n-60)'],
    'shift':['transpose(-7/2,{note(1)})','note(3)'],
    'address':['target=world.cell(4,0)','target.replace({note(3)})','target.transpose(7)','here.offset(1,0).transpose(-12)'],
    'counter_mask':[r'flow(world.cell(0,1),\right,3)','note(5)','stop()'],
    'counter_parent':['n=0',r'rampCounter(\n,to:6,beats:3)',r'flow(world.cell(0,1),\right,2)','note(n)','stop()'],
    'counter_child':['n=2',r'flow(world.cell(0,1),\right,2)','note(n)','note(n)','stop()'],
    'counter_reset':['n=6',r'resetCounter(\n,every:1)',r'flow(world.cell(0,1),\right,2)','note(n)','stop()'],
    'counter_entry':['note(1,step:4)','note(2)','stop()'],
    'counter_nested':[r'flow(world.cell(0,1),\right,4)','note(2)','stop()'],
    'automation_return':[r'flow(world.cell(0,1),\right,2,curve:[3,1])','note(4,step:1/2)','note(5,step:1/2)','note(6)','stop()'],
    'automation_replace':[r'ramp(\amp,from:0.1,to:0.9,beats:4)',r'flow(world.cell(0,1),\right,2)','note(4)','note(5)','stop()'],
    'automation_wave':[r'mod(\l,triangle(4))',r'modulate(\amp,\l,0,1)','wait(1/2)',r'flow(world.cell(0,1),\right,2,curve:[1,3])','note(4)','stop()'],
    'deep_flow':[r'flow(world.cell(0,1),\right,1)','note(2)','stop()'],
    'switch_nested':['n=1',r'flow(cell(0,1),\right,2)','note(n)','note(4)',r'use(\glass)','note(5)','stop()'],
    'switch_flow':['n=1',r'flow(cell(0,1),\right,1)','note(n)','note(4)',r'use(\glass)','note(5)','stop()'],
    'dynamic_address':['dest=here.offset(0,1)',r'd=\right','span=3','flow(dest,d,span,curve:[3,1])','stop()'],
    'dynamic_relative':['n=2',r'flow(here.offset(n,1),\left,3)','stop()'],
    'dynamic_world':['n=1',r'flow(world.cell(n+1,1),\left,3)','stop()'],
    'route_dynamic_relative':['note(1,step:4)','note(2)','stop()'],
    'route_dynamic_alias':['dest=here.offset(2,1)',r'd=\left','note(1,step:4)','stop()'],
    'route_dynamic_path':[r'd=\left',r'e=\right','note(1,step:4)','stop()'],
    'route_curve':['note(1,step:4)','note(2)','stop()'],
    'route_path':['note(1,step:4)','note(2)','stop()'],
    'route_reverse':['note(1,step:4)','note(2)','stop()'],
    'redirect_state':[r'flow(world.cell(0,1),\right,4,curve:[3,1])','note(9)','stop()'],
    'redirect':['note(0,step:4,hits:8,hold:2)','note(9,step:4)','stop()'],
    'route_stop':['note(1,step:4)','note(2)','stop()'],
    'route_wait':['note(1,step:4)','note(2)','stop()'],
    'route_roll':['note(1,step:4)','note(2)','stop()'],
    'pat_alias_mid':[r'p=pattern([1,2,3]).every(1,\reverse)','note(p.next())','q=p','note(p.next())','note(q.next())','note(q.next())','stop()'],
    'pat_alias_chord':['a=[1,3]','b=a','a=[2,4]','note(b)','note(a)','stop()'],
    'pat_alias_self':['reply=[3,2,1]','reply=[0,reply[1],reply[2]]','note(reply[1])','note(reply[2])','stop()'],
    'pat_alias_cursor':['p=pattern([1,2,3])','q=p','note(p.next())','note(q.next())','note(p.next())','stop()'],
    'pat_alias_rebind':['p=pattern([1,2,3])','q=p','note(p.next())','p=pattern([4,5])','note(q.next())','note(p.next())','stop()'],
    'pat_alias_flow':['p=pattern([1,2,3])','q=p',r'flow(world.cell(0,1),\right,1)','note(p.next())','note(q.next())','stop()'],
    'pat_alias_transform':['p=pattern([1,2,3])','q=p','p=q.reverse()','note(q.next())','note(p.next())','stop()'],
    'ctrl_ramp':[r'k=\amp','ramp(k,0.7,1,0.1)','note(1,step:1/2)','note(2,step:1/2)','note(3)','stop()'],
    'ctrl_pattern':[r'p=pattern([\amp,0.5,2,0.1])','ramp(p.next(),p.next(),p.next(),p.next())','note(1)','note(2)','note(3)','stop()'],
    'ctrl_named':[r'ramp(beats:1,from:0.2,to:0.8,control:\amp)','note(1)','note(2)','stop()'],
    'ctrl_wave':[r'k=\amp',r'w=\l','mod(w,triangle(1))','modulate(k,w,0.1,0.9)','note(1,step:1/8)','unmod(k)','note(2)','stop()'],
    'ctrl_cancel':[r'mod(\l,triangle(1))',r'modulate(\amp,\l,0.1,0.9)',r'ramp(\amp,from:0.2,to:0.6,beats:1)','note(1,step:1/2)','note(2,step:1/2)','note(3)','stop()'],
    'chpat_direct':['p=pattern([[0,2,4],[1,3],5]).reverse()','note(p.next())','note(p.next())','note(p.next())','stop()'],
    'chpat_assign':['a=[1,3,5]','p=pattern([a,[2,4]])','b=p.next()','note(b)','note(p.next())','stop()'],
    'chpat_strokes':['p=pattern([[0.1,0.3],[0.4,0.2]])','note(1,hits:2,amp:p.next())','note(2,hits:2,amp:p.next())','stop()'],
    'chpat_shared':['p=pattern([[1,4],[0.3,0.1],[2,5],[0.2,0.4]])','note(p.next(),hits:2,amp:p.next())','note(p.next(),hits:2,amp:p.next())','stop()'],
    'switch_tuning_raw':[r'scale(\minor)',r'chord(1,instrument:\alt,inversion:1)',r'note(4,instrument:\alt)','stop()'],
    'switch_tuning_variant':[r'scale(\major)',r'chord(\V7,instrument:\alt)',r'transpose(12,{note(3,instrument:\alt)})','stop()'],
    'switch_tuning_raw_pedal':[r'scale(\dorian,root:D3)',r'chord(2,pedal:36,instrument:\alt)','stop()'],
    'switch_tuning_raw_negative':[r'scale(\minorPentatonic,root:Ab3)',r'chord(-2,inversion:-1,instrument:\alt)','stop()'],
    'switch_tuning_scaleDegree':[r'r=\Fs3',r'scale(\major,root:r)',r'chord(1,instrument:\alt)','stop()'],
    'switch_tuning_ratio':[r'note(3/2,instrument:\alt)',r'scale(\dorian,root:D3)',r'chord(3,instrument:\alt)','stop()'],
    'switch_tuning_nTet':[r'note(-3/2,instrument:\alt)',r'note(19,instrument:\alt)',r'scale(\minor,root:Fs3)',r'chord(1,instrument:\alt)','stop()'],
    'switch_tuning_table':[r'note(-1,instrument:\alt)',r'note(4,instrument:\alt)',r'scale(\minor,root:Eb4)',r'chord(0,instrument:\alt)','stop()'],
    'switch_tuning_frequency':[r'note(440,instrument:\alt)',r'scale(\major,root:A3)',r'chord(2,instrument:\alt)','stop()'],
    'switch_tuning_midi':[r'note(60.5,instrument:\alt)',r'scale(\major,root:A3)',r'chord(2,instrument:\alt)','stop()'],
    'switch_record_default':['set(params:(amp:0.4))','note(1,amp:0.2)','note(2,params:(amp:0.7))','note(3)','stop()'],
    'switch_record_replace':['set(amp:0.1,params:(amp:0.5))','note(1)','set(params:(cutoff:600))','note(2)','stop()'],
    'switch_record_switch':['set(params:(amp:0.3))',r'use(\alt)','set(params:(amp:0.5))','note(1,amp:0.2)',r'use(\glass)','note(2,amp:0.1)','stop()'],
    'switch_record_ramp':['set(amp:0.1,params:(amp:0.5))',r'ramp(\amp,to:0.7,beats:1)','note(1,step:1/2)','note(2,step:1/2)','note(3,amp:0.2)','set(params:(cutoff:500))','note(4)','stop()'],
    'switch_record_flow':['set(params:(amp:0.3))',r'flow(world.cell(0,1),\right,1)','note(3,amp:0.1)','stop()'],
    'record_params_note':['a=0.4','r=(amp:a)','a=0.7','note(2,params:r)','emit(1,params:r)','note(4)','stop()'],
    'record_params_set':['r=(amp:0.3)','set(params:r)','note(2)','note(4)','stop()'],
    'record_params_strokes':['r=(amp:[0.4,0.1])','q=r','r=(amp:0.7)','note(2,hits:2,params:q)','note(1,params:r)','stop()'],
    'record_params_pattern':['p=pattern([(amp:0.3),(amp:0.7)])','note(2,params:p.next())','r=p.next()','note(4,params:r)','stop()'],
    'record_params_flow':['r=(amp:0.3)',r'flow(world.cell(0,1),\right,1)','note(3,params:r)','stop()'],
    'switch_defaults_pos':[r'use(\alt)','set(1/2,1/8,(amp:0.4))','note(2)',r'use(\glass)','note(3)',r'use(\alt)','note(4)','stop()'],
    'switch_defaults_order':['p=pattern([0.4,1/2,1/8])','set(params:(amp:p.next()),step:p.next(),hold:p.next())','note(1)','note(2)','stop()'],
    'switch_defaults_hits':[r'note(1,hits:0.5,instrument:\alt)','note(2,hits:3)','stop()'],
    'switch_defaults_flow':[r'use(\alt)',r'flow(world.cell(0,1),\right,1)','note(3)',r'use(\glass)','note(4)','stop()'],
    'leading_mask':[r'scale(\major)','chord(0)','mask([0],{chord(14)})','chord(4,voiceLead:true)','stop()'],
    'leading_nested':[r'scale(\major)','chord(0)',r'flow(world.cell(0,1),\right,1,transpose:12)','chord(2,voiceLead:true)','stop()'],
    'leading_previous':[r'scale(\major)','transpose(12,{chord(0)})','chord(4,voiceLead:true)','stop()'],
    'leading_current':[r'scale(\major)','chord(0)','transpose(-12,{chord(4,voiceLead:true)})','stop()'],
    'leading_common':[r'scale(\major)','transpose(7,{chord(0)})','chord(4,common:true)','stop()'],
    'leading_fraction':[r'scale(\minor)','transpose(13/2,{chord(0)})','chord(0,voiceLead:true)','stop()'],
    'leading_flow':[r'scale(\major)','chord(0)',r'flow(world.cell(0,1),\right,1,transpose:12)','chord(2,voiceLead:true)','stop()'],
    'switch_harm_shared':[r'harmony(\song,60,\major)',r'followHarmony(\song)','chord(1)',r'harmony(\song,57,\minor)','chord(1)',r'followHarmony(\off)','note(3)','stop()'],
    'switch_harm_local':[r'm=\minor',r'key=\song','harmony(mode:m,root:57,name:key)','followHarmony(key)','note(2)',r'scale(\major)','note(2)','stop()'],
    'switch_harm_sequence':[r'scale(\major)',r'p=pattern([\I,1/2,\alt,1])','chord(p.next(),step:p.next(),instrument:p.next(),inversion:p.next())','note(3)','stop()'],
    'switch_harm_symbol':[r'scale(\major)',r'c=\V7','chord(c)','stop()'],
    'switch_harm_pattern':[r'scale(\major)',r'p=pattern([\I,\ivMinor,\V7])','chord(p.next())','chord(p.next())','chord(p.next())','stop()'],
    'switch_harm_position':[r'scale(\minor)',r'chord(0,3,1/2,1/4,\alt,(amp:0.4),2,1)','note(2)','stop()'],
    'switch_harm_named':[r'scale(\dorian)',r'chord(voices:3,degree:2,inversion:1,step:1/2,instrument:\alt)','note(3)','stop()'],
    'switch_harm_scale':[r'm=\minor','root=57','scale(m,root:root)','chord(1)','stop()'],
    'switch_args_default':['note(1)','rest()','note(3)','stop()'],
    'switch_args_params':['p=pattern([0.3,2,0.5])','note(params:(amp:p.next()),degree:p.next(),step:p.next())','note(1)','stop()'],
    'switch_args_positional':[r'note(2,1/2,1/4,\alt,(amp:0.4),2)','note(3)','stop()'],
    'switch_args_emit':[r'emit(1,1/2,\alt,(amp:0.25))','note(2,1,1/4)','stop()'],
    'switch_args_named':['note(amp:0.3,hold:1/8,degree:2,step:1/2)','note(4)','stop()'],
    'switch_args_pattern':[r'p=pattern([0.5,\alt,3,0.25])','note(step:p.next(),instrument:p.next(),degree:p.next(),hold:p.next())','note(2)','stop()'],
    'switch_args_rest':['note(1)','rest(beats:1/4)','wait(beats:1/2)','note(3)','stop()'],
    'switch_override_var':[r'v=\alt','note(1,instrument:v)','note(2)','stop()'],
    'switch_override_pattern':[r'p=pattern([\alt,\glass])','note(1,instrument:p.next(),hits:3)','note(2,instrument:p.next())','stop()'],
    'switch_override_order':[r'p=pattern([2,\alt,3,\glass])','note(p.next(),instrument:p.next())','note(p.next(),instrument:p.next())','stop()'],
    'switch_override_duration':[r'p=pattern([2,1/2,\alt,3,1,\glass])','note(p.next(),step:p.next(),instrument:p.next())','note(p.next(),step:p.next(),instrument:p.next())','stop()'],
    'switch_override_emit':[r'v=\alt','emit(2,instrument:v)','note(3)','stop()'],
    'switch_derive_math':['p=pattern([1,2,3,4])','note(p.next()*3+p.next())','note(10-p.next(),step:p.next()/4)','stop()'],
    'switch_derive_voice':[r'p=pattern([\glass,\alt])','q=p.reverse()','use(q.next())','note(1)','use(p.next())','note(2)','stop()'],
    'switch_derive_cursor':['p=pattern([1,2,3])','note(p.next())','q=p.rotate(1).reverse()','note(q.next())','note(p.next())','note(q.next())','stop()'],
    'switch_derive_index':['p=pattern([1,0])',r'bank=[\glass,\alt]','use(bank[p.next()])','note(1)','use(bank[p.next()])','note(2)','stop()'],
    'switch_pattern_direct':[r'p=pattern([\alt,\glass,\glass]).rotate(1).every(2,\reverse)']+['use(p.next())','note(2)']*3+['stop()'],
    'switch_pattern_bank':[r'bank=[\glass,\alt]',r'p=pattern(bank).stutter(2)','v=p.next()','use(v)','note(1)','stop()'],
    'switch_pattern_mix':[r'p=pattern([\alt,3,\glass,5])','use(p.next())','note(p.next())','use(p.next())','note(p.next())','stop()'],
    'switch_pattern_reset':[r'p=pattern([1,2,3]).every(2,\reverse).rotate(1)']+['note(p.next())']*6+['stop()'],
    'switch_list_cycle':[r'bank=[\alt,\glass]','use(bank[beat%2])','note(2,step:1)']+['']*5,
    'switch_list_copy':[r'v=\alt',r'bank=[v,\glass]',r'v=\glass','other=bank','use(other[0])','note(2)','stop()'],
    'switch_list_flow':[r'bank=[\alt,\glass]',r'flow(world.cell(0,1),\right,2)','use(bank[0])','note(4)','stop()'],
    'switch_list_path':[r'pathList=[\left,\right]',r'flow(world.cell(1,1),\right,4,path:pathList)','stop()'],
    'switch_symbol':[r'v=\alt','use(v)','note(1)',r'v=\glass','use(instrument:v)','note(2)','stop()'],
    'switch_symbol_copy':[r'v=\alt','w=v','v=3','use(w)','note(v)','stop()'],
    'switch_symbol_flow':[r'v=\alt',r'flow(world.cell(0,1),\right,1)','use(v)','note(4)','stop()'],
    'switch_symbol_curve':[r'c=\accelerate',r'flow(cell(0,1),\right,4,curve:c)','stop()'],
    'switch_away':[r'mod(\l,triangle(1))',r'modulate(\amp,\l,0,1)',r'use(\alt)','wait(1/8)',r'use(\glass)','wait(1/8)','emit(1)','stop()'],
    'switch_back':[r'mod(\l,triangle(1))',r'modulate(\amp,\l,0,1)',r'use(\alt)','wait(1/32)',r'use(\glass)','wait(1/8)','emit(1)','stop()'],
    'stroke_wave':[r'mod(\l,sine(1))',r'modulate(\amp,\l,0,1)','note(1,hits:3,step:3/32)',r'unmod(\amp)','note(2,step:1/32)','note(3,step:1/8)','stop()'],
    'set_during_ramp':[r'ramp(\amp,from:0.1,to:0.7,beats:1)','rest(1/2)','set(amp:0.2)','note(1,step:1/2)','note(2,step:1/4)','set(amp:0.4)','note(3)','stop()'],
    'wave':[r'mod(\a,smoothRandom(2,seed:42))','note(1,amp:a)','note(2,amp:a)','note(3,amp:a)'],
}
for case in ('auto_sweep','auto_end','auto_long','auto_held','auto_roll','auto_mod','auto_groove','rollreply','rollreply_short','query_last','query_density','query_self','query_age','lookup','loud','rate','pitch','atbeat','interleave','reassign','changed','pattern','when','quiet','off','order','part'):
    cases['listen_reverse_'+case]=cases['listen_'+case]
    cases['listen_song_'+case]=cases['listen_'+case]
cases['listen_song_delayed']=cases['listen_interleave']
with tempfile.TemporaryDirectory() as folder:
    for name,commands in cases.items():
        doc=json.loads(Path('examples/first-steps.json').read_text())
        doc['bindings'][0]['file']=str(Path('examples',doc['bindings'][0]['file']).resolve())
        if name=='switch_poly_flow':doc['grid']['width']=doc['sequences'][0]['width']=len(commands)
        if name.startswith('switch_'):
            doc['bindings'].append(dict(doc['bindings'][0],id='alt'))
        if name.startswith('switch_answer_pool'):doc['bindings'][1]['defaults']=dict(doc['bindings'][0]['defaults'],amp=0.18,cutoff=1000)
        if name.startswith('switch_answer_'):doc['bindings'][1]['pitch']=dict(mode='nTet',rootHz=432,divisions=19,period=3,control='freq')
        if name.startswith('switch_tuning_'):
            mode=name.split('_')[2]
            pitch=dict(mode=mode,control='freq')
            if mode in ('ratio','table','nTet','scaleDegree'):pitch['rootHz']=432
            if mode in ('table','scaleDegree'):pitch.update(ratios=[1,1.25,1.5],period=3)
            if mode=='nTet':pitch.update(divisions=19,period=3)
            doc['bindings'][1]['pitch']=pitch
        doc['regions']=[dict(id='riff',x=0,y=1,width=4,height=1)]
        doc['grid']['height']=2
        doc['cells']=[dict(x=i,y=y,source=v) for y,line in enumerate((commands,['note(1)','note(2)','note(3)','note(4)'])) for i,v in enumerate(line)]
        if name.startswith('evolanes_'):
            doc['sequences'][0]['height']=2
            writer=0 if name in ('evolanes_same','evolanes_local') else 1
            doc['playheads'][0]['id']=1-writer
            doc['playheads'].append(dict(doc['playheads'][0],id=writer,y=1))
            line=['evolve(light:[1,5],over:4)','wait(2)','evolve(light:[5,1],over:12)','stop()']
            if name in ('evolanes_section','evolanes_entry','evolanes_reset'):
                line=['wait(8)','stop()']
                doc['song']=dict(beatsPerBar=4,scenes={'A':[0,1],'B':[0,1]},
                    entryCells={'A':{'1':'evolve(light:[0,4])'},'B':{'1':'evolve(light:[5,1])'}},
                    timeline=[dict(scene='A',beats=2),dict(scene='B',beats=2)])
                if name=='evolanes_reset':
                    doc['song']['entryCells']={'A':{'1':'evolve(light:[1/4,1/2],over:8)'}}
                if name=='evolanes_entry':
                    doc['song']['entryCells']['A']['0']='evolve(light:[3,5])'
                    doc['playheads'].reverse()
            doc['cells']=doc['cells'][:-4]+[dict(x=i,y=1,source=v) for i,v in enumerate(line)]
        if name.startswith('randsec_'):
            first=r'evolve(light:[rand(7),rand(7)],over:1)'
            entry={'randsec_ramp':first,'randsec_parent':r'section(\B,inherit:\A,transpose:rand(5))',
                   'randsec_density':r'section(\B,density:3/2)','randsec_chord':r'section(\B,density:3/2)'}[name]
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},
                entryCells={'A':{'0':first},'B':{'0':entry}},
                timeline=[dict(scene='B',beats=6)])
        if name.startswith('redirect_parent_'):
            parent=r'\A' if name.endswith('_fixed') else 'p.next()' if name.endswith('_pattern') else 'p'
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0],'C':[0]},
                entryCells={'A':{'0':r'flow(world.cell(0,1),\right,2)'},'B':{'0':r'section(\B,inherit:'+parent+')'}},
                timeline=[dict(scene='C',beats=2),dict(scene='B',beats=5)])
        if name.startswith('inherit_'):
            child={'inherit_positional':r'section(\B,\A,2,2)',
                   'inherit_chain':r'set(amp:0.2);section(\B,inherit:\A,transpose:2,density:2)',
                   'inherit_over':r'section(\B,inherit:\A,transpose:2,density:2)',
                   'inherit_space':r' section ( \B, inherit: \A, transpose:2, density:2 )'}[name]
            parent='evolve(light:[0,4],over:1)' if name=='inherit_over' else 'evolve(light:[0,4])'
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},
                entryCells={'A':{'0':parent},'B':{'0':child}},
                timeline=[dict(scene='A',beats=2),dict(scene='B',beats=2)])
        if name.startswith('switch_replay_section'):
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},
                entryCells={'B':{'0':r'section(\B,inherit:\A,transpose:2,density:2)'}},
                timeline=[dict(scene='A',beats=4),dict(scene='B',beats=8)])
            if name.endswith(('_fraction','_mask')):
                doc['song']['entryCells']['B']['0']=doc['song']['entryCells']['B']['0'].replace('density:2','density:3/2')
        if name.startswith('recap_remote'):
            doc['grid']['height']=doc['sequences'][0]['height']=3
            doc['playheads'] += [dict(doc['playheads'][0],id=i,y=i) for i in (1,2)]
            if name.endswith('_rev'):doc['playheads'].reverse()
            doc['cells']=doc['cells'][:-4]
            for y,line in enumerate((['note(3)','a=capture(melody,0,1,lanes:[1])','b=a.follow([6])','play([a,b].interleaveY())','stop()'],['wait(4)','stop()']),1):
                doc['cells'] += [dict(x=x,y=y,source=v) for x,v in enumerate(line)]
        if name.startswith('recap_split'):
            doc['grid']['width']=doc['sequences'][0]['width']=4
            doc['sequences'][0]['height']=2
        if name.startswith('switch_lanes_'):
            doc['sequences'][0]['height']=2
            doc['playheads'].append(dict(doc['playheads'][0],id=1,y=1))
            for cell,source in zip(doc['cells'][-4:],[r'note(5,instrument:\alt,amp:0.5)',r'note(6,instrument:\alt,amp:0.6)','stop()','']):
                cell['source']=source
            if name=='switch_lanes_fraction':
                for cell,source in zip(doc['cells'][-4:],['wait(1/10)','wait(1/5)',r'note(5,instrument:\alt,amp:0.5)','stop()']):
                    cell['source']=source
            if name=='switch_lanes_chord':doc['cells'][-4]['source']=r'note([5,7],instrument:\alt,amp:0.5)'
        if name.startswith('chain_'):
            doc['grid']['height']=doc['sequences'][0]['height']=3
            doc['playheads'] += [dict(doc['playheads'][0],id=i,y=i) for i in (1,2)]
            doc['cells']=doc['cells'][:-4]
            for y,line in enumerate(([r'when(2,\onset,{note(triggerDegree+1,hold:2)})','rest(12)','stop()'],
                                     ['rest(1)','note(3)','stop()']),1):
                doc['cells'] += [dict(x=x,y=y,source=v) for x,v in enumerate(line)]
        if name.startswith('chain_cascade'):
            doc['cells'][-6]['source']=r'when(2,\onset,{note(triggerDegree+1,hits:5,step:10,amp:[0.1,0.2,0.3,0.4,0.5])})'
            if name!='chain_cascade':doc['playheads'].reverse()
            if name=='chain_cascade_song':
                doc['song']=dict(beatsPerBar=4,scenes={'All':[0,1,2]},timeline=[dict(scene='All',beats=32)])
        if name.startswith('chain_unison'):
            doc['playheads'].reverse()
            doc['cells'][-6]['source']='rest(1)'
            doc['cells'][-5]['source']='note(5)'
        if name in ('wave_arg_shared','wave_arg_swap','wave_arg_controls'):
            doc['sequences'][0]['height']=2
            doc['playheads'].append(dict(doc['playheads'][0],id=1,y=1))
            if name=='wave_arg_swap':doc['playheads'].reverse()
            for cell,source in zip(doc['cells'][-4:],[r'mod(\l,triangle(4))','wait(2)',r'mod(\l,triangle(2))','stop()']):
                cell['source']=source
        if name.startswith('switch_write_'):
            doc['sequences'][0]['height']=2
            doc['playheads'].append(dict(doc['playheads'][0],id=1,y=1))
            if name.endswith('_rev'): doc['playheads'].reverse()
            if name.endswith('_first'):
                doc['playheads'][0]['id']=1
                doc['playheads'][1]['id']=0
            delay='wait(1)' if 'same' in name else 'wait(16)' if name.endswith('_late') else 'wait(1/2)'
            writer=[delay,r'world.cell(1,0).set(\instrument,\alt)',r'world.cell(2,0).set(\degree,6)','stop()']
            if name.endswith('_shift'):writer[1:3]=['world.cell(1,0).transpose(5)','world.cell(2,0).transpose(7)']
            if name.endswith('_place'):writer=[delay,'place(world.region(3,1,1,1),into:region(1,0,1,1))','stop()','note(5)']
            if name.startswith('switch_write_fraction'):
                if name.endswith('_first'):
                    writer=['wait(1/10)','wait(200000001/1000000000)' if 'after' in name else 'wait(1/5)',writer[1],'stop()']
                else:
                    writer=['wait(299999999/1000000000)' if 'before' in name else 'wait(3/10)',writer[2],'stop()','']
            for cell,source in zip(doc['cells'][-4:],writer):cell['source']=source
        if name.startswith('switch_write_multi_'):
            doc['grid']['height']=doc['sequences'][0]['height']=3
            doc['playheads'].append(dict(doc['playheads'][0],id=2,y=2))
            later=['wait(3/4)','world.cell(1,0).transpose(2)','stop()']
            earlier=['wait(1/4)','world.cell(1,0).transpose(5)','stop()']
            if name.endswith('_reset'):later[1]='world.cell(1,0).replace({note(4)})'
            if name.endswith('_copy'):later[1]='place(world.region(1,0,1,1),into:region(2,0,1,1))'
            if name.endswith('_voice'):
                earlier[1]=r'world.cell(1,0).set(\instrument,\alt)'
                later[1]=r'world.cell(1,0).set(\degree,5)'
            if name.endswith('_relay'):
                later=['wait(3/4)']+['world.cell(1,0).transpose(1)','wait(1)']*12+['stop()']
                earlier=['wait(1/4)']+['world.cell(1,0).transpose(-1)','wait(1)']*12+['stop()']
                doc['grid']['width']=doc['sequences'][0]['width']=len(later)
            doc['cells']=doc['cells'][:-4]
            for y,line in enumerate((later,earlier),1):
                doc['cells'] += [dict(x=x,y=y,source=v) for x,v in enumerate(line)]
        if name.startswith('shared_clock_'):
            doc['sequences'][0]['height']=2
            doc['playheads'].append(dict(doc['playheads'][0],id=1,y=1))
            if name.endswith('_rev'): doc['playheads'].reverse()
            if name.endswith('_first'):
                doc['playheads'][0]['id']=1
                doc['playheads'][1]['id']=0
            writer=[r'harmony(\song,60,\major)','wait(2)',r'harmony(\song,57,\minor)','stop()']
            if 'groove' in name: writer=[r'groove(\g,swing:0.6)','wait(2)',r'groove(\g,swing:0.7)','stop()']
            if name.startswith('shared_clock_fraction'):writer[1]='wait(3/10)'
            if name.endswith('_late'):writer[1]='wait(16)'
            for cell,source in zip(doc['cells'][-4:],writer):cell['source']=source
        if name.startswith('shared_clock_entry_'):
            for cell,source in zip(doc['cells'][-4:],['wait(8)','stop()','stop()','stop()']):cell['source']=source
            first,second=r'harmony(\song,60,\major)',r'harmony(\song,57,\minor)'
            if 'wave' in name:first,second=r'mod(\l,triangle(4))',r'mod(\l,sine(8))'
            if 'groove' in name:first,second=r'set(amp:0.1);groove(\g,swing:0.6)',r'groove(\g,swing:0.7)'
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0,1],'B':[0] if name.endswith('_off') else [0,1]},
                entryCells={'A':{'1':first},'B':{'1':second}},
                timeline=[dict(scene='A',beats=2),dict(scene='B',beats=2)])
        if name.startswith('listen_'):
            doc['sequences'][0]['height']=2
            doc['playheads'].insert(0,dict(doc['playheads'][0],id=1,y=1))
            if name.startswith(('listen_reverse_','listen_song_')):doc['playheads'].reverse()
            if name.startswith('listen_song_'):
                doc['song']=dict(beatsPerBar=4,scenes={'Both':[0,1]},timeline=[dict(scene='Both',beats=32)])
            if name=='listen_song_delayed':
                doc['song']['scenes']['Intro']=[]
                doc['song']['timeline']=[dict(scene='Intro',beats=4),dict(scene='Both',beats=28)]
            for cell,source in zip(doc['cells'][-4:],['rest(1)','note(4,step:8)','note(7,step:3)','stop()']):
                cell['source']=source
        if name=='listen_clock_section':doc['song']=dict(beatsPerBar=4,scenes={'Both':[0,1]},timeline=[dict(scene='Both',beats=32)])
        if name=='listen_clock_late':doc['cells'][-3]['source']='note(4,step:16)'
        if name.startswith('listen_harmony_'):
            doc['bindings'].append(dict(doc['bindings'][0],id='alt',pitch=dict(mode='nTet',rootHz=432,divisions=19,period=3,control='freq')))
            writer=[r'harmony(\song,60,\major)','wait(1)','note(4,step:16)' if name.endswith('_late') else 'note(4,step:8)',r'harmony(\song,57,\minor)','note(7,step:3)','stop()']
            doc['cells']=doc['cells'][:-4]+[dict(x=x,y=1,source=v) for x,v in enumerate(writer)]
        if name.startswith('listen_harmony_conductor'):
            doc['grid']['height']=doc['sequences'][0]['height']=3
            doc['playheads'].append(dict(doc['playheads'][0],id=2,y=2))
            if name.endswith('_rev'):doc['playheads'].reverse()
            if name.endswith('_song'):
                doc['song']=dict(beatsPerBar=4,scenes={'All':[0,1,2]},timeline=[dict(scene='All',beats=32)])
            doc['cells']=[c for c in doc['cells'] if c['y']==0]
            for y,line in enumerate((['wait(1)','note(4,step:8)','note(7,step:3)','stop()'],
                                    [r'harmony(\song,60,\major)','wait(9)',r'harmony(\song,57,\minor)','stop()']),1):
                doc['cells'] += [dict(x=x,y=y,source=v) for x,v in enumerate(line)]
        if name=='switch_defaults_hits':
            doc['bindings'][1]['controls']=dict(doc['bindings'][1]['controls'],hits={'min':0,'max':8})
        if name=='leading_nested':
            doc['grid']['height']=3
            doc['cells'][-4]['source']=r'flow(world.cell(0,2),\right,1,transpose:7)'
            doc['cells'].append(dict(x=0,y=2,source='chord(4,step:1,voiceLead:true)'))
        if name=='leading_flow':
            doc['cells'][-4]['source']='chord(4,step:1,voiceLead:true)'
        if name=='switch_record_flow':
            doc['cells'][-4]['source']='emit(1,amp:0.1)'
            doc['cells'][-3]['source']='set(params:(amp:0.6))'
            doc['cells'][-2]['source']='note(2,step:1,amp:0.1)'
        if name=='record_params_flow':
            doc['cells'][-4]['source']='emit(1,params:r)'
            doc['cells'][-3]['source']='r=(amp:0.6)'
            doc['cells'][-2]['source']='note(2,step:1,params:r)'
        if name=='switch_defaults_flow':
            doc['cells'][-4]['source']='set(1/2,1/8,(amp:0.45))'
        if name.startswith('entryarg_'):
            cmd={'entryarg_cell':r'flow(world.cell(y:1,x:0),\right,2)',
                 'entryarg_pattern':r'flow(world.cell(0,1),\right,p.next(),transpose:p.next())',
                 'entryarg_reverse':r'flow(from:world.cell(p.next(),1),direction:\right,beats:p.next(),transpose:p.next())'}[name]
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},entryCells={'B':{'0':cmd}},
                timeline=[dict(scene='A',beats=1),dict(scene='B',beats=6)])
        if name.startswith('clocktail_'):
            doc['cells'][-4]['source']='stop()' if name.endswith('_stop') else 'wait(6)'
            if name in ('clocktail_nested','clocktail_parent'):
                doc['grid']['height']=3
                doc['cells'].append(dict(x=0,y=2,source='wait(5)'))
                line=[r'rampCounter(\flowStep,to:5,beats:3)' if name.endswith('_parent') else 'wait(1)',
                      r'flow(world.cell(0,2),\right,3)','note(flowStep,step:1)','stop()']
                for cell,v in zip(doc['cells'][-5:-1],line):cell['source']=v
            if name.endswith('_entry'):
                doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},
                    entryCells={'B':{'0':r'flow(world.cell(0,1),\right,5)'}},
                    timeline=[dict(scene='A',beats=1),dict(scene='B',beats=10)])
        if name.startswith('counter_'):
            source={
                'counter_mask':[r'rampCounter(\flowStep,to:6,beats:3)','mask([1,0],{note(1,step:1)})','mask([1,0],{note(2,step:1)})','mask([1,0],{note(3,step:1)})'],
                'counter_parent':['note(n,step:1)','note(n,step:1)'],
                'counter_child':['wait(1)',r'rampCounter(\n,to:8,beats:3)','note(n,step:1)'],
                'counter_reset':['note(n,step:1)',r'cancelReset(\n)','n=3','note(n,step:1)'],
                'counter_entry':['note(flowStep,step:1)','note(8*flowProgress,step:1)',r'resetCounter(\flowProgress)','note(flowProgress,step:2)'],
                'counter_nested':[r'rampCounter(\flowStep,to:6,beats:2)','note(flowStep,step:1)',r'flow(world.cell(0,2),\right,1)','note(flowStep,step:2)'],
            }
            for cell,command in zip(doc['cells'][-4:],source[name]):
                cell['source']=command
            if name=='counter_entry':
                doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},
                    entryCells={'B':{'0':r'flow(world.cell(0,1),\right,4,curve:[3,1])'}},
                    timeline=[dict(scene='A',beats=4),dict(scene='B',beats=8)])
            if name=='counter_nested':
                doc['grid']['height']=3
                doc['cells'].append(dict(x=0,y=2,source='note(flowStep,step:1)'))
        if name.startswith('automation_'):
            source={
                'automation_return':['wait(1)',r'ramp(\amp,from:0.1,to:0.7,beats:3/2)','note(2,step:1,hits:2)','stop()'],
                'automation_replace':['note(1,step:1)',r'ramp(\amp,to:0.7,beats:2)','note(2,step:1)','stop()'],
                'automation_wave':['note(1,step:1,hits:2)','note(2,step:1,hits:2)','stop()','stop()'],
            }
            for cell,command in zip(doc['cells'][-4:],source[name]):
                cell['source']=command
        if name=='deep_flow':
            doc['grid']['height']=33
            doc['cells']=doc['cells'][:-4]
            for y in range(1,33):
                source=rf'flow(world.cell(0,{y+1}),\right,1)' if y<32 else 'note(3,step:1)'
                doc['cells'].append(dict(x=0,y=y,source=source))
        if name=='switch_symbol_curve':
            doc['sequences'][0]['height']=2
        if name=='pat_alias_flow':
            doc['cells'][-4]['source']='note(q.next(),step:1)'
        if name=='switch_list_flow':
            for cell,source in zip(doc['cells'][-4:],['use(bank[0])','note(2,step:1)',r'bank=[\glass,\alt]','note(3,step:1)']):
                cell['source']=source
        if name=='switch_symbol_flow':
            for cell,source in zip(doc['cells'][-4:],['use(v)',r'v=\glass','note(2,step:1)','stop()']):
                cell['source']=source
        if name=='switch_flow':
            doc['sequences'][0]['height']=2
            for cell,source in zip(doc['cells'][-4:],[r'use(\alt)','set(hold:3/4,step:1/2,amp:0.35)','n=n+2','note(n,step:1)']):
                cell['source']=source
        if name=='switch_nested':
            doc['grid']['height']=doc['sequences'][0]['height']=3
            doc['cells'][-4]['source']=r'flow(world.cell(0,2),\right,1)'
            doc['cells'][-3]['source']='note(n,step:1)'
            inner=[r'use(\alt)','set(hold:3/4,step:1/2,amp:0.35)','n=n+2','note(n,step:1)']
            doc['cells'].extend(dict(x=i,y=2,source=v) for i,v in enumerate(inner))
        if name=='redirect_state':
            doc['bindings'].append(dict(doc['bindings'][0],id='alt'))
            for cell,source in zip(doc['cells'][-4:],['note(3,step:2,hold:1)',r'use(\alt)','set(amp:0.8)','note(4,step:2)']):
                cell['source']=source
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},
                entryCells={'B':{'0':r'flow(world.cell(3,1),\right,1)'}},
                timeline=[dict(scene='A',beats=1),dict(scene='B',beats=4)])
        if name=='redirect':
            doc['sequences'][0]['height']=2
            doc['cells'][-4]['source']='note(2,step:4,hits:8)'
            doc['cells'][-3]['source']='note(3,step:4)'
            doc['song']=dict(beatsPerBar=4,scenes={'A':[0],'B':[0],'C':[0],'D':[]},
                entryCells={'B':{'0':r'flow(cell(0,1),\right,4)'}},
                timeline=[dict(scene='A',beats=1),dict(scene='B',beats=1),
                          dict(scene='C',beats=2,overrides={'0':dict(enabled=True,source=r'flow(cell(1,1),\left,sectionLength/2)')}),
                          dict(scene='D',beats=1)])
        if name.startswith('route_'):
            doc['song']=dict(beatsPerBar=4,scenes={'Lead':[0],'Turn':[0]},
                entryCells={'Turn':{'0':r'flow(world.cell(0,1),\right,4)'}},
                timeline=[dict(scene='Lead',beats=4),dict(scene='Turn',beats=28)])
            routes={
                'route_dynamic_relative':r'flow(here.offset(0,1),\right,4)',
                'route_dynamic_alias':r'flow(dest,d,4)',
                'route_dynamic_path':r'flow(world.cell(1,1),e,4,path:[d,e])',
                'route_curve':r'flow(cell(0,1),\right,4,curve:[3,1])',
                'route_path':r'flow(from:world.cell(0,1),direction:\right,beats:4,path:[\right,\left],cells:3,transpose:5)',
                'route_reverse':r'flow(world.cell(3,1),\right,4,reverse:true,curve:\accelerate)',
            }
            if name in routes:
                doc['sequences'][0]['height']=2
                doc['song']['entryCells']['Turn']['0']=routes[name]
                for i,cell in enumerate(doc['cells'][-4:]):
                    cell['source']=f'note({i+1},step:1,hold:1/2,hits:2)'
            else:
                doc['cells'][-4]['source']='note(3,step:3)'
                doc['cells'][-3]['source']=dict(route_stop='stop()',route_wait='wait(12)',
                    route_roll='note(4,step:4,hits:8)')[name]
        path=Path(folder,name+'.json')
        path.write_text(json.dumps(doc))
        ref=subprocess.check_output([original,'trace',path,'--beats','32'],text=True)
        voices=[v['binding'] for v in map(json.loads,ref.splitlines())]
        expected=[tuple(float(Fraction(v.get(k,0))) for k in ('beat','degree','hold','semitones')) +(float(Fraction(dict(v['controls'])['amp'])),) for v in map(json.loads,ref.splitlines())]
        for flags in ([],['--trace-stream']):
            raw=subprocess.check_output([native,'--check','--trace-instruments',*flags,'--trace-files',path],text=True)
            bindings=[line.split()[6] for line in raw.splitlines() if line.startswith(name+' ')]
            if name.startswith(('switch_tuning_', 'shared_clock_', 'listen_harmony_', 'switch_answer_')):
                bank={b['id']:b for b in doc['bindings']}
                hz=[mapped_pitch(bank[v['binding']],Fraction(v['degree']),Fraction(v.get('semitones',0))) for v in map(json.loads,ref.splitlines())]
                native_hz=[float(line.split()[7]) for line in raw.splitlines() if line.startswith(name+' ')]
                if len(hz)!=len(native_hz) or any(not math.isclose(x,y,rel_tol=1e-8,abs_tol=1e-8) for x,y in zip(hz,native_hz)):
                    raise RuntimeError((name,hz,native_hz))
            expected_controls=[{k:float(Fraction(v)) for k,v in event['controls']} for event in map(json.loads,ref.splitlines())]
            actual_controls=[{k:float(v) for k,v in (item.split('=',1) for item in line.split()[8:])} for line in raw.splitlines() if line.startswith(name+' ')]
            for index,(want,got) in enumerate(zip(expected_controls,actual_controls)):
                if want.keys()!=got.keys() or any(abs(want[k]-got[k])>1e-7 for k in want):
                    raise RuntimeError((name,flags,index,want,got))
            if voices!=bindings:
                raise RuntimeError((name,voices[:10],bindings[:10]))
            actual=[tuple(map(float,line.split()[2:6])) +(float(dict(item.split('=') for item in line.split()[8:])['amp']),) for line in raw.splitlines() if line.startswith(name+' ')]
            if not expected or len(actual)!=len(expected) or any(abs(a-b)>1e-7 for pair in zip(actual,expected) for a,b in zip(*pair)):
                raise RuntimeError((name,len(expected),len(actual),next(((i,a,b) for i,(a,b) in enumerate(zip(expected,actual)) if any(abs(x-y)>1e-7 for x,y in zip(a,b))),None)))
            print(name,flags,len(actual),'matched')
