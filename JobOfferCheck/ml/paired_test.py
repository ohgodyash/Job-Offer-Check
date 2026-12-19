"""Paired independent-of-fitting test. Never fit models or tune on this split."""
import csv
import hashlib
import json
import os
import random
import textwrap
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.main import app
from ml.baseline import normalize
from ml.inference import screen
from ml.lab import render
from ml.predict_study import configure_local, GROUPED, LOCAL_DIGEST
from ml.train_baseline import FIELDS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/evaluation'


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle,'sha256').hexdigest()


def grams(text):
    words=normalize(text).split()
    return set(zip(words,words[1:],words[2:]))


def cohort():
    source=ROOT/'data/raw/fake_job_postings.csv'
    splits=ROOT/'artifacts/baseline/splits.csv'
    manifest=json.loads((ROOT/'artifacts/distilbert/comparison.json').read_text())
    if digest(source)!=manifest['dataset_sha256'] or digest(splits)!=manifest['split_sha256'] or digest(GROUPED)!=LOCAL_DIGEST:
        raise ValueError('Unexpected data, split or reviewed model')
    with splits.open() as file:
        split={r['job_id']:r for r in csv.DictReader(file)}
    with source.open(encoding='utf-8-sig',newline='') as file:
        data=list(csv.DictReader(file))
    seen=set()
    refs=[]
    candidates=[]
    for row in data:
        spec=split[row['job_id']]
        full=' '.join(row[k] for k in FIELDS)
        assert hashlib.sha256(normalize(full).encode()).hexdigest()==spec['group_hash']
        excerpt='Role: '+' '.join(row['title'].split())+'\n'+' '.join(row['description'].split()[:85])
        if spec['split']!='test':
            seen.add(spec['group_hash'])
            refs.append(grams(excerpt))
        elif len(excerpt.split())>=30:
            candidates.append((row['job_id'],int(row['fraudulent']),excerpt,spec['group_hash']))
    for folder in ('evidence','replication'):
        for line in (ROOT/'data'/folder/'cases.jsonl').read_text().splitlines():
            refs.append(grams(json.loads(line)['text']))
    random.Random(3042).shuffle(candidates)
    # Inverted list on candidate trigrams limits pair comparisons.
    from collections import defaultdict, Counter
    index=defaultdict(list)
    for i,ref in enumerate(refs):
        for token in ref:
            index[token].append(i)
    counts=Counter()
    selected=[]
    for ident,label,text,group in candidates:
        if counts[label]>=50 or group in seen:
            continue
        g=grams(text)
        common=Counter(i for token in g for i in index[token])
        if not g or any(3*n>=len(g)+len(refs[i]) for i,n in common.items()):
            continue
        for token in g:
            index[token].append(len(refs))
        refs.append(g)
        seen.add(group)
        counts[label]+=1
        selected.append((ident,label,text))
    if len(selected)!=100:
        raise ValueError(counts)
    return selected


def paired(rows, target):
    with TemporaryDirectory() as tmp, patch.dict(os.environ,dict(
        DATABASE_URL='sqlite:///'+tmp+'/test.sqlite',VERIFY_COMPANIES='0',VERIFY_RDAP='0',
        VERIFY_JOB_BOARDS='0',ALLOW_LIVE_CHECKS='0',OFFLINE_EVALUATION='1',
        ADMIN_TOKEN='',REVIEWER_TOKEN='',EVIDENCE_MODEL=str(GROUPED),REVIEWED_FUSION_SHA256=LOCAL_DIGEST)):
        configure_local()
        predictions=[]
        with TestClient(app) as client:
            for ident,label,text in rows:
                p,flag,used=screen(text,'distilbert')
                assert used=='distilbert'
                image=render('\n'.join(textwrap.fill(line,width=60) for line in text.splitlines()))
                response=client.post('/api/analyze',data={'text':text,'model':'distilbert'},
                        files={'screenshot':('test.png',image,'image/png')})
                response.raise_for_status()
                result=response.json()
                assert result['ocr_text'] and (result['fusion'] is None or result['fusion']['status']=='reviewed')
                predictions.append(dict(id=ident,label=label,text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                        distilbert=float(p),flag=bool(flag),fusion=result['fraud_probability'],band=result['risk_band']))
                if len(predictions)%10==0:
                    print(len(predictions),flush=True)
        target.write_text(json.dumps(dict(fusion_sha256=digest(GROUPED),transformer_sha256=digest(ROOT/'artifacts/distilbert/model.safetensors'),predictions=predictions),indent=2)+'\n')


if __name__=='__main__':
    paired(cohort(), OUT/'paired.json')
