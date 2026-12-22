import copy, unittest
from gate import *
H=lambda s:sha256(s.encode())
DAY="2026-12-22"
SRC="a"*40; MORN="b"*40
PAGES={"https://kosmonovinky.cz/clanky/test.html":H("page")}
PAYLOADS={c:dict(text="Ověřený hlavní výsledek ve dvou celých větách. Jde o výpočet, ne měření.",article_url=list(PAGES)[0],tracked_url=list(PAGES)[0]+"?utm_source="+c,image_sha256=H(c),image_url="https://kosmonovinky.cz/assets/test.jpg") for c in CHANNELS}
HASHES={c:canonical_sha(p) for c,p in PAYLOADS.items()}
MARK={"schema":SCHEMA,"day":DAY,"approved":True,"source_sha":SRC,"source_news_sha256":H("news"),"original_sha":MORN,
      "original_run":123,"x_lead":"2612.32900v1","channels":PAYLOADS,"pages":PAGES}
CTX=dict(today=DAY,source_sha=SRC,source_news=b"news",current_news=b"news",original_sha=MORN,original_run=123,
         original_lead="2612.32900v1",rendered_payload_hashes=HASHES,live_page_hashes=PAGES,attempted=set(),published=set())
REF="refs/heads/codex/sisi-release-marker-test"; PATH=".github/probes/sisi-release-marker-v1.json"
EVENT={"ref":REF,"sender":{"login":OWNER},"before":"c"*40,"after":"d"*40,"forced":False,"deleted":False,"created":False}
class Tests(unittest.TestCase):
 def test_positive(self): self.assertEqual(validate(MARK,**CTX),("bluesky","facebook","x"))
 def test_event(self): validate_event(EVENT,[(PATH,"A")],PATH,expected_ref=REF)
 def test_ordinary_commit(self):
  with self.assertRaises(ValueError): validate_event(EVENT,[("data/news.json","M")],PATH,expected_ref=REF)
 def test_marker_update_and_extra_file(self):
  for change in [[(PATH,"M")],[(PATH,"A"),("README.md","M")]]:
   with self.assertRaises(ValueError): validate_event(EVENT,change,PATH,expected_ref=REF)
 def test_other_sender(self):
  with self.assertRaises(ValueError): validate_event(dict(EVENT,sender={"login":"not-owner"}),[(PATH,"A")],PATH,expected_ref=REF)
 def test_wrong_date(self):
  with self.assertRaises(ValueError): validate(dict(MARK,day="2026-12-21"),**CTX)
 def test_wrong_source(self):
  with self.assertRaises(ValueError): validate(dict(MARK,source_sha="f"*40),**CTX)
 def test_modified_news(self):
  with self.assertRaises(ValueError): validate(MARK,**dict(CTX,current_news=b"fifi"))
 def test_live_drift(self):
  with self.assertRaises(ValueError): validate(MARK,**dict(CTX,live_page_hashes={k:H("fifi") for k in PAGES}))
 def test_payload_drift(self):
  with self.assertRaises(ValueError): validate(MARK,**dict(CTX,rendered_payload_hashes=dict(HASHES,x=H("wrong"))))
 def test_attempt_and_receipt(self):
  for scope in [dict(attempted={"facebook"}),dict(published={"x"})]:
   with self.assertRaises(ValueError): validate(MARK,**dict(CTX,**scope))
 def test_no_x(self):
  channels={k:v for k,v in PAYLOADS.items() if k!="x"}
  self.assertEqual(validate(dict(MARK,x_lead=None,channels=channels),**dict(CTX,original_lead=None,rendered_payload_hashes={c:canonical_sha(p) for c,p in channels.items()})),("bluesky","facebook"))
  with self.assertRaises(ValueError):validate(MARK,**dict(CTX,original_lead=None))
 def test_no_implicit_approval(self):
  with self.assertRaises(ValueError): validate(dict(MARK,approved=False),**CTX)
 def test_incomplete_copy(self):
  with self.assertRaises(ValueError): validate(dict(MARK,channels=dict(PAYLOADS,bluesky=dict(PAYLOADS["bluesky"],text="Nedokončený text…"))),**CTX)
 def test_image_hash(self):
  with self.assertRaises(ValueError): validate(dict(MARK,channels=dict(PAYLOADS,x=dict(PAYLOADS["x"],image_sha256=H("wrong image")))),**CTX)
 def test_wrong_morning_run(self):
  with self.assertRaises(ValueError): validate(MARK,**dict(CTX,original_run=124))
if __name__=="__main__":unittest.main(verbosity=2)
