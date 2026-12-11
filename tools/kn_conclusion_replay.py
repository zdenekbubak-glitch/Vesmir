"""One-off, read-only replay. Nine public arXiv abstracts, one call per item."""
import base64, html, json, os, re, secrets, subprocess, sys, tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from google import genai
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_and_update as production

IDS=("2612.16062v1","2612.17079v1","2612.15859v1","2612.12937v1",
     "2612.11182v1","2612.10025v1","2612.05646v1","2612.10954v1","2612.02588v1")
PUBLIC_KEY="-----BEGIN PUBLIC KEY-----\nMIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEA41H+grJ/JLgagBYyQU3y\nS4CHmFQyfhz/OqX4GKrHhchZ5W6fiLB8QDc96+uIM0BUyBoOqYlYxF1AL+cpoWLf\nw8JmwKNhq2dCKpglpt2LO1GNLBZ20qnh0Fuu1wz85rR+dZJmmysWKxsqsHQYNsfO\ncU3TUEU889Ke/BT+Ku0Y8LVUFqsb6Ff8IBeiLCSd0Ycw0QiMD9DYt9peJLlMltQT\nJSYne+sJpycEMTiq7c8kC8VwaVGY2XVcpyY8IGfsd63WfxAB3Un77zhV9iscVP2a\niVdCp8xWILbyxu4t4mwmfdkXPZo0hzSakv7/1GKMg4GQUM/tmC2ckwsSone1qSx1\n57E63aUuzPjtDLCQULxa+yUhHyM4YbMVIy90FAs/AbZHamYDW0JidVqd2yYFVnET\nNPIQy2T1kQdMdivkqOvs0Wz2ybtsp2jq9GtIuANCR6WeD7LanjJMADP9zmUuDvZQ\ntAXzDxC9eGhvh1y5pfP/PW5Wtz0/Va24X7d+gfeiyExrAgMBAAE=\n-----END PUBLIC KEY-----\n"
oaep=["-pkeyopt","rsa_padding_mode:oaep","-pkeyopt","rsa_oaep_md:sha256"]
def source(paper):
    url="https://arxiv.org/abs/"+paper
    req=Request(url,headers={"User-Agent":"Kosmonovinky one-time editorial replay (kosmonovinky.cz)"})
    with urlopen(req, timeout=16) as r:
        page=r.read().decode("utf-8")
    def extract(pattern):
        m=re.search(pattern,page,re.S)
        if not m:
            raise ValueError("arXiv metadata unavailable")
        return " ".join(html.unescape(re.sub(r"<[^>]+>"," ",m.group(1))).split())
    title=extract(r'<meta name="citation_title" content="([^"]+)"')
    abstract=extract(r'<blockquote class="abstract[^"]*">(.+?)</blockquote>').removeprefix("Abstract:").strip()
    if len(abstract)<100: raise ValueError("Insufficient primary abstract")
    return title,abstract,url
class CappedChat:
    def __init__(self,chat,events): self.chat,self.events=chat,events
    def send_message(self,prompt,**kwargs):
        try:
            t=self.chat.send_message(prompt,**kwargs)
        except Exception as e:
            self.events.append(type(e).__name__)
            raise production.DailyQuotaExhausted(type(e).__name__) from None
        m=t.usage_metadata
        self.events.append([getattr(m,k,0) or 0 for k in ("prompt_token_count","candidates_token_count","thoughts_token_count")])
        try:
            raw=json.loads(t.text)
            self.events.append({'initial_summary':raw.get('summary_cs'), 'review':raw.get('conclusion_review')})
        except (ValueError,TypeError): pass
        return t
class Cap:
    def __init__(self,c): self.real,self.chats,self.calls,self.events=c,self,0,[]
    def create(self,model):
        if self.calls: raise production.DailyQuotaExhausted("invalid or incomplete response; no retry")
        self.calls+=1
        return CappedChat(self.real.chats.create(model=model),self.events)
def seal(o):
    data=json.dumps(o,ensure_ascii=False).encode("utf-8")
    key=secrets.token_hex(32).encode()
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/"public.pem";p.write_text(PUBLIC_KEY)
        def run(args,data):
            return subprocess.run(["openssl",*args],input=data,stdout=subprocess.PIPE,check=True).stdout
        wrapped=run(["pkeyutl","-encrypt","-pubin","-inkey",str(p),*oaep],key)
        env=dict(os.environ,REPLAY_LOCAL_PASS=key.decode())
        ct=subprocess.run(["openssl","enc","-aes-256-cbc","-salt","-pbkdf2","-iter","120000","-pass","env:REPLAY_LOCAL_PASS"],env=env,input=data,stdout=subprocess.PIPE,check=True).stdout
    for name,value in (("WRAP",wrapped),("DATA",ct)):
        s=base64.b64encode(value).decode()
        for i in range(0,len(s),2000): print(f"SEALED_{name} {s[i:i+2000]}")
def main():
    key=os.environ.get("GEMINI_API_KEY")
    if not key: raise SystemExit("No test credential")
    c=genai.Client(api_key=key)
    rows=[]
    production.time.sleep=lambda _: None
    for ident in IDS:
        capped=Cap(c)
        try:
            title,abstract,url=source(ident)
            v=production.summarize_czech(capped,title,abstract,url,facebook=True,research=False)
            rows.append({"id":ident,"title":v.get("title_cs") if v else None,"summary":v.get("summary_cs") if v else None,"events":capped.events})
        except Exception as e:
            rows.append({"id":ident,"error":type(e).__name__,"events":capped.events})
            if isinstance(e,production.DailyQuotaExhausted) and "ClientError" in str(e):
                break
    seal({"model":production.GEMINI_MODEL,"rows":rows})
if __name__=="__main__": main()
