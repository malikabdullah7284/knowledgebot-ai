"""
documents.py — Step 6: uploading knowledge (feature 4, and indexing).

When a user uploads a file, three things happen:
1. We read the plain text out of the file (PDF, .txt or .md).
2. We cut the text into small overlapping pieces called "chunks",
   so search can find the exact relevant part later.
3. Each chunk is saved with its search vector (see search.py).
"""
import base64
import json
import re
import time
import zlib

import config
from database import db
from search import term_vector


def chunk_text(text, size=900, overlap=150):
    """Cut long text into pieces of ~900 characters.

    Pieces overlap a little so a sentence cut in half still appears
    complete in the next piece. We prefer to cut at a full stop.
    """
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind(". ", start + size // 2, end)
            if cut > start:
                end = cut + 1
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return [c for c in chunks if len(c) > 20]


# ---------------------------------------------------------------------------
# PDF text extraction (standard library only)
#
# A PDF is a set of numbered "objects". Page text lives in objects with a
# stream (a blob of bytes), usually compressed with one or more filters,
# e.g. ReportLab writes  /Filter [ /ASCII85Decode /FlateDecode ]  meaning:
# first undo ASCII85, then undo Flate (zlib). The old version only tried
# Flate, so ReportLab PDFs (like Abdullah's CV) produced no text at all.
#
# Inside a decoded page stream, text is drawn with operators:
#   (Hello) Tj            draw this string
#   [(Hel) 20 (lo)] TJ    draw pieces, numbers = spacing adjustments
#   <48656C6C6F> Tj       same, but the string is written in hex
#   /F2 11 Tf             switch to font F2 (matters for decoding, below)
#
# How bytes become letters depends on the font:
#   - Simple fonts (Helvetica etc.) use WinAnsiEncoding ~ cp1252.
#   - Embedded/CID fonts often use custom codes; their /ToUnicode CMap
#     is the dictionary that maps those codes back to real Unicode.
# ---------------------------------------------------------------------------

def _pdf_objects(data):
    """Split a PDF into {object_number: (dictionary_bytes, stream_or_None)}."""
    objects = {}
    for m in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)\bendobj\b", data, re.S):
        body = m.group(2)
        stream = None
        head = body
        sm = re.search(rb"\bstream\r?\n", body)
        if sm:
            head = body[:sm.start()]
            rest = body[sm.end():]
            # Trust /Length when present: binary data may contain the
            # word "endstream" by accident, length cannot lie.
            lm = re.search(rb"/Length\s+(\d+)", head)
            if lm:
                stream = rest[:int(lm.group(1))]
            else:
                stream = rest.split(b"endstream")[0].rstrip(b"\r\n")
        objects[int(m.group(1))] = (head, stream)
    return objects


def _decode_stream(head, stream):
    """Undo a stream's filter chain, in order. Returns bytes or None."""
    fm = re.search(rb"/Filter\s*(\[[^\]]*\]|/\w+)", head)
    filters = re.findall(rb"/(\w+)", fm.group(1)) if fm else []
    raw = stream
    try:
        for name in filters:
            if name == b"FlateDecode":
                raw = zlib.decompress(raw)
            elif name == b"ASCII85Decode":
                raw = base64.a85decode(raw.strip(), adobe=True) \
                    if raw.strip().startswith(b"<~") else \
                    base64.a85decode(b"<~" + raw.strip(), adobe=True)
            elif name == b"ASCIIHexDecode":
                hextext = re.sub(rb"[^0-9A-Fa-f]", b"", raw.split(b">")[0])
                if len(hextext) % 2:
                    hextext += b"0"
                raw = bytes.fromhex(hextext.decode("ascii"))
            elif name == b"RunLengthDecode":
                out, i = bytearray(), 0
                while i < len(raw) and raw[i] != 128:
                    n = raw[i]; i += 1
                    if n < 128:
                        out += raw[i:i + n + 1]; i += n + 1
                    else:
                        out += raw[i:i + 1] * (257 - n); i += 1
                raw = bytes(out)
            else:
                return None  # e.g. DCTDecode = JPEG image, no text
    except Exception:
        return None
    return raw


def _parse_tounicode(cmap_bytes):
    """Parse a ToUnicode CMap into {code_bytes: unicode_text}.

    Handles the two common forms:
      <0041> <0042>                  bfchar: code 41 -> "B"
      <0000> <00FF> <0020>           bfrange: range of codes -> from space
      <0000> <0002> [<0041> <0042>]  bfrange with an explicit list
    """
    mapping = {}
    text = cmap_bytes.decode("latin-1", "ignore")

    def uni(hexs):
        b = bytes.fromhex(hexs)
        return b.decode("utf-16-be", "ignore") if len(b) % 2 == 0 and len(b) > 1 \
            else b.decode("latin-1", "ignore")

    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            mapping[bytes.fromhex(src)] = uni(dst)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for lo, hi, dst in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            start, end, base = int(lo, 16), int(hi, 16), int(dst, 16)
            width = len(lo) // 2
            for code in range(start, min(end, start + 65535) + 1):
                mapping[code.to_bytes(width, "big")] = chr(base + code - start)
        for lo, hi, lst in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[([^\]]*)\]", block):
            start, width = int(lo, 16), len(lo) // 2
            for i, dst in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", lst)):
                mapping[(start + i).to_bytes(width, "big")] = uni(dst)
    return mapping


