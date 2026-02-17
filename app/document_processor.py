"""
Sistema de procesamiento de documentos para extracción de texto
Soporta: PDF, Word, Excel, TXT, CSV, Imágenes (OCR)
"""

import io
import logging
from typing import Tuple

logger = logging.getLogger(__name__)


def extract_text_from_file(file, file_type: str) -> Tuple[str, str]:
    """
    Extrae texto de un archivo según su tipo
    
    Args:
        file: Objeto de archivo Django
        file_type: Tipo de archivo (pdf, docx, txt, etc.)
    
    Returns:
        Tuple[str, str]: (texto_extraído, mensaje_error)
    """
    try:
        # TXT - Más simple
        if file_type == 'txt':
            return extract_text_from_txt(file)
        
        # CSV
        elif file_type == 'csv':
            return extract_text_from_csv(file)
        
        # PDF
        elif file_type == 'pdf':
            return extract_text_from_pdf(file)
        
        # Word (DOCX)
        elif file_type == 'docx':
            return extract_text_from_docx(file)
        
        # Word (DOC - antiguo)
        elif file_type == 'doc':
            return extract_text_from_doc(file)
        
        # Excel (XLSX)
        elif file_type == 'xlsx':
            return extract_text_from_xlsx(file)
        
        # Excel (XLS - antiguo)
        elif file_type == 'xls':
            return extract_text_from_xls(file)
        
        # Imágenes (OCR)
        elif file_type in ['jpg', 'jpeg', 'png']:
            return extract_text_from_image(file)
        
        else:
            return "", f"Tipo de archivo no soportado: {file_type}"
    
    except Exception as e:
        logger.exception(f"Error extrayendo texto de {file_type}")
        return "", f"Error al procesar archivo: {str(e)}"


def extract_text_from_txt(file) -> Tuple[str, str]:
    """Extrae texto de archivo TXT"""
    try:
        file.seek(0)
        content = file.read()
        
        # Intentar diferentes encodings
        for encoding in ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']:
            try:
                text = content.decode(encoding)
                return text.strip(), ""
            except (UnicodeDecodeError, AttributeError):
                continue
        
        return "", "No se pudo decodificar el archivo de texto"
    except Exception as e:
        return "", f"Error leyendo TXT: {str(e)}"


def extract_text_from_csv(file) -> Tuple[str, str]:
    """Extrae texto de archivo CSV"""
    try:
        import csv
        file.seek(0)
        
        # Intentar diferentes encodings
        for encoding in ['utf-8', 'latin-1', 'cp1252']:
            try:
                content = file.read().decode(encoding)
                file.seek(0)
                
                # Leer CSV
                csv_reader = csv.reader(io.StringIO(content))
                rows = []
                for row in csv_reader:
                    rows.append(' | '.join(row))
                
                text = '\n'.join(rows)
                return text.strip(), ""
            except (UnicodeDecodeError, AttributeError):
                continue
        
        return "", "No se pudo decodificar el archivo CSV"
    except Exception as e:
        return "", f"Error leyendo CSV: {str(e)}"


def extract_text_from_pdf(file) -> Tuple[str, str]:
    """Extrae texto de archivo PDF usando PyPDF2"""
    try:
        import PyPDF2
        
        file.seek(0)
        pdf_reader = PyPDF2.PdfReader(file)
        
        text_parts = []
        for page_num in range(len(pdf_reader.pages)):
            page = pdf_reader.pages[page_num]
            text_parts.append(page.extract_text())
        
        text = '\n'.join(text_parts)
        return text.strip(), ""
    
    except ImportError:
        return "", "PyPDF2 no está instalado. Instala con: pip install PyPDF2"
    except Exception as e:
        return "", f"Error leyendo PDF: {str(e)}"


def extract_text_from_docx(file) -> Tuple[str, str]:
    """Extrae texto de archivo DOCX usando python-docx"""
    try:
        from docx import Document
        
        file.seek(0)
        doc = Document(file)
        
        text_parts = []
        
        # Extraer párrafos
        for paragraph in doc.paragraphs:
            if paragraph.text.strip():
                text_parts.append(paragraph.text)
        
        # Extraer tablas
        for table in doc.tables:
            for row in table.rows:
                row_text = ' | '.join(cell.text.strip() for cell in row.cells)
                if row_text.strip():
                    text_parts.append(row_text)
        
        text = '\n'.join(text_parts)
        return text.strip(), ""
    
    except ImportError:
        return "", "python-docx no está instalado. Instala con: pip install python-docx"
    except Exception as e:
        return "", f"Error leyendo DOCX: {str(e)}"


def extract_text_from_doc(file) -> Tuple[str, str]:
    """
    Extrae texto de archivo DOC (formato antiguo)
    Requiere antiword o textract
    """
    try:
        import textract
        
        file.seek(0)
        text = textract.process(file, method='antiword').decode('utf-8')
        return text.strip(), ""
    
    except ImportError:
        return "", "textract no está instalado. Instala con: pip install textract"
    except Exception as e:
        # Fallback: informar que DOC antiguo no es soportado directamente
        return "", f"Formato DOC antiguo no soportado directamente. Convierte a DOCX. Error: {str(e)}"


