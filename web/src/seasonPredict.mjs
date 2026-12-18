import config from './season-model.json' with {type:'json'};
export const MODEL_NAMES={baseline:'Season strength baseline',calibrated:'Season recalibration · provisional',full:'All factors · experimental'};
export function predictSeason(features,mode='calibrated'){
 if(!Array.isArray(features)||features.length!==config.featureNames.length||features.some(v=>!Number.isFinite(v)))return null;
 let intercept=0,terms;
 if(mode==='full'){
  terms=features.map((v,i)=>(v-config.means[i])/config.scales[i]*config.coefficients[i]*config.calibration.slope);
  intercept=config.calibration.slope*config.intercept+config.calibration.intercept;
 }else{
  const slope=mode==='calibrated'?config.baselineCalibration.slope:1;
  intercept=mode==='calibrated'?config.baselineCalibration.intercept:0;
  terms=features.map((v,i)=>v*(i===0?1:i===1?.093:0)*slope);
 }
 const z=intercept+terms.reduce((s,v)=>s+v,0);
 const home=Math.max(.001,Math.min(99.999,100/(1+Math.exp(-z))));
 return {home,away:100-home,z,intercept,terms,mode,featureNames:config.featureNames};
}
