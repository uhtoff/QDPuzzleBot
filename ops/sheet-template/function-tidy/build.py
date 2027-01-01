import os,csv,re,sys,zipfile,io,html,json
S=sys.argv[1]; sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from template_io import named_functions
xlsx=open(S+'/master/master.xlsx','rb').read()
F=dict(named_functions(xlsx)); assert len(F)==112
REMOVE="SCRABBLE ALPHABET MAKE_CROSSWORD CROSSWORD_LETTER BRACKET_SPLIT MISSING_LETTERS MORSE_TO MORSE_FROM BRAILLE BFG_LETTER_AND BFG_ENUMERATE ATOMIC INDEX_INTO_WORD ROTATE CYCLE_EXTRACT SORT_BY_LENGTHS BFG_FACTORIAL".split()
SPECIAL={"BFG_LETTER_NOT":"MISSING_LETTERS","BFG_FREQUENCY":"LETTER_COUNTS","BFG_XOR":"XOR_DIGITS","BFG_XOR_ITER":"XOR_DIGITS_ITER","BFG_PERIODIC":"ELEMENT_SPLITS","BFG_ROTATE":"ROTATE_RIGHT","TURN":"ROTATE_LEFT"}
ren={}
for n in F:
    if n in REMOVE: continue
    ren[n]=SPECIAL.get(n, n[4:] if n.startswith("BFG_") else n)
assert len(set(ren.values()))==len(ren),"clash"
# what a call to a removed function becomes (Reference only)
gone={"SCRABBLE":"SCRABBLE","ALPHABET":"ALPHABET","MAKE_CROSSWORD":"MAKE_CROSSWORD","MISSING_LETTERS":"MISSING_LETTERS","BRAILLE":"BRAILLE","MORSE_TO":"MORSE","MORSE_FROM":"MORSE","INDEX_INTO_WORD":"INDEX_INTO_SENTENCE","ROTATE":"CYCLE_STRING","SORT_BY_LENGTHS":"SORT_BY_LENGTH","BFG_FACTORIAL":"FACT"}
full={**ren,**gone}
call=re.compile(r'(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]*)(?=\()')
def sub(t,m): return call.sub(lambda k:m.get(k[1].upper(),k[1]) if m.get(k[1].upper(),k[1].upper())!=k[1].upper() else k[1],t)
new={}
for o,n in ren.items():
    for k in call.findall(F[o]): assert k.upper() not in REMOVE,(o,k)
    new[n]=sub(F[o],ren)
# MORSE: exact lookup, so ? and * are not wildcards
a="VLOOKUP(SPLIT_INTO_CELLS(str),{chars,morse},2,FALSE)"; assert a in new["MORSE"]
new["MORSE"]=new["MORSE"].replace(a,'VLOOKUP(REGEXREPLACE(SPLIT_INTO_CELLS(str),"([?*~])","~$1"),{chars,morse},2,FALSE)')
# BRAILLE: letters -> cells; dot numbers or cells -> letters
glyphs=re.search(r'"(A B K L[^"]*)"',F["BRAILLE"])[1]
print(repr(glyphs))
dots=new["BRAILLE"]                       # the BFG dot-number reader
body=re.fullmatch(r'LAMBDA\(string,\s*(.*)\)',dots,re.S)[1].replace("SPLIT(string,","SPLIT(text,")
new["BRAILLE"]=('LAMBDA(cell, LET(text,TO_TEXT(cell),glyphs,"'+glyphs+'",IF(LEN(text)=0,"",IF(REGEXMATCH(text,"^[0-9 ]+$"),'+body+
 ',IF(REGEXMATCH(text,"[\u2800-\u28FF]"),CONCATENATE(ARRAYFORMULA(LET(c,SPLIT_INTO_CELLS(text),n,UNICODE(c)-10240,IF((n<0)+(n>255),IF(c="/"," ",c),IF(n=0," ",IF(TRIM(MID(glyphs,n,1))="","?",MID(glyphs,n,1))))))),'
 'CONCATENATE(ARRAYFORMULA(IF(SPLIT_INTO_CELLS(text)=" ","/",IFERROR(CHAR(10240+FIND(UPPER(SPLIT_INTO_CELLS(text)),glyphs)),"")))))))))')
print(len(F),'->',len(new)); assert not [n for n in new if n.startswith("BFG")]
# workbook
z=zipfile.ZipFile(io.BytesIO(xlsx)); out=io.BytesIO()
defs="<definedNames>"+"".join(f'<definedName name="{n}">{html.escape(f)}</definedName>' for n,f in sorted(new.items()))+"</definedNames>"
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as d:
    for i in z.infolist():
        b=z.read(i.filename)
        if i.filename=='xl/workbook.xml':
            t=b.decode(); t,k=re.subn(r'<definedNames>.*</definedNames>',lambda m:defs,t,flags=re.S); assert k==1; b=t.encode()
        elif i.filename=='xl/worksheets/sheet1.xml':
            t=b.decode(); t=re.sub(r'(<f\b[^>]*>)(.*?)(</f>)',lambda m:m[1]+sub(m[2],full)+m[3],t,flags=re.S); b=t.encode()
        d.writestr(i,b)
open(S+'/new/master.xlsx','wb').write(out.getvalue())
# Reference: E,F,G,H,I = 4..8
R=list(csv.reader(open(S+'/master/reference.tsv',encoding='utf-8',newline=''),delimiter='\t'))
W=max(map(len,R)); R=[r+['']*(W-len(r)) for r in R]
def row(n,**k):
    for c,v in k.items(): R[n-1]["EFGHI".index(c)+4]=v
for r in R:
    for c,v in enumerate(r):
        if v.startswith(('=',';=')): r[c]=sub(v,full)
row(41,E='Braille, either direction: letters -> braille (letters only)',I='=BRAILLE(G41)')
row(44,E='Scrabble score ([ ] = double, { } = triple, ( ) = zero)')
row(45,E='Morse, either direction (works out which)'); row(46,E='Morse, either direction (works out which)')
row(88,E='Sort by length (letters and digits only)')
row(161,E='Braille, either direction: dot numbers -> letters (0 = space, contractions too)')
row(162,E='Braille, either direction: braille -> letters',F='=BRAILLE(CELL)',G='⠓⠊/⠞⠓⠑⠗⠑',I='=BRAILLE(G162)')
row(171,E='XOR two binary strings, digit by digit')
row(183,E="Factorial (Google's own)")
row(158,E='Many of these functions are by CREDIT_NAME, who wrote them as a set (their names used to start BFG_)')
blank=[163,186,188,195,197,220,243,263,266,277]
for n in blank: row(n,E='',F='',G='',H='',I='')
left=[(i+1,v[:80]) for i,r in enumerate(R) for v in r if re.search(r'BFG_|(?<!\w)(MORSE_TO|MORSE_FROM|ATOMIC|INDEX_INTO_WORD|SORT_BY_LENGTHS|CYCLE_EXTRACT|TURN|LETTER_AND)(?!\w)',v)]
print('left over',left)
csv.writer(open(S+'/new/reference.tsv','w',encoding='utf-8',newline=''),delimiter='\t',lineterminator='\n').writerows(R)
json.dump({"ren":ren,"new":new,"old":F,"blank":blank},open(S+'/new/map.json','w'))
