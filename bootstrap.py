"""Startup preparation for hosted runs (Render / Docker).

The knowledge base (student roster, past pre-reads, curriculum, BSL list) holds personal data, so it is
never committed. On a host it is supplied as ONE of:
  * a Render "Secret File" named knowledge.tgz.b64  (default path /etc/secrets/knowledge.tgz.b64,
    override with KNOWLEDGE_FILE), or
  * the KNOWLEDGE_B64 environment variable,
both holding base64 of `tar -czf - knowledge` (made by `python bootstrap.py pack`).
It is unpacked into ./knowledge at startup. Locally (knowledge/ already present) nothing happens.
"""
import base64, io, os, sys, tarfile
from pathlib import Path

HERE = Path(__file__).parent
KB = HERE / "knowledge"


def _source():
    f = Path(os.environ.get("KNOWLEDGE_FILE", "/etc/secrets/knowledge.tgz.b64"))
    if f.is_file():
        return f.read_text().strip(), str(f)
    b = os.environ.get("KNOWLEDGE_B64", "").strip()
    return (b, "KNOWLEDGE_B64") if b else (None, None)


def _safe_extract(tf, dest):
    dest = dest.resolve()
    for m in tf.getmembers():
        target = (dest / m.name).resolve()
        if not (m.isfile() or m.isdir()) or not str(target).startswith(str(dest)) or not m.name.startswith("knowledge"):
            raise RuntimeError(f"refusing unsafe archive member: {m.name}")
    tf.extractall(dest)


def prepare():
    for d in ("cache", "output", "data", "work"):
        (HERE / d).mkdir(exist_ok=True)
    data, where = _source()
    if data:
        with tarfile.open(fileobj=io.BytesIO(base64.b64decode(data)), mode="r:gz") as tf:
            _safe_extract(tf, HERE)
        print(f"knowledge base loaded from {where}: {len(list(KB.glob('*.json')))} files", flush=True)
    if not (KB / "students.json").exists():
        print("WARNING: knowledge/students.json missing - add the knowledge.tgz.b64 secret file "
              "(see README 'Deploy on Render'). Pre-reads will fail until then.", flush=True)


def pack(out="knowledge.tgz.b64"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(KB, arcname="knowledge")
    Path(out).write_text(base64.b64encode(buf.getvalue()).decode())
    print(f"wrote {out} ({Path(out).stat().st_size:,} bytes) - upload it to Render as a Secret File. Do NOT commit it.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["pack"]:
        pack(*(sys.argv[2:3] or []))
    else:
        prepare()