def _font_maps(objects):
    """Return {resource_name like b'F2': tounicode_map_or_None}.

    Page resources say e.g. /F2 3 0 R; object 3 is the font and may point
    to a /ToUnicode CMap object. Fonts without one decode as WinAnsi.
    """
    fonts = {}
    for head, _ in objects.values():
        for name, ref in re.findall(rb"/(F\w*)\s+(\d+)\s+\d+\s+R", head):
            font_head = objects.get(int(ref), (b"", None))[0]
            if b"/BaseFont" not in font_head and b"/Subtype" not in font_head:
                continue
            cmap = None
            tm = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", font_head)
            if tm and int(tm.group(1)) in objects:
                chead, cstream = objects[int(tm.group(1))]
                if cstream is not None:
                    decoded = _decode_stream(chead, cstream)
                    if decoded:
                        cmap = _parse_tounicode(decoded)
            fonts[name] = cmap
    return fonts


def _unescape_pdf_string(raw):
    """Turn the inside of a ( ... ) PDF string into real bytes.

    Handles \\( \\) \\\\ \\n \\r \\t and octal escapes like \\227 (an em dash
    in WinAnsi) plus a backslash at end of line (line continuation).
    """
    out, i = bytearray(), 0
    simple = {ord("n"): 10, ord("r"): 13, ord("t"): 9,
              ord("b"): 8, ord("f"): 12,
              ord("("): 40, ord(")"): 41, ord("\\"): 92}
    while i < len(raw):
        c = raw[i]
        if c != 0x5C:  # not a backslash: copy as-is
            out.append(c); i += 1; continue
        i += 1
        if i >= len(raw):
            break
        c = raw[i]
        if c in simple:
            out.append(simple[c]); i += 1
        elif 0x30 <= c <= 0x37:  # up to 3 octal digits
            j = i
            while j < len(raw) and j < i + 3 and 0x30 <= raw[j] <= 0x37:
                j += 1
            out.append(int(raw[i:j], 8) & 0xFF); i = j
        elif c in (10, 13):  # escaped newline = nothing
            i += 1
            if c == 13 and i < len(raw) and raw[i] == 10:
                i += 1
        else:
            out.append(c); i += 1
    return bytes(out)


def _decode_text_bytes(raw, cmap):
    """Bytes from a Tj/TJ string -> readable text, using the font's map."""
    if cmap:
        out, i = [], 0
        while i < len(raw):
            # Codes are usually 2 bytes for CID fonts, sometimes 1.
            for width in (2, 1):
                piece = raw[i:i + width]
                if len(piece) == width and piece in cmap:
                    out.append(cmap[piece]); i += width; break
            else:
                i += 1  # unknown code: skip it rather than print garbage
        return "".join(out)
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "ignore")
    # WinAnsiEncoding is almost exactly cp1252; \x7f is used as a bullet
    # by some generators (ReportLab), and control codes are not text.
    text = raw.decode("cp1252", "ignore").replace("\x7f", "•")
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)


# One token in a page content stream: a (string), a <hex string>, an
# [array] for TJ, a /FontName, a number, or an operator word like Tj.
_TOKEN = re.compile(rb"""
      \((?:\\.|[^\\()])*\)          # literal string
    | <[0-9A-Fa-f\s]*>              # hex string
    | \[(?:\\.|[^\]\\])*\]          # array (for TJ)
    | /[^\s/<>\[\]()]+              # name, e.g. /F2
    | -?\d+(?:\.\d+)?               # number
    | [A-Za-z'"*]+                  # operator, e.g. Tj, TJ, Tf, T*
    """, re.X)


