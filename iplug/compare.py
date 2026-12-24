"""Compare the two packaged CLIs, including control changes. Does not start audio."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("BOUSTRO_ROOT",HERE.parent))


def trace(app, relative):
    contents = ROOT/'dist'/app/'Contents'
    project = contents/'Resources/examples'/relative
    command = [contents/'MacOS/boustro','trace',project,'--controls']
    if not json.loads(project.read_text()).get('song'):
        command.extend(['--beats','32'])
    digest = hashlib.sha256()
    count = 0
    with subprocess.Popen(command,stdout=subprocess.PIPE) as child:
        for line in child.stdout:
            event=json.dumps(json.loads(line),sort_keys=True,separators=(',',':'))
            digest.update(event.encode()+b'\n')
            count+=1
        if child.wait():
            raise RuntimeError(f'{app} failed to trace {relative}')
    return count,digest.hexdigest()


if __name__=='__main__':
    scores=json.loads((HERE/'reference/contract.json').read_text())['scores']
    events=0
    for group,items in scores.items():
        for _,relative,_ in items:
            original=trace('boustro.app',relative)
            new=trace('boustro Metal.app',relative)
            print(relative,original[0],original[1],new==original,flush=True)
            assert new==original,relative
            events+=original[0]
    print(events,'events agree')
