export type User = {id: number; display_name: string; dorm: string; balance_cents: number};
export type Listing = {id: number; seller_id: number; seller_name: string; mode: 'sale'|'rent'; title: string; description: string; category: string; condition: string; dorm: string; status: string; price_cents: number; deposit_cents: number; rules: string; daily_start: string; daily_end: string; image_url: string|null; receipt_url: string|null; created_at: string};
export type Booking = {id: number; listing_id: number; renter_id: number; start_ts: number; end_ts: number; fee_cents: number; deposit_cents: number; status: string};
export type Ledger = {id:number;kind:string; amount_cents:number;reference:string;created_at:string};
let token = sessionStorage.getItem('hust_token') || '';
export const setToken = (value:string) => {token = value; value ? sessionStorage.setItem('hust_token',value) : sessionStorage.removeItem('hust_token')};
export const hasToken = () => Boolean(token);
export const yuan = (n:number) => '¥' + (n / 100).toFixed(2);
export async function api<T>(path:string, method='GET', body?:unknown):Promise<T>{
 const headers:Record<string,string>={};
 if (token) headers.Authorization='Bearer '+token;
 if(body!==undefined) headers['Content-Type']='application/json';
 let response:Response;
 try {response=await fetch('/api'+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body)})}
 catch {throw new Error('Cannot connect to the server. Start the backend on port 8000.');}
 if(!response.ok){
  let message=`Request failed (${response.status})`;
  try{const error=await response.json(); const detail=error.detail;
   message=typeof detail==='string'?detail:Array.isArray(detail)?detail.map((x:{msg?:string})=>x.msg).join('; '):message;
  }catch{ /* default message */ }
  throw new Error(message);
 }
 return response.json() as Promise<T>;
}
export async function uploadImage(file:File,purpose="photo"){
 const data=new FormData(); data.append('file',file);
 const response=await fetch('/api/uploads?purpose='+purpose,{method:'POST',headers: token?{Authorization:'Bearer '+token}:{},body:data});
 if(!response.ok) throw new Error('Upload failed. Check that your image is JPEG/PNG/WebP and below 5 MB.');
 return (await response.json() as {url:string}).url;
}

export async function downloadReceipt(path:string){const res=await fetch(path,{headers:{Authorization:'Bearer '+token}});if(!res.ok)throw new Error('Receipt unavailable');const url=URL.createObjectURL(await res.blob());const a=document.createElement('a');a.href=url;a.download='receipt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
