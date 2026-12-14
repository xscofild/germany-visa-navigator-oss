from __future__ import annotations

import io
import warnings
import zipfile
from contextlib import ExitStack
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import PurePath

import pymupdf
import pytesseract
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_PAGES = 50
MAX_PIXELS = 20_000_000
MAX_DOCUMENT_TEXT = 300_000
IMAGE_FORMATS = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}
EXTENSIONS = {'.pdf', '.docx', *IMAGE_FORMATS}
WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
TESSERACT_TIMEOUT = 15


class DocumentError(ValueError):
    pass


@dataclass
class Section:
    location: str
    text: str


@dataclass
class DocumentText:
    page_count: int | None
    sections: list[Section] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_file(data: bytes, name: str) -> str:
    extension = PurePath(name).suffix.lower()
    if not data or len(data) > MAX_FILE_BYTES:
        raise DocumentError('Файл пуст или превышает 25 МиБ.')
    if extension not in EXTENSIONS:
        raise DocumentError('Поддерживаются PDF, DOCX, JPG, PNG и WEBP.')
    signatures = {
        '.pdf': data.startswith(b'%PDF-'),
        '.docx': data.startswith(b'PK\x03\x04'),
        '.jpg': data.startswith(b'\xff\xd8\xff'),
        '.jpeg': data.startswith(b'\xff\xd8\xff'),
        '.png': data.startswith(b'\x89PNG\r\n\x1a\n'),
        '.webp': data.startswith(b'RIFF') and data[8:12] == b'WEBP',
    }
    if not signatures[extension]:
        raise DocumentError('Содержимое файла не соответствует расширению.')
    return extension


@lru_cache(maxsize=1)
def ocr_languages() -> str:
    languages = set(pytesseract.get_languages())
    selected = [language for language in ('eng', 'deu', 'rus', 'ukr', 'tur') if language in languages]
    if not selected:
        raise DocumentError('У Tesseract отсутствуют языковые пакеты.')
    return '+'.join(selected)


def ocr(image: Image.Image) -> str:
    if image.width * image.height > MAX_PIXELS:
        raise DocumentError('Изображение превышает 20 мегапикселей.')
    prepared = ImageOps.exif_transpose(image).convert('RGBA')
    background = Image.new('RGB', prepared.size, 'white')
    background.paste(prepared, mask=prepared.getchannel('A'))
    background.thumbnail((2600, 2600))
    return pytesseract.image_to_string(background, lang=ocr_languages(), timeout=TESSERACT_TIMEOUT).strip()


def image_text(data: bytes, expected: str | None = None) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(data), formats=list(set(IMAGE_FORMATS.values()))) as image:
            if expected and image.format != expected:
                raise DocumentError('Формат изображения не совпадает с расширением.')
            if getattr(image, 'n_frames', 1) != 1:
                raise DocumentError('Анимированные изображения не поддерживаются.')
            return ocr(image)


def pdf_document(data: bytes) -> DocumentText:
    with ExitStack() as documents:
        pdf = documents.enter_context(pymupdf.open(stream=data, filetype='pdf'))
        if pdf.needs_pass:
            raise DocumentError('PDF требует пароль для открытия.')
        if not 1 <= pdf.page_count <= MAX_PAGES:
            raise DocumentError('В PDF должно быть от 1 до 50 страниц.')
        result = DocumentText(pdf.page_count)
        if pdf_has_attachments(pdf):
            # Import page content and resources only. Never retrieve embedded file payloads.
            pages = documents.enter_context(pymupdf.open())
            pages.insert_pdf(pdf, links=False, annots=False, widgets=False)
            pdf = pages
            result.warnings.append('Вложения PDF пропущены. Проанализированы только страницы документа.')
        for page in pdf:
            location = f'стр. {page.number + 1}'
            text = page.get_text(sort=True).strip()
            area = page.rect.get_area()
            image_area = sum((pymupdf.Rect(info['bbox']) & page.rect).get_area() for info in page.get_image_info())
            if len(text) < 45 or (area and image_area / area > 0.45):
                try:
                    if not area:
                        raise DocumentError('Пустая страница.')
                    scale = min(3, 2600 / max(page.rect.width, page.rect.height))
                    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False, annots=False)
                    scanned = ocr(Image.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples))
                    if scanned and scanned != text:
                        text = '\n'.join(filter(None, (text, scanned)))
                except (DocumentError, RuntimeError, OSError, ValueError):
                    result.warnings.append(f'{location}: скан прочитан частично или не распознан.')
            if text:
                result.sections.append(Section(location, text))
            else:
                result.warnings.append(f'{location}: текст не найден.')
            if len(text) >= 45 and image_area < area * 0.45:
                try:
                    tables = page.find_tables(strategy='lines_strict').tables
                    for number, table in enumerate(tables[:10], 1):
                        for row, cells in enumerate(table.extract()[:100], 1):
                            text = ' | '.join(' '.join((cell or '').split()) for cell in cells)
                            if text.strip(' |'):
                                result.sections.append(Section(f'{location}, табл. {number}, строка {row}', text))
                except (RuntimeError, ValueError, TypeError):
                    result.warnings.append(f'{location}: структура таблицы прочитана частично.')
        return result


