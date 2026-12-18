export type Score = { state:string; label:string; homeId:string; awayId:string; home:number|null; away:number|null; completed?:boolean;period?:number;clock?:string };
type Event = { id?:string; status?:{period?:number;displayClock?:string;type?:{state?:string;name?:string;shortDetail?:string;description?:string;completed?:boolean}}; competitions?:{competitors?:{id?:string;homeAway?:string;score?:unknown}[]}[] };
const points = (value:unknown) => {
  if (typeof value!=='string' && typeof value!=='number') return null;
  if (String(value).trim()==='') return null;
  const n=Number(value);
  return Number.isInteger(n)&&n>=0?n:null;
};
export function parseScores(payload:unknown):Record<string,Score> {
  if (!payload || typeof payload!=='object' || !('events' in payload) || !Array.isArray(payload.events)) throw Error('Invalid score feed');
  const result:Record<string,Score>={};
  for (const event of payload.events as Event[]) {
    const sides=event.competitions?.[0]?.competitors;
    const home=sides?.find(t=>t.homeAway==='home');
    const away=sides?.find(t=>t.homeAway==='away');
    const status=event.status?.type;
    if(!event.id||!home?.id||!away?.id||!status?.state) continue;
    const scored=status.state==='in'||status.state==='post';
    result[event.id]={state:status.state,label:status.name==='STATUS_SCHEDULED'?'Not started':status.shortDetail||status.description||'Status unavailable',homeId:home.id,awayId:away.id,home:scored?points(home.score):null,away:scored?points(away.score):null,...(status.completed?{completed:true}:{}),...(typeof event.status?.period==='number'?{period:event.status.period}:{}),...(typeof event.status?.displayClock==='string'?{clock:event.status.displayClock}:{})};
  }
  return result;
}
