"""Authenticated Korean meal reports generated from authorized saved snapshots."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import os
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether

from localization import translate
from nutrition_analysis import NUTRIENTS, DAYS, week_assignment, totals, meal_period
from patient_store import PatientStoreError
from profile_form import profile_summary

_FONT_LOCK = Lock()


def report_font():
    with _FONT_LOCK:
        if 'HumbleNutriKorean' in pdfmetrics.getRegisteredFontNames():
            return 'HumbleNutriKorean'
        paths = [os.environ.get('HUMBLENUTRI_PDF_FONT', ''),
                 str(Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/malgun.ttf'),
                 '/usr/share/fonts/truetype/nanum/NanumGothic.ttf']
        for path in paths:
            if path and Path(path).is_file():
                pdfmetrics.registerFont(TTFont('HumbleNutriKorean', path))
                return 'HumbleNutriKorean'
        raise PatientStoreError('PDF용 한글 TTF 글꼴이 필요합니다. HUMBLENUTRI_PDF_FONT를 설정해 주세요.')


def export_pdf(result, store):
    if store is None:
        raise PatientStoreError('로그인한 저장소가 필요합니다.')
    with store.connection() as db:
        store._principal(db)
    patient_id = result.get('patient_id')
    if patient_id:
        patient = store.get_patient(patient_id)
        # Ignore caller-supplied patient contents; reload the authorized immutable history.
        result = store.get_history(patient_id, result.get('history_id'))
        patient_name = patient['name']
    else:
        patient_name = '환자 저장 없이 생성한 식단'
    font = report_font()
    body = ParagraphStyle('body', fontName=font, fontSize=9, leading=14, wordWrap='CJK', spaceAfter=4)
    title = ParagraphStyle('title', parent=body, fontSize=21, leading=30, textColor=colors.HexColor('#304F72'), spaceAfter=14)
    heading = ParagraphStyle('heading', parent=body, fontSize=13, leading=20, spaceBefore=10, spaceAfter=8)
    small = ParagraphStyle('small', parent=body, fontSize=8, leading=12)
    center = ParagraphStyle('center', parent=small, alignment=TA_CENTER)

    def p(value, style=body):
        return Paragraph(escape(str(value)).replace('\n', '<br/>'), style)

    def grid(rows, widths, header=True):
        table = Table([[p(cell, small) for cell in row] for row in rows], colWidths=widths,
                      repeatRows=1 if header else 0, hAlign='LEFT')
        commands = [('FONTNAME', (0, 0), (-1, -1), font), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 7),
                    ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                    ('LINEBELOW', (0, 0), (-1, -1), .4, colors.HexColor('#DFE7EF'))]
        if header:
            commands.append(('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#EAF1F8')))
        table.setStyle(TableStyle(commands))
        return table

    moment = datetime.now(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M (한국 시간)')
    story = [p('HumbleNutri 주간 식단 보고서', title), p(patient_name, heading), p('발행: ' + moment),
             p('추천 당시 조건: ' + profile_summary(result['input_profile'])),
             p('이 보고서는 추천 식단입니다. 식사 완료 표시나 실제 섭취량을 의미하지 않습니다.', small),
             p('연구·시연용 자료이며 실제 적용 전 담당 영양사의 검토가 필요합니다.', small)]
    if result.get('source_notice'):
        story.append(p(result['source_notice'], small))
    assignment = week_assignment(result)
    daily = [totals(result['selected'][result['selected'].meal_num == number]) for number in assignment]
    story.extend([p('7일 편성 요약', heading), grid(
        [['요일', '식단', '열량 (kcal)', '단백질 (g)', '나트륨 (mg)']] +
        [[day, f'묶음 {result["selected_numbers"].index(number) + 1}', f'{values["calories [cal]"]:.1f}',
          f'{values["protein [g]"]:.1f}', f'{values["sodium [mg]"]:.1f}']
         for day, number, values in zip(DAYS, assignment, daily)], [28*mm, 35*mm, 34*mm, 36*mm, 37*mm]),
        p('주간 영양소 합계 · 일평균', heading), grid(
            [['영양소', '주간 합계', '일평균']] +
            [[f'{label} ({unit})', f'{sum(float(row[col]) for row in daily):,.1f}',
              f'{sum(float(row[col]) for row in daily)/7:,.1f}'] for col, (label, unit, _, _) in NUTRIENTS.items()],
            [74*mm, 48*mm, 48*mm])])
    for day, number, values in zip(DAYS, assignment, daily):
        frame = result['selected'][result['selected'].meal_num == number]
        story.extend([PageBreak(), p(day + ' 식단', title), p(patient_name, small)])
        for period in ('아침', '점심', '저녁'):
            meal = frame[frame.meal_type.map(meal_period) == period]
            rows = [['음식 · 원자료 출처', '열량 (kcal)', '단백질 (g)']]
            for _, row in meal.iterrows():
                rows.append([translate(row['title']) + ' · ' + str(row.get('data_source') or '기존 내장 레시피'),
                             f'{float(row["calories [cal]"]):.1f}', f'{float(row["protein [g]"]):.1f}'])
            story.append(KeepTogether([p(period, heading), grid(rows, [105*mm, 32*mm, 33*mm])]))
        story.extend([Spacer(1, 5*mm), p('하루 영양소 합계', heading),
                      p(' / '.join(f'{label} {values[col]:,.1f} {unit}' for col, (label, unit, _, _) in NUTRIENTS.items()), small)])
    output = BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.HexColor('#596B7D'))
        canvas.drawString(20*mm, 12*mm, 'HumbleNutri | 추천 식단 · 실제 섭취 기록 아님')
        canvas.drawRightString(190*mm, 12*mm, str(doc.page))
        canvas.restoreState()

    SimpleDocTemplate(output, pagesize=A4, leftMargin=20*mm, rightMargin=20*mm,
                      topMargin=18*mm, bottomMargin=22*mm, title='HumbleNutri 주간 식단 보고서',
                      author='HumbleNutri').build(story, onFirstPage=footer, onLaterPages=footer)
    # A long-running export must not return data after a concurrent revocation.
    with store.connection() as db:
        if patient_id:
            store.authorize_patient(db, patient_id)
        else:
            store._principal(db)
    return output.getvalue()


def render_pdf_download(result, store):
    import streamlit as st
    if store is None:
        st.info('PDF 다운로드는 로그인한 저장소가 필요합니다.')
        return
    try:
        report_font()
    except (PatientStoreError, OSError, ValueError) as exc:
        st.error(str(exc))
        return
    # Deferred generation checks the session and ownership again at download time.
    st.download_button('주간 식단 보고서 PDF 다운로드', data=lambda: export_pdf(result, store),
                       file_name='HumbleNutri_주간_식단.pdf', mime='application/pdf', on_click='ignore')
