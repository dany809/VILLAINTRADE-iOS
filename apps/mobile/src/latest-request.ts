/** Prevent a late instrument/page response from replacing the current selection. */
export class LatestRequest {
 private generation=0;
 private pending?:{key:string;promise:Promise<unknown>;generation:number};
 invalidate(){this.generation++;this.pending=undefined;}
 async run<T>(key:string,load:()=>Promise<T>):Promise<{current:boolean;value:T}>{
  const existing=this.pending;
  const entry=existing?.key===key?existing:{key,generation:++this.generation,promise:load()};
  this.pending=entry;
  try{const value=await entry.promise as T;return {current:this.generation===entry.generation,value};}
  finally{if(this.pending===entry)this.pending=undefined;}
 }
}
