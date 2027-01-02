ARG BASE
FROM $BASE
COPY tests /opt/trade/tests
COPY loopback_entry.py /opt/trade/
RUN ["python", "-c", "p='/opt/trade/engine/live.py'; s=open(p).read(); a='    block()\\n'; assert s.count(a)==1; open(p,'w').write(s.replace(a, a+'    from loopback_entry import run\\n    raise SystemExit(run())\\n'))"]
