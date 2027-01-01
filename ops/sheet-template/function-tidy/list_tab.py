import sys,json
sys.path.insert(0,'.')
from bot.utils.gsheets import get_sheet
S=sys.argv[1]; ID=open(S+'/id').read().strip(); sh=get_sheet(); M=json.load(open(S+'/new/map.json')); ren=M["ren"]
merged=[("SCRABBLE, BFG_SCRABBLE","SCRABBLE","BFG formula: also takes [double], {triple} and (zero) tiles"),
("MORSE_TO, MORSE_FROM, BFG_MORSE","MORSE","BFG formula, either direction. Fixed: ? was encoded as the letter A"),
("BRAILLE, BFG_BRAILLE","BRAILLE","New formula joining the two. Takes letters, dot numbers or braille characters"),
("MISSING_LETTERS, BFG_LETTER_NOT","MISSING_LETTERS","BFG formula: the old one gave an error on hyphens and empty cells"),
("MAKE_CROSSWORD, BFG_MAKE_CROSSWORD","MAKE_CROSSWORD","BFG formula: tidies the answers first. Digits in answers are dropped"),
("CROSSWORD_LETTER, BFG_CROSSWORD_LETTER","CROSSWORD_LETTER","BFG formula (helper for MAKE_CROSSWORD)"),
("BRACKET_SPLIT, BFG_BRACKET_SPLIT","BRACKET_SPLIT","BFG formula (helper for MAKE_CROSSWORD)"),
("ALPHABET, BFG_ALPHABET","ALPHABET","Were identical"),
("BFG_COMMON_LETTERS, BFG_LETTER_AND","COMMON_LETTERS","Were identical"),
("PERIODIC, ATOMIC","PERIODIC","Were identical"),
("INDEX_INTO_SENTENCE, INDEX_INTO_WORD","INDEX_INTO_SENTENCE","Were identical"),
("CYCLE_STRING, ROTATE","CYCLE_STRING","Were identical"),
("CYCLIC_ORDER, CYCLE_EXTRACT","CYCLIC_ORDER","Were identical"),
("SORT_BY_LENGTH, SORT_BY_LENGTHS","SORT_BY_LENGTH","Keeps the text as typed; SORT_BY_LENGTHS also capitalised it and stripped punctuation"),
("ENUMERATE, BFG_ENUMERATE","ENUMERATE","Non-BFG formula: it counts digits. No brackets round the result"),
("BFG_FACTORIAL","FACT (Google's own)","Google already has this")]
why={"BFG_FREQUENCY":"Google already has a FREQUENCY","BFG_XOR":"Google already has an XOR","BFG_XOR_ITER":"Helper for XOR_DIGITS","BFG_PERIODIC":"PERIODIC is a different function","BFG_ROTATE":"Clockwise; pairs with ROTATE_LEFT","TURN":"Anticlockwise; pairs with ROTATE_RIGHT"}
used={x.strip() for a,_,_ in merged for x in a.split(",")}
A=[("Merged",)+m for m in merged]+[("New name",o,ren[o],w) for o,w in why.items()]
A+=[("BFG_ dropped",o,n,"") for o,n in sorted(ren.items()) if o!=n and o not in used and o not in why]
A+=[("No change",o,n,"") for o,n in sorted(ren.items()) if o==n and o not in used]
olds=[x.strip() for r in A for x in r[1].split(",")]
assert sorted(olds)==sorted(M["old"]),set(M["old"])^set(olds)
assert {r[2] for r in A}-{"FACT (Google's own)"}==set(M["new"])
from collections import Counter; print(Counter(r[0] for r in A))
g=sh.batchUpdate(spreadsheetId=ID,body={"requests":[{"addSheet":{"properties":{"title":"Proposed changes","index":0,"gridProperties":{"rowCount":len(A)+4,"columnCount":4,"frozenRowCount":3}}}}]}).execute()["replies"][0]["addSheet"]["properties"]["sheetId"]
V=[["Proposed function names: 112 functions become 95. TEST COPY, nothing is live. Working examples are on the REFERENCE tab."],[],["Change","Name now","Proposed name","Notes"]]+[list(r) for r in A]
sh.values().update(spreadsheetId=ID,range="'Proposed changes'!A1",valueInputOption="RAW",body={"values":V}).execute()
b=lambda r:{"repeatCell":{"range":{"sheetId":g,"startRowIndex":r,"endRowIndex":r+1},"cell":{"userEnteredFormat":{"textFormat":{"bold":True}}},"fields":"userEnteredFormat.textFormat.bold"}}
sh.batchUpdate(spreadsheetId=ID,body={"requests":[b(0),b(2),{"setBasicFilter":{"filter":{"range":{"sheetId":g,"startRowIndex":2,"endRowIndex":len(V),"startColumnIndex":0,"endColumnIndex":4}}}}]+[{"updateDimensionProperties":{"range":{"sheetId":g,"dimension":"COLUMNS","startIndex":i,"endIndex":i+1},"properties":{"pixelSize":w},"fields":"pixelSize"}} for i,w in enumerate((120,330,220,560))]}).execute()
print([s["properties"]["title"] for s in sh.get(spreadsheetId=ID).execute()["sheets"]])
