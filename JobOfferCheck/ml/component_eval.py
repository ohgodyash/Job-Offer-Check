"""Frozen component evaluations on original crops and labeled controlled pairs."""
import json
import unicodedata
from collections import Counter
from pathlib import Path
from backend import context, verification
from backend.indicators import indicators
from backend.ocr import read_screenshot
from ml.entities import MODEL, KINDS, load, spans
from ml.lab import render
from ml.train_entities import parse

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/evaluation'


def distance(a,b):
    if len(b)>len(a):
        return distance(b,a)
    prev=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):
            row.append(min(row[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
        prev=row
    return prev[-1]


def clean(s):
    return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())


def ocr():
    rows={}
    gold=json.loads((DATA/'ocr.json').read_text())
    hashes={r['case_id']:r['image_sha256'] for r in map(json.loads,(ROOT/'data/evidence/review.jsonl').read_text().splitlines())}
    import hashlib
    for name,ref in gold.items():
        image=(ROOT/'data/evidence/images'/f'{name}.png').read_bytes()
        assert hashlib.sha256(image).hexdigest()==hashes[name]
        ref=clean(ref)
        guess=clean(read_screenshot(image))
        rows[name]=dict(chars=len(ref),words=len(ref.split()),char_edits=distance(ref,guess),word_edits=distance(ref.split(),guess.split()))
    total=sum(map(Counter,rows.values()),Counter())
    return dict(n=len(rows),cer=total['char_edits']/total['chars'],wer=total['word_edits']/total['words'],counts=total,by_image=rows)


def prf(tp,fp,fn):
    return dict(tp=tp,fp=fp,fn=fn,precision=tp/max(tp+fp,1),recall=tp/max(tp+fn,1),f1=2*tp/max(1,2*tp+fp+fn))


def ner():
    model=load(MODEL,MODEL.stat().st_mtime_ns)
    expected,predicted=set(),set()
    lines=(ROOT/'data/study/ner-eval.txt').read_text().splitlines()
    for i,line in enumerate(lines):
        text,entities=parse(line)
        expected.update((i,*s) for s in entities)
        predicted.update((i,*s) for s in spans(text,model))
    scores={}
    for tag in [*KINDS,'overall']:
        actual,found=({v for v in group if tag in (v[1],'overall')} for group in [expected,predicted])
        scores[tag]=prf(len(actual&found),len(found-actual),len(actual-found))
    return dict(sentences=len(lines),scores=scores)


def binary(pairs):
    table=Counter(pairs)
    tp,fp,fn,tn=[table[key] for key in [(1,1),(0,1),(1,0),(0,0)]]
    n=tp+fp+tn+fn
    if n!=len(pairs) or not n:
        raise ValueError('Need nonempty binary labels and predictions')
    return dict(n=n,tn=tn,**prf(tp,fp,fn),accuracy=(tp+tn)/n,fpr=fp/(fp+tn) if fp+tn else None)


def rules():
    by_code={}
    all_pairs=[]
    for code,(yes,no) in json.loads((DATA/'rules.json').read_text()).items():
        pairs=[(truth,code in dict(indicators(s))) for truth,examples in [(1,yes),(0,no)] for s in examples]
        by_code[code]=binary(pairs)
        all_pairs.extend(pairs)
    return dict(overall=binary(all_pairs),by_code=by_code)


def checks():
    results={}
    for kind in ['company','recruiter']:
        rows=verification.REGISTRY if kind=='company' else verification.DIRECTORY
        statuses=[]
        for i,r in enumerate(rows):
            other=rows[(i+1)%len(rows)]
            if kind=='company':
                domain=r['official_domains'][0]
                wrong=next(c['official_domains'][0] for c in rows[i+1:]+rows if c['official_domains'][0] not in r['official_domains'])
                texts=[f"Company: {r['name']}\nOfficial domain: {domain}",f"Company: {r['name']}\nOfficial domain: {wrong}",f"Company: Unknown Example {i}\nOfficial domain: example.org"]
                code='url_verification'
            else:
                texts=[f"Company: {r['company']}\nRecruiter: {name}\n{email}" for name,email in [(r['name'],r['email']),(other['name'],r['email']),(r['name'],'unknown@example.org')]]
                code='recruiter'
            for truth,text in zip(('matched','mismatch','unverified'),texts,strict=True):
                fields=context.details(text,'','')['text']
                records=verification.verify(text,'',fields,live=False)
                actual=next((item['status'] for item in records if item['code']==code),'missing')
                statuses.append((truth,actual))
        results[kind]=dict(n=len(statuses),accuracy=sum(a==b for a,b in statuses)/len(statuses),
            matrix={label:dict(Counter(b for a,b in statuses if a==label)) for label in sorted(set(a for a,b in statuses))})
    return results


def cross():
    fields={'Company':('Infosys','Wipro'),'Location':('Pune','Mumbai'),'Role':('Data Analyst','Shop Manager'),'Recruiter':('Ashok Rao','Sunil Shah'),'Job ID':('874623','245839'),'Salary':('INR 45000','INR 78000'),'Contact':('jobs@example.org','staff@example.net'),'Phone':('9876543210','8123456789'),'Official domain':('wipro.com','infosys.com'),'Application URL':('https://example.org','https://example.net')}
    output={}
    for name,values in fields.items():
        cases=[]
        for value in values:
            truth=f'{name}: {value}'
            ocr_text=read_screenshot(render(truth))
            for ref in values:
                text=f'{name}: {ref}'
                def conflict(image):
                    records=context.details(text,image,'')
                    return any(c[0]=='source_conflict' for c in context.context(records,text,image,''))
                cases.append((ref!=value,conflict(truth),conflict(ocr_text)))
        output[name]=cases
    return {k:dict(overall=binary([(x[0],x[idx]) for items in output.values() for x in items]), by_field={name:binary([(x[0],x[idx]) for x in items]) for name,items in output.items()}) for idx,k in [(1,'clean'),(2,'with_ocr')]}


if __name__=='__main__':
    metrics={}
    for fn in [ner,rules,checks,ocr,cross]:
        metrics[fn.__name__]=fn()
        print(fn.__name__,str(metrics[fn.__name__])[:210],flush=True)
    (ROOT/'docs/evaluation/components.json').write_text(json.dumps(metrics,indent=2)+'\n')
