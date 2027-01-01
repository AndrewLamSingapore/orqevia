export interface FeedbackAction {id:string; label:string; run:()=>void; disabled?:boolean}
export interface FeedbackInput {state?:string;locale?:string;label?:string;detail?:string;result?:string;failure?:string;recovery?:string;preserved?:boolean;progress?:{completed:number;total:number};actions?:FeedbackAction[]}
export interface FeedbackModel {state:string;terminal:boolean;busy:boolean;label:string;detail:string;progress:{completed:number;total:number;percent:number}|null;progressText:string;result:string;resultLabel:string;failure:string;recovery:string;preservation:string;alert:boolean;locale:string;actions:FeedbackAction[]}
export const VERSION:string;
export function feedbackModel(input?:FeedbackInput):FeedbackModel;
