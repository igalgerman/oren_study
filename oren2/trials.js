/* #1082 on/off trials of game changes (rules: tools/game_health_trials.py, registry: oren2/trials.json, injected at the token below by build_talents.py).
   TAL_trial(id) -> true = the change is ON (the shipped behaviour), false = OFF. Inside a trial window the arm alternates by the local calendar day
   (day 0 on, day 1 off, ...); outside it, and for an unknown id, the change is on. The analyzer (tools/game_health_trials.py) uses the same rule on the session's day.
   Tests set window.__trial={id:true|false} to pin an arm; TAL_trial(id,'YYYY-MM-DD') asks for a given day. */
(()=>{const TABLE=/*TRIALS*/[];
const dn=s=>{const [y,m,d]=s.split('-').map(Number);return Date.UTC(y,m-1,d)/864e5;};
const today=()=>{const t=new Date();return Date.UTC(t.getFullYear(),t.getMonth(),t.getDate())/864e5;};
window.TAL_trial=(id,day)=>{const ov=window.__trial;if(ov&&id in ov)return !!ov[id];
  const t=TABLE.find(x=>x.id===id);if(!t)return true;
  const n=(day==null?today():dn(day))-dn(t.start);
  return n<0||n>=t.days||n%2===0;};})();
