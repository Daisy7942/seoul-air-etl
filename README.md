# 서울 공기질 모니터링 ETL & 대시보드

서울시 열린데이터광장의 대기환경 API를 수집·적재하고, 웹 대시보드로 실시간/과거 공기질 현황을 시각화하며, 등급이 바뀔 때 텔레그램으로 알림을 보내는 개인 프로젝트입니다.

## 주요 기능

- **ETL**: CSV 초기 적재 및 서울 열린데이터광장 API 기반 시간 단위 증분 적재 (`src/initial_load.py`, `src/incremental_load.py`, `src/api_incremental_load.py`)
- **보존 정책**: 증분 적재 시 3년이 지난 원본 데이터를 자동 삭제
- **텔레그램 알림**: 서울 전체 평균 PM2.5 등급(좋음/보통/나쁨/매우 나쁨)이 직전 시간 대비 변경될 때만 알림 전송, 발송 이력은 `telegram_alerts` 테이블에 기록
- **웹 대시보드** (`src/web_server.py`, FastAPI):
  - 현재 현황: 자치구별 공기질 지도, 최근 24시간 PM10/PM2.5 추이 그래프, 초미세먼지 TOP 5, 텔레그램 알림 이력
  - 과거 조회: 기간(최대 92일)·자치구·시간별/일별 단위로 조회, 요약 통계(평균/최댓값/최솟값), 페이지네이션 목록
  - CSV 다운로드: 항목을 선택해 과거 데이터를 CSV로 내보내기

## 기술 스택

- Python (FastAPI, PyMySQL, pandas, requests)
- MySQL
- 순수 HTML/CSS/JavaScript 대시보드 (프레임워크 없음)
- 서울 열린데이터광장 OpenAPI (`TimeAverageCityAir`), Telegram Bot API

## 시스템 구성도

<img src="docs/images/시스템구성도.png" width="800" alt="시스템 구성도">

## 프로젝트 구조

```
src/
  initial_load.py         CSV 초기 적재
  incremental_load.py     CSV 기준 증분 적재
  api_incremental_load.py 서울시 API 증분 적재 + 보존기간 삭제 + 텔레그램 알림
  check_csv.py            적재 전 CSV 인코딩/컬럼 점검
  test_api.py             서울시 API 키 연결 테스트
  web_server.py           대시보드 정적 파일 서빙 + 조회용 REST API
web/
  index.html, static/css, static/js   대시보드 프런트엔드
sql/
  create_table.sql                air_quality_hourly 테이블
  create_telegram_alerts_table.sql telegram_alerts 테이블
  validation_queries.sql          적재 결과 검증 쿼리
scripts/
  run_initial_load.sh, run_api_incremental.sh, run_incremental.sh  실행/크론용 셸 스크립트
  build_map_data.py, geo_data/     자치구 지도 GeoJSON 가공
```

## 실행 방법

Python 가상환경을 만들고 의존성을 설치합니다.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

프로젝트 루트에 `.env` 파일을 만들고 DB·API·텔레그램 정보를 설정합니다.

```env
DB_HOST=localhost
DB_USER=air_user
DB_PASSWORD=your_password
DB_NAME=air_db
SEOUL_API_KEY=your_seoul_openapi_key
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
TELEGRAM_CHAT_ID=your_telegram_chat_id
```

`TELEGRAM_BOT_TOKEN`과 `TELEGRAM_CHAT_ID`는 아래 순서로 발급받습니다.