def _text_from_content(content, fonts):
    """Walk one decoded page stream and collect the drawn text in order."""
    parts, stack, font = [], [], None
    for m in _TOKEN.finditer(content):
        tok = m.group(0)
        if tok.startswith(b"("):
            stack.append(("str", _unescape_pdf_string(tok[1:-1])))
        elif tok.startswith(b"<"):
            hextext = re.sub(rb"\s", b"", tok[1:-1])
            if len(hextext) % 2:
                hextext += b"0"
            try:
                stack.append(("str", bytes.fromhex(hextext.decode("ascii"))))
            except Exception:
                stack.append(("str", b""))
        elif tok.startswith(b"["):
            # TJ array: strings mixed with spacing numbers. A large
            # negative number means a visible gap -> add a space.
            pieces = []
            for inner in _TOKEN.finditer(tok[1:-1]):
                t = inner.group(0)
                if t.startswith(b"("):
                    pieces.append(_unescape_pdf_string(t[1:-1]))
                elif t.startswith(b"<"):
                    h = re.sub(rb"\s", b"", t[1:-1])
                    if len(h) % 2:
                        h += b"0"
                    try:
                        pieces.append(bytes.fromhex(h.decode("ascii")))
                    except Exception:
                        pass
                elif re.fullmatch(rb"-?\d+(?:\.\d+)?", t) and float(t) < -150:
                    pieces.append(b" ")
            stack.append(("str", b"".join(pieces)))
        elif tok.startswith(b"/"):
            stack.append(("name", tok[1:]))
        elif re.fullmatch(rb"-?\d+(?:\.\d+)?", tok):
            stack.append(("num", tok))
        else:
            op = tok.decode("latin-1")
            if op == "Tf" and stack:  # /F2 11 Tf -> remember current font
                names = [v for kind, v in stack if kind == "name"]
                if names:
                    font = names[-1]
            elif op in ("Tj", "TJ", "'", '"'):
                strings = [v for kind, v in stack if kind == "str"]
                if strings:
                    if op in ("'", '"'):
                        parts.append("\n")
                    parts.append(_decode_text_bytes(strings[-1], fonts.get(font)))
            elif op in ("Td", "TD", "T*", "ET"):
                parts.append("\n")  # moved to a new line / ended text block
            stack = []
    return "".join(parts)


def extract_pdf_text(data: bytes) -> str:
    """Best-effort PDF text extraction using only the standard library.

    Decodes each page stream (ASCII85/Flate/ASCIIHex/RunLength filters),
    reads Tj/TJ text with the right font decoding (ToUnicode CMap when
    present, otherwise WinAnsi), and joins pages in file order.
    Scanned/image PDFs have no text layer and would need OCR.
    """
    objects = _pdf_objects(data)
    fonts = _font_maps(objects)
    pages = []
    for _num, (head, stream) in sorted(objects.items()):
        if stream is None or b"/Subtype /Image" in head or b"/Image" in head and b"/XObject" in head:
            continue  # pictures contain no text
        decoded = _decode_stream(head, stream)
        if not decoded or b"BT" not in decoded:
            continue  # not a page content stream (metadata, CMap, ...)
        if b"Tj" not in decoded and b"TJ" not in decoded:
            continue
        text = _text_from_content(decoded, fonts)
        if text.strip():
            pages.append(text)
    # Tidy up: collapse the many layout newlines/spaces into readable text.
    text = "\n".join(pages)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def extract_text(filename, data: bytes) -> str:
    """Read plain text from an uploaded file, based on its extension."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "pdf":
        return extract_pdf_text(data)
    if ext in ("txt", "md", "markdown", "text"):
        return data.decode("utf-8", "ignore")
    raise ValueError("Only PDF, .txt and .md files are supported")


def list_documents(project_id):
    """All documents uploaded to one project, newest first."""
    conn = db()
    rows = conn.execute(
        "SELECT id,filename,size,chunks,created FROM documents "
        "WHERE project_id=? ORDER BY created DESC", (project_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def upload_document(project_id, filename, raw: bytes):
    """Save + index one uploaded file. Returns (result, error, status)."""
    if len(raw) > config.MAX_FILE_BYTES:
        return None, f"File too large (max {config.MAX_FILE_BYTES // (1024 * 1024)} MB)", 413

    conn = db()
    count = conn.execute("SELECT COUNT(*) c FROM documents WHERE project_id=?",
                         (project_id,)).fetchone()["c"]
    if count >= config.MAX_DOCS:
        conn.close()
        return None, f"Document limit reached ({config.MAX_DOCS} per project)", 403

    try:
        text = extract_text(filename, raw)
    except ValueError as e:
        conn.close()
        return None, str(e), 400

    chunks = chunk_text(text)
    if not chunks:
        conn.close()
        return None, "No readable text found in this file (scanned PDFs need OCR — not in MVP)", 400

    # Save the document, then every chunk with its search vector.
    cur = conn.execute(
        "INSERT INTO documents(project_id,filename,size,chunks,created) VALUES(?,?,?,?,?)",
        (project_id, filename, len(raw), len(chunks), time.time()))
    doc_id = cur.lastrowid
    for i, ch in enumerate(chunks):
        conn.execute(
            "INSERT INTO chunks(project_id,document_id,idx,text,vector) VALUES(?,?,?,?,?)",
            (project_id, doc_id, i, ch, json.dumps(term_vector(ch))))
    conn.commit()
    conn.close()
    return {"id": doc_id, "filename": filename, "chunks": len(chunks),
            "characters": len(text)}, None, 200
