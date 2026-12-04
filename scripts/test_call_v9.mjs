import assert from 'node:assert/strict';
import {test} from 'node:test';
import {isFarewell} from '../frontend-react/src/callVad.js';
test('acknowledgement before a farewell is not a transfer or a booking confirmation',()=>{
  for(const t of ['D’accord, à bientôt.','Très bien, au revoir','OK, merci, bonne journée'])assert.equal(isFarewell(t),true,t);
  for(const t of ['D’accord','Merci','D’accord, à bientôt, mais je veux annuler','Au revoir, je ne peux plus respirer','Oui je confirme'])assert.equal(isFarewell(t),false,t);
});
