"""Read bounded text attachments for the Fitness assistant."""

from pathlib import Path

MAX_FILE_BYTES = 12 * 1024 * 1024
MAX_TEXT = 24000
SUFFIXES = ('.pdf', '.docx', '.txt', '.md', '.csv', '.json', '.log', '.py')


def read_document(path, name=None):
    path = Path(path)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('文件需小于 12 MB')
    name = name or path.name
    suffix = Path(name).suffix.lower()
    if suffix == '.pdf':
        from pypdf import PdfReader

        with path.open('rb') as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                raise ValueError('请先解密 PDF')
            pages, size = [], 0
            for page in reader.pages:
                text = page.extract_text() or ''
                pages.append(text)
                size += len(text)
                if size >= MAX_TEXT:
                    break
        text = '\n\n'.join(pages)
    elif suffix == '.docx':
        from xml.etree import ElementTree
        from zipfile import ZipFile

        with ZipFile(path) as archive:
            entry = archive.getinfo('word/document.xml')
            if entry.file_size > MAX_FILE_BYTES:
                raise ValueError('Word 正文过大')
            root = ElementTree.fromstring(archive.read(entry))
        namespace = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        text = '\n'.join(''.join(node.text or '' for node in paragraph.iter(namespace + 't'))
                         for paragraph in root.iter(namespace + 'p'))
    elif suffix in SUFFIXES:
        data = path.read_bytes()
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('gb18030')
    else:
        raise ValueError('支持 PDF、DOCX、TXT、Markdown、CSV 和 JSON 等文本文件')
    if not text.strip():
        raise ValueError('文件中没有可提取的文字，扫描件请作为图片发送')
    return {'name': name, 'content': text[:MAX_TEXT]}
