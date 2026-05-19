import os
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER

def generar_oficio_pdf(output_path: str, requerimiento_id: str, pregunta: str, respuesta: str):
    """Genera el documento formal en PDF con la respuesta al requerimiento."""
    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        rightMargin=72, leftMargin=72,
        topMargin=72, bottomMargin=18
    )
    
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='Justify', alignment=TA_JUSTIFY, fontSize=11, leading=14))
    styles.add(ParagraphStyle(name='CenterTitle', alignment=TA_CENTER, fontSize=14, spaceAfter=20, fontName="Helvetica-Bold"))
    
    story = []
    
    # Encabezado
    story.append(Paragraph("MINISTERIO DE EDUCACIÓN NACIONAL", styles['CenterTitle']))
    story.append(Paragraph("Respuesta Oficial a Requerimiento", styles['CenterTitle']))
    story.append(Spacer(1, 20))
    
    # Referencia
    story.append(Paragraph(f"<b>Referencia:</b> Requerimiento ID: {requerimiento_id}", styles['Normal']))
    story.append(Spacer(1, 12))
    
    # Pregunta
    story.append(Paragraph("<b>Asunto / Pregunta del Requerimiento:</b>", styles['Normal']))
    story.append(Spacer(1, 6))
    story.append(Paragraph(pregunta, styles['Justify']))
    story.append(Spacer(1, 20))
    
    # Respuesta
    story.append(Paragraph("<b>Respuesta Oficial:</b>", styles['Normal']))
    story.append(Spacer(1, 6))
    
    # Manejar múltiples párrafos si los hay
    for p in respuesta.split('\n'):
        if p.strip():
            story.append(Paragraph(p.strip(), styles['Justify']))
            story.append(Spacer(1, 10))
            
    doc.build(story)
    return output_path

def generar_detalle_fuentes_pdf(output_path: str, requerimiento_id: str, pregunta: str, documentos_contexto: list):
    """Genera el reporte PDF con el detalle de las fuentes utilizadas (Trazabilidad)."""
    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        rightMargin=72, leftMargin=72,
        topMargin=72, bottomMargin=18
    )
    
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='JustifySmall', alignment=TA_JUSTIFY, fontSize=9, leading=11, textColor="grey"))
    styles.add(ParagraphStyle(name='CenterTitle', alignment=TA_CENTER, fontSize=14, spaceAfter=20, fontName="Helvetica-Bold"))
    
    story = []
    
    story.append(Paragraph("REPORTE DE TRAZABILIDAD Y FUENTES", styles['CenterTitle']))
    story.append(Spacer(1, 10))
    story.append(Paragraph(f"<b>Requerimiento:</b> {requerimiento_id}", styles['Normal']))
    story.append(Paragraph(f"<b>Pregunta Analizada:</b> {pregunta}", styles['Normal']))
    story.append(Spacer(1, 20))
    
    story.append(Paragraph("<b>Extractos Documentales Recuperados por RAG:</b>", styles['Normal']))
    story.append(Spacer(1, 10))
    
    for idx, doc_ctx in enumerate(documentos_contexto):
        fuente = doc_ctx.metadata.get("source", "Fuente desconocida")
        story.append(Paragraph(f"<b>Fuente #{idx+1}:</b> {fuente}", styles['Normal']))
        # Escapar XML chars para reportlab
        texto_limpio = doc_ctx.page_content.replace('<', '&lt;').replace('>', '&gt;')
        story.append(Paragraph(texto_limpio, styles['JustifySmall']))
        story.append(Spacer(1, 15))
        
    doc.build(story)
    return output_path

def generar_documento_afinamiento(output_path: str, requerimiento_id: str, pregunta: str, documentos_contexto: list):
    """Genera un archivo de texto en crudo para ser usado en Prompt Engineering con LLMs externos."""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(f"=== DOCUMENTO DE AFINAMIENTO PARA LLM ===\n")
        f.write(f"REQUERIMIENTO ID: {requerimiento_id}\n")
        f.write(f"PREGUNTA ORIGINAL: {pregunta}\n\n")
        f.write(f"INSTRUCCIONES SUGERIDAS PARA EL LLM:\n")
        f.write(f"Actúa como un experto legal gubernamental. Utiliza el siguiente contexto recuperado de nuestras bases de datos para responder a la pregunta original. Debes ser formal, claro y citar siempre la fuente entre corchetes, ej: [NombreFuente.pdf] o [nombre_correo.eml].\n\n")
        f.write(f"--- INICIO DEL CONTEXTO RECUPERADO ---\n\n")
        
        for idx, doc_ctx in enumerate(documentos_contexto):
            fuente = doc_ctx.metadata.get("source", "Fuente desconocida")
            f.write(f"FUENTE {idx+1}: {fuente}\n")
            f.write(f"CONTENIDO:\n{doc_ctx.page_content}\n")
            f.write(f"----------------------------------------\n\n")
            
        f.write(f"--- FIN DEL CONTEXTO ---\n")
    return output_path
