"""Offline reconciliation subset of buprint Sync v0.2.0."""
import csv, math, posixpath, re, zipfile
from xml.etree import ElementTree as ET
NS = {'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
ID_RE = re.compile(r'\bFL-\d{2,}-\d{2,}\b', re.I)
class SyncError(Exception): pass
def mass(v):
    if v is None or v=='': return None
    if isinstance(v,bool): raise SyncError('Invalid numeric field.')
    try: n=float(v)
    except (TypeError,ValueError): raise SyncError('Invalid numeric field.') from None
    if not math.isfinite(n) or n<0: raise SyncError('Invalid numeric field.')
    return int(n) if n.is_integer() else n

def workbook_xml(archive, name):
    data = archive.read(name)
    # Excel XML data contains no document type or entity declarations.
    if b"<!DOCTYPE" in data.upper().replace(b"\x00", b""):
        raise SyncError("Unsupported XML declaration.")
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        raise SyncError("Malformed workbook XML.") from None


def read_master(path):
    if path.stat().st_size > 40_000_000:
        raise SyncError("Workbook exceeds size limit.")
    with zipfile.ZipFile(path) as z:
        if len(z.infolist())>1000 or sum(x.file_size for x in z.infolist())>100_000_000: raise SyncError('Workbook exceeds safety limit.')
        wb=workbook_xml(z, 'xl/workbook.xml')
        sheet=next((s for s in wb.findall('x:sheets/x:sheet',NS) if s.get('name')=='Spool Inventory'),None)
        if sheet is None: raise SyncError('Spool Inventory sheet not found.')
        rid=sheet.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rel=workbook_xml(z, 'xl/_rels/workbook.xml.rels')
        target=next((x.get('Target') for x in rel if x.get('Id')==rid),None)
        if not target: raise SyncError('Worksheet relationship not found.')
        target=target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join('xl',target))
        if not target.startswith('xl/'): raise SyncError('Unexpected worksheet path.')
        ss=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            ss=[''.join(t.text or '' for t in s.findall('.//x:t',NS)) for s in workbook_xml(z, 'xl/sharedStrings.xml').findall('x:si',NS)]
        rows=[]; head=None; ids=set()
        for row in workbook_xml(z, target).findall('x:sheetData/x:row',NS):
            cells={}
            for c in row.findall('x:c',NS):
                col=re.match(r'[A-Z]+',c.get('r','')); v=c.findtext('x:v',default='',namespaces=NS)
                if not col: continue
                if c.get('t')=='s':
                    if not v.isascii() or not v.isdecimal() or len(v)>9 or int(v)>=len(ss):
                        raise SyncError('Invalid shared string reference.')
                    v=ss[int(v)]
                elif c.get('t')=='inlineStr': v=''.join(t.text or '' for t in c.findall('.//x:t',NS))
                cells[col.group()]=v
            if 'Spool ID' in cells.values(): head={v:k for k,v in cells.items()}; continue
            if not head: continue
            required=('Spool ID','Brand','Material','Color','Initial g (listed)','Remaining g','Filament code')
            if not set(required)<=head.keys(): raise SyncError('Unexpected master headers.')
            rec={k:cells.get(head[k],'') for k in required}
            if not rec['Spool ID']: continue
            sid=rec['Spool ID']
            if sid in ids: raise SyncError('Duplicate master ID.')
            ids.add(sid)
            rows.append({'master_id':sid,'brand':rec['Brand'],'material':rec['Material'],'color':rec['Color'],'initial_g':mass(rec['Initial g (listed)']),'master_remaining_g':mass(rec['Remaining g']),'code':rec['Filament code']})
        if not rows: raise SyncError('No inventory records found.')
        return rows

def key(s): return ' '.join(str(s or '').casefold().split())
def base(s):
    for k in ('petg','pla','tpu','abs','asa','pc','pa'):
        if re.search(r'\b'+k+r'\b',key(s)): return k
    return key(s)
def hex6(s):
    h=str(s or '').lstrip('#').upper()
    return h[:6] if re.fullmatch(r'[0-9A-F]{6}([0-9A-F]{2})?',h) else ''
