import json,subprocess
G=("v0.4","v0.5","v0.6","v0.7","v0.8","main")
def q(g,s): return json.loads(subprocess.run(["dolt","sql","-r","json","-q",s],cwd=f"/tmp/repro-7-20261225/clones/{g}",capture_output=True,text=True,check=True).stdout or "{}").get("rows",[])
