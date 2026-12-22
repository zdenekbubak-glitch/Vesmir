"""No-op CI runner; actual push-event verification and synthetic test data only."""
import os, json, subprocess
from pathlib import Path
from gate import validate_event, validate
from test_gate import CTX, MARK, PATH, REF
def main():
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    # No interpolation of untrusted input into a shell.
    raw=subprocess.check_output(["git","diff","--name-status","--no-renames","-z",event["before"],event["after"]])
    fields=raw.decode().split("\0")[:-1]
    if len(fields)%2: raise ValueError("unexpected diff")
    changed=[(fields[i+1],fields[i]) for i in range(0,len(fields),2)]
    validate_event(event,changed,PATH,expected_ref=REF)
    marker=json.loads(Path(PATH).read_text())
    assert marker==MARK, "fixture only; nothing else accepted by this test"
    print("Explicit owner-created release marker accepted by real push event",validate(marker,**CTX))
    print("PROBE ONLY: synthetic data; no posting, scheduling, token writes, external social endpoints or secrets")
if __name__=="__main__":main()
