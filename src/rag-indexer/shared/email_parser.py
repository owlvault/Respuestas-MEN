"""
email_parser.py — Parser robusto de archivos .eml con limpieza de ruido

Resuelve:
  - Firmas largas indexadas como contenido util
  - Disclaimers de confidencialidad contaminando el indice
  - Cadenas Reply-All infinitas (solo conserva el ultimo mensaje)
  - Headers crudos en el texto
  - Encodings rotos (latin-1, cp1252, etc.)
"""

import re
import email
import email.policy
from datetime import datetime
from typing import Optional


# Patrones de corte para firmas y disclaimers
FIRMA_SEPARATORS = [
    r'\n-- \n',                          # Separador estandar de firma
    r'\n_{3,}',                          # _____ linea separadora
    r'\n-{3,}',                          # ----- linea separadora
    r'\nSent from my ',                  # Enviado desde mi iPhone/Android
    r'\nEnviado desde mi ',
    r'\nGet Outlook for ',
]

DISCLAIMER_PATTERNS = [
    r'(?i)aviso\s+de\s+confidencialidad',
    r'(?i)este\s+mensaje\s+(es\s+)?confidencial',
    r'(?i)this\s+e?-?mail\s+is\s+confidential',
    r'(?i)privileged\s+and\s+confidential',
    r'(?i)disclaimer',
    r'(?i)nota\s+legal',
    r'(?i)if\s+you\s+are\s+not\s+the\s+intended\s+recipient',
    r'(?i)si\s+usted\s+no\s+es\s+el\s+destinatario',
]

# Patron para detectar texto citado (Reply-All)
QUOTE_PATTERNS = [
    r'^>+ .*$',                          # > texto citado
    r'^El .+ escribi[oó]:?\s*$',         # El dd/mm/yyyy, Fulano escribio:
    r'^On .+ wrote:?\s*$',               # On Mon, Jan 1, ... wrote:
    r'^De:\s+.*$',                        # De: fulano@...
    r'^From:\s+.*$',                      # From: fulano@...
    r'^Enviado:\s+.*$',                   # Enviado: lunes, 1 de enero...
    r'^Sent:\s+.*$',                      # Sent: Monday, January 1...
]


def parse_eml(eml_path: str) -> Optional[dict]:
    """Parsea un archivo .eml y retorna un dict estructurado con contenido limpio.

    Returns:
        dict con keys: asunto, de, para, fecha, cuerpo_limpio, tiene_adjuntos
        None si el archivo no se puede parsear o esta vacio.
    """
    try:
        with open(eml_path, "rb") as f:
            msg = email.message_from_binary_file(f, policy=email.policy.default)
    except Exception as e:
        print(f"  [!] Error parseando {eml_path}: {e}")
        return None

    # Extraer headers
    asunto = _decode_header(msg.get("Subject", ""))
    de = _decode_header(msg.get("From", ""))
    para = _decode_header(msg.get("To", ""))
    fecha = _parse_date(msg.get("Date", ""))

    # Extraer cuerpo (prefiere text/plain, fallback a text/html limpio)
    cuerpo = _extraer_cuerpo(msg)
    if not cuerpo or not cuerpo.strip():
        return None

    # Limpiar
    cuerpo_limpio = _limpiar_cuerpo(cuerpo)
    if not cuerpo_limpio or len(cuerpo_limpio.strip()) < 20:
        return None  # Correo vacio o solo firma

    # Detectar adjuntos
    tiene_adjuntos = any(
        part.get_content_disposition() == "attachment"
        for part in msg.walk()
    )

    return {
        "asunto": asunto,
        "de": de,
        "para": para,
        "fecha": fecha,
        "cuerpo_limpio": cuerpo_limpio,
        "tiene_adjuntos": tiene_adjuntos,
    }


def _decode_header(value: str) -> str:
    """Decodifica headers MIME (pueden tener encoding RFC 2047)."""
    if not value:
        return ""
    try:
        decoded = email.header.decode_header(value)
        parts = []
        for text, charset in decoded:
            if isinstance(text, bytes):
                parts.append(text.decode(charset or "utf-8", errors="replace"))
            else:
                parts.append(text)
        return " ".join(parts)
    except Exception:
        return str(value)


def _parse_date(date_str: str) -> Optional[str]:
    """Intenta parsear la fecha del header Date a formato ISO."""
    if not date_str:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(date_str)
        return parsed.strftime("%Y-%m-%d")
    except Exception:
        return None


def _extraer_cuerpo(msg) -> str:
    """Extrae el cuerpo del email. Prefiere text/plain, fallback a text/html."""
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is None:
        # Fallback: buscar la primera parte text/*
        for part in msg.walk():
            ct = part.get_content_type()
            if ct in ("text/plain", "text/html"):
                body = part
                break

    if body is None:
        return ""

    try:
        content = body.get_content()
        if isinstance(content, bytes):
            content = content.decode("utf-8", errors="replace")
    except Exception:
        try:
            payload = body.get_payload(decode=True)
            charset = body.get_content_charset() or "utf-8"
            content = payload.decode(charset, errors="replace") if payload else ""
        except Exception:
            content = ""

    # Si es HTML, hacer una limpieza basica
    if body.get_content_type() == "text/html":
        content = _strip_html(content)

    return content


def _strip_html(html: str) -> str:
    """Limpieza basica de HTML a texto plano."""
    # Eliminar tags
    text = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL)
    text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL)
    text = re.sub(r'<[^>]+>', ' ', text)
    # Entidades HTML comunes
    text = text.replace('&nbsp;', ' ').replace('&amp;', '&')
    text = text.replace('&lt;', '<').replace('&gt;', '>')
    # Limpiar whitespace excesivo
    text = re.sub(r'\n\s*\n', '\n\n', text)
    text = re.sub(r'  +', ' ', text)
    return text.strip()


def _limpiar_cuerpo(texto: str) -> str:
    """Aplica todas las heuristicas de limpieza al cuerpo del email."""
    # 1. Cortar en separador de firma
    for pattern in FIRMA_SEPARATORS:
        match = re.search(pattern, texto)
        if match:
            texto = texto[:match.start()]
            break

    # 2. Eliminar bloques de disclaimer
    for pattern in DISCLAIMER_PATTERNS:
        match = re.search(pattern, texto)
        if match:
            # Cortar desde donde empieza el disclaimer hasta el final
            texto = texto[:match.start()]

    # 3. Eliminar cadenas Reply-All (conservar solo el ultimo mensaje)
    lines = texto.split('\n')
    clean_lines = []
    in_quote = False
    consecutive_quotes = 0

    for line in lines:
        is_quote = any(re.match(p, line) for p in QUOTE_PATTERNS)
        if is_quote:
            consecutive_quotes += 1
            if consecutive_quotes >= 3:  # 3+ lineas citadas seguidas = cortar
                in_quote = True
        else:
            consecutive_quotes = 0

        if not in_quote:
            clean_lines.append(line)
        elif not is_quote and in_quote:
            # Si salimos de la zona citada, cortamos aqui
            break

    texto = '\n'.join(clean_lines)

    # 4. Limpiar whitespace final
    texto = re.sub(r'\n{3,}', '\n\n', texto)
    return texto.strip()
