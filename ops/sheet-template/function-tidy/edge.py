import sys,json,time
sys.path.insert(0,'.')
from bot.utils.gsheets import get_sheet
S=sys.argv[1]; ID=open(S+'/id').read().strip(); sh=get_sheet(); O=json.load(open(S+'/new/map.json'))["old"]
o=lambda n,a:"="+O[n].replace("\n"," ")+f"({a})"
T=[]
def t(l,f): T.append((l,f))
for s in ['"What?"','"A*B"','"a test?"','".- / -..."','"3, 4!"']:
    t("new MORSE "+s,f"=MORSE({s})"); t(" old BFG_MORSE",o("BFG_MORSE",s)); t(" old TO",o("MORSE_TO",s)); t(" old FROM",o("MORSE_FROM",s))
for s in ['"The Quick"','"well-known"','""','"ABC]"']:
    t("new MISSING "+s,f"=MISSING_LETTERS({s})"); t(" old",o("MISSING_LETTERS",s))
for s in ['"Potato"','"QU?Z"','"two words"','""','"A1!"']:
    t("new SCRABBLE "+s,f"=SCRABBLE({s})"); t(" old",o("SCRABBLE",s))
for s in ['"Hi There"','"⠓⠊/⠞⠓⠑⠗⠑"','"⠓⠊⠀⠞⠓"','"⠼⠁"','"125 24 0 2345"','12','"12346 1"','""','BRAILLE("the quick brown fox jumps over a lazy dog")','"AB!"']:
    t("new BRAILLE "+s,f"=BRAILLE({s})")
    if 'BRAILLE(' not in s: t(" old BRAILLE",o("BRAILLE",s)); t(" old BFG",o("BFG_BRAILLE",s))
for s in ['"Route 66"','"Don\'t Stop"','"MERRY-GO-ROUND"']:
    t("ENUMERATE "+s,f"=ENUMERATE({s})"); t(" old BFG",o("BFG_ENUMERATE",s))
for n in (0,5,10): t(f"FACT {n}",f"=FACT({n})"); 
t("VIG",'=VIGENERE_DECRYPT(VIGENERE_ENCRYPT("ATTACK AT DAWN","LEMON"),"LEMON")'); t("BASE",'=BASE_10(BASE_N(10,-2),-2)')
g=sh.batchUpdate(spreadsheetId=ID,body={"requests":[{"addSheet":{"properties":{"title":"edge check"}}}]}).execute()["replies"][0]["addSheet"]["properties"]["sheetId"]
try:
    sh.values().update(spreadsheetId=ID,range="'edge check'!A1",valueInputOption="USER_ENTERED",body={"values":[[f] for _,f in T]}).execute(); time.sleep(3)
    r=sh.values().get(spreadsheetId=ID,range=f"'edge check'!A1:A{len(T)}").execute().get("values",[])
    for i,(l,_) in enumerate(T): print(l,'=>',repr(r[i][0]) if i<len(r) and r[i] else "''")
finally: sh.batchUpdate(spreadsheetId=ID,body={"requests":[{"deleteSheet":{"sheetId":g}}]}).execute()
