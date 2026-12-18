export const MODEL_NAMES:Record<string,string>;
export function predictSeason(features:number[],mode?:string):{home:number;away:number;z:number;intercept:number;terms:number[];mode:string;featureNames:string[]}|null;
