import csv,sys
sys.path.insert(0,'.')
from bot.utils.gsheets import get_drive,get_sheet
S=sys.argv[1]; ID=open(S+'/id').read().strip(); sh=get_sheet()
rd=lambda p:list(csv.reader(open(p,encoding='utf-8',newline=''),delimiter='\t'))
old,new=rd(S+'/master/reference.tsv'),rd(S+'/new/reference.tsv')
gid=[s['properties']['sheetId'] for s in sh.get(spreadsheetId=ID).execute()['sheets'] if s['properties']['title']=='REFERENCE'][0]
req=[]
for r,row in enumerate(new):
    o=old[r]+['']*(len(row)-len(old[r]))
    for c,v in enumerate(row):
        if v==o[c]: continue
        if c==5 or not v.startswith('='):
            req.append({"updateCells":{"rows":[{"values":[{"userEnteredValue":{"stringValue":v}} if v else {}]}],"fields":"userEnteredValue","start":{"sheetId":gid,"rowIndex":r,"columnIndex":c}}})
print(len(req),'text cells')
rows=[163,186,188,195,197]+list(range(220,227))+[243,244,245,263,266]
for n in rows: assert not any(new[n-1]),n
for n in sorted(rows,reverse=True):
    req.append({"deleteDimension":{"range":{"sheetId":gid,"dimension":"ROWS","startIndex":n-1,"endIndex":n}}})
sh.batchUpdate(spreadsheetId=ID,body={"requests":req}).execute()
get_drive().permissions().create(fileId=ID,body={"type":"anyone","role":"reader"}).execute()
