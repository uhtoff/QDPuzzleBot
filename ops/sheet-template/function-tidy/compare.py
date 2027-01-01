import sys
sys.path.insert(0,'.')
from bot.utils.gsheets import get_sheet
S=sys.argv[1]; ID=open(S+'/id').read().strip(); sh=get_sheet()
g=lambda i:sh.values().get(spreadsheetId=i,range="REFERENCE").execute().get("values",[])
a,b=g(sys.argv[2]),g(ID)
gone=set([163,186,188,195,197]+list(range(220,227))+[243,244,245,263,266])
m=[n for n in range(1,len(a)+20) if n not in gone]; nd=same=0
col=lambda c:chr(65+c) if c<26 else 'A'+chr(39+c)
for new,old in enumerate(m,1):
    x=a[old-1] if old<=len(a) else []; y=b[new-1] if new<=len(b) else []
    for c in range(max(len(x),len(y))):
        p=x[c] if c<len(x) else ''; q=y[c] if c<len(y) else ''
        if p==q: same+=bool(p)
        elif c!=5: nd+=1; print(f"{col(c)} old{old}/new{new}: {p[:70]!r} -> {q[:70]!r}")
print('same',same,'different',nd,'(formula-text column F left out)')
print('errors in new:',[(r+1,col(c),v) for r,l in enumerate(b) for c,v in enumerate(l) if v.startswith('#') and v[1:2].isupper()],'in old:',[(r+1,col(c),v) for r,l in enumerate(a) for c,v in enumerate(l) if v.startswith('#') and v[1:2].isupper()])
