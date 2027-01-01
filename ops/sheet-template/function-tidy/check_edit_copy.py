import sys,time; sys.path.insert(0,'.')
from bot.utils.gsheets import get_drive,get_sheet
N=sys.argv[1]; sh,d=get_sheet(),get_drive()
v=sh.values()
T=[('BFG_MORSE("What?")','.-- .... .- - ..--..'),('BFG_MORSE(".- / -...")','A B'),('MORSE_TO("What?")','.-- .... .- - ..--..'),('MORSE_TO("A*B")','.-  -...'),('MORSE_FROM(MORSE_TO("WHY NOT?"))','WHY NOT?'),
('MISSING_LETTERS("well-known")','ABCDFGHIJMPQRSTUVXYZ'),('MISSING_LETTERS("")','ABCDEFGHIJKLMNOPQRSTUVWXYZ'),('SCRABBLE("QU?Z")','21'),('SCRABBLE("Potato")','8'),('BFG_SCRABBLE_TILE("?")','0'),('BFG_SCRABBLE("QU?Z")','21'),('BFG_SCRABBLE("QU[I]{Z}")','43'),
('BRAILLE("HI THERE")','⠓⠊/⠞⠓⠑⠗⠑'),('BRAILLE(BRAILLE("the quick brown fox jumps over a lazy dog"))','THE QUICK BROWN FOX JUMPS OVER A LAZY DOG'),('BRAILLE("125 24 0 2345")','HI T'),('BRAILLE(12)','B')]
c=d.files().copy(fileId=N,body={"name":"temporary function check (safe to delete)"},fields="id").execute()["id"]; assert c!=N
try:
    sh.batchUpdate(spreadsheetId=c,body={"requests":[{"addSheet":{"properties":{"title":"t"}}}]}).execute()
    v.update(spreadsheetId=c,range="t!A1",valueInputOption="USER_ENTERED",body={"values":[["="+f] for f,_ in T]}).execute(); time.sleep(3)
    r=v.get(spreadsheetId=c,range=f"t!A1:A{len(T)}").execute()["values"]
    for (f,w),g in zip(T,r): print("PASS" if g and g[0]==w else "FAIL",f,g,'' if g and g[0]==w else w)
finally: d.files().delete(fileId=c).execute(); print("temporary copy deleted")
