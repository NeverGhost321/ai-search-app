# backend/pdf_report.py
"""
Генерация PDF-отчётов с результатами поиска.
Улучшенное форматирование для профессионального вида.
"""

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from datetime import datetime
import io
import os


def register_cyrillic_font():
    """Регистрирует шрифт с поддержкой кириллицы"""
    font_paths = [
        "C:\\Windows\\Fonts\\arial.ttf",
        "C:\\Windows\\Fonts\\times.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Arial.ttf",
    ]
    
    for path in font_paths:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont("CustomFont", path))
                return "CustomFont"
            except:
                continue
    return "Helvetica"


FONT_NAME = register_cyrillic_font()


def generate_search_report(query: str, articles: list, category: str = None, user_email: str = None) -> bytes:
    """
    Генерирует профессиональный PDF-отчёт с улучшенным форматированием.
    """
    
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=1.5*cm,
        leftMargin=1.5*cm,
        topMargin=2*cm,
        bottomMargin=2*cm,
        title=f"AI Search Report - {query[:50]}"
    )
    
    styles = getSampleStyleSheet()
    
    # === СТИЛИ ===
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontName=FONT_NAME,
        fontSize=20,
        spaceAfter=1.5*cm,
        textColor=colors.HexColor('#667eea'),
        alignment=1,  # Center
        leading=24,
    )
    
    subtitle_style = ParagraphStyle(
        'Subtitle',
        parent=styles['Normal'],
        fontName=FONT_NAME,
        fontSize=12,
        spaceAfter=0.8*cm,
        textColor=colors.HexColor('#4b5563'),
        alignment=1,
    )
    
    section_style = ParagraphStyle(
        'Section',
        parent=styles['Heading2'],
        fontName=FONT_NAME,
        fontSize=14,
        spaceAfter=0.5*cm,
        spaceBefore=0.8*cm,
        textColor=colors.black,
        borderWidth=0,
        borderPadding=5,
        borderColor=colors.HexColor('#667eea'),
    )
    
    normal_style = ParagraphStyle(
        'CustomNormal',
        parent=styles['Normal'],
        fontName=FONT_NAME,
        fontSize=10,
        leading=14,
        spaceAfter=0.3*cm,
    )
    
    meta_style = ParagraphStyle(
        'Meta',
        parent=styles['Normal'],
        fontName=FONT_NAME,
        fontSize=9,
        textColor=colors.HexColor('#6b7280'),
        spaceAfter=0.2*cm,
    )
    
    footer_style = ParagraphStyle(
        'Footer',
        parent=styles['Normal'],
        fontName=FONT_NAME,
        fontSize=8,
        textColor=colors.grey,
        alignment=2,  # Right
    )
    
    elements = []
    
    # === ЗАГОЛОВОК ===
    elements.append(Paragraph("🔍 AI Search Assistant", title_style))
    elements.append(Spacer(1, 0.3*cm))
    
    # Подзаголовок
    elements.append(Paragraph("Отчёт по результатам поиска научных статей", subtitle_style))
    elements.append(Spacer(1, 0.5*cm))
    
    # === МЕТА-ИНФОРМАЦИЯ ===
    meta_info = []
    meta_info.append(f"<b>Поисковый запрос:</b> {query}")
    meta_info.append(f"<b>Дата генерации:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}")
    if category:
        meta_info.append(f"<b>Категория:</b> {category}")
    if user_email:
        meta_info.append(f"<b>Пользователь:</b> {user_email}")
    meta_info.append(f"<b>Всего найдено:</b> {len(articles)} статей")
    
    for item in meta_info:
        elements.append(Paragraph(item, meta_style))
    
    elements.append(Spacer(1, 0.8*cm))
    
    # === ТАБЛИЦА РЕЗУЛЬТАТОВ ===
    elements.append(Paragraph(f"📄 Результаты поиска", section_style))
    
    if articles:
        # Заголовки таблицы
        table_data = [[
            '<b>№</b>',
            '<b>Название</b>',
            '<b>Авторы</b>',
            '<b>Год</b>',
            '<b>Ссылка</b>'
        ]]
        
        # Данные (максимум 50 статей для читаемости)
        for i, article in enumerate(articles[:50], 1):
            # Название (обрезаем до 80 символов)
            title = article.get('title', 'Без названия')
            if len(title) > 80:
                title = title[:77] + '...'
            # Экранируем специальные символы для ReportLab
            title = title.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            
            # Авторы (первые 3)
            authors = article.get('authors', [])
            if isinstance(authors, list):
                authors_str = ', '.join(authors[:3])
                if len(authors) > 3:
                    authors_str += ' и др.'
            else:
                authors_str = str(authors)[:60]
            authors_str = authors_str.replace('&', '&amp;')
            
            # Год
            year = article.get('published', '')[:4] if article.get('published') else 'N/A'
            
            # Ссылка (сокращаем)
            pdf_link = article.get('pdf', article.get('link', 'N/A'))
            if len(pdf_link) > 50:
                pdf_link = pdf_link[:47] + '...'
            pdf_link = pdf_link.replace('&', '&amp;')
            
            table_data.append([
                str(i),
                title,
                authors_str,
                year,
                pdf_link
            ])
        
        # Создаём таблицу с улучшенным форматированием
        table = Table(
            table_data,
            colWidths=[0.7*cm, 6*cm, 3.5*cm, 1.2*cm, 4.4*cm],
            repeatRows=1,  # Повторять заголовок на каждой странице
            style=[
                # Заголовок
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#667eea')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('FONTNAME', (0, 0), (-1, 0), FONT_NAME),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('TOPPADDING', (0, 0), (-1, 0), 12),
                
                # Выравнивание
                ('ALIGN', (0, 0), (0, -1), 'CENTER'),  # № по центру
                ('ALIGN', (3, 0), (3, -1), 'CENTER'),  # Год по центру
                ('ALIGN', (0, 1), (-1, -1), 'LEFT'),   # Остальное слева
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),   # Всё сверху
                
                # Сетка
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#d1d5db')),
                ('LINEBELOW', (0, 0), (-1, 0), 2, colors.HexColor('#667eea')),
                
                # Чередование строк
                ('BACKGROUND', (0, 1), (-1, -1), colors.white),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [
                    colors.HexColor('#f9fafb'),
                    colors.white
                ]),
                
                # Отступы
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('TOPPADDING', (0, 0), (-1, -1), 6),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                
                # Шрифт для данных
                ('FONTNAME', (0, 1), (-1, -1), FONT_NAME),
                ('FONTSIZE', (0, 1), (-1, -1), 8.5),
            ]
        )
        elements.append(table)
        
        # Если статей больше 50
        if len(articles) > 50:
            elements.append(Spacer(1, 0.5*cm))
            elements.append(Paragraph(
                f"<i>Примечание: Показаны первые 50 из {len(articles)} статей. "
                f"Полный список доступен в веб-интерфейсе.</i>",
                footer_style
            ))
    else:
        # Нет результатов
        elements.append(Paragraph(
            "❌ По вашему запросу не найдено статей.",
            ParagraphStyle(
                'NoResults',
                parent=styles['Normal'],
                fontName=FONT_NAME,
                fontSize=11,
                textColor=colors.HexColor('#dc2626'),
                spaceAfter=1*cm,
            )
        ))
        elements.append(Paragraph(
            "Рекомендации:<br/>"
            "• Проверьте правильность написания запроса<br/>"
            "• Используйте ключевые слова на английском языке<br/>"
            "• Попробуйте более общие термины",
            normal_style
        ))
    
    # === ФУТЕР ===
    elements.append(PageBreak())
    elements.append(Spacer(1, 1.5*cm))
    
    footer_text = f"""
    <para align="center" fontName="{FONT_NAME}" fontSize="8" textColor="grey">
    Отчёт сгенерирован системой <b>AI Search Assistant</b><br/>
    Источник: https://arxiv.org • {datetime.now().year}<br/>
    <i>Система интеллектуального поиска научных публикаций</i>
    </para>
    """
    elements.append(Paragraph(footer_text, footer_style))
    
    # === ГЕНЕРАЦИЯ PDF ===
    try:
        doc.build(elements)
        pdf_bytes = buffer.getvalue()
        buffer.close()
        return pdf_bytes
    except Exception as e:
        buffer.close()
        raise RuntimeError(f"PDF generation failed: {e}")