import {useCallback, useEffect, useState} from 'react';
import {api, hasToken, setToken, uploadImage, downloadReceipt, yuan, type Booking, type Ledger, type Listing, type User} from './api';

type Page = 'explore'|'publish'|'activity'|'account';
type AuthMode = 'login'|'register';
const categories=['All categories','Transport','Electronics','Kitchen','Books','Clothing','Furniture','Other'];
const conditions=['new','like_new','good','used'];
const iconFor=(category:string)=>({Transport:'🚲',Electronics:'💻',Kitchen:'🍳',Books:'📚',Clothing:'🧥',Furniture:'🪑'}[category] || '📦');
const fmtDate=(ts:number)=>new Date(ts*1000).toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});

export default function App(){
 const [page,setPage]=useState<Page>('explore');
 const [authMode,setAuthMode]=useState<AuthMode>('login');
 const [user,setUser]=useState<User|null>(null);
 const [authOpen,setAuthOpen]=useState(false);
 const [error,setError]=useState('');
 const [success,setSuccess]=useState('');
 const [loading,setLoading]=useState(false);
 const [listings,setListings]=useState<Listing[]>([]);
 const [chosen,setChosen]=useState<Listing|null>(null);
 const [mode,setMode]=useState<'all'|'sale'|'rent'>('all');
 const [search,setSearch]=useState('');
 const [category,setCategory]=useState('All categories');
 const [sort,setSort]=useState('newest');
 const [bookings,setBookings]=useState<Booking[]>([]);
 const [ledger,setLedger]=useState<Ledger[]>([]);
 const [myListings,setMyListings]=useState<Listing[]>([]);
 const [form,setForm]=useState({mode:'sale',title:'',description:'',category:'Transport',condition:'good',price:'',deposit:'0',rules:'',daily_start:'09:00',daily_end:'20:00'});
 const [file,setFile]=useState<File|null>(null);
 const [receiptFile,setReceiptFile]=useState<File|null>(null);
 const [authForm,setAuthForm]=useState({student_id:'',password:'',display_name:'',dorm:'Friendship Apartments'});
 const [bidValue,setBidValue]=useState('');
 const [question,setQuestion]=useState('');
 const [start,setStart]=useState('');
 const [end,setEnd]=useState('');
 const [acceptRules,setAcceptRules]=useState(false);

 const notify=(text:string,bad=false)=>{if(bad){setError(text);setSuccess('')}else{setSuccess(text);setError('')}window.scrollTo({top:0,behavior:'smooth'})};
 const refresh=useCallback(async()=>{
   try{
     const list=await api<Listing[]>('/listings?include_sold=true&limit=100');
     setMyListings(list);
     if(hasToken()){
       const me=await api<User>('/me');setUser(me);
       const [b,l]=await Promise.all([api<Booking[]>('/bookings'),api<Ledger[]>('/wallet/ledger')]);
       setBookings(b);setLedger(l);
     }
   }catch{setUser(null);setToken('');}
 },[]);
 const fetchListings=useCallback(async()=>{
   try{
     const params=new URLSearchParams({sort});
     if(mode!=='all') params.set('mode',mode);
     if(category!=='All categories')params.set('category',category);
     if(search.trim())params.set('q',search.trim());
     setListings(await api<Listing[]>('/listings?'+params.toString()));
   }catch(e){notify((e as Error).message,true)}
 },[mode,search,category,sort]);
 useEffect(()=>{void refresh();},[refresh]);
 useEffect(()=>{void fetchListings();},[fetchListings]);
 const action=async(task:()=>Promise<unknown>,message:string)=>{
   setLoading(true);
   try{await task(); notify(message); await Promise.all([refresh(),fetchListings()]);setChosen(null)}
   catch(e){notify((e as Error).message,true)}
   finally{setLoading(false)}
 };
 const mustLogin=(next:()=>void)=>{if(!user){setAuthOpen(true);notify('Sign in to continue.',true)}else{next()}};
 async function submitAuth(e:React.FormEvent){
   e.preventDefault();setLoading(true);
   try{
     const endpoint=authMode==='login'?'/login':'/register';
     const payload=authMode==='login'?{student_id:authForm.student_id,password:authForm.password}:authForm;
     const result=await api<{token:string;user:User}>(endpoint,'POST',payload);
     setToken(result.token);setUser(result.user);setAuthOpen(false);notify('Signed in as '+result.user.display_name);
     await refresh();
   }catch(e){notify((e as Error).message,true)}finally{setLoading(false)}
 }
 async function submitListing(e:React.FormEvent){
  e.preventDefault();if(!user){setAuthOpen(true);return}
  await action(async()=>{
   const image_url=file?await uploadImage(file):null;
   const receipt_url=receiptFile?await uploadImage(receiptFile,"receipt"):null;
   await api('/listings','POST',{...form,price_cents:Math.round(Number(form.price)*100),deposit_cents:Math.round(Number(form.deposit)*100),image_url,receipt_url});
   setForm({mode:'sale',title:'',description:'',category:'Transport',condition:'good',price:'',deposit:'0',rules:'',daily_start:'09:00',daily_end:'20:00'});
   setFile(null);setReceiptFile(null);setPage('explore');
  },'Your listing is now available in the catalog.');
 }
 const navigation=(target:Page)=>{setPage(target);setChosen(null);setError('');setSuccess('');window.scrollTo({top:0,behavior:'smooth'})};
 const activeList=myListings.filter(l=>l.seller_id===user?.id);
 return <div className="shell">
  <div className="announcement"><span>ACADEMIC DEMONSTRATION</span> · Demo credits only. No real payments or official HUST identity checks.</div>
  <header className="site-header"><div className="header-inner">
   <button className="brand" onClick={()=>navigation('explore')}><span className="brand-icon">m.</span><span><strong>maimai<span className="brand-dot">.</span>zuyong</strong><small>HUST STUDENT MARKETPLACE</small></span></button>
   <nav className="desktop-nav"><button className={page==='explore'?'active':''} onClick={()=>navigation('explore')}>Explore</button><button className={page==='publish'?'active':''} onClick={()=>navigation('publish')}>Sell / Rent</button><button className={page==='activity'?'active':''} onClick={()=>navigation('activity')}>Activity</button></nav>
   <div className="header-actions">{user?<><span className="wallet-pill">◉ {yuan(user.balance_cents)}</span><button className="profile-button" onClick={()=>navigation('account')}>{user.display_name.slice(0,1).toUpperCase()}</button></>:<button className="primary small" onClick={()=>{setAuthMode('login');setAuthOpen(true)}}>Sign in / Join</button>}</div>
  </div></header>
  <main className="content">
   {error&&<div className="notice danger" role="alert">⚠ {error}<button onClick={()=>setError('')}>×</button></div>}
   {success&&<div className="notice okay" role="status">✓ {success}<button onClick={()=>setSuccess('')}>×</button></div>}
   {page==='explore'&&<>
    <section className="hero"><div className="hero-copy"><div className="eyebrow">MADE FOR THE HUST COMMUNITY</div><h1>Good finds.<br/><em>Better campus life.</em></h1><p>Find it. Sell it. Share it. One simpler way for students to exchange everyday essentials.</p><div className="hero-buttons"><button className="white-button" onClick={()=>document.getElementById('catalog')?.scrollIntoView({behavior:'smooth'})}>Explore listings <span>↗</span></button><button className="ghost-button" onClick={()=>navigation('publish')}>List an item</button></div></div><div className="hero-art" aria-hidden="true"><div className="hero-bubble bubble-a">🚲</div><div className="hero-bubble bubble-b">💻</div><div className="hero-bubble bubble-c">🍳</div><div className="hero-circle"></div></div></section>
    <section className="benefits"><div><span>01</span><strong>Student to student</strong><small>Local campus exchanges</small></div><div><span>02</span><strong>Buy, bid or rent</strong><small>Choose what fits your needs</small></div><div><span>03</span><strong>Clear status</strong><small>Know what is available</small></div></section>
    <section className="catalog" id="catalog"><div className="section-heading"><div><div className="eyebrow green">THE MARKETPLACE</div><h2>Explore campus listings<span className="brand-dot">.</span></h2></div><p>{listings.length} available item{listings.length===1?'':'s'}</p></div>
    <div className="filters"><div className="mode-switch">{([['all','All items'],['sale','For sale'],['rent','For rent']] as const).map(([val,label])=><button key={val} className={mode===val?'selected':''} onClick={()=>setMode(val)}>{label}</button>)}</div><div className="search-area"><label className="searchbox"><span>⌕</span><input aria-label="Search listings" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search bicycles, books, appliances..." /></label><select aria-label="Category" value={category} onChange={e=>setCategory(e.target.value)}>{categories.map(c=><option key={c}>{c}</option>)}</select><select aria-label="Sort" value={sort} onChange={e=>setSort(e.target.value)}><option value="newest">Newest</option><option value="price_low">Price: low to high</option><option value="price_high">Price: high to low</option></select></div></div>
    {listings.length===0?<div className="empty"><div>🛍️</div><h3>No matching items yet</h3><p>Try a different filter, or add the first listing.</p><button className="primary" onClick={()=>navigation('publish')}>Create a listing</button></div>:<div className="product-grid">{listings.map(l=><button className="product-card" key={l.id} onClick={()=>setChosen(l)}><div className="product-photo">{l.image_url?<img src={l.image_url} alt={l.title}/>:<span>{iconFor(l.category)}</span>}<span className={'product-badge '+(l.mode==='rent'?'rent':'')}>{l.mode==='sale'?'FOR SALE':'FOR RENT'}</span></div><div className="product-body"><div className="product-category">{l.category} · {l.condition.replace('_',' ')}</div><h3>{l.title}</h3><strong className="price">{yuan(l.price_cents)}{l.mode==='rent'&&<small> / hour</small>}</strong><div className="seller-line"><span>⌖ {l.dorm}</span><span>View ↗</span></div></div></button>)}</div>}
    </section>
   </>}
   {page==='publish'&&<section className="inner-page"><div className="eyebrow green">SHARE WITH YOUR COMMUNITY</div><h1>List your item<span className="brand-dot">.</span></h1><p className="page-intro">Describe what you're offering. A clear listing makes it easier for other students to decide.</p><form className="form-card listing-form" onSubmit={submitListing}><div className="form-row"><label>Transaction type<select value={form.mode} onChange={e=>setForm({...form,mode:e.target.value})}><option value="sale">Sell an item</option><option value="rent">Rent out an item</option></select></label><label>Category<select value={form.category} onChange={e=>setForm({...form,category:e.target.value})}>{categories.filter(c=>c!=='All categories').map(c=><option key={c}>{c}</option>)}</select></label></div><label>Listing title<input required minLength={3} maxLength={120} value={form.title} onChange={e=>setForm({...form,title:e.target.value})} placeholder="e.g. Used Giant city bicycle"/></label><label>Description<textarea rows={3} value={form.description} onChange={e=>setForm({...form,description:e.target.value})} placeholder="Condition, age, included accessories..." /></label><div className="form-row"><label>Condition<select value={form.condition} onChange={e=>setForm({...form,condition:e.target.value})}>{conditions.map(c=><option key={c} value={c}>{c.replace('_',' ')}</option>)}</select></label><label>{form.mode==='sale'?'Sale price (RMB)':'Hourly rental rate (RMB)'}<input type="number" required min="0.01" step="0.01" value={form.price} onChange={e=>setForm({...form,price:e.target.value})} placeholder="190.00"/></label></div>{form.mode==='rent'&&<><div className="form-row"><label>Refundable deposit (RMB)<input type="number" min="0" step="0.01" value={form.deposit} onChange={e=>setForm({...form,deposit:e.target.value})}/></label><label>Rental rules<input required value={form.rules} onChange={e=>setForm({...form,rules:e.target.value})} placeholder="e.g. Clean before return"/></label></div><div className="form-row"><label>Daily available from<input type="time" value={form.daily_start} onChange={e=>setForm({...form,daily_start:e.target.value})}/></label><label>Daily available until<input type="time" value={form.daily_end} onChange={e=>setForm({...form,daily_end:e.target.value})}/></label></div><p className="hint">This MVP supports single-day rentals in whole-hour periods. All booking times are checked in China Standard Time.</p></>}
    <div className="form-row"><label>Item photo <small>(optional, max 5 MB)</small><input type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>setFile(e.target.files?.[0]||null)}/></label><label>Purchase receipt <small>(optional; not verified)</small><input type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>setReceiptFile(e.target.files?.[0]||null)}/></label></div><button className="primary submit" disabled={loading}>{loading?'Publishing...':'Publish listing ↗'}</button></form></section>}
   {page==='activity'&&<section className="inner-page"><div className="eyebrow green">YOUR TRANSACTIONS</div><h1>Activity<span className="brand-dot">.</span></h1><p className="page-intro">Track your listings, bookings and demo wallet activity in one place.</p>{!user?<div className="empty"><p>Sign in to see your activity.</p><button className="primary" onClick={()=>setAuthOpen(true)}>Sign in</button></div>:<div className="activity-layout"><div><h2>Rental bookings</h2>{bookings.length===0?<p className="muted">No bookings yet.</p>:bookings.map(b=><div className="activity-card" key={b.id}><div><strong>Booking #{b.id}</strong><small>{fmtDate(b.start_ts)} – {fmtDate(b.end_ts)}</small><small>Rental {yuan(b.fee_cents)} · Deposit {yuan(b.deposit_cents)}</small></div><div className="activity-actions"><span className="status">{b.status}</span>{b.status==='confirmed'&&<>{b.renter_id===user.id?<button className="outline small" disabled={loading} onClick={()=>void action(()=>api(`/bookings/${b.id}/cancel`,'POST'), 'Booking cancelled; demo credits restored.')}>Cancel booking</button>:<button className="primary small" disabled={loading} onClick={()=>void action(()=>api(`/bookings/${b.id}/return`,'POST'),'Return confirmed; demo refund completed.')}>Confirm return</button>}</>}</div></div>)}<h2>Your listings</h2>{activeList.length===0?<p className="muted">You have not published an item yet.</p>:activeList.map(l=><div className="activity-card" key={l.id}><div><strong>{l.title}</strong><small>{l.mode} · {yuan(l.price_cents)} · {l.status}</small></div><div className="activity-actions">{l.status==='active'&&<><button className="outline small" onClick={()=>{setChosen(l);navigation('explore');setChosen(l)}}>Details</button>{l.mode==='sale'&&<button className="primary small" disabled={loading} onClick={()=>void action(()=>api(`/listings/${l.id}/accept-bid`,'POST'),'Highest bid accepted.')}>Accept top bid</button>}<button className="outline small" disabled={loading} onClick={()=>void action(()=>api(`/listings/${l.id}`,'DELETE'),'Listing unlisted.')}>Unlist</button></>}</div></div>)}</div><aside className="wallet-sidebar"><h2>Demo wallet</h2><div className="balance-label">Current balance</div><div className="big-balance">{yuan(user.balance_cents)}</div><p>These are fictional credits for testing checkout and rental behavior.</p><hr/><h3>Recent movements</h3>{ledger.length===0?<p className="muted">No records</p>:ledger.slice(0,10).map(x=><div className="ledger-line" key={x.id}><span>{x.kind.replaceAll('_',' ')}<small>{x.reference}</small></span><strong className={x.amount_cents>=0?'positive':'negative'}>{x.amount_cents>=0?'+':''}{yuan(x.amount_cents)}</strong></div>)}</aside></div>}</section>}
   {page==='account'&&<section className="inner-page"><div className="eyebrow green">ACCOUNT</div><h1>My profile<span className="brand-dot">.</span></h1>{user?<div className="form-card profile"><div className="large-avatar">{user.display_name.slice(0,1).toUpperCase()}</div><h2>{user.display_name}</h2><p>{user.dorm}</p><p><strong>Demo wallet:</strong> {yuan(user.balance_cents)}</p><button className="outline" onClick={()=>{setToken('');setUser(null);setBookings([]);setLedger([]);navigation('explore');notify('Signed out.')}}>Sign out</button></div>:<div className="empty"><p>You are not signed in.</p><button className="primary" onClick={()=>setAuthOpen(true)}>Sign in</button></div>}</section>}
  </main>
  <footer className="footer"><span>maimai.zuyong</span><p>Built as an individual Advanced Software Engineering course project · HUST, 2026</p><p>Educational prototype — simulated transactions only.</p></footer>
  <nav className="mobile-nav"><button className={page==='explore'?'on':''} onClick={()=>navigation('explore')}><span>⌂</span>Explore</button><button className={page==='publish'?'on':''} onClick={()=>navigation('publish')}><span>＋</span>List item</button><button className={page==='activity'?'on':''} onClick={()=>navigation('activity')}><span>▤</span>Activity</button><button className={page==='account'?'on':''} onClick={()=>navigation('account')}><span>◉</span>Account</button></nav>
  {authOpen&&<div className="modal-overlay" role="presentation" onMouseDown={()=>setAuthOpen(false)}><div className="modal auth-modal" role="dialog" aria-modal="true" aria-label="Account" onMouseDown={e=>e.stopPropagation()}><button className="close" aria-label="Close" onClick={()=>setAuthOpen(false)}>×</button><div className="eyebrow green">JOIN THE CAMPUS COMMUNITY</div><h2>{authMode==='login'?'Welcome back.':'Create your account.'}</h2><p className="muted">Student IDs are self-reported; this is not an official HUST login.</p><div className="auth-toggle"><button className={authMode==='login'?'selected':''} onClick={()=>setAuthMode('login')}>Sign in</button><button className={authMode==='register'?'selected':''} onClick={()=>setAuthMode('register')}>Register</button></div><form onSubmit={submitAuth}><label>Student ID<input required value={authForm.student_id} onChange={e=>setAuthForm({...authForm,student_id:e.target.value})} placeholder="e.g. I202621009"/></label>{authMode==='register'&&<><label>Display name<input required minLength={2} value={authForm.display_name} onChange={e=>setAuthForm({...authForm,display_name:e.target.value})}/></label><label>Dorm / residence<input required value={authForm.dorm} onChange={e=>setAuthForm({...authForm,dorm:e.target.value})}/></label></>}<label>Password<input required type="password" minLength={8} value={authForm.password} onChange={e=>setAuthForm({...authForm,password:e.target.value})}/></label><button className="primary submit" disabled={loading}>{loading?'Working...':authMode==='login'?'Sign in':'Create account'}</button></form></div></div>}
  {chosen&&<div className="modal-overlay" role="presentation" onMouseDown={()=>setChosen(null)}><div className="modal detail-modal" role="dialog" aria-modal="true" aria-label="Item details" onMouseDown={e=>e.stopPropagation()}><button className="close" aria-label="Close" onClick={()=>setChosen(null)}>×</button><div className="detail-grid"><div className="detail-picture">{chosen.image_url?<img src={chosen.image_url} alt={chosen.title}/>:<span>{iconFor(chosen.category)}</span>}</div><div className="detail-content"><div className="eyebrow green">{chosen.category.toUpperCase()} · {chosen.mode==='sale'?'FOR SALE':'FOR RENT'}</div><h2>{chosen.title}</h2><p className="detail-price">{yuan(chosen.price_cents)}{chosen.mode==='rent'&&<small> / hour</small>}</p><p>{chosen.description||'No description provided.'}</p><dl><div><dt>Condition</dt><dd>{chosen.condition.replace('_',' ')}</dd></div><div><dt>Listed by</dt><dd>{chosen.seller_name}</dd></div><div><dt>Location</dt><dd>{chosen.dorm}</dd></div><div><dt>Availability</dt><dd>{chosen.status}</dd></div></dl>{chosen.receipt_url&&<p className="hint">Receipt attached (private; unverified). {user?.id===chosen.seller_id&&<button type="button" onClick={()=>downloadReceipt(chosen.receipt_url!).catch(e=>alert(e.message))}>View receipt</button>}</p>}
    {chosen.seller_id===user?.id?<div className="owner-note">This is your own listing. Manage bids and bookings in Activity.</div>:chosen.mode==='sale'?<div className="detail-actions"><button className="primary" disabled={loading} onClick={()=>mustLogin(()=>void action(()=>api(`/listings/${chosen.id}/buy`,'POST'),'Purchase successful! The item is marked sold.'))}>Buy now · {yuan(chosen.price_cents)}</button><div className="inline-form"><input type="number" min="0.01" step="0.01" placeholder="Bid amount (¥)" value={bidValue} onChange={e=>setBidValue(e.target.value)}/><button className="outline" disabled={loading} onClick={()=>mustLogin(()=>void action(()=>api(`/listings/${chosen.id}/bids`,'POST',{amount_cents:Math.round(Number(bidValue)*100)}),'Your bid has been saved.'))}>Place bid</button></div></div>:<div className="rental-widget"><p><strong>Daily hours:</strong> {chosen.daily_start}–{chosen.daily_end} (China time)</p><p><strong>Refundable deposit:</strong> {yuan(chosen.deposit_cents)}</p><div className="rules">Owner's rules: {chosen.rules}</div><div className="form-row"><label>Start<input type="datetime-local" value={start} onChange={e=>setStart(e.target.value)}/></label><label>End<input type="datetime-local" value={end} onChange={e=>setEnd(e.target.value)}/></label></div><label className="checkbox-label"><input type="checkbox" checked={acceptRules} onChange={e=>setAcceptRules(e.target.checked)}/>I agree to the owner's rules</label><button className="primary submit" disabled={loading} onClick={()=>mustLogin(()=>void action(()=>api(`/listings/${chosen.id}/book`,'POST',{start:new Date(start).toISOString(),end:new Date(end).toISOString(),accept_rules:acceptRules}),'Rental booked. The fee and deposit are held as demo credits.'))}>Reserve this item</button><p className="hint">Choose whole-hour slots on the same day. The fee and deposit are held until return.</p></div>}
    {chosen.seller_id!==user?.id&&<div className="ask-widget"><label>Ask the seller a question</label><div className="inline-form"><input placeholder="Is it still available?" value={question} onChange={e=>setQuestion(e.target.value)}/><button className="outline" disabled={loading} onClick={()=>mustLogin(()=>void action(()=>api(`/listings/${chosen.id}/inquiries`,'POST',{message:question}), 'Your question was saved for the seller.'))}>Send</button></div></div>}
    </div></div></div></div>}
 </div>;
}
