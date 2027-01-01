import json,re,sys,time
sys.path.insert(0,'.')
from bot.utils.gsheets import get_sheet
S=sys.argv[1]; M=json.load(open(S+'/new/map.json')); O,N=M["old"],M["new"]
def body(f,arg):
    m=re.fullmatch(r'LAMBDA\('+arg+r',\s*(.*)\)',f.replace("\r\n"," ").replace("\n"," "),re.S); return m[1]
def rep(t,a,b): assert t.count(a)==1,(a,t.count(a)); return t.replace(a,b)
esc=lambda x:f'REGEXREPLACE({x},"([?*~])","~$1")'
B={}
B["BFG_MORSE"]=("str",body(N["MORSE"],"str"))
B["MORSE_TO"]=("cell",rep(body(O["MORSE_TO"],"cell"),'SUBSTITUTE(MID(UPPER(CELL),SEQUENCE(LEN(UPPER(CELL))),1),"?","~?")',esc('MID(UPPER(CELL),SEQUENCE(LEN(UPPER(CELL))),1)')))
B["MISSING_LETTERS"]=("cell","BFG_LETTER_NOT(cell)")
B["SCRABBLE"]=("cell",rep(body(O["SCRABBLE"],"cell"),'MID(UPPER(CELL),SEQUENCE(LEN(CELL)),1)',esc('MID(UPPER(CELL),SEQUENCE(LEN(CELL)),1)')))
B["BFG_SCRABBLE_TILE"]=("str",rep(body(O["BFG_SCRABBLE_TILE"],"str"),'VLOOKUP(str,','VLOOKUP('+esc('str')+','))
B["BRAILLE"]=("cell",body(N["BRAILLE"],"cell"))
json.dump({k:{"arg":a,"formula":"="+b} for k,(a,b) in B.items()},open(S+'/small.json','w'),ensure_ascii=False)
T=[]
args={"BFG_MORSE":['"What?"','"A*B"','"sos 1!"','".- / -..."'],"MORSE_TO":['"What?"','"A*B"','"sos 1!"','"A~B"'],
"SCRABBLE":['"Potato"','"QU?Z"','"two words"','"A*1~"','"quiz"'],"BFG_SCRABBLE_TILE":['"?"','"Q"','"q"','"*"','""','"7"'],
"BRAILLE":['"HI THERE"','"⠓⠊/⠞⠓⠑⠗⠑"','"125 24 0 2345"','"UVWXYZ"']}
for k,l in args.items():
    for s in l:
        a,b=B[k]; T+=[(f"{k} {s} new",f"=LAMBDA({a},{b})({s})"),("   old","="+O[k].replace("\n"," ")+f"({s})")]
ID=open(S+'/id').read().strip(); sh=get_sheet()
g=sh.batchUpdate(spreadsheetId=ID,body={"requests":[{"addSheet":{"properties":{"title":"small fix check"}}}]}).execute()["replies"][0]["addSheet"]["properties"]["sheetId"]
try:
    sh.values().update(spreadsheetId=ID,range="'small fix check'!A1",valueInputOption="USER_ENTERED",body={"values":[[f] for _,f in T]}).execute(); time.sleep(3)
    r=sh.values().get(spreadsheetId=ID,range=f"'small fix check'!A1:A{len(T)}").execute().get("values",[])
    for i,(l,_) in enumerate(T): print(l,'=>',r[i][0] if i<len(r) and r[i] else "''")
finally: sh.batchUpdate(spreadsheetId=ID,body={"requests":[{"deleteSheet":{"sheetId":g}}]}).execute()
