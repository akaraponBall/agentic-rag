"""Extract edge exposure and original-source reading paths without causal claims."""
import json
from pathlib import Path
from evaluations.comparison_metrics import original_evidence, tool_payload

D = Path('docs/evaluation/temporal-relationships-v1')

def main():
    meta = json.loads((D/'run/metadata.json').read_text())
    manifest = json.loads(Path('.rag/index.json').read_text())
    if manifest['temporal']['generation_id'] != meta['graph_generation']:
        raise ValueError('Published graph changed; audit must use frozen catalog')
    catalog = json.loads((Path('.rag')/manifest['temporal']['catalog_path']).read_text())
    names = {d['document_id']:d['source'] for d in catalog['documents']}
    rows=[]
    for line in (D/'run/results.jsonl').read_text().splitlines():
        r=json.loads(line)
        if r['arm']!='graph':
            continue
        exposed=[]; read=set(); events=[]
        for e in r['tool_events']:
            v=tool_payload(e.get('result',{}))
            evidence=list(original_evidence(v))
            read.update(i['source'] for i in evidence)
            edges=v.get('relationships',[])
            for edge in edges:
                a,b=edge.get('source_document'),edge.get('target_document')
                exposed.append({'kind':edge.get('kind'),'source':names.get(a,a),'target':names.get(b,b),'source_read_before':names.get(a) in read,'target_read_before':names.get(b) in read})
            cards=[]
            for doc in v.get('documents',[]):
                reasons=doc.get('retrieval_reasons',[])
                cards.append({'source':doc.get('source'),'reasons':reasons})
            if edges or e['name'] in ('search_document_graph','get_document_relationships'):
                events.append({'name':e['name'],'arguments':e.get('arguments'),'edges':edges,'cards':cards})
        for edge in exposed:
            edge['source_original_retrieved']=edge['source'] in read
            edge['target_original_retrieved']=edge['target'] in read
        rows.append({'id':r['id'],'exposed_edges':exposed,'original_sources_read':sorted(read),'graph_events':events})
    (D/'graph_use_audit.json').write_text(json.dumps({'note':'Endpoint reads and edge exposure are observational; an edge may repeat an already discovered source. Material answer contribution requires manual trace/claim review.','cases':rows},ensure_ascii=False,indent=2)+'\n')
    print('Cases with exposed edges:',[r['id'] for r in rows if r['exposed_edges']])

if __name__=='__main__':
    main()