def extract_text_from_xlsx(file) -> Tuple[str, str]:
    """Extrae texto de archivo XLSX usando openpyxl"""
    try:
        from openpyxl import load_workbook
        
        file.seek(0)
        workbook = load_workbook(file, data_only=True)
        
        text_parts = []
        
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            text_parts.append(f"\n=== Hoja: {sheet_name} ===\n")
            
            for row in sheet.iter_rows(values_only=True):
                row_text = ' | '.join(str(cell) if cell is not None else '' for cell in row)
                if row_text.strip().replace('|', '').strip():
                    text_parts.append(row_text)
        
        text = '\n'.join(text_parts)
        return text.strip(), ""
    
    except ImportError:
        return "", "openpyxl no está instalado. Instala con: pip install openpyxl"
    except Exception as e:
        return "", f"Error leyendo XLSX: {str(e)}"


def extract_text_from_xls(file) -> Tuple[str, str]:
    """Extrae texto de archivo XLS (formato antiguo) usando xlrd"""
    try:
        import xlrd
        
        file.seek(0)
        workbook = xlrd.open_workbook(file_contents=file.read())
        
        text_parts = []
        
        for sheet_idx in range(workbook.nsheets):
            sheet = workbook.sheet_by_index(sheet_idx)
            text_parts.append(f"\n=== Hoja: {sheet.name} ===\n")
            
            for row_idx in range(sheet.nrows):
                row = sheet.row(row_idx)
                row_text = ' | '.join(str(cell.value) for cell in row)
                if row_text.strip().replace('|', '').strip():
                    text_parts.append(row_text)
        
        text = '\n'.join(text_parts)
        return text.strip(), ""
    
    except ImportError:
        return "", "xlrd no está instalado. Instala con: pip install xlrd"
    except Exception as e:
        return "", f"Error leyendo XLS: {str(e)}"


def extract_text_from_image(file) -> Tuple[str, str]:
    """
    Extrae texto de imagen usando OCR (Tesseract)
    Requiere pytesseract y Pillow
    """
    try:
        from PIL import Image
        import pytesseract
        
        file.seek(0)
        image = Image.open(file)
        
        # Intentar OCR (puede fallar si Tesseract no está configurado)
        try:
            text = pytesseract.image_to_string(image, lang='spa+eng')
        except Exception as ocr_error:
            # Si falla con spa+eng, intentar solo inglés
            try:
                text = pytesseract.image_to_string(image, lang='eng')
            except:
                # Si también falla, usar sin especificar idioma
                try:
                    text = pytesseract.image_to_string(image)
                except Exception as final_error:
                    return "", (
                        "OCR no disponible. Instala Tesseract:\n"
                        "Ubuntu/Debian: sudo apt-get install tesseract-ocr tesseract-ocr-spa\n"
                        "Arch: sudo pacman -S tesseract tesseract-data-spa\n"
                        f"Error técnico: {str(final_error)}"
                    )
        
        if not text.strip():
            return "", "No se pudo extraer texto de la imagen (vacía o poco legible)"
        
        return text.strip(), ""
    
    except ImportError as e:
        if 'PIL' in str(e) or 'Image' in str(e):
            return "", "Pillow no instalado: pip install Pillow"
        elif 'pytesseract' in str(e):
            return "", "pytesseract no instalado: pip install pytesseract"
        else:
            return "", f"Dependencia faltante: {str(e)}"
    except Exception as e:
        return "", f"Error procesando imagen: {str(e)}"


def get_required_dependencies():
    """
    Retorna un diccionario de dependencias requeridas por tipo de archivo
    """
    return {
        'pdf': 'PyPDF2',
        'docx': 'python-docx',
        'doc': 'textract',
        'xlsx': 'openpyxl',
        'xls': 'xlrd',
        'images': 'Pillow, pytesseract',
        'csv': 'Built-in',
        'txt': 'Built-in',
    }


def check_dependencies():
    """
    Verifica qué dependencias están instaladas
    Retorna un diccionario con el estado
    """
    status = {}
    
    # PyPDF2
    try:
        import PyPDF2
        status['PyPDF2'] = True
    except ImportError:
        status['PyPDF2'] = False
    
    # python-docx
    try:
        from docx import Document
        status['python-docx'] = True
    except ImportError:
        status['python-docx'] = False
    
    # openpyxl
    try:
        from openpyxl import load_workbook
        status['openpyxl'] = True
    except ImportError:
        status['openpyxl'] = False
    
    # xlrd
    try:
        import xlrd
        status['xlrd'] = True
    except ImportError:
        status['xlrd'] = False
    
    # Pillow
    try:
        from PIL import Image
        status['Pillow'] = True
    except ImportError:
        status['Pillow'] = False
    
    # pytesseract
    try:
        import pytesseract
        status['pytesseract'] = True
    except ImportError:
        status['pytesseract'] = False
    
    return status
