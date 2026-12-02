# HumbleNutri 인계 · 2026-12-02

## 완료
- 식사 완료: 환자·날짜·끼니별 DB 저장, 해제, 화면 전환/새 세션/저장소 재연결 후 유지. 기존 폴더에 별도 완료 구현이 없어 실제 섭취 기록과 구분해 보완함.
- 회원가입·로그인·로그아웃, scrypt(n=131072,r=8,p=1)+무작위 salt, 12~128자 비밀번호, 5회 실패 시 15분 제한, 12시간 세션. DB에는 세션 토큰의 SHA-256만 저장.
- 일반 회원/관리자 분리. 환자·식단·섭취·완료·PDF 접근 시 서버에서 세션/소유권 확인. 계정 전환/로그아웃 시 화면 상태 초기화.
- 회원별 환자 등록/수정 및 식단 이력 관리. 기존 데이터는 소유자 미지정으로 관리자만 접근하며 자동 할당하지 않음.
- 관리자 페이지: 회원/환자/이력 현황, 회원 사용 중지·재활성화, 세션 회수, 관리자 변경 기록. 회원/환자 데이터 삭제 작업 없음.
- 비밀번호 변경: 현재 비밀번호 검증, 시도 제한, 모든 기기 세션 만료 후 재로그인.
- PDF: 한글 글꼴 포함 주간 요약+요일별 식단, 실제 영양소 합계/평균, 다운로드 시 권한 재검사. 가상 자료 8페이지 텍스트·렌더링 확인 완료.

## 검증 · 데이터 보존
- 변경 범위 테스트 **26개 통과**: `test_completion.py` 3, `test_auth.py` 4, `test_accounts_data.py` 4, `test_account_ui.py` 6, `test_admin.py` 3, `test_password.py` 3, `test_pdf_report.py` 3.
- 기존 68개 테스트/API 4종 재검증 및 전체 회귀 테스트는 실행하지 않음. 음식 교체/영양 비교/추천 엔진/API 로직 변경 없음.
- 사전 코드·DB 백업: `.local/backups/20261202_080749/`.
- 스키마 3 적용 전 자동 DB 백업: `.local/backups/schema3_20261201T232336_31c3962a/patients.sqlite3`.
- 실제 DB 확장 완료: 기존 환자 **3명**, 이력 **5건** 원문 해시 동일, 소유자 미지정 **3명**, integrity=ok, 외래키 오류=0. 실제 계정 생성/데이터 삭제 없음.
- UI/PDF 로그: `.local/account-ui-tests.log`, `.local/pdf-tests.log`. PDF 검증 자료: `.local/validation/account_pdf/` (모두 가상 자료).

## 남은 작업 · 실행
- **이메일 비밀번호 재설정 미구현**: 환경변수/Streamlit 설정에 SMTP·메일·재설정 설정 없음. 실제 발송 환경 확보 후 만료/일회용 토큰, 발송 제한, 발송 실패 처리, 실제 수신 검증까지 구현해야 완료. 현재 UI에 미지원 표시.
- 최초 관리자 계정은 운영자가 직접 생성: `.venv_verify1900/Scripts/python.exe scripts/create_admin.py`. 이메일/비밀번호를 대화형 입력하며 첫 가입자 자동 승격 없음. 기존 환자는 그대로 미지정 유지.
- 실행/검증 환경: `.venv_verify1900/Scripts/python.exe` (Streamlit 1.67.0). 신규 PDF 의존성 reportlab 4.5.1, 테스트용 pypdf 6.21.4만 추가. 환경 재생성/서버 재시작 없음.
- 다른 환경 설치: `requirements.txt` (테스트는 `requirements-test.txt`). PDF는 Windows 맑은 고딕 또는 NanumGothic TTF 사용. 다른 한글 TTF는 `HUMBLENUTRI_PDF_FONT` 지정.
- 기존 전체 테스트는 인증 도입 전 fixture를 사용하므로 향후 실행할 때 인증 fixture 적용이 필요함. 이번에는 요청 범위인 신규/변경 테스트만 실행.
- Git 저장소 없는 작업 폴더이므로 커밋 대신 파일 저장. 변경 파일 스냅샷: `.local/releases/accounts-20261202.zip`.

## 수정 파일
- 기존: `Home.py`, `app_ui.py`, `dashboard_ui.py`, `patient_store.py`, `intake_store.py`, `pages/4_Patients.py`, `requirements.txt`.
- 신규: `auth_store.py`, `auth_ui.py`, `db_schema.py`, `meal_completion.py`, `meal_pdf.py`, `pages/5_Account.py`, `pages/6_Admin.py`, `scripts/create_admin.py`, `scripts/migrate_accounts.py`, `requirements-test.txt`, 위 테스트 7개, `HANDOVER.md`.
- 비밀번호 해시 기준: [OWASP Password Storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