def pdf_has_attachments(pdf: pymupdf.Document) -> bool:
    if pdf.embfile_count() or pdf.xref_get_key(pdf.pdf_catalog(), 'AF')[0] != 'null':
        return True
    return any(
        pdf.xref_get_key(page.xref, 'AF')[0] != 'null'
        or any(kind == pymupdf.PDF_ANNOT_FILE_ATTACHMENT for _, kind, _ in page.annot_xrefs())
        for page in pdf
    )


def paragraph_text(element) -> str:
    return ''.join(node.text or '' for node in element.iter(f'{WORD}t')).strip()


def docx_document(data: bytes) -> DocumentText:
    result = DocumentText(None)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if (len(entries) > 500 or len(entries) != len(names)
                or sum(entry.file_size for entry in entries) > 55 * 1024 * 1024
                or any(entry.flag_bits & 1 for entry in entries)):
            raise DocumentError('Архив DOCX превышает ограничения или защищён паролем.')
        if {'[Content_Types].xml', 'word/document.xml'} - names:
            raise DocumentError('Файл не содержит структуру DOCX.')
        if any(part.lower().startswith(('word/embeddings/', 'word/activex/', 'word/vba')) for part in names):
            raise DocumentError('Загрузите DOCX без макросов и вложенных объектов.')
        if archive.getinfo('word/document.xml').file_size > 5 * 1024 * 1024:
            raise DocumentError('Текстовая структура DOCX слишком большая.')
        root = ElementTree.fromstring(archive.read('word/document.xml'), forbid_dtd=True)
        if any(root.iter(f'{WORD}altChunk')):
            raise DocumentError('DOCX содержит вложенное содержимое неподдерживаемого типа.')
        body = root.find(f'{WORD}body')
        if body is None:
            raise DocumentError('В DOCX отсутствует основной текст.')
        table_number = 0
        for number, block in enumerate(body, 1):
            if block.tag == f'{WORD}tbl':
                table_number += 1
                for row, element in enumerate(block.findall(f'{WORD}tr'), 1):
                    cells = [' / '.join(filter(None, (paragraph_text(p) for p in cell.iter(f'{WORD}p'))))
                             for cell in element.findall(f'{WORD}tc')]
                    if any(cells):
                        result.sections.append(Section(f'табл. {table_number}, строка {row}', ' | '.join(cells)))
            elif text := paragraph_text(block):
                result.sections.append(Section(f'абзац {number}', text))
        pictures = sorted(part for part in names if part.startswith('word/media/') and PurePath(part).suffix.lower() in IMAGE_FORMATS)
        if len(pictures) > 12:
            result.warnings.append('Прочитаны первые 12 встроенных изображений DOCX.')
        for number, part in enumerate(pictures[:12], 1):
            location = f'встроенное изображение {number}'
            try:
                if text := image_text(archive.read(part)):
                    result.sections.append(Section(location, text))
            except (DocumentError, OSError, RuntimeError, Image.DecompressionBombError, Image.DecompressionBombWarning):
                result.warnings.append(f'{location}: не удалось распознать.')
    return result


def read_document(data: bytes, name: str) -> DocumentText:
    extension = check_file(data, name)
    try:
        if extension == '.pdf':
            document = pdf_document(data)
        elif extension == '.docx':
            document = docx_document(data)
        else:
            document = DocumentText(1, [Section('изображение', image_text(data, IMAGE_FORMATS[extension]))])
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise DocumentError('Изображение превышает безопасный размер.') from error
    except pytesseract.TesseractNotFoundError as error:
        raise DocumentError('На сервере недоступен Tesseract OCR.') from error
    except (UnidentifiedImageError, OSError, RuntimeError, zipfile.BadZipFile, ElementTree.ParseError, DefusedXmlException) as error:
        raise DocumentError('Не удалось безопасно прочитать файл. Проверьте его формат и целостность.') from error
    sections: list[Section] = []
    chars_left = MAX_DOCUMENT_TEXT
    for section in document.sections:
        if section.text and chars_left > 0 and len(sections) < 600:
            sections.append(Section(section.location, section.text[:chars_left]))
            chars_left -= len(sections[-1].text)
    if len(sections) < len(document.sections) or chars_left == 0:
        document.warnings.append('Достигнут лимит текста. Для оставшихся сведений загрузите отдельные страницы.')
    document.sections = sections
    if not sections:
        document.warnings.append('Читаемый текст не найден. Добавьте более чёткую копию.')
    return document
