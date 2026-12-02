장안대학교 컴퓨터공학과 1학년 B반 3조 · HumbleNutri
프로젝트 주제: 환자 맞춤 건강식 관리 시스템
제출일: 2026년 12월 2일

HumbleNutri final submission package

1. Run RUN.bat by double-clicking it.
2. The first run creates .venv_final and installs the packages in requirements.txt.
3. Open http://localhost:8506 if the browser does not open automatically.
4. The included public-food cache contains 2,189 normalized domestic-food records and supports
   Korean-food recommendations offline.
5. The submission includes .streamlit\secrets.toml with four configured public-data API credentials
   for the fast connection check and incremental refresh feature.

The package creates the local account database on first run and includes two professor demonstration
accounts. Use the credentials listed below to log in. Existing local accounts are preserved.
This is a local research and demonstration program, not a clinical prescription service.

Verification included in FINAL_SUBMISSION_REPORT.txt:
- 93 automated tests passed in the development environment.
- 60 core tests passed again in a separately created Python 3.11 environment.
- The verified domestic-food cache contains 2,189 records. It produces 541 unique recommendation
  candidates; the 605 role assignments count foods that can be used in more than one meal role.

See README.md for technical details, data sources, limits, and licensing notes.
교수님 시연 계정
- 일반 회원: demo.user@humblenutri.local / HumbleNutriDemo2026!
- 관리자: demo.admin@humblenutri.local / HumbleNutriAdmin2026!
- 두 계정은 최초 실행 시 이 컴퓨터의 로컬 데이터베이스에 자동으로 생성됩니다. 별도 회원가입은 필요하지 않습니다.

