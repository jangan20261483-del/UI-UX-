# Personalized and Culturally-Tailored Meal Planning Recommendation for Clinical Nutrition

## 한국어 환자 맞춤 건강식 관리

기존 영양 계산식과 최적화 모델을 유지하면서 환자 관리, 식단 변경, 영양 분석과 이력을 연결했습니다. 실행 진입점은 `Home.py`이며 로컬 주소는 `http://localhost:8506`입니다. 현재 검증 환경은 Python 3.11 / Streamlit 1.67이며, 번역 생성 도구는 별도의 가상환경을 사용합니다.

- **환자 관리:** 등록·수정·불러오기·삭제, 알레르기 8종, 직접 제외 재료와 기피 식품 저장. 기존 환자 JSON은 새 항목을 빈 목록으로 보완해 읽습니다.
- **추천과 변경:** 아침·점심·저녁 식단, 반복을 줄이는 묶음 선택, 음식별 대체 후보. 변경 확정 시 전체 하루의 열량·단백질 상하한 및 나머지 영양 제한을 재검사합니다. 선택 불가 사유를 표시하고 이전 이력을 보존합니다.
- **대시보드:** 실제 8개 영양소의 최소 미달·정상·최대 초과 상태, 식사별 비교, 실제 7일 편성에 따른 주간 합계. 설명은 계산 수치에서 만들어지며 외부 생성형 AI를 호출하지 않습니다.
- **이력:** 추천 당시 환자 조건과 식단을 함께 저장합니다. 과거 이력 불러오기, 음식 변경·주간 편성 이력, 두 이력의 7일 일평균 영양 비교를 지원합니다.
- **Excel:** 한국어 식단·재료·조리법·영양 기준·주간 분석 시트와 원본 호환용 숨김 시트. 기존 Excel 업로드 분석을 유지합니다.
- **화면:** 네이비 팔레트, 환자·식단·영양 카드, 좁은 화면에서 세로 배치와 표 내부 가로 스크롤을 사용합니다.

국내 밥·국·주찬·부찬을 조합하는 경로는 구현되어 있습니다. API 연동 작업에서 수집한 최신 캐시 중 필수 영양소와 제공량 기준이 확인된 자료를 사용합니다. 추천 조건에 맞는 국내 자료가 부족하면 출처와 사유를 표시하고 원래 내장 데이터로 작동합니다. 미확인 영양값은 생성하거나 0으로 채우지 않습니다. 실제 수집 상태는 웹사이트의 국내 데이터 영역에서 확인합니다.

## Run the web app locally

