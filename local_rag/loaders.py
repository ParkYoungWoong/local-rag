"""Read text out of document files so they can be chunked like markdown.

Plain text and markdown are read as they are. Office files (.docx, .pptx, .xlsx), Hangul .hwpx and HTML are read
with the standard library only. PDF needs the optional pypdf package (installed into the virtual environment when
it is available offline or online); without it, PDF files are skipped with a reason.

Every loader returns markdown-like text: headings become #, ##, ### lines so the chunker can keep the section
titles, and tables become "a | b | c" rows.
"""
import html.parser
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

TEXT_SUFFIXES = {".md", ".markdown", ".txt"}
# Formats converted to markdown-like text before chunking.
DOCUMENT_SUFFIXES = {".docx", ".pptx", ".xlsx", ".hwpx", ".html", ".htm", ".pdf"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | DOCUMENT_SUFFIXES
# Size limits. Text files larger than this are usually logs or data dumps, not documents.
MAX_TEXT_BYTES = 1024 * 1024
MAX_DOCUMENT_BYTES = 50 * 1024 * 1024
# Protects against zip bombs: the total of uncompressed XML parts read from one file.
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class LoadError(Exception):
    """The file cannot be read as a document (damaged, encrypted, or a missing optional package)."""


def max_bytes(suffix):
    return MAX_DOCUMENT_BYTES if suffix.lower() in DOCUMENT_SUFFIXES else MAX_TEXT_BYTES


def is_markdown_like(suffix):
    """Whether the chunker should split this file by # headings."""
    return suffix.lower() in {".md", ".markdown"} | DOCUMENT_SUFFIXES


def pdf_available():
    import importlib.util
    return importlib.util.find_spec("pypdf") is not None


def load(path, data=None):
    """Return the text of a document file as markdown-like text."""
    path = Path(path)
    suffix = path.suffix.lower()
    if data is None:
        data = path.read_bytes()
    if suffix in TEXT_SUFFIXES:
        return decode_text(data)
    readers = {".docx": read_docx, ".pptx": read_pptx, ".xlsx": read_xlsx, ".hwpx": read_hwpx,
               ".html": read_html, ".htm": read_html, ".pdf": read_pdf}
    reader = readers.get(suffix)
    if reader is None:
        raise LoadError(f"unsupported file type: {suffix}")
    return reader(path, data)


def decode_text(data, declared=None):
    """Text in UTF-8 (with or without BOM), UTF-16 with a BOM, a declared charset, or CP949 (older Korean files)."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    encodings = ["utf-8-sig"] + ([declared] if declared else []) + ["cp949"]
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Zip based formats
# ---------------------------------------------------------------------------

def open_zip(path, data):
    import io
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise LoadError("not a valid document (damaged, or protected with a password)") from error
    if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED_BYTES:
        raise LoadError("the document expands to more than 200MB")
    return archive


def parse_xml(archive, name):
    raw = archive.read(name)
    # Office and Hangul documents never need a DTD. Refusing them avoids entity expansion attacks.
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
        raise LoadError(f"unexpected DTD in {name}")
    try:
        return ElementTree.fromstring(raw)
    except ElementTree.ParseError as error:
        raise LoadError(f"cannot read {name}: {error}") from error


def numbered(names, pattern):
    """Sort zip member names like slide10.xml after slide9.xml."""
    found = []
    for name in names:
        match = re.fullmatch(pattern, name)
        if match:
            found.append((int(match.group(1)), name))
    return [name for _, name in sorted(found)]


def clean_lines(lines):
    text = "\n".join(line.rstrip() for line in lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def read_docx(path, data):
    archive = open_zip(path, data)
    if "word/document.xml" not in archive.namelist():
        raise LoadError("word/document.xml is missing")
    body = parse_xml(archive, "word/document.xml").find(f"{W}body")
    if body is None:
        return ""
    # Localized Word names heading styles by number ("1", "21"); the real name and outline level are in styles.xml.
    styles = {}
    if "word/styles.xml" in archive.namelist():
        for style in parse_xml(archive, "word/styles.xml").iter(f"{W}style"):
            name = style.find(f"{W}name")
            outline = style.find(f"{W}pPr/{W}outlineLvl")
            styles[style.get(f"{W}styleId") or ""] = ((name.get(f"{W}val") if name is not None else "") or "",
                                                      outline.get(f"{W}val") if outline is not None else None)
    lines = []

    def paragraph_text(paragraph):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{W}tab":
                parts.append("\t")
            elif node.tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
        return "".join(parts).strip()

    def heading_level(paragraph):
        style = paragraph.find(f"{W}pPr/{W}pStyle")
        value = (style.get(f"{W}val") if style is not None else "") or ""
        name, style_outline = styles.get(value, ("", None))
        for candidate in (value, name):
            if candidate.lower() == "title":
                return 1
            match = re.match(r"(?i)heading\s*([1-6])$", candidate) or re.match(r"(?i)제목\s*([1-6])$", candidate)
            if match:
                return min(int(match.group(1)), 3)
        outline = paragraph.find(f"{W}pPr/{W}outlineLvl")
        level = outline.get(f"{W}val") if outline is not None else style_outline
        if level is not None and str(level).isdigit() and int(level) < 9:
            return min(int(level) + 1, 3)
        return 0

    def blocks(parent):
        """Paragraphs and tables in order, including those inside content controls (w:sdt) and custom XML."""
        for child in parent:
            if child.tag == f"{W}sdt":
                content = child.find(f"{W}sdtContent")
                if content is not None:
                    yield from blocks(content)
            elif child.tag == f"{W}customXml":
                yield from blocks(child)
            else:
                yield child

    for child in blocks(body):
        if child.tag == f"{W}p":
            text = paragraph_text(child)
            if not text:
                lines.append("")
                continue
            level = heading_level(child)
            lines.append(("#" * level + " " + text.replace("\n", " ")) if level else text)
            if level:
                lines.append("")
        elif child.tag == f"{W}tbl":
            for row in child.iter(f"{W}tr"):
                cells = [" ".join(paragraph_text(p) for p in cell.iter(f"{W}p")).strip() for cell in row.iter(f"{W}tc")]
                if any(cells):
                    lines.append(" | ".join(cells))
            lines.append("")
    return clean_lines(lines)


def read_pptx(path, data):
    archive = open_zip(path, data)
    slides = numbered(archive.namelist(), r"ppt/slides/slide(\d+)\.xml")
    if not slides:
        raise LoadError("no slides found")
    lines = []
    for number, name in enumerate(slides, 1):
        root = parse_xml(archive, name)
        title, texts = "", []
        for shape in root.iter(f"{P}sp"):
            placeholder = shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
            kind = placeholder.get("type", "") if placeholder is not None else ""
            paragraphs = []
            for paragraph in shape.iter(f"{A}p"):
                text = "".join(node.text or "" for node in paragraph.iter(f"{A}t")).strip()
                if text:
                    paragraphs.append(text)
            if kind in ("title", "ctrTitle") and paragraphs and not title:
                title = " ".join(paragraphs)
            else:
                texts.extend(paragraphs)
        for table in root.iter(f"{A}tbl"):
            for row in table.iter(f"{A}tr"):
                cells = ["".join(node.text or "" for node in cell.iter(f"{A}t")).strip() for cell in row.iter(f"{A}tc")]
                if any(cells):
                    texts.append(" | ".join(cells))
        lines.append(f"# Slide {number}" + (f": {title}" if title else ""))
        lines.append("")
        lines.extend(texts)
        lines.append("")
    return clean_lines(lines)


def read_xlsx(path, data):
    archive = open_zip(path, data)
    names = archive.namelist()
    shared = []
    if "xl/sharedStrings.xml" in names:
        for item in parse_xml(archive, "xl/sharedStrings.xml").iter(f"{S}si"):
            shared.append("".join(node.text or "" for node in item.iter(f"{S}t")))
    titles = {}
    if "xl/workbook.xml" in names:
        for index, sheet in enumerate(parse_xml(archive, "xl/workbook.xml").iter(f"{S}sheet"), 1):
            titles[index] = sheet.get("name") or f"Sheet {index}"
    lines = []
    for name in numbered(names, r"xl/worksheets/sheet(\d+)\.xml"):
        number = int(re.search(r"(\d+)\.xml$", name).group(1))
        lines.append(f"# {titles.get(number, f'Sheet {number}')}")
        lines.append("")
        for row in parse_xml(archive, name).iter(f"{S}row"):
            cells = []
            for cell in row.iter(f"{S}c"):
                kind = cell.get("t")
                value = cell.find(f"{S}v")
                if kind == "s" and value is not None and (value.text or "").isdigit():
                    index = int(value.text)
                    cells.append(shared[index] if index < len(shared) else "")
                elif kind == "inlineStr":
                    cells.append("".join(node.text or "" for node in cell.iter(f"{S}t")))
                else:
                    cells.append(value.text if value is not None and value.text else "")
            if any(cell.strip() for cell in cells):
                lines.append(" | ".join(cell.strip() for cell in cells))
        lines.append("")
    return clean_lines(lines)


def hwpx_text(node):
    """Text of an hp:t element. It is mixed content: line breaks and tabs are child elements with text after them."""
    parts = [node.text or ""]
    for child in node:
        name = child.tag.rsplit("}", 1)[-1]
        if name == "lineBreak":
            parts.append("\n")
        elif name == "tab":
            parts.append("\t")
        parts.append(child.tail or "")
    return "".join(parts)


def read_hwpx(path, data):
    archive = open_zip(path, data)
    sections = numbered(archive.namelist(), r"Contents/section(\d+)\.xml")
    if not sections:
        raise LoadError("Contents/section0.xml is missing")
    lines = []
    for name in sections:
        root = parse_xml(archive, name)
        for paragraph in root.iter():
            if not paragraph.tag.endswith("}p"):
                continue
            text = "".join(hwpx_text(node) for node in paragraph.iter() if node.tag.endswith("}t")).strip()
            # Nested paragraphs (inside tables) are visited again on their own, so only keep leaf paragraphs.
            if text and not any(child.tag.endswith("}p") for child in paragraph.iter() if child is not paragraph):
                lines.append(text)
        lines.append("")
    return clean_lines(lines)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

class _HtmlText(html.parser.HTMLParser):
    BLOCKS = {"p", "div", "li", "tr", "br", "section", "article", "header", "footer", "table", "ul", "ol", "pre",
              "blockquote", "h4", "h5", "h6", "dt", "dd"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.current, self.skip, self.heading = [], [], 0, 0

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.current)).strip()
        if text:
            self.lines.append(("#" * self.heading + " " + text) if self.heading else text)
            if self.heading:
                self.lines.append("")
        self.current = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template", "svg"):
            self.skip += 1
        elif tag in ("h1", "h2", "h3"):
            self.flush()
            self.heading = int(tag[1])
        elif tag in ("td", "th"):
            self.current.append(" | ")
        elif tag in self.BLOCKS:
            self.flush()

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template", "svg"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("h1", "h2", "h3"):
            self.flush()
            self.heading = 0
        elif tag in self.BLOCKS:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.current.append(data)


def read_html(path, data):
    match = re.search(rb"<meta[^>]+charset=[\"']?([A-Za-z0-9_-]+)", data[:4096], re.I)
    declared = match.group(1).decode("ascii", errors="ignore").lower() if match else None
    parser = _HtmlText()
    parser.feed(decode_text(data, declared))
    parser.flush()
    return clean_lines(line.strip(" |") if " | " in line else line for line in parser.lines)


# ---------------------------------------------------------------------------
# PDF (optional pypdf)
# ---------------------------------------------------------------------------

def read_pdf(path, data):
    try:
        import io
        import logging
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as error:
        raise LoadError("reading PDF needs the pypdf package (run `local-rag install` again to add it)") from error
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    raise LoadError("the PDF is protected with a password")
            except Exception as error:
                raise LoadError("the PDF is protected with a password") from error
        lines = []
        for number, page in enumerate(reader.pages, 1):
            text = (page.extract_text() or "").strip()
            if text:
                lines.append(f"# Page {number}")
                lines.append("")
                lines.append(text)
                lines.append("")
    except LoadError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as error:
        raise LoadError(f"cannot read the PDF: {error}") from error
    if not lines:
        raise LoadError("the PDF has no text layer (scanned images need OCR first)")
    return clean_lines(lines)