1. 텔레그램에서 [@BotFather](https://t.me/BotFather)와 대화를 시작하고 `/newbot` 명령으로 새 봇을 만듭니다. 봇 이름을 정하면 `TELEGRAM_BOT_TOKEN`으로 쓸 토큰(`숫자:영문자 조합`)을 받습니다.
2. 방금 만든 봇을 텔레그램에서 검색해 아무 메시지나 하나 보냅니다(`/start` 등). 봇은 사용자가 먼저 말을 걸어야 메시지를 보낼 수 있습니다.
3. 브라우저에서 아래 주소에 접속해 `chat_id`를 확인합니다 (`<TOKEN>`은 1번에서 받은 토큰으로 교체).

   ```
   https://api.telegram.org/bot<TOKEN>/getUpdates
   ```

   응답 JSON의 `result[0].message.chat.id` 값이 `TELEGRAM_CHAT_ID`입니다. 결과가 비어 있으면(`"result":[]`) 2번 단계에서 봇에게 메시지를 보냈는지 다시 확인하세요.

MySQL에서 테이블 생성 SQL을 실행합니다. DB 이름을 바꿨다면 SQL 파일의 `USE air_db;`도 함께 수정하세요.

```bash
mysql -u air_user -p air_db < sql/create_table.sql
mysql -u air_user -p air_db < sql/create_telegram_alerts_table.sql
```

CSV로 초기 적재를 하려면 `data/raw/`에 CSV 파일을 넣고 실행합니다. `check_csv.py`는 인코딩·컬럼 점검용입니다.

```bash
source .venv/bin/activate
python src/check_csv.py
bash scripts/run_initial_load.sh
```

CSV 기준으로 DB의 마지막 측정일시 이후 데이터만 증분 적재하려면:

```bash
python src/incremental_load.py
```

서울 열린데이터광장 API에서 마지막 측정일시 이후 데이터를 받아 적재(및 3년 보존기간 삭제, 등급 변경 시 텔레그램 알림)하려면:

```bash
bash scripts/run_api_incremental.sh
```

기존 `scripts/run_incremental.sh`도 동일하게 API 증분 적재를 실행하지만, 새로 등록할 때는 이름이 더 명확한 `scripts/run_api_incremental.sh`를 사용하세요.

크론탭에 등록해 주기적으로 자동 실행할 수 있습니다 (예: 매시간 정각). `scripts/run_api_incremental.sh`는 내부에서 `.venv/bin/python`을 직접 사용하므로 크론탭에서 별도로 가상환경을 활성화하지 않아도 됩니다.

```bash
crontab -e
```

```cron
0 * * * * /bin/bash /home/smt06/seoul-air-etl/scripts/run_api_incremental.sh >> /home/smt06/seoul-air-etl/logs/cron.log 2>&1
```

등록된 크론탭 확인, 실행 로그 확인, 수동 실행은 각각 다음과 같습니다.

```bash
crontab -l
tail -f logs/cron.log
bash scripts/run_api_incremental.sh
```

`.env`의 `SEOUL_API_KEY`가 정상인지 확인하려면:

```bash
python src/test_api.py
```

적재 결과를 MySQL에서 검증하려면:

```bash
mysql -u air_user -p air_db < sql/validation_queries.sql
```

웹 대시보드(HTML/CSS/JS)와 조회용 API를 함께 실행하려면:

```bash
python src/web_server.py
```

브라우저에서 `http://localhost:8000`으로 접속합니다.

## 참고

- `.env`, `.venv/`, `data/raw`·`data/processed`의 실제 데이터, `logs/`는 Git에 포함하지 않습니다.
- `data/raw/.gitkeep`, `data/processed/.gitkeep`, `logs/.gitkeep`는 폴더 유지를 위해 남겨둡니다.
- `scripts/run_initial_load.sh`, `scripts/run_api_incremental.sh`는 현재 프로젝트 경로를 `/home/smt06/seoul-air-etl`로 고정해 사용합니다. 다른 위치에서 실행하려면 스크립트의 `PROJECT_DIR` 값을 수정하세요.
- 대기질 등급 기준(PM2.5 ㎍/㎥)은 좋음(0\~15)/ 보통(16\~35)/ 나쁨(36\~75)/ 매우 나쁨(76\~)이며, 마스크 착용 권장 등 행동요령은 에어코리아 기준을 따릅니다.

## 시연 모습

**현재 현황 대시보드** — 자치구별 공기질 지도, 최근 24시간 추이, 초미세먼지 TOP 5, 텔레그램 알림 이력  
지도에서 자치구를 클릭하면 해당 지역의 상세 정보를 확인할 수 있습니다.

<img src="docs/images/대시보드메인화면.png" width="800" alt="현재 현황 대시보드">

오른쪽 하단에서 최근 텔레그램 알림 내역을 확인 할 수 있습니다. 

<img src="docs/images/텔레그램대시보드화면.png" width="800" alt="자치구 선택 지도">

**과거 조회** — 기간·자치구·시간별/일별 단위 조회 및 요약 통계

<img src="docs/images/과거조회.png" width="800" alt="과거 조회">

날짜와 자치구는 각각 아래처럼 선택할 수 있습니다.

<img src="docs/images/날짜선택.png" width="400" alt="날짜 선택"> <img src="docs/images/자치구선택.png" width="400" alt="자치구 선택">

**CSV 다운로드** — 원하는 항목만 선택해 과거 데이터를 CSV로 내보내기

<img src="docs/images/자료다운로드.png" width="450" alt="CSV 다운로드 항목 선택"> 

<img src="docs/images/다운받은파일.png" width="450" alt="다운로드된 CSV 파일">

**텔레그램 알림** — 공기질 등급이 바뀔 때 자동으로 오는 알림 메시지

<img src="docs/images/텔레그램알림.png" width="300" alt="텔레그램 알림">
