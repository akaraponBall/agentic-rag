"""Summarize the frozen temporal configuration experiment and blinded judgments."""
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

from evaluations.comparison_metrics import case_metrics, distribution

D = Path('docs/evaluation/temporal-relationships-v1')

def main():
    data = json.loads((D/'dataset.json').read_text())
    records = [json.loads(s) for s in (D/'run/results.jsonl').read_text().splitlines()]
    judgments = {r['id']: r['judgment'] for r in map(json.loads,(D/'judgments.jsonl').read_text().splitlines())}
    for correction in json.loads((D/'judgment_audit.json').read_text())['overrides']:
        judgments[correction['id']][correction['candidate']].update(correction['scores'])
    mapping = json.loads((D/'judge_mapping.json').read_text())
    texts = {p.relative_to('articles').as_posix(): p.read_text(encoding='utf-8-sig') for p in Path('articles').rglob('*.md')}
    lookup = {c['id']: c for c in data['cases']}
    aliases = {'articles/effective-context-engineering-2025.md':['articles/effective_context_engineering.md']}
    metrics = [case_metrics(r, lookup[r['id']], texts, aliases) for r in records]
    (D/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2)+'\n')
    rows=[]
    for c in data['cases']:
        scores={}
        for label,arm in mapping[c['id']].items():
            j=judgments[c['id']][label]
            record=next(r for r in records if r['id']==c['id'] and r['arm']==arm)
            scores[arm]=dict(j,total=j['correctness']+j['grounding']+j['calibration']) if record['status']=='completed' else dict(j,total=0,correctness=0,grounding=0,calibration=0)
        b,g=scores['baseline']['total'],scores['graph']['total']
        cb,cg=scores['baseline']['correctness'],scores['graph']['correctness']
        rows.append(dict(id=c['id'],scores=scores,winner='tie' if b==g else 'graph' if g>b else 'baseline',content_winner='tie' if cb==cg else 'graph' if cg>cb else 'baseline'))
    summaries={}
    for group,ids in [('all',set(lookup)),('original',{i for i in lookup if i.startswith('R')}),('temporal',{i for i in lookup if i.startswith('T')})]:
        subset=[r for r in rows if r['id'] in ids]
        summary={'wins':dict(Counter(r['winner'] for r in subset)),'content_wins':dict(Counter(r['content_winner'] for r in subset))}
        for arm in ('baseline','graph'):
            rs=[r for r in records if r['arm']==arm and r['id'] in ids]
            ms=[m for m in metrics if m['arm']==arm and m['id'] in ids]
            summary[arm]={'mean_score':statistics.mean(r['scores'][arm]['total'] for r in subset),'completed':sum(r['status']=='completed' for r in rs),'latency_seconds':distribution([r['duration_seconds'] for r in rs]),'tokens':sum(r['usage']['total_tokens'] for r in rs),'tools':dict(sum((Counter(m['tool_calls']) for m in ms),Counter())),'mean_required_source_recall':statistics.mean(m['required_source_recall'] for m in ms),'returned_source_characters':sum(m['returned_source_characters_including_repeats'] for m in ms),'relationship_payloads':sum(m['unique_relationship_payloads_seen'] for m in ms)}
        summaries[group]=summary
    (D/'scores.json').write_text(json.dumps({'summary':summaries,'cases':rows},ensure_ascii=False,indent=2)+'\n')
    lines=['# Temporal relationship configuration evaluation v1','', '**Exploratory, single paired run; assistant-authored development references and same-deployment model judge.**','', '32 questions on the frozen 40-document corpus: 20 original relationship cases plus 12 new temporal questions. No ingestion or production-state mutation. See [questions and references](questions.md), [protocol](protocol.md), [runtime metadata](run/metadata.json), [raw answers and tool traces](run/results.jsonl), [blinded judgments](judgments.jsonl), [scores](scores.json), and [retrieval metrics](metrics.json).','', '| Subset | Baseline wins | Graph wins | Ties | Baseline mean /8 | Graph mean /8 |','| --- | ---: | ---: | ---: | ---: | ---: |']
    lines[4:4] = [
        '**Finding: this run does not demonstrate a useful graph advantage.** The audited scores favor baseline on question wins, with nearly equal mean scores. The new temporal cases mostly tie. Keep passage retrieval as the default on this corpus; graph enrichment has not yet justified its added runtime token use through demonstrated edge-derived answers.', '',
        'This tests natural tool choice with the current available configurations. It does not test whether enforced traversal or a matched-interface edge-on/off experiment could help. The sources explicitly cross-reference their histories, making hybrid retrieval competitive. No statistical superiority or general failure of graphs is established.', '',
    ]
    for name,s in summaries.items():
        lines.append(f"| {name} | {s['wins'].get('baseline',0)} | {s['wins'].get('graph',0)} | {s['wins'].get('tie',0)} | {s['baseline']['mean_score']:.2f} | {s['graph']['mean_score']:.2f} |")
    lines += ['', 'Correctness-only win counts (excluding grounding and calibration): '+json.dumps({k:s['content_wins'] for k,s in summaries.items()})+'.','', '| Arm | Completed | Mean seconds | Median seconds | Total tokens | Required-source recall | Relationship payloads |','| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for arm in ('baseline','graph'):
        s=summaries['all'][arm]; latency=s['latency_seconds']
        lines.append(f"| {arm} | {s['completed']}/32 | {latency.get('mean',0):.2f} | {latency.get('median',0):.2f} | {s['tokens']} | {s['mean_required_source_recall']:.1%} | {s['relationship_payloads']} |")
    lines += ['', 'Tool counts: '+json.dumps({a:summaries['all'][a]['tools'] for a in ('baseline','graph')})+'.','','Scores are normalized factual coverage (0–4), grounding (0–2), and calibration/scope (0–2). Equal totals tie; failed turns score zero. Raw fact-level judgments and rationales are retained. Source recall measures retrieved originals, not semantic evidence sufficiency. Quote coverage uses broad frozen supporting paragraphs and is a strict diagnostic only.','','| Question | Baseline /8 | Graph /8 | Winner |','| --- | ---: | ---: | --- |']
    for r in rows:
        lines.append(f"| {r['id']} | {r['scores']['baseline']['total']:.2f} | {r['scores']['graph']['total']:.2f} | {r['winner']} |")
    lines += ['', 'This compares two tool bundles. Additional document reading, metadata, tool schemas, source volume and sampling can affect scores. It does not isolate saved-edge causality. Temporal questions explicitly specify cutoffs where needed; baseline lacks the same discovery publication filter, and cumulative evidence volume is observed rather than matched. Incident enrichment remains off. References were frozen before runs, but source families overlap, synthetic histories are explicit, and no independent reviewer or held-out generalization claim applies. One repetition cannot establish stable superiority. Optional tracing export was disabled; local audit artifacts are the record.','']
    lines += [
        'The graph arm used 1,280,316 reported tokens versus 752,942 for baseline (70.0% more); these are runtime usage totals, not monetary costs or build costs. Overall mean latency includes the failed baseline request; baseline completed-turn mean was 43.57 seconds. One R13 baseline APITimeoutError counts as zero, while graph completed it. Excluding that failed pair leaves baseline 7 wins, graph 3 wins and 21 ties under the audited rubric.', '',
        'The [source-label coverage check](graph_coverage.json) found 12 of 16 intended synthetic links with the expected direction and kind. This is structural label agreement, not semantic precision. The [graph-use audit](graph_use_audit.json) found only three turns exposing saved relationships: R12 (AlphaEvolve–A2A), R14 (AlphaEvolve–context engineering), and T01 (two HarborSync documents during a Northstar query). No exposed pair had both endpoint originals retrieved. These observed links do not substantiate a useful edge-to-source-to-claim path. No get_document_relationships or incident-tool calls occurred.', '',
        'Concrete temporal errors: baseline T07 conflated the July 1 00:00 effective time with the 22:00 restricted-hour start; graph T12 incorrectly moved independent sign-off from October 11 to October 12. T03 favored baseline on grounding. The temporal correctness-only comparison is one win each and ten ties. Graph T01 supplied date-only known_by despite an instant cutoff and saw a later notice; its primary historical answer correctly excluded later findings. Treat this as answer-level cutoff compliance, not retrieval-level temporal isolation.', '',
        'The raw model judge gave baseline 6 wins, graph 4 wins and 22 ties. An [explicit author audit](judgment_audit.json) corrected R04 candidate A: an unsupported MCP date and placeholder citation text reduce grounding and calibration from 2 to 1. This produces the audited 7–4–21 result above; the raw 32 judgments remain untouched. Author review was unblinded and not independent. T07, T12 and the unsupported no-tool R17 graph answer were checked against originals. The judge is lenient and remaining scores are exploratory; the correctness-only sensitivity and concrete errors should carry more weight than hundredths in mean score.', '',
        'Reproduce source validation with `uv run --no-sync python docs/evaluation/temporal-relationships-v1/validate.py`. Run collection with `uv run --no-sync python -m evaluations.main_agent_comparison --dataset docs/evaluation/temporal-relationships-v1/dataset.json --output <new-directory>`. The judge, report and audit helper modules currently target this v1 directory. Do not overwrite frozen run artifacts. Runtime code was unchanged during answer collection; recorded hashes and graph identity are included alongside the report.', '',
    ]
    (D/'report.md').write_text('\n'.join(lines))
    answers=['# Recorded answers\n']
    for r in records:
        answers.append(f"## {r['id']} — {r['arm']}\n\nStatus: {r['status']}; {r['duration_seconds']:.2f} seconds.\n\n{r['answer'] or r.get('error_type','No answer')}\n")
    (D/'answers.md').write_text('\n'.join(answers))
    print(json.dumps(summaries,indent=2))

if __name__=='__main__':
    main()
