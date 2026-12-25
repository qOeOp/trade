import math
def m(r):
    n=len(r)
    if n<2: return None
    e=p=1;dd=0
    for x in r: e*=1+x; p=max(p,e); dd=max(dd,1-e/p)
    mu=sum(r)/n; s=math.sqrt(sum((x-mu)**2 for x in r)/(n-1))
    return (max(e,0)**(365/n)-1, dd, mu/s*math.sqrt(365) if s else 0,n)
