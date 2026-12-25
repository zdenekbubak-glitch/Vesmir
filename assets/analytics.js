/* One page-load event; no cookies, visitor identifiers or browser storage of analytics data. */
(() => {
 if (window.__kosmoAnalytics || navigator.webdriver || !['kosmonovinky.cz','www.kosmonovinky.cz','zdenekbubak-glitch.github.io'].includes(location.hostname) || (location.hostname==='zdenekbubak-glitch.github.io'&&!location.pathname.startsWith('/Vesmir/'))) return;
 window.__kosmoAnalytics=true;
 // Explicit test-only opt-out. The only stored value is a tab-local test flag,
 // never a visitor ID or analytics history. New ordinary tabs remain measured.
 const qaMode=new URL(location.href).searchParams.get('kn_test');
 let skipQa=qaMode==='1';
 try {
  if(qaMode==='1')sessionStorage.setItem('kn_analytics_test','1');
  else if(qaMode==='0')sessionStorage.removeItem('kn_analytics_test');
  else skipQa=sessionStorage.getItem('kn_analytics_test')==='1';
 } catch {}
 if(skipQa)return;
 /* Classify source category; only other_web may include a bare domain. Never send a referrer URL or search terms. */
 function classifyTraffic(pageUrl, referrer, internalNavigation = false) {
   const page = new URL(pageUrl);
   let ref = '';
   try { ref = new URL(referrer).hostname.toLowerCase(); } catch {}
   const host = page.hostname.toLowerCase();
   const internalFamilies = [
     ['kosmonovinky.cz','www.kosmonovinky.cz','zdenekbubak-glitch.github.io'],
     ['f1-posledni-zavod.zdenek-bubak.chatgpt.site','f1-posledni-zavod-monza.zdenek-bubak.chatgpt.site']
   ];
   if (internalNavigation || (ref && (ref === host || internalFamilies.some(group => group.includes(host) && group.includes(ref))))) return 'internal';
   const aliases = {google:'google',seznam:'seznam',bing:'bing',x:'x',twitter:'x',facebook:'facebook',fb:'facebook',bluesky:'bluesky',bsky:'bluesky',linkedin:'linkedin',youtube:'youtube',youtu:'youtube',newsletter:'newsletter',buttondown:'newsletter',email:'newsletter',duckduckgo:'other_search',yahoo:'other_search',ecosia:'other_search',brave:'other_search',instagram:'other_social',reddit:'other_social',tiktok:'other_social',threads:'other_social',mastodon:'other_social'};
   const tagged = (page.searchParams.get('utm_source') || '').toLowerCase();
   if (Object.hasOwn(aliases, tagged)) return aliases[tagged];
   if (!ref) return 'direct_unknown';
   if (/(^|\.)google\.(?:com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})$/.test(ref)) return 'google';
   const domains = {seznam:['seznam.cz'],bing:['bing.com'],other_search:['duckduckgo.com','search.yahoo.com','ecosia.org','search.brave.com','qwant.com','startpage.com','yandex.com','yandex.ru'],x:['x.com','twitter.com','t.co'],facebook:['facebook.com','fb.com','fb.me'],bluesky:['bsky.app','bsky.social'],linkedin:['linkedin.com','lnkd.in'],youtube:['youtube.com','youtu.be','youtube-nocookie.com'],newsletter:['buttondown.com','buttondown.email'],other_social:['instagram.com','reddit.com','tiktok.com','threads.net','threads.com','pinterest.com']};
   for (const [source, hosts] of Object.entries(domains)) if (hosts.some(domain => ref === domain || ref.endsWith('.' + domain))) return source;
   return 'other_web';
 }

 const q=new URL(location.href).searchParams;
 const aliases={x:'x',twitter:'x',facebook:'facebook',fb:'facebook',bluesky:'bluesky',bsky:'bluesky',linkedin:'linkedin',youtube:'youtube',youtu:'youtube'};
 let source=aliases[(q.get('utm_source')||'').toLowerCase()],method='utm',external=true;
 let ref='';try {ref=new URL(document.referrer).hostname.toLowerCase();external=!['kosmonovinky.cz','www.kosmonovinky.cz','zdenekbubak-glitch.github.io'].includes(ref);}catch{}
 if (!source && ref && external) {
  const domains={x:['x.com','twitter.com','t.co'],facebook:['facebook.com','fb.com','fb.me'],bluesky:['bsky.app','bsky.social'],linkedin:['linkedin.com','lnkd.in'],youtube:['youtube.com','youtu.be','youtube-nocookie.com']};
  for(const [name,hosts] of Object.entries(domains))if(hosts.some(h=>ref===h||ref.endsWith('.'+h)))source=name;
  method='referrer';
 }
 const token=(value,max)=>new RegExp('^[a-zA-Z0-9_-]{1,'+max+'}$').test(value||'')?value:'';
 const data={site:'vesmir',id:crypto.randomUUID(),path:location.pathname,trafficSource:classifyTraffic(location.href,document.referrer)};
 if(data.trafficSource==='other_web'){
  try {
   const url=new URL(document.referrer), domain=url.hostname.toLowerCase().replace(/^www\./,'').replace(/\.$/,'');
   if(['http:','https:'].includes(url.protocol)&&domain.length<=253&&/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$/.test(domain)&&!['localhost','local','internal','lan','home','test','invalid','example','onion'].includes(domain.split('.').at(-1)))data.referralDomain=domain;
  }catch{}
 }
 if(source && external)data.social={source,method,post:method==='utm'?token(q.get('utm_content'),100):'',kind:method==='utm'?token(q.get('utm_term'),24)||'unknown':'unknown'};
 const body=JSON.stringify(data);
 async function send(){try{return (await fetch('https://sber-navstevnosti.zdenek-bubak.chatgpt.site/api/analytics/collect',{method:'POST',mode:'cors',credentials:'omit',headers:{'Content-Type':'application/json'},body,keepalive:true})).ok;}catch{return false;}}
 send().then(ok=>{if(!ok)setTimeout(send,1500);});
})();
