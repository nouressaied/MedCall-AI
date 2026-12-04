import React,{useCallback,useEffect,useState} from 'react';
import {PhoneCall,MessageCircle} from 'lucide-react';
import PatientAssistant from './PatientAssistant';
import CallMode from './CallMode';
import './callMode.css';
export default function PatientModes({onBusyChange}) {
 const [mode,setMode]=useState('call'),[busy,setBusy]=useState(false);
 const [voices,setVoices]=useState([]),[voiceId,setVoiceId]=useState('');
 useEffect(()=>{let active=true;fetch('/api/voices').then(r=>r.ok?r.json():{voices:[]}).then(r=>{if(active)setVoices(r.voices||[])}).catch(()=>{});return()=>{active=false}},[]);
 const change=useCallback(v=>{setBusy(v);onBusyChange?.(v)},[onBusyChange]);
 return <div><label className="mc-voice-choice">Voix de l’assistant (prochain appel)<select value={voiceId} disabled={busy} onChange={e=>setVoiceId(e.target.value)}><option value="">Voix locale par défaut</option>{voices.map(v=><option key={v.id} value={v.id}>{v.label}</option>)}</select></label><div className="mc-mode-tabs" aria-label="Mode de communication"><button className={mode==='call'?'selected':''} aria-pressed={mode==='call'} disabled={busy} onClick={()=>setMode('call')}><PhoneCall size={20}/> Appel automatique</button><button className={mode==='manual'?'selected':''} aria-pressed={mode==='manual'} disabled={busy} onClick={()=>setMode('manual')}><MessageCircle size={20}/> Messages vocaux</button></div>{mode==='call'?<CallMode onBusyChange={change} voiceId={voiceId}/>:<PatientAssistant onBusyChange={change} voiceId={voiceId}/>}</div>;
}
