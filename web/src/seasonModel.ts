import type { Score } from './scores';
import {modelChance,type ModelChance} from './liveModel';
import{predictSeason}from'./seasonPredict.mjs';
export function seasonChance(score:Score,context:any,mode:string,snapshot:any):ModelChance|null{
 const old=modelChance(score,context.priorHome);
 if(!old||old.kind==='final')return old;
 if((score.period??0)>4)return {...old,context:old.context+' · Unvalidated overtime fallback'};
 let features:number[],anchor:string;
 if(mode==='full'){
  if(!snapshot||snapshot.gameId!==context.id)return null;
  features=snapshot.features;anchor=`Estimate at ${snapshot.away}–${snapshot.home} (away–home) · Q${snapshot.period} ${snapshot.clock}`;
 }else{
  if(!old.breakdown||!old.strengthWeight)return null;
  features=Array(13).fill(0);features[0]=old.breakdown.pregameTerm;features[1]=old.breakdown.homeMargin/old.strengthWeight;
  anchor=old.context;
 }
 const prediction=predictSeason(features,mode);if(!prediction)return null;
 const neutral=[...features];neutral[0]=0;const p0=predictSeason(neutral,mode);
 return {...old,home:prediction.home,away:prediction.away,context:anchor,priorEffect:p0?prediction.home-p0.home:undefined,
   seasonBreakdown:{mode,prediction,snapshot,priorHome:context.priorHome,features,score,context}};
}
