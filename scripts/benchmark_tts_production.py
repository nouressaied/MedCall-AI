import json, subprocess, sys, tempfile, time, statistics, math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
TEXTS=["Bonjour, comment puis-je vous aider ?", "Le centre est ouvert le samedi matin.", "Veuillez confirmer votre rendez-vous pour une IRM du genou.", "Je peux vous proposer un créneau vendredi à dix heures."]
def main():
 rows=[]
 with tempfile.TemporaryDirectory() as d:
  source=Path(d)/"text.txt"; dest=Path(d)/"voice.wav"
  for i in range(21):
   source.write_text(TEXTS[i%len(TEXTS)],encoding="utf-8")
   dest.unlink(missing_ok=True)
   start=time.perf_counter()
   subprocess.run([sys.executable,"-c","import sys; from pathlib import Path; from src.audio.tts import generer_reponse_vocale; generer_reponse_vocale(Path(sys.argv[1]).read_text(encoding='utf-8'),sys.argv[2])",str(source),str(dest)],cwd=ROOT,check=True,timeout=30,capture_output=True)
   raw=dest.read_bytes(); elapsed=(time.perf_counter()-start)*1000
   assert raw[:4]==b"RIFF" and raw[8:12]==b"WAVE"
   rows.append(elapsed)
 warm=sorted(rows[1:]); result={"first_ms":rows[0],"n_subsequent":len(warm),"mean_ms":statistics.mean(warm),"median_ms":statistics.median(warm),"p95_ms":warm[math.ceil(.95*len(warm))-1],"all_ms":rows,"scope":"production TTS subprocess and WAV read, not browser playback"}
 out=ROOT/"results"/"tts_final"/f"production_{time.time_ns()}.json";out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2),encoding="utf-8");print(json.dumps(result,indent=2));print(out)
if __name__=="__main__":main()