def eligible(m,c):
    # Explicit product series conflicts must never become strong candidates.
    if key(m['brand'])=='bambu lab':
        series=key(c['filamentName']); series=re.sub(r'^bambu(?: lab)? ', '', series)
        known={'pla basic','pla pure','pla matte','pla silk multi-color','pla silk+','pla silk'}
        if key(m['material']) in known and series in known and key(m['material'])!=series:
            # PLA Silk may represent the legacy multi-color product; leave it for review.
            if not (series=='pla silk' and key(m['material'])=='pla silk multi-color'): return False
    if m['code'] and c.get('colorCode') and m['code']!=c['colorCode']: return False
    return (m['initial_g'] is not None and key(m['brand'])==key(c['filamentVendor']) and base(m['material'])==base(c['filamentType'] or c['filamentName']) and m['initial_g']==c['totalNetWeight'])
def color_evidence(m,c):
    if m['code'] and m['code']==c.get('colorCode'): return 'explicit color code'
    if c['colorName'] and key(m['color'])==key(c['colorName']): return 'color name'
    return ''
def review(master,cloud):
    by_id={m['master_id']:m for m in master}; out=[]; referenced=set(); tag_count={}
    for c in cloud:
        tags=set(ID_RE.findall(str(c['note'] or '').upper()))
        for tag in tags: tag_count[tag]=tag_count.get(tag,0)+1
    for c in cloud:
        tags=set(ID_RE.findall(str(c['note'] or '').upper())); possible=[m for m in master if eligible(m,c)]; strong=[m for m in possible if color_evidence(m,c)]; candidates=[]
        if tags:
            candidates=[by_id[t] for t in sorted(tags) if t in by_id]
            if len(tags)==1 and len(candidates)==1 and tag_count[next(iter(tags))]==1 and eligible(candidates[0],c): status='NOTE_ID_CANDIDATE'
            else: status='NOTE_CONFLICT'
        elif strong: candidates=strong; status='COLOR_CANDIDATE' if len(strong)==1 else 'AMBIGUOUS_COLOR'
        elif possible: candidates=possible; status='AMBIGUOUS_IDENTITY' if len(possible)>1 else 'WEAK_CANDIDATE'
        else: status='CLOUD_ONLY_REVIEW'
        referenced.update(m['master_id'] for m in candidates)
        out.append({'status':status,'cloud_id':c['id'],'candidate_master_ids':'; '.join(m['master_id'] for m in candidates),'cloud_brand':c['filamentVendor'],'cloud_type':c['filamentType'],'cloud_series':c['filamentName'],'cloud_color':c['color'],'cloud_color_name':c['colorName'],'cloud_original_g':c['totalNetWeight'],'cloud_remaining_g':c['netWeight'],'cloud_remain_percent':c['remainPercent'],'master_remaining_g':candidates[0]['master_remaining_g'] if len(candidates)==1 else None,'evidence':'; '.join(filter(None,(color_evidence(m,c) for m in candidates))),'weight_warning':'Remaining exceeds original' if c['netWeight'] is not None and c['totalNetWeight'] is not None and c['netWeight']>c['totalNetWeight'] else '', 'note':c['note']})
    # Flag all single claims that overlap another candidate set, including ambiguous sets.
    counts={}
    for r in out:
        for sid in filter(None,r['candidate_master_ids'].split('; ')):
            counts[sid]=counts.get(sid,0)+1
    for r in out:
        ids=list(filter(None,r['candidate_master_ids'].split('; ')))
        if len(ids)==1 and counts.get(ids[0],0)>1 and r['status'] in ('NOTE_ID_CANDIDATE','COLOR_CANDIDATE','WEAK_CANDIDATE'):
            r['status']='MULTIPLE_CLOUD_CLAIMS'
    for m in master:
        if m['master_id'] not in referenced:
            out.append({'status':'UNRESOLVED_MASTER' if m['initial_g'] is None else 'MASTER_ONLY_REVIEW','candidate_master_ids':m['master_id'],'master_remaining_g':m['master_remaining_g'],'evidence':f"{m['brand']} | {m['material']} | {m['color']}"})
    return out

def safe_cell(v):
    # Prevent spreadsheet formula interpretation of cloud-controlled text.
    if isinstance(v,str) and (v.lstrip(' \t\r\n\ufeff\u200b').startswith(('=','+','-','@','＝','＋','－','＠')) or v.startswith(('\t','\r','\n'))): return "'"+v
    return v

def write_csv(path,rows,fields):
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for r in rows:
            # Excel rounds long numeric identifiers; prefix CSV IDs as literal text.
            w.writerow({k:safe_cell('id:'+str(r[k]) if k in ('id','cloud_id') and r.get(k) else r.get(k)) for k in fields})