The app uses the repository's precomputed recommendation bundles and the Streamlit UI. It does not need the separate model-training stack to serve the demo.

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
streamlit run Home.py
```

If PuLP cannot find its CBC solver on your system, install the `coinor-cbc` package listed in `packages.txt` using your operating system's package manager. Keep the bundled `final_target_items` directory alongside `Home.py`.

The app is a research demonstration, not a clinical decision system. It uses the original repository's nutrient calculations and a selected demo preference profile; a registered dietitian should review all inputs, food data, constraints, and meal plans before any patient use. Patient profiles and plan histories are stored in the local SQLite database described below. The local server binds to localhost; downloaded workbooks remain under the user's control.

The code is provided under Apache License 2.0. Recipe data, source datasets, and linked documents can have separate terms; check their respective sources before redistribution.

Meal prescription interventions are essential for managing patients' dietary needs, yet existing approaches either require manual meal planning or rely on generic apps that lack cultural customization. We introduce HumbleNutri, a meal prescription plan recommender system that generates personalized, culturally tailored meal plans for patients with specific dietary needs under the guidance of a Registered Dietitian Nutritionist (RDN). HumbleNutri begins with a semi-supervised learning step to categorize recipes by meal type and cuisine, enabling culturally informed recommendations, with a focus on Latin American cuisines in this application. The system employs a modular framework that combines collaborative filtering-based recommenders with a bundle optimization model with constraints, suggesting meals that are aligned with patient preferences and RDN guidelines while ensuring that meal combinations satisfy patient-specific nutritional requirements based on their clinical profiles. Meals are organized into daily bundles (breakfast, lunch, dinner) and sequenced into weekly plans that support practical preparation and adherence to clinical nutrition targets. HumbleNutri translates clinical diet guidelines into culturally relevant meal plans, offering a scalable and equitable platform to deliver precision nutrition with an open source toolkit and web application.

> ## Overview.

HumbleNutri is a multimodule system that generates culturally tailored and clinically personalized meal recommendations for patients, guided by clinical nutrition principles and cultural relevance. The system works through the integration of four modules: (1) a semi-supervised learning method to infer cuisine and meal type labels at scale to identify culturally relevant recipes; (2) collaborative filtering for recipe recommendation, (3) a “recipe alignment” step to reflect nutritionist-specified constraints on ingredients and preparation methods, and (4) a structured optimization framework to generate personalized weekly meal bundles. Figure below illustrates an overview of the HumbleNutri system with the recommended weekly meal bundle structure. Following the guidance of the Registered Dietitian Nutritionist (RDN), these modules are integrated to produce daily meal bundles structured into breakfast, lunch consisting of main dish and 1 side dish (vegetables) and dinner consisting of main-dish and 2 side-dishes (vegetables and whole grains).

![HN_diagram](https://github.com/HumbleNutri/HumbleNutri/blob/main/images/HN_model.png)

**Illustration of the overview of HumbleNutri.** The system takes recipe names as input and outputs a weekly plan of clinically personalized and culturally-tailored meals. 1) Recipe self-labels via semi-supervised fully-connected network (FCN), 2) then generates candidate recipes with meal type-specific recommenders. 3) RDN aligns the recipe for patient populations, 4) then optimization via linear programming allows us to generate personalized meal bundles.

> Additional materials:
- [`Web application`](https://humblenutri.streamlit.app/)
- [`RDN-defined constraints (nutrients, ingredients, and preparation) document`](https://docs.google.com/document/d/12w9B8cionp8PxD6zfMDzp7uv377Dk4BwlfZGY-NVYEg/edit?tab=t.0) 

## 국내 식품영양성분 API

[식품의약품안전처 식품영양성분DB정보](https://www.data.go.kr/data/15127578/openapi.do)의 개발계정 활용신청 후 일반 인증키(Decoding)를 로컬 `.streamlit/secrets.toml`의 `DATA_GO_KR_SERVICE_KEY`에 입력합니다. 파일이 없으면 `.streamlit/secrets.toml.example`을 복사합니다. 실제 설정 파일은 Git에서 제외됩니다.

`public_food_api.py`는 식약처 레시피·식품영양성분, 농촌진흥청 음식 목록·영양 상세의 네 HTTPS 경로를 처리합니다. 식약처는 `DATA_GO_KR_SERVICE_KEY`와 `MFDS_RECIPE_API_KEY`, 농촌진흥청은 `RDA_FOOD_LIST_API_KEY`와 `RDA_NUTRITION_API_KEY`를 사용하며 로그에 인증 URL이나 원문 오류를 출력하지 않습니다.

### GitHub 제출용 API 인증 설정

GitHub 저장소에는 실제 인증키를 올리지 않습니다. 실시간 API 기능을 평가하려면 `.streamlit/secrets.toml.example`을 같은 폴더에 `secrets.toml`로 복사한 뒤, 발급받은 네 인증키를 입력합니다. 이 파일은 `.gitignore`로 제외되며, 인증키가 없어도 포함된 국내 음식 캐시로 식단 추천 기능을 실행할 수 있습니다.

`korean_foods.py`는 제공량, 영양 단위, 출처를 통일하고 중복을 제거합니다. 제출 캐시는 국내 음식 2,189건으로 구성되며, 이 중 고유 추천 후보는 541건입니다. 후보가 여러 끼니 역할에 배정되는 횟수까지 합치면 605건으로 집계됩니다. 화면의 **국내 데이터 새로고침**으로 수집하며 공개 음식 캐시는 `.cache/korean_foods.json`에 저장됩니다. 재조회 실패 시 이전 수집 자료를 보존합니다. 추천에 필요한 8개 영양성분 또는 함량 기준이 확인되지 않은 음식은 후보에서 제외합니다. 사용 가능한 국내 후보가 없거나 영양 제한을 만족하는 조합이 없으면 내장 자료로 추천하고 화면에 이유를 표시합니다.

농촌진흥청 영양 상세는 재료별 중량·수분·회분·영양소 질량 합계와 제공 중량을 검증한 자료만 추천에 사용합니다. 계산 기준 중량은 조리 후 무게와 다를 수 있습니다. 레시피 공개 샘플 조회 성공은 발급 키 인증 성공과 별도로 표시합니다.

## 로컬 환자 관리와 식단 이력

**환자 관리 · 식단 이력**에서 환자를 등록·수정·삭제할 수 있습니다. 저장된 환자로 추천하면 당시 입력 조건과 선택 식단을 자동으로 보관합니다. 삭제 시 해당 환자의 이력도 함께 삭제합니다.

저장소는 `.local/patients.sqlite3`이며 Git 제외 대상입니다. 환자 정보는 공공데이터 API 요청에 포함되지 않습니다. API 요청에는 음식 검색어, 음식 코드, 인증키만 사용합니다. 두 분석 화면은 현재 식단과 기존 Excel 업로드를 모두 지원합니다. Excel의 기존 Sheet1·Sheet2 형식을 유지하고 한글 표시용 시트를 추가합니다.

제출 시연 계정은 일반 회원 `demo.user@humblenutri.local` / `HumbleNutriDemo2026!`, 관리자 `demo.admin@humblenutri.local` / `HumbleNutriAdmin2026!`입니다. 두 계정은 최초 실행 시 로컬 데이터베이스에 자동으로 생성되며, 기존 계정은 유지됩니다.

화면 메뉴·입력·안내·영양소 명칭은 한국어로 표시합니다. 해외 음식명·재료·조리법은 `data/ko_translations.json`의 표시용 번역과 `localization.py`의 검토 용어를 사용합니다. 영양 계산·알레르기 원문 검사·원본 레시피 파일은 번역으로 수정하지 않습니다. 원문 재료가 누락된 경우 미상으로 표시하며, 번역 문구는 자동 번역이므로 실제 조리 전 원문 대조가 필요합니다. 표준 단위 기호(g, mg, kcal 등), 브랜드 이름과 원본 대조 영역은 별도로 보존합니다.

## 번역 생성 및 검증

앱 실행에는 번역 모델이나 번역 API가 필요하지 않습니다. 저장된 번역 JSON만 읽습니다. `scripts/build_korean_catalog.py`는 공개 레시피 파일만 읽는 개발용 로컬 도구이며 환자 데이터베이스나 인증 파일을 읽지 않습니다. 숫자 토큰이 달라진 번역은 그대로 채택하지 않습니다. 재료의 원본 용량 문자열은 모델 번역 대신 단위 사전으로 표시합니다. `data/ko_glossary.json`의 조리 용어 사전과 원문별 교정값을 우선 적용하며, 모든 재료와 수량은 그룹명이 같게 번역되는 경우에도 보존합니다.

- [Argos Translate 공개 모델 목록](https://github.com/argosopentech/argospm-index)
- [CTranslate2 공식 실행 문서](https://opennmt.net/CTranslate2/guides/transformers.html)

자동 검증은 `tests/test_workflows.py`에 있습니다. 임시 데이터베이스와 가상 환자를 사용하며, 실제 공공 API 호출 없이 오류·캐시·단위 정규화·영양 제약·알레르기·변경·이력·한국어 Excel 왕복 분석을 검사합니다. 구조 테스트의 가상 음식은 런타임 국내 데이터에 추가되지 않습니다.



## 2026-12-01 기능 검증과 로컬 실행

디자인/CSS/테마와 원본 영양 계산식은 유지했습니다. 추천과 실제 섭취 기록은 서로 구분합니다.

- 한국식 음식의 역할을 유지한 채 열량·단백질 분포를 비교해 끼니를 재배치합니다. 하루 영양 합계와 제공량을 변경하지 않습니다. 주재료·조리 방식의 다양성은 영양 제한 안에서만 선호합니다.
- 한 끼 또는 하루 변경 전후 8개 영양소 비교, 현재 조건으로 하루 재추천, 확정 시 재검증과 이력 저장을 지원합니다.
- 환자 관리의 실제 섭취 기록은 저장된 이력의 음식별 섭취 비율을 직접 입력합니다. 미기록 끼니를 0으로 채우지 않으며 동일 날짜·끼니를 조용히 덮어쓰지 않습니다.
- 주간 합계·일평균 및 각 요일의 제한 위반을 화면과 Excel의 일별검증/주간일평균 시트에 함께 표시합니다.
- 기존 모델은 당뇨 전단계, 고혈압, 고콜레스테롤, 수술 후 회복 조건을 다룹니다. 진단된 당뇨나 신장질환 단계·투석별 처방 기준은 구현되지 않았습니다.

```powershell
Set-Location -LiteralPath "C:\Users\Admin\Desktop\장안대학교_1학년B반_3조_HumbleNutri"
.\RUN.bat
```

현재 서버가 이미 8506 포트를 사용하면 중복 실행하지 마세요. `RUN.bat`은 Python 3.11 가상환경 생성과 `requirements.txt` 설치를 처리합니다.

검증 명령: `.\.venv_new\Scripts\python.exe -m unittest discover -s tests -v`.
`python scripts/backup_workspace.py`는 소스와 공공 캐시를 ZIP에, 환자 DB를 별도 SQLite 스냅샷에 저장합니다. 인증키와 가상환경은 제외합니다. 복구는 실행을 중단하고 현재 DB를 먼저 백업한 후 신뢰할 수 있는 스냅샷을 사용하세요. 다른 사람의 DB/피클은 불러오지 마세요.

`python scripts/verify_public_data.py`는 공식 API의 안전한 상태 요약만 출력하고 농촌진흥청 상세 자료를 최대 약 5분간 이어받습니다. 한 번의 상세 배치는 12코드, 코드 간 간격은 1초입니다. 실패한 코드는 다음 실행에서 재시도하며 호출 제한 응답에는 쿨다운을 적용합니다. 목록은 지정 검색어별 최대 2페이지이며 전체 포털 수집을 의미하지 않습니다. 레시피는 300개씩 최대 3000개 범위에서 페이지를 조회합니다.

## 외부 배포 전 확인 사항

현재 앱은 localhost 전용 프로토타입입니다. 서버 로그인/역할별 접근 제어, 사용자별 데이터 소유권, 암호화된 저장·백업, 비밀 관리 서비스, 감사 로그에서 건강정보 제거, 보존·삭제 정책, TLS, 동시 접속·부하 검증은 별도 구축이 필요합니다. 식품 원자료의 제공량과 알레르기 표기, 기존 계산식의 임상 적합성은 영양 전문가가 검토해야 합니다. 기존 데모 계산 결과를 검증된 치료 처방으로 표시하지 않습니다.

코드는 Apache-2.0입니다. 공공데이터와 해외 레시피의 이용 조건은 코드 라이선스와 별개입니다. 2026-12-01 공식 포털 확인 기준:

- [식약처 영양성분](https://www.data.go.kr/data/15127578/openapi.do): 이용허락범위 제한 없음.
- [농촌진흥청 음식 목록](https://www.data.go.kr/data/15141900/openapi.do): 공공누리 제1유형.
- [농촌진흥청 영양 상세](https://www.data.go.kr/data/15143461/openapi.do): 공공누리 제4유형(출처표시·상업적 이용금지·변경금지). 상용 서비스 이용과 가공 데이터 배포 범위는 제공기관 확인 전 승인된 것으로 간주하지 않습니다.
- [식약처 레시피](https://www.foodsafetykorea.go.kr/api/newDatasetDetail.do?svc_no=COOKRCP01): 이용·재배포 조건을 배포 전 별도로 확인해야 합니다.

`.cache`의 번역 모델 다운로드, `.venv_translate`, 검증 가상환경, `.local/backups`는 개발·검증 산출물입니다. 삭제하지 않았으며 서비스 배포 파일에서는 제외해야 합니다. 환자 DB와 인증키를 공개 패키지에 포함하지 마세요.
