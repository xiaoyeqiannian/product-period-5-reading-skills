"""Extract a visually selected borderless table; preserve cell geometry and crop."""
import argparse
import json
from pathlib import Path
import pdfplumber
from parse_pdf import write_json, table_html, contained, line_fragments

def extract(pdf,page_number,bbox,out,columns=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    with pdfplumber.open(pdf) as doc:
        page=doc.pages[page_number-1]
        region=page.crop(tuple(bbox))
        settings={'vertical_strategy':'text','horizontal_strategy':'text','min_words_vertical':2}
        if columns:
            rows=[]
            for w in sorted(region.extract_words(),key=lambda w:w['top']):
                yc=(w['top']+w['bottom'])/2
                if not rows or abs(yc-rows[-1])>4: rows.append(yc)
            boundaries=[bbox[1]]+[(a+b)/2 for a,b in zip(rows,rows[1:])]+[bbox[3]]
            settings.update(vertical_strategy='explicit',explicit_vertical_lines=columns,horizontal_strategy='explicit',explicit_horizontal_lines=boundaries)
        tables=[]
        for ti,t in enumerate(region.find_tables(settings)):
            cells=[]
            xs=sorted(set(c[i] for c in t.cells for i in [0,2]));ys=sorted(set(c[i] for c in t.cells for i in [1,3]))
            for b in t.cells:
                cells.append({'row':ys.index(b[1]),'col':xs.index(b[0]),'rowspan':ys.index(b[3])-ys.index(b[1]),'colspan':xs.index(b[2])-xs.index(b[0]),'bbox':list(b),'text':' '.join(w['text'] for w in region.extract_words() if contained(w,b))})
            tables.append({'id':f'p{page_number:04}-region-t{ti+1}','page':page_number,'bbox':list(t.bbox),'rows':len(ys)-1,'cols':len(xs)-1,'cells':cells,'review_status':'unreviewed'})
        region.to_image(resolution=180).original.save(out/'source.png')
        result={'status':'extracted_unreviewed' if tables else 'partial','page':page_number,'bbox':bbox,'tables':tables,'uncertainty':['Text strategy can create blank separator rows or split merged headers; visually verify every cell.'],'source_preview':'source.png'}
        write_json(out/'tables.json',result)
        (out/'tables.html').write_text('<meta charset="utf-8"><img src="source.png">'+''.join(table_html(t) for t in tables))
        return result

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('pdf');ap.add_argument('--page',type=int,required=True);ap.add_argument('--bbox',type=float,nargs=4,required=True);ap.add_argument('--columns',type=float,nargs='+');ap.add_argument('--out',required=True)
    a=ap.parse_args()
    try:
        if a.page<1:raise ValueError('page must be 1-based')
        r=extract(a.pdf,a.page,a.bbox,a.out,a.columns);print(json.dumps({'status':r['status'],'tables':len(r['tables'])}))
    except Exception as e:
        write_json(Path(a.out)/'tables.json',{'status':'failed','reason':type(e).__name__+': '+str(e)});raise SystemExit(2)
