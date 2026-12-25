const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync(require('node:path').join(__dirname,'../assets/analytics.js'),'utf8');
function simulate(url,{storage=new Map(),webdriver=false,referrer='',denyStorage=false}={}){
 const calls=[];
 const sessionStorage={getItem:k=>{if(denyStorage)throw Error('disabled');return storage.get(k)??null;},setItem:(k,v)=>{if(denyStorage)throw Error('disabled');storage.set(k,v);},removeItem:k=>{if(denyStorage)throw Error('disabled');storage.delete(k);}};
 const location=new URL(url); const ctx={window:{},navigator:{webdriver},location,document:{referrer},sessionStorage,URL,crypto:{randomUUID:()=> 'test-local-only'},fetch:(dest,opts)=>{calls.push(JSON.parse(opts.body));return Promise.resolve({ok:true});},setTimeout:()=>{}};
 vm.runInNewContext(code,ctx);
 return {calls,storage};
}
const base='https://kosmonovinky.cz/';
test('normal visits send one classified event and no storage writes',()=>{let x=simulate(base);assert.equal(x.calls.length,1);assert.equal(x.calls[0].trafficSource,'direct_unknown');assert.equal(x.storage.size,0);});
test('normal tagged Facebook visit preserves source and social attribution',()=>{let x=simulate(base+'?utm_source=facebook&utm_content=abc');assert.equal(x.calls.length,1);assert.equal(x.calls[0].trafficSource,'facebook');assert.equal(x.calls[0].social.source,'facebook');assert.equal(x.calls[0].social.post,'abc');});
test('explicit test opt-out skips all events even with UTM',()=>{let x=simulate(base+'?utm_source=facebook&kn_test=1');assert.equal(x.calls.length,0);assert.equal(x.storage.get('kn_analytics_test'),'1');});
test('internal navigation in test tab remains excluded, fresh tab normal',()=>{let x=simulate(base+'?kn_test=1');assert.equal(simulate(base+'clanky/example.html',{storage:x.storage,referrer:base}).calls.length,0);assert.equal(simulate(base+'clanky/example.html').calls.length,1);});
test('explicit reset clears test flag and resumes normal tracking',()=>{let x=simulate(base+'?kn_test=1');let y=simulate(base+'?kn_test=0',{storage:x.storage});assert.equal(y.calls.length,1);assert.equal(y.storage.size,0);});
test('explicit test URL still excludes when storage denied, ordinary URL measured',()=>{assert.equal(simulate(base+'?kn_test=1',{denyStorage:true}).calls.length,0);assert.equal(simulate(base,{denyStorage:true}).calls.length,1);});
test('webdriver and out-of-scope hosts remain excluded',()=>{assert.equal(simulate(base,{webdriver:true}).calls.length,0);assert.equal(simulate('https://example.com/').calls.length,0);});
test('GitHub Pages subpath opt-out honored, unrelated path excluded',()=>{assert.equal(simulate('https://zdenekbubak-glitch.github.io/Vesmir/?kn_test=1').calls.length,0);assert.equal(simulate('https://zdenekbubak-glitch.github.io/other/').calls.length,0);});

test('other web includes only normalized hostname, no path, query, port, userinfo or fragment',()=>{let x=simulate(base,{referrer:'https://WWW.Example.org:8443/path?private=123#hidden'});assert.equal(x.calls[0].trafficSource,'other_web');assert.equal(x.calls[0].referralDomain,'example.org');assert.equal(JSON.stringify(x.calls[0]).includes('private'),false);});
test('domain is absent for known sources, internal, direct, IPs, local and non-web URLs',()=>{for(const referrer of ['https://facebook.com/some','https://google.com/search?q=private',base,'','https://127.0.0.1/private','http://server.internal/','file://example.org/private'])assert.equal(simulate(base,{referrer}).calls[0].referralDomain,undefined);});
test('test opt-out ignores otherwise recordable external domain',()=>{assert.equal(simulate(base+'?kn_test=1',{referrer:'https://example.org/path'}).calls.length,0);});
