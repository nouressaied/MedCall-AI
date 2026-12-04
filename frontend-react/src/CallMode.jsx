import React, {useEffect, useRef, useState} from 'react';
import {PhoneCall, PhoneOff, Mic, MicOff, Bot, Clock} from 'lucide-react';
import {toWav} from './audio';
import {createVad, advanceVad, VAD, NAME_VAD, isFarewell, confirmedBooking} from './callVad';
import './callMode.css';

const stopError = () => new DOMException('Appel terminé', 'AbortError');
const alive = r => !r.abort.signal.aborted;
const ensure = r => { if (!alive(r)) throw stopError(); };
const deleteSession = sid => sid && fetch('/api/sessions/'+sid, {method:'DELETE',keepalive:true}).catch(()=>{});
async function request(path, options={}) {
  const response = await fetch('/api'+path, {...options,cache:'no-store'});
  if (!response.ok) throw new Error(`API : ${response.status}`);
  return response;
}
const post = (path, body, signal) => request(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal}).then(r=>r.json());
const tracks = (r, enabled) => r.stream?.getAudioTracks().forEach(t=>{t.enabled=enabled});
function pause(ms, signal) {
  return new Promise((resolve,reject)=>{
    if(signal.aborted) return reject(stopError());
    const abort=()=>{clearTimeout(id);reject(stopError())};
    const id=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve()},ms);
    signal.addEventListener('abort',abort,{once:true});
  });
}
async function beep(r) {
  ensure(r); tracks(r,false);
  const ctx=r.context; await ctx.resume(); ensure(r);
  const o=ctx.createOscillator(), g=ctx.createGain(), t=ctx.currentTime;
  o.frequency.value=720;g.gain.setValueAtTime(0,t);g.gain.linearRampToValueAtTime(.055,t+.015);g.gain.linearRampToValueAtTime(0,t+.11);
  o.connect(g);g.connect(ctx.destination);o.start(t);o.stop(t+.12);
  await pause(180,r.abort.signal);
}
async function playReply(r, reply, speechEnd=null) {
  ensure(r);tracks(r,false);
  const res=await request(`/sessions/${r.sid}/audio/${reply.reply_id}`,{signal:r.abort.signal});
  const blob=await res.blob();ensure(r);
  const u=URL.createObjectURL(blob), a=new Audio(u);r.audio=a;
  try {
    await new Promise((resolve,reject)=>{
      let settled=false;
      const finish=(err)=>{if(settled)return;settled=true;clearTimeout(timer);r.abort.signal.removeEventListener('abort',abort);a.onended=a.onerror=a.onplaying=null;err?reject(err):resolve()};
      const abort=()=>finish(stopError());
      const timer=setTimeout(()=>finish(new Error('Lecture audio trop longue')),120000);
      r.abort.signal.addEventListener('abort',abort,{once:true});
      a.onended=()=>finish();a.onerror=()=>finish(new Error('Lecture audio impossible'));
      a.onplaying=()=>{
        if(speechEnd!==null){const sample={mode:'voice_call',status:'playing',estimated_speech_end_to_play_ms:Math.round(performance.now()-speechEnd)};const log=window.medcallLatency||(window.medcallLatency=[]);log.push(sample);if(log.length>200)log.shift();console.info('[MedCall latency]',JSON.stringify(sample));speechEnd=null;}
      };
      a.play().catch(finish);
    });
  } finally {a.pause();a.removeAttribute('src');a.load();URL.revokeObjectURL(u);if(r.audio===a)r.audio=null;}
}
// Record from the already-open microphone, including the beginning of speech.
// The silence timer is sampled from an analyser; no network or model runs here.
async function capture(r, update) {
  ensure(r);await beep(r);ensure(r);
  tracks(r,!r.muted);
  const recorder=new MediaRecorder(r.stream), chunks=[];r.recorder=recorder;
  const buffer=new Float32Array(r.analyser.fftSize);
  const recordingStart=performance.now(), muteVersion=r.muteVersion;
  let vad=createVad(recordingStart);
  let outcome;
  try {
    const result=await new Promise((resolve,reject)=>{
      let settled=false, tick=null, stopping=false;
      const finish=(error,value)=>{if(settled)return;settled=true;clearInterval(tick);r.abort.signal.removeEventListener('abort',abort);recorder.onstop=recorder.onerror=recorder.ondataavailable=null;if(recorder.state!=='inactive')recorder.stop();error?reject(error):resolve(value)};
      const abort=()=>finish(stopError());
      r.abort.signal.addEventListener('abort',abort,{once:true});
      recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
      recorder.onerror=()=>finish(new Error('Enregistrement impossible'));
      recorder.onstop=()=>finish(null,{...outcome,blob:new Blob(chunks,{type:recorder.mimeType})});
      try{recorder.start(250);}catch(e){finish(e);return;}
      update(r.muted?'muted':'listening');
      tick=setInterval(()=>{
        if(stopping||settled)return;
        try{
          const now=performance.now();
          if(r.muteVersion!==muteVersion){outcome={action:'RESTART'};stopping=true;recorder.stop();return;}
          if(r.muted){outcome={action:'MUTED'};stopping=true;recorder.stop();return;}
          r.analyser.getFloatTimeDomainData(buffer);let sum=0;for(const x of buffer)sum+=x*x;
          const event=advanceVad(vad,Math.sqrt(sum/buffer.length),now,r.nameExpected?NAME_VAD:VAD);
          if(event==='REMIND')update('reminder');
          else if(event==='SEND'||event==='IDLE'){outcome={action:event,speechEnd:vad.lastSpeech,speechStart:vad.firstSpeech};stopping=true;recorder.stop();}
          else if(vad.firstSpeech!==null)update('hearing');
        }catch(e){finish(e);}
      },25);
    });
    ensure(r);
    if(r.muteVersion!==muteVersion)return {action:'RESTART'};
    if(result.action!=='SEND')return result;
    update('processing'); tracks(r,false);
    const wav=await toWav(result.blob,{trimStart:Math.max(0,(result.speechStart-recordingStart-350)/1000)});
    ensure(r);
    if(r.muteVersion!==muteVersion||r.typing)return {action:'RESTART'};
    return {...result,wav};
  } finally {tracks(r,false);if(r.recorder===recorder)r.recorder=null;}
}
function dispose(r) {
  if(!r)return;r.abort.abort();r.audio?.pause();
  try{if(r.recorder&&r.recorder.state!=='inactive')r.recorder.stop()}catch{}
  r.stream?.getTracks().forEach(t=>t.stop());r.context?.close().catch(()=>{});void deleteSession(r.sid);
}
const labels={idle:'Prêt à appeler',connecting:'Connexion au centre…',speaking:'MedCall vous parle…',listening:'Je vous écoute…',hearing:'Votre voix est détectée…',reminder:'Je vous écoute. Vous pouvez parler.',processing:'Analyse de votre demande…',muted:'Microphone coupé',typing:'Saisie du nom au clavier',ended:'Appel terminé'};

