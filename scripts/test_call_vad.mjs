import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createVad,advanceVad,isFarewell,confirmedBooking} from '../frontend-react/src/callVad.js';
function feed(state,start,end,rms){let event;for(let t=start;t<=end;t+=25)event=advanceVad(state,rms,t);return event;}
test('silence: reminder once, then idle without sending',()=>{
 const s=createVad(0);assert.equal(feed(s,25,9975,0),'WAIT');assert.equal(advanceVad(s,0,10000),'REMIND');assert.equal(advanceVad(s,0,10025),'WAIT');assert.equal(feed(s,10050,30000,0),'IDLE');
});
test('short yes and 700 ms trailing silence',()=>{
 const s=createVad(0);feed(s,25,500,0);feed(s,525,725,.05);assert.notEqual(s.firstSpeech,null);assert.equal(feed(s,750,1400,0),'WAIT');assert.equal(advanceVad(s,0,1425),'SEND');
});
test('isolated transient never triggers a turn',()=>{
 const s=createVad(0);feed(s,25,75,.2);assert.equal(feed(s,100,3000,0),'WAIT');assert.equal(s.firstSpeech,null);
});
test('brief pauses do not split a sentence',()=>{
 const s=createVad(0);feed(s,25,250,.05);feed(s,275,650,0);feed(s,675,950,.05);assert.equal(feed(s,975,1625,0),'WAIT');assert.equal(advanceVad(s,0,1650),'SEND');
});
test('maximum continuous speech is bounded',()=>{
 const s=createVad(0);assert.equal(feed(s,25,30000,.05),'WAIT');assert.equal(advanceVad(s,.05,30025),'SEND');
});
test('farewell is explicit and not a booking confirmation',()=>{
 for(const t of ['Au revoir','Merci beaucoup, au revoir !','Bonne journée','Au revoir, merci','À bientôt !','Merci, à bientôt','Merci, c’est tout'])assert.equal(isFarewell(t),true,t);
 for(const t of ['Merci','À bientôt, mais j’ai une question','Merci mais je veux un rendez-vous','Oui je confirme','Au revoir, je veux annuler','Non merci','Le premier me convient parfaitement'])assert.equal(isFarewell(t),false,t);
});
test('summary only on confirmed booking with reference',()=>{
 const booking={exam:'Scanner',date:'2026-12-04',time:'09:00',reference:17};assert.equal(confirmedBooking({booking_state:'AWAITING_CONFIRMATION',booking}),null);assert.equal(confirmedBooking({booking_state:'CONFIRMED',booking:{...booking,reference:null}}),null);assert.deepEqual(confirmedBooking({booking_state:'CONFIRMED',booking}),booking);
});
test('name capture keeps a 1 second hesitation, then sends after 1800 ms',async()=>{
 const {NAME_VAD}=await import('../frontend-react/src/callVad.js');const s=createVad(0);let event;
 for(let t=25;t<=250;t+=25)event=advanceVad(s,.05,t,NAME_VAD);
 for(let t=275;t<=1250;t+=25)event=advanceVad(s,0,t,NAME_VAD);assert.equal(event,'WAIT');
 for(let t=1275;t<=1500;t+=25)event=advanceVad(s,.05,t,NAME_VAD);
 for(let t=1525;t<=3275;t+=25)event=advanceVad(s,0,t,NAME_VAD);assert.equal(event,'WAIT');assert.equal(advanceVad(s,0,3300,NAME_VAD),'SEND');
});
