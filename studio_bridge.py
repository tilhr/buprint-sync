"""Local-only Bambu Studio UI text capture reconciliation. No cloud requests."""
import argparse, hashlib, json, re, sys, tempfile, shutil, zipfile
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
from offline_engine import read_master, review, write_csv, ID_RE, SyncError

VERSION='0.3.2'
MATERIAL=re.compile(r'\b(PETG|PLA|TPU|ABS|ASA|PC|PA)\b',re.I)
GRAM=re.compile(r'(\d+)\s*g')
HEX=re.compile(r'#[0-9A-Fa-f]{6}(?![0-9A-Fa-f])')

def require(ok,msg):
    if not ok: raise SyncError(msg)

def validate_footer(tail, row_count, group_count):
    # The screenshot shows a 50/page selector, which UIA may expose as text
    # or as an object replacement character. Accept only page 1 with the
    # original navigation glyphs and an optional explicit page-size label.
    # Never discard extra page numbers or unknown trailing content.
    footer=' '.join(tail)
    footer=re.sub(r'[\u200e\u200f\u202a-\u202e\u2066-\u2069]', '', footer)
    m=re.fullmatch(r'\s*‹\s*1\s*›(?:\s+(\d{1,3})\s*/\s*page)?\s*',footer,re.I)
    if row_count and m and (m[1] is None or int(m[1])>=row_count):
        return
    # Print structure only: never raw text, colors, notes or UI paths.
    def classify(line):
        if line in ('‹','›','▾','▸'): return line
        if re.fullmatch(r'[0-9]{1,3}',line): return 'number:'+line
        if re.fullmatch(r'[0-9]{1,3}\s*/\s*page',line,re.I): return 'page-size:'+line
        if re.fullmatch(r'[‹›0-9\s]+',line): return 'navigation:'+line
        return 'other-text'
    shape=', '.join(classify(line) for line in tail[:12]) or 'empty'
    raise SyncError(f'Pagination/group boundary not recognized: parsed_rows={row_count}; verified_groups={group_count}; remaining_lines={len(tail)}; tail_shape=[{shape}]. Confirm All, no filters, single page; if grouped, expand all groups.')

def parse_row(lines, i, rows, expected_name=None):
    require(i+2<len(lines),'Truncated spool row.')
    name=lines[i]; m=MATERIAL.search(name)
    require(m is not None and m.start()>0 and (expected_name is None or name==expected_name)
            and re.fullmatch(r'\d+(?:\.\d+)?\s*mm',lines[i+1]),'Missing or unexpected spool row.')
    brand=name[:m.start()].strip(); series=name[m.start():]; mat=m[1].upper()
    i+=2; meta=[]
    while i<len(lines) and not GRAM.fullmatch(lines[i]):
        require(lines[i] not in ('▾','▸','‹','›') and lines[i]!=name and len(meta)<20
                and not re.fullmatch(r'\d+(?:\.\d+)?\s*mm',lines[i]),'Missing weight fields.')
        meta.append(lines[i]); i+=1
    require(i+2<len(lines) and lines[i+1]=='/' and GRAM.fullmatch(lines[i+2]),'Invalid weight pair.')
    rem=int(GRAM.fullmatch(lines[i])[1]); initial=int(GRAM.fullmatch(lines[i+2])[1]); i+=3
    require(0<=rem<=initial and initial>0,'Invalid spool weights.')
    raw=' '.join(meta); colors=list(HEX.finditer(raw)); require(len(colors)==1,'Missing or ambiguous color hex.')
    h=colors[0]; pre=raw[:h.start()].strip(' |·'); post=raw[h.end():]
    code=re.search(r'·\s*(\d{5})\s*$',pre); color_name=pre[:code.start()].strip(' |·') if code else pre
    tags=sorted(set(ID_RE.findall(post.upper())))
    rows.append(dict(id=f'UI-ROW-{len(rows)+1:04}',filamentVendor=brand,filamentType=mat,filamentName=series,color=h[0][1:].upper(),colorName=color_name or None,colorCode=code[1] if code else None,filamentId=None,totalNetWeight=initial,netWeight=rem,remainPercent=None,note='; '.join(tags) or None))
    return i,rem

