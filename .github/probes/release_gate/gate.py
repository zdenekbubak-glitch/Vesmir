"""Pure fail-closed release contract; no network, no social posting."""
import re
import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import PurePosixPath
from urllib.parse import urlsplit, parse_qs
OWNER = "zdenekbubak-glitch"
SCHEMA = "kn-social-release/v1"
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
CHANNELS = {"x", "facebook", "bluesky"}
def sha256(data): return hashlib.sha256(data).hexdigest()
def fail(reason): raise ValueError(reason)
def canonical_sha(payload):
    return sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode())
def validate_payload(channel, payload, pages):
    required={"text","article_url","tracked_url","image_sha256","image_url"}
    if not isinstance(payload,dict) or set(payload)!=required: fail("invalid payload fields")
    if payload["article_url"] not in pages: fail("target not verified")
    pp=urlsplit(payload["tracked_url"]); query=parse_qs(pp.query)
    # One exact article target, with correct channel attribution and no alternate target.
    if pp._replace(query="",fragment="").geturl()!=payload["article_url"] or query.get("utm_source")!=[channel]: fail("wrong tracked URL")
    t=payload["text"]
    if not isinstance(t,str) or not t.strip() or t.rstrip().endswith(("…","...")) or not t.rstrip().endswith((".","!","?")): fail("incomplete or empty copy")
    if not HEX64.fullmatch(payload["image_sha256"]): fail("missing image digest")
    ip=urlsplit(payload["image_url"])
    if ip.scheme!="https" or ip.netloc!="kosmonovinky.cz" or not ip.path.startswith("/assets/") or ip.fragment: fail("invalid image URL")
    # Bluesky text and visible linked suffix must fit 300 codepoints; UTF-8 facet generated from exact text.
    if channel=="bluesky" and len(t+"\n\nhttps://kosmonovinky.cz")>300: fail("Bluesky text too long without truncation")
    return canonical_sha(payload)
def check_url(url):
    p = urlsplit(url)
    return p.scheme == "https" and p.netloc == "kosmonovinky.cz" and p.path.startswith("/clanky/") and p.path.endswith(".html") and not p.query and not p.fragment
def validate_event(event, changed, marker_path, *, expected_ref):
    if event.get("ref") != expected_ref or event.get("sender", {}).get("login") != OWNER: fail("wrong ref or sender")
    if event.get("deleted") or event.get("forced") or event.get("created") or not HEX40.fullmatch(event.get("before", "")) or not HEX40.fullmatch(event.get("after", "")): fail("not an ordinary linear push")
    if list(changed) != [(marker_path, "A")]: fail("not a single explicit release marker creation")
def validate(marker, *, today, source_sha, source_news, current_news, original_sha, original_run,
             original_lead, rendered_payload_hashes, live_page_hashes, attempted, published):
    keys = {"schema","day","approved","source_sha","source_news_sha256","original_sha","original_run","x_lead","channels","pages"}
    if not isinstance(marker,dict) or set(marker)!=keys: fail("unknown marker fields")
    if marker["schema"]!=SCHEMA or marker["approved"] is not True: fail("not explicit approval")
    if marker["day"]!=today: fail("wrong day")
    if not HEX40.fullmatch(marker["source_sha"]) or marker["source_sha"]!=source_sha: fail("wrong immutable approved revision")
    if not HEX64.fullmatch(marker["source_news_sha256"]) or marker["source_news_sha256"]!=sha256(source_news): fail("approved data hash mismatch")
    if source_news!=current_news: fail("current daily data drift")
    if not HEX40.fullmatch(marker["original_sha"]) or marker["original_sha"]!=original_sha or marker["original_run"]!=original_run: fail("wrong original morning selection")
    if marker["x_lead"]!=original_lead: fail("X lead substitution")
    c=marker["channels"]; expected={"facebook","bluesky"} | ({"x"} if original_lead is not None else set())
    if not isinstance(c,dict) or set(c)!=expected: fail("channel set changed")
    p=marker["pages"]
    if not isinstance(p,dict) or not p or not all(check_url(k) and isinstance(v,str) and HEX64.fullmatch(v) for k,v in p.items()) or p!=live_page_hashes: fail("live page mismatch")
    if {k:validate_payload(k,v,p) for k,v in c.items()}!=rendered_payload_hashes: fail("channel payload changed")
    if attempted or published: fail("already attempted or published; fail closed")
    return tuple(sorted(c))
