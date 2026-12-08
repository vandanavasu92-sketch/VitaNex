"""Generate offline HTML report from actual CSV results; no dependencies."""
import argparse,csv,html
from pathlib import Path

def main():
 p=argparse.ArgumentParser(); p.add_argument('directory'); a=p.parse_args(); root=Path(a.directory); parts=['<!doctype html><meta charset="utf-8"><title>VitaNex performance</title><style>body{font:15px system-ui;margin:32px;color:#183435}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #ddd;text-align:left}h2{margin-top:32px} .bar{background:#16877e;height:12px;display:inline-block}</style><h1>VitaNex performance results</h1><p>Measured results only. Administrator, scratch-table, RLS and API timings are distinct workloads.</p>']; esc=lambda x:html.escape(str(x))
 for f in sorted(root.rglob('*.csv')):
  with f.open(encoding='utf-8') as stream: rows=list(csv.DictReader(stream))
  if not rows: continue
  parts.append('<h2>'+esc(f.relative_to(root))+'</h2><table><tr>'+''.join('<th>'+esc(k)+'</th>' for k in rows[0])+'</tr>')
  for row in rows: parts.append('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row.values())+'</tr>')
  parts.append('</table>')
  groups={}
  for row in rows:
   if row.get('median_ms'): groups.setdefault(row.get('test',row.get('operation',row.get('name',row.get('recipient','workload')))),[]).append(row)
  for key,group in groups.items():
   maximum=max(float(r['median_ms']) for r in group) or 1; parts.append('<h3>'+esc(key)+' — median milliseconds</h3>')
   for r in group: parts.append('<div>'+esc(r.get('variant',r.get('connections',r.get('role','result'))))+' <span class="bar" style="width:'+str(300*float(r['median_ms'])/maximum)+'px"></span> '+esc(r['median_ms'])+'</div>')
 if len(parts)==1: raise SystemExit('No CSV results')
 (root/'report.html').write_text('\n'.join(parts),encoding='utf-8')
if __name__=='__main__': main()
