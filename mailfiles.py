"""File attachments. Downloaded files never become page HTML."""
import base64
import hashlib
import mimetypes
import re
from urllib.parse import quote

MAX_SEND = 20 * 1024 * 1024
MAX_RECEIVE = 25 * 1024 * 1024


def filename(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', "_", name or "")
    return name.strip(" .")[:160] or "attachment.bin"


def validate(files, existing=()):
    saved = {f["id"]: f for f in existing}
    total = 0
    result = []
    if len(files) > 10:
        raise ValueError()
    for entry in files:
        if "data" not in entry:
            entry = saved[entry["id"]]
        name = filename(entry["name"])
        data = entry["data"]
        raw = base64.b64decode(data, validate=True)
        total += len(raw)
        if not raw or total > MAX_SEND:
            raise ValueError()
        key = hashlib.sha256(name.encode() + b"\x00" + raw).hexdigest()
        result.append(dict(id=key, name=name, size=len(raw), data=data))
    return result


def metadata(files):
    return [{k: f[k] for k in ("id", "name", "size")} for f in files]


def mime(f):
    return mimetypes.guess_type(f["name"])[0] or "application/octet-stream"


def graph_files(files):
    return [{"@odata.type": "#microsoft.graph.fileAttachment", "name": f["name"],
             "contentType": mime(f), "contentBytes": f["data"]} for f in files]


def smtp_files(message, files):
    for f in files:
        main, sub = mime(f).split("/", 1)
        message.add_attachment(base64.b64decode(f["data"]), maintype=main,
                               subtype=sub, filename=f["name"])


def mime_files(message, selected=None):
    items = []
    for i, part in enumerate(message.walk()):
        if part.is_multipart() or not (part.is_attachment() or part.get_filename()):
            continue
        key = str(i)
        if selected is not None and key != selected:
            continue
        name = filename(part.get_filename())
        raw = part.get_payload(decode=True) or b""
        if selected is not None:
            if len(raw) > MAX_RECEIVE:
                raise ValueError()
            return name, raw
        items.append(dict(id=key, name=name, size=len(raw)))
    if selected is not None:
        raise LookupError()
    return items


def outlook_files(graph, token, rid, selected=None):
    path = "/messages/" + quote(rid, safe="") + "/attachments"
    params = {"$select": "id,name,size,isInline", "$top": 100}
    result = graph(token, path, params=params)
    items = []
    for f in result["value"]:
        if f.get("isInline") or f.get("@odata.type") != "#microsoft.graph.fileAttachment":
            continue
        name = filename(f["name"])
        if selected == f["id"]:
            if f["size"] > MAX_RECEIVE:
                raise ValueError()
            data = graph(token, path + "/" + quote(selected, safe=""))
            raw = base64.b64decode(data["contentBytes"], validate=True)
            if len(raw) > MAX_RECEIVE:
                raise ValueError()
            return name, raw
        items.append(dict(id=f["id"], name=name, size=f["size"]))
    if selected is not None:
        raise LookupError()
    return items
