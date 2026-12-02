"""Korean workbooks with untouched, hidden compatibility sheets."""
from io import BytesIO
import pandas as pd
from app_utils import MEAL_LABELS, bundle_label, localize_constraints
from localization import translate, ingredient_lines, directions_ko
from nutrition_analysis import NUTRIENTS, DAYS, week_assignment, totals


def plan_display(frame, details=False):
    labels = {"meal_num": "식단 번호", "meal_type": "식사", "title": "음식명", "servingSize [g]": "계산 기준 중량 (g)"}
    labels.update({column: f"{label} ({unit})" for column, (label, unit, _, _) in NUTRIENTS.items()})
    labels.update({"data_source": "실제 데이터 출처"})
    result = frame[[column for column in labels if column in frame]].copy()
    result["meal_num"] = result["meal_num"].map(bundle_label)
    result["meal_type"] = result["meal_type"].map(MEAL_LABELS).fillna(result["meal_type"])
    result["title"] = result["title"].map(translate)
    result = result.rename(columns=labels)
    if details:
        result["재료·원본 용량"] = frame["ingredients"].map(lambda value: "\n".join(ingredient_lines(value)))
        result["조리법"] = frame["directions"].map(lambda value: "\n".join(f"{i}. {step}" for i, step in enumerate(directions_ko(value), 1)))
        result["번역 안내"] = "화면용 자동 번역 · 원본 수치 유지 · 원문과 대조 가능"
    return result


def export_workbook(result):
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        plan_display(result["selected"], details=True).to_excel(writer, sheet_name="식단", index=False)
        localize_constraints(result["constraints"]).to_excel(writer, sheet_name="영양기준", index=False)
        weekly = []
        for day, number in zip(DAYS, week_assignment(result)):
            total = totals(result["selected"][result["selected"]["meal_num"] == number])
            weekly.append({"요일": day, "식단 번호": bundle_label(number),
                           **{f"{label} ({unit})": total[column] for column, (label, unit, _, _) in NUTRIENTS.items()}})
        pd.DataFrame(weekly).to_excel(writer, sheet_name="주간분석", index=False)
        from nutrition_analysis import weekly_summary
        daily_status, average = weekly_summary(result)
        daily_status['식단'] = daily_status['식단'].map(bundle_label)
        daily_status.rename(columns={col: f'{label} ({unit})' for col, (label, unit, _, _) in NUTRIENTS.items()}).to_excel(
            writer, sheet_name='일별검증', index=False)
        average.drop(columns='column').rename(columns={'실제 함량': '일평균 함량'}).to_excel(writer, sheet_name='주간일평균', index=False)
        pd.DataFrame({"안내": ["실제 음식 원자료의 영양 수치로 계산했습니다.",
                               result.get("source_notice", ""),
                               "번역은 표시용입니다. 원본 데이터는 호환용 숨김 시트에 그대로 보존했습니다."]}).to_excel(writer, sheet_name="자료안내", index=False)
        result["selected"].to_excel(writer, sheet_name="Sheet1", index=False)
        result["constraints"].to_excel(writer, sheet_name="Sheet2", index=False)
        for worksheet in writer.book.worksheets:
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for column in worksheet.columns:
                worksheet.column_dimensions[column[0].column_letter].width = 22
            for row in worksheet:
                for cell in row:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            if worksheet.title in {"Sheet1", "Sheet2"}:
                worksheet.sheet_state = "hidden"
    return output.getvalue()