def parse_inventory(text):
    lines=[x.strip() for x in text.replace('\ufffc','').splitlines() if x.strip()]
    require('All' in lines and '+ Add Filament' in lines and lines.count('Operation')==1,'Wrong document or unsupported inventory layout.')
    start=lines.index('Operation')+1
    require(start<len(lines),'No inventory data.')
    rows=[]; groups=[]; i=start
    if lines[i]=='▾':
        while i<len(lines) and lines[i]=='▾':
            require(i+3<len(lines),'Truncated group header.')
            name,count,gsum=lines[i+1:i+4]; m=MATERIAL.search(name)
            require(m is not None and m.start()>0 and count.isdecimal() and GRAM.fullmatch(gsum),'Invalid group header.')
            n=int(count); total=int(GRAM.fullmatch(gsum)[1]); i+=4
            require(0<n<=1000,'Invalid group count.')
            subtotal=0
            for _ in range(n):
                i,rem=parse_row(lines,i,rows,name); subtotal+=rem
            require(subtotal==total,'Group subtotal does not reconcile.')
            groups.append({'name':name,'count':n,'remaining_g':total})
    else:
        # Exact observed flat layout: each row starts with product name + diameter.
        # Do not skip unknown content, collapse duplicates, or accept mixed layouts.
        while i+1<len(lines) and re.fullmatch(r'\d+(?:\.\d+)?\s*mm',lines[i+1]):
            i,_=parse_row(lines,i,rows)
    validate_footer(lines[i:],len(rows),len(groups))
    return rows,groups

def run(master, first, second, expected, out, fixture=False):
    require(master.stat().st_size<=40_000_000,'Workbook exceeds size limit.')
    digest=hashlib.sha256(master.read_bytes()).hexdigest(); m=read_master(master)
    a,ga=parse_inventory(first); b,gb=parse_inventory(second)
    require(a==b and ga==gb,'Two UI captures disagree; retry after inventory settles.')
    require(len(b)==expected,'Visible spool count differs from operator-confirmed total.')
    report=review(m,b)
    origin='offline_fixture' if fixture else 'studio_ui_text'
    # Existing engine expects an id; UI IDs are snapshot row ordinals only.
    for row in report:
        row['ui_row']=row.pop('cloud_id','')
        if row['status']=='CLOUD_ONLY_REVIEW': row['status']='STUDIO_ONLY_REVIEW'
        for k in list(row):
            if k.startswith('cloud_'): row['studio_'+k[6:]]=row.pop(k)
    summary={'version':VERSION,'origin':origin,'master_sha256':digest,'master_rows':len(m),'master_identified':sum(x['initial_g'] is not None for x in m),'master_initial_g':sum(x['initial_g'] or 0 for x in m),'studio_rows':len(b),'studio_original_g':sum(x['totalNetWeight'] for x in b),'studio_remaining_g':sum(x['netWeight'] for x in b),'studio_depleted_rows':sum(x['netWeight']==0 for x in b),'groups':len(gb),'layout':'grouped' if gb else 'ungrouped','group_subtotals_verified':bool(gb),'two_text_reads_agree':None if fixture else True,'operator_confirmed_count':None if fixture else expected,'cloud_identity_verified':False,'review_status_counts':dict(Counter(x['status'] for x in report))}
    out.mkdir(parents=True,exist_ok=True); stage=Path(tempfile.mkdtemp(prefix='.incomplete-',dir=out))
    try:
        snap=[{('ui_row' if k=='id' else k):v for k,v in r.items()} for r in b]
        (stage/'snapshot.json').write_text(json.dumps({'origin':origin,'identity':'snapshot-local row numbers only','spools':snap,'groups':gb},indent=2),encoding='utf-8')
        write_csv(stage/'studio_inventory.csv',snap,tuple(snap[0]))
        fields=('status','ui_row','candidate_master_ids','studio_brand','studio_type','studio_series','studio_color','studio_color_name','studio_original_g','studio_remaining_g','master_remaining_g','evidence','weight_warning','note')
        write_csv(stage/'reconciliation.csv',report,fields)
        (stage/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        require(hashlib.sha256(master.read_bytes()).hexdigest()==digest,'Master changed during capture.')
        dest=out/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'); stage.rename(dest)
        return summary,dest
    finally:
        if stage.exists(): shutil.rmtree(stage)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--master',type=Path,required=True);p.add_argument('--first',type=Path,required=True);p.add_argument('--second',type=Path,required=True);p.add_argument('--expected-count',type=int,required=True);p.add_argument('--out',type=Path,default=Path('private-ui-runs'));p.add_argument('--fixture',action='store_true',help='Label reconstructed or synthetic inputs as non-live');a=p.parse_args()
    try:
        require(0<a.expected_count<=1000,'Invalid expected count.')
        require(all(x.stat().st_size<=500000 for x in (a.first,a.second)),'Capture too large.')
        s,d=run(a.master,a.first.read_text(encoding='utf-8-sig'),a.second.read_text(encoding='utf-8-sig'),a.expected_count,a.out,a.fixture)
        print(json.dumps(s,indent=2));print('Private output:',d)
        return 0
    except (SyncError,OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile) as e:
        print('STOP:',str(e) if isinstance(e,SyncError) else type(e).__name__,file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
