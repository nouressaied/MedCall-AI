// Simple energy-based VAD, not a trained speech detector. Times in milliseconds.
export const VAD = Object.freeze({ threshold: 0.018, minSpeech: 180, silence: 700, reminder: 10000, idle: 30000, maxSpeech: 30000 });
export const NAME_VAD = Object.freeze({...VAD, silence: 1800});
export function createVad(start) {
  return { start, candidate: null, lastVoice: null, voicedMs: 0, previous: start, firstSpeech: null, lastSpeech: null, reminded: false };
}
export function advanceVad(state, rms, now, cfg = VAD) {
  const delta = Math.max(0, Math.min(50, now - state.previous));
  state.previous = now;
  if (rms >= cfg.threshold) {
    if (state.candidate === null || (state.lastVoice !== null && now - state.lastVoice > 120)) {
      state.candidate = now; state.voicedMs = 0;
    }
    state.voicedMs += delta;
    state.lastVoice = now;
    if (state.voicedMs >= cfg.minSpeech && state.firstSpeech === null) state.firstSpeech = state.candidate;
    if (state.firstSpeech !== null) state.lastSpeech = now;
  } else if (state.lastVoice !== null && now - state.lastVoice > 120) {
    state.candidate = null; state.voicedMs = 0;
  }
  if (state.firstSpeech !== null) {
    if (now - state.lastSpeech >= cfg.silence || now - state.firstSpeech >= cfg.maxSpeech) return 'SEND';
  } else {
    if (now - state.start >= cfg.idle) return 'IDLE';
    if (!state.reminded && now - state.start >= cfg.reminder) { state.reminded = true; return 'REMIND'; }
  }
  return 'WAIT';
}
export function isFarewell(text) {
  const t = String(text || '').normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase().replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
  return /^merci(?: beaucoup)? c est tout$/.test(t) || /^(?:(?:d accord|ok|tres bien) )?(?:merci(?: beaucoup)? )?(?:au revoir|bonne journee|bonne soiree|a bientot|a la prochaine)(?: merci(?: beaucoup)?)?$/.test(t);
}
export function confirmedBooking(trace) {
  const b = trace?.booking;
  return trace?.booking_state === 'CONFIRMED' && b?.reference != null && b.exam && b.date && b.time ? {...b} : null;
}
