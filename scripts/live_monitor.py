"""Read-only terminal monitor. Ctrl+C exits; never calls the backend or models."""
import json, time, statistics, math, subprocess
from collections import deque
from pathlib import Path
import psutil
from rich.live import Live
from rich.table import Table
from rich.console import Group
from rich.panel import Panel

PATH=Path(__file__).resolve().parents[1]/'results/monitoring/pipeline_metrics.jsonl'


def gpu():
    try:
        p=subprocess.run(['nvidia-smi','--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=2,check=True)
        u,m,total,temp=p.stdout.splitlines()[0].split(',')
        return f'GPU {u.strip()}% | VRAM {m.strip()}/{total.strip()} MiB | {temp.strip()} °C'
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        return 'GPU indisponible'


def display(rows, hardware):
    t=Table(title='MedCall Live Performance Monitor',expand=True)
    for c in ('Session','Endpoint','Temps serveur','Statut','Mode / intention'):
        t.add_column(c)
    for r in list(rows)[-8:]:
        t.add_row(r['session'],r['endpoint'],f"{r['elapsed_ms']:.1f} ms",r['status'],str(r.get('tts_mode') or r.get('intent') or r.get('route') or '—'))
    stages=Table(title='Dernier traitement agent — temps inclusifs (non additionnables)',expand=True)
    stages.add_column('Composant');stages.add_column('ms',justify='right');stages.add_column('Statut')
    last=next((r for r in reversed(rows) if r['endpoint']=='turn'),None)
    if last:
        for s in last['stages']:
            stages.add_row(s['stage'],f"{s['ms']:.3f}",s['status'])
    stats=Table(title='Statistiques depuis ouverture du moniteur',expand=True)
    for c in ('Endpoint','N OK','Moyenne ms','Médiane ms','P95 ms'):
        stats.add_column(c)
    for endpoint in ('transcribe','turn','audio'):
        a=sorted(r['elapsed_ms'] for r in rows if r['endpoint']==endpoint and r['status']=='OK')
        if a: stats.add_row(endpoint,str(len(a)),f'{statistics.mean(a):.1f}',f'{statistics.median(a):.1f}',f'{a[math.ceil(.95*len(a))-1]:.1f}')
    return Group(Panel(hardware+' | 1000 derniers événements max. | Ctrl+C pour quitter'),t,stages,stats,Panel('Pas de TTFA navigateur dans cette version. Les temps HTTP serveur ne sont pas le temps de réponse complet.'))


def main():
    rows=deque(maxlen=1000);offset=PATH.stat().st_size if PATH.exists() else 0
    hardware='Initialisation';last_poll=0
    with Live(display(rows,hardware),refresh_per_second=2) as live:
        while True:
            if PATH.exists():
                if PATH.stat().st_size<offset: offset=0
                with PATH.open('rb') as f:
                    f.seek(offset)
                    while True:
                        line=f.readline()
                        if not line or not line.endswith(b'\n'): break
                        offset=f.tell()
                        try: rows.append(json.loads(line))
                        except (ValueError,UnicodeError): pass
            if time.monotonic()-last_poll>=5:
                hardware=f'CPU {psutil.cpu_percent()}% | RAM {psutil.virtual_memory().percent}% | '+gpu();last_poll=time.monotonic()
            live.update(display(rows,hardware));time.sleep(.5)

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: pass