export default function CallMode({onBusyChange,voiceId}) {
  const run=useRef(null), mounted=useRef(true), transcriptRef=useRef(null);
  const [phase,setPhase]=useState('idle'),[active,setActive]=useState(false),[muted,setMuted]=useState(false),[seconds,setSeconds]=useState(0),[messages,setMessages]=useState([]),[error,setError]=useState(''),[summary,setSummary]=useState(null),[showTranscript,setShowTranscript]=useState(true),[endReason,setEndReason]=useState('');
  const [nameExpected,setNameExpected]=useState(false),[typedName,setTypedName]=useState(''),[typing,setTyping]=useState(false);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;dispose(run.current);run.current=null;}},[]);
  useEffect(()=>{onBusyChange?.(active);return()=>onBusyChange?.(false)},[active,onBusyChange]);
  useEffect(()=>{if(!active)return;const id=setInterval(()=>{if(run.current)setSeconds(Math.floor((Date.now()-run.current.started)/1000))},250);return()=>clearInterval(id)},[active]);
  useEffect(()=>{if(transcriptRef.current)transcriptRef.current.scrollTop=transcriptRef.current.scrollHeight},[messages,showTranscript]);
  function current(r){return mounted.current&&run.current===r&&alive(r)}
  function update(r,p){if(current(r))setPhase(p)}
  function append(r,role,text){if(current(r))setMessages(old=>[...old,{role,text}])}
  function end(r,reason){if(run.current!==r)return;run.current=null;dispose(r);if(mounted.current){setActive(false);setMuted(false);setNameExpected(false);setTyping(false);setTypedName('');setPhase('ended');setEndReason(reason);}}
  async function say(r,reply,speechEnd=null){append(r,'assistant',reply.answer);update(r,'speaking');await playReply(r,reply,speechEnd)}
  async function finish(r,reason,speechEnd=null){
    update(r,'processing');const goodbye=await post(`/sessions/${r.sid}/finish`,{reason},r.abort.signal);ensure(r);
    await say(r,goodbye,speechEnd);end(r,reason==='idle'?'Appel terminé après une période de silence.':'Conversation terminée.');
  }
  async function start(){
    if(run.current)return;
    const r={abort:new AbortController(),sid:'',started:Date.now(),muted:false,muteVersion:0,context:null,stream:null};run.current=r;
    setActive(true);setMuted(false);setNameExpected(false);setTyping(false);setTypedName('');setSeconds(0);setMessages([]);setSummary(null);setError('');setEndReason('');setPhase('connecting');
    try{
      if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw new Error('Microphone indisponible. Utilisez un navigateur compatible sur localhost.');
      r.context=new AudioContext();await r.context.resume();ensure(r);
      const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1}});
      if(!current(r)){stream.getTracks().forEach(t=>t.stop());return;}r.stream=stream;tracks(r,false);
      r.analyser=r.context.createAnalyser();r.analyser.fftSize=1024;r.source=r.context.createMediaStreamSource(stream);r.source.connect(r.analyser);
      stream.getAudioTracks().forEach(t=>t.addEventListener('ended',()=>{if(current(r)){setError('Microphone déconnecté.');end(r,'Appel interrompu.');}},{once:true}));
      // Do not abort creation: if hangup happens while waiting, delete the late-created session.
      const welcome=await post('/sessions',{voice_id:voiceId||null});r.sid=welcome.session_id;if(!current(r)){void deleteSession(r.sid);return;}
      await say(r,welcome);
      while(current(r)){
        if(r.typing){
          update(r,'typing');tracks(r,false);
          if(!r.pendingName){await pause(100,r.abort.signal);continue;}
          const text=r.pendingName;r.pendingName=null;r.typing=false;
          setTyping(false);setTypedName('');append(r,'user',text);update(r,'processing');
          const reply=await post(`/sessions/${r.sid}/turn`,{text,name_entry:true},r.abort.signal);ensure(r);
          r.nameExpected=Boolean(reply.trace?.name_expected);setNameExpected(r.nameExpected);
          const booking=confirmedBooking(reply.trace);if(booking)setSummary(booking);
          await say(r,reply);
          if(reply.trace?.phase==='CLOSED'){end(r,'Conversation terminée.');return;}
          if(reply.trace?.phase==='TRANSFERRED'){end(r,'Transfert simulé vers le secrétariat. Aucun appel téléphonique réel.');return;}
          continue;
        }
        if(r.muted){update(r,'muted');await pause(100,r.abort.signal);continue;}
        const recorded=await capture(r,p=>update(r,p));ensure(r);
        if(recorded.action==='RESTART'||recorded.action==='MUTED')continue;
        if(recorded.action==='IDLE'){await finish(r,'idle');return;}
        const form=new FormData();form.append('audio',recorded.wav,'call.wav');
        const stt=await request(`/sessions/${r.sid}/transcribe`,{method:'POST',body:form,signal:r.abort.signal}).then(x=>x.json());ensure(r);
        append(r,'user',stt.text||'Audio non compris');
        if(stt.status==='ACCEPT'&&isFarewell(stt.text)){await finish(r,'farewell',recorded.speechEnd);return;}
        const reply=await post(`/sessions/${r.sid}/turn`,{text:stt.text||'',draft_id:stt.draft_id},r.abort.signal);ensure(r);
        r.nameExpected=Boolean(reply.trace?.name_expected);setNameExpected(r.nameExpected);
        const booking=confirmedBooking(reply.trace);if(booking)setSummary(booking);
        await say(r,reply,recorded.speechEnd);
        if(reply.trace?.phase==='CLOSED'){end(r,'Conversation terminée.');return;}
        if(reply.trace?.phase==='TRANSFERRED'){end(r,'Transfert simulé vers le secrétariat. Aucun appel téléphonique réel.');return;}
      }
    }catch(e){if(current(r)){setError(`${e.message}. Si une confirmation finale a été envoyée, vérifiez l’agenda avant de réessayer.`);end(r,'Appel interrompu.');}}
  }
  function openTyping(){
    const r=run.current;if(!r||!r.nameExpected||!['listening','hearing','reminder','muted'].includes(phase))return;
    r.typing=true;r.muteVersion++;tracks(r,false);setTyping(true);setPhase('typing');
  }
  function closeTyping(){const r=run.current;if(!r)return;r.typing=false;r.pendingName=null;setTyping(false);setTypedName('');}
  function submitName(e){e.preventDefault();const r=run.current;const text=typedName.trim();if(!r||!r.typing||!r.nameExpected||!text||r.pendingName)return;r.pendingName=text;}
  function toggleMute(){const r=run.current;if(!r)return;r.muted=!r.muted;r.muteVersion++;setMuted(r.muted);if(r.muted)tracks(r,false);}
  const clock=`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;
  return <section className="mc-call panel">
    <div className="mc-call-title"><span className="mc-call-tag">APPEL VOCAL · LOCAL</span><h1>Assistant MedCall</h1><p>Parlez naturellement après le bip. Les confirmations de rendez-vous restent obligatoires.</p></div>
    <div className={'mc-call-avatar '+(phase==='speaking'||phase==='hearing'?'pulse':'')}><Bot size={46}/></div>
    <div className="mc-call-clock"><Clock size={16}/> {clock}</div>
    <div className="mc-call-wave" aria-hidden="true">{[12,24,38,20,46,32,18,42,26,14,30].map((h,i)=><i key={i} className={phase==='hearing'||phase==='speaking'?'moving':''} style={{height:h,animationDelay:`${i*65}ms`}}/>)}</div>
    <p className="mc-call-status" role="status" aria-live="polite">{labels[phase]}</p>
    <div className="mc-call-controls">{active?<><button className="outline" onClick={toggleMute} aria-pressed={muted} aria-label={muted?'Réactiver le microphone':'Couper le microphone'}>{muted?<MicOff/>:<Mic/>}{muted?'Réactiver':'Muet'}</button><button className="mc-hangup" onClick={()=>end(run.current,phase==='processing'?'Appel raccroché. Si une confirmation finale a déjà été envoyée, vérifiez l’agenda.':'Appel raccroché.')}><PhoneOff size={21}/> Raccrocher</button></>:<button className="mc-start" onClick={start}><PhoneCall size={21}/>{phase==='ended'?'Nouvel appel':'Appeler MedCall'}</button>}</div>
    {active&&nameExpected&&!typing&&['listening','hearing','reminder','muted'].includes(phase)&&<button className="outline" onClick={openTyping}>Saisir mon nom au clavier</button>}
    {active&&typing&&<form onSubmit={submitName} className="mc-call-summary"><label htmlFor="mc-typed-name">Nom et prénom</label><input id="mc-typed-name" value={typedName} onChange={e=>setTypedName(e.target.value)} maxLength={120} autoFocus required autoComplete="off"/><div className="mc-call-controls"><button type="submit" disabled={!typedName.trim()}>Envoyer</button><button type="button" onClick={closeTyping}>Reprendre le micro</button></div></form>}
    {error&&<p className="error" role="alert">{error}</p>}{endReason&&<p className="mc-call-note">{endReason}</p>}
    {summary&&<div className="mc-call-summary"><b>Réservation confirmée pendant cet appel</b><p>{summary.exam} · {summary.date} à {summary.time}</p><p>Référence : {summary.reference}</p><small>État au moment de la confirmation. Vérifiez l’agenda si une modification a été demandée ensuite.</small></div>}
    <label className="mc-transcript-toggle"><input type="checkbox" checked={showTranscript} onChange={e=>setShowTranscript(e.target.checked)}/> Afficher la transcription</label>
    {showTranscript&&<div className="mc-transcript" ref={transcriptRef}>{messages.length?messages.map((m,i)=><div className={'mc-line '+m.role} key={i}><b>{m.role==='assistant'?'MedCall':'Patient'}</b><p>{m.text}</p></div>):<p className="mc-call-note">Les échanges apparaîtront ici.</p>}</div>}
    <small className="mc-call-note">Prototype administratif, sans diagnostic ni véritable ligne téléphonique. En cas d’urgence, contactez les secours.</small>
  </section>;
}
