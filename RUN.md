# 실행 방법

서울시 대기질 데이터를 CSV 또는 서울 열린데이터광장 API에서 가져와 MySQL 테이블에 적재하는 ETL 프로젝트입니다.

## 1. 준비

Python 가상환경을 만들고 의존성을 설치합니다.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

프로젝트 루트에 `.env` 파일을 만들고 DB와 API 정보를 설정합니다.

```env
DB_HOST=localhost
DB_USER=air_user
DB_PASSWORD=your_password
DB_NAME=air_db
SEOUL_API_KEY=your_seoul_openapi_key
```

## 2. DB 테이블 생성

MySQL에서 테이블 생성 SQL을 실행합니다.

```bash
mysql -u air_user -p air_db < sql/create_table.sql
```

`sql/create_table.sql` 안에 `USE air_db;`가 포함되어 있으므로 DB 이름을 바꿨다면 SQL 파일도 함께 수정하세요.

## 3. CSV 초기 적재

초기 적재용 CSV 파일을 `data/raw/` 폴더에 넣습니다.

```bash
source .venv/bin/activate
python src/check_csv.py
bash scripts/run_initial_load.sh
```

`src/check_csv.py`는 CSV 인코딩과 컬럼을 확인하는 용도이고, `src/initial_load.py`가 실제 초기 적재를 수행합니다.

## 4. 증분 적재

CSV 파일 기준으로 DB의 마지막 측정일시 이후 데이터만 적재하려면 다음을 실행합니다.

```bash
source .venv/bin/activate
python src/incremental_load.py
```

서울 열린데이터광장 API에서 DB의 마지막 측정일시 이후 데이터를 받아 적재하려면 다음을 실행합니다.

```bash
bash scripts/run_api_incremental.sh
```

기존 `scripts/run_incremental.sh`도 API 증분 적재를 실행하지만, 새로 등록할 때는 이름이 더 명확한 `scripts/run_api_incremental.sh`를 사용하세요.

```bash
bash scripts/run_incremental.sh
```

## 5. 크론탭 자동 실행

크론탭을 열어 API 증분 적재 스크립트를 주기적으로 실행하도록 등록합니다.

```bash
crontab -e
```

예를 들어 매시간 정각에 실행하려면 아래 내용을 추가합니다.

```cron
0 * * * * /bin/bash /home/smt06/seoul-air-etl/scripts/run_api_incremental.sh >> /home/smt06/seoul-air-etl/logs/cron.log 2>&1
```

등록된 크론탭은 다음 명령으로 확인합니다.

```bash
crontab -l
```

크론탭 실행 로그는 다음 명령으로 확인합니다.

```bash
tail -f logs/cron.log
```

수동으로 한 번 실행해보고 싶다면 다음을 사용합니다.

```bash
bash scripts/run_api_incremental.sh
```

`scripts/run_api_incremental.sh`는 내부에서 `.venv/bin/python`을 직접 사용하므로 크론탭에서 별도로 가상환경을 활성화하지 않아도 됩니다.

API 증분 적재를 실행할 때마다 `msrmt_dt`가 실행 시각 기준 3년보다 오래된
`air_quality_hourly` 데이터는 자동으로 삭제됩니다. 신규 API 데이터가 없는
실행에서도 보존 기간 정리는 수행됩니다.

## 6. API 연결 테스트

`.env`의 `SEOUL_API_KEY`가 정상인지 확인하려면 다음을 실행합니다.

```bash
source .venv/bin/activate
python src/test_api.py
```

## 7. 적재 결과 확인

MySQL에서 검증 SQL을 실행합니다.

```bash
mysql -u air_user -p air_db < sql/validation_queries.sql
```

## 8. 웹 대시보드 실행

HTML/CSS/JavaScript 대시보드와 읽기 전용 데이터 API를 함께 실행합니다.

```bash
source .venv/bin/activate
python src/web_server.py
```

브라우저에서 `http://localhost:8000`으로 접속합니다.

## 참고

- `.env`, `.venv/`, `data/raw/`, `data/processed/`, `logs/`의 실제 파일은 Git에 포함하지 않습니다.
- `data/raw/.gitkeep`, `data/processed/.gitkeep`, `logs/.gitkeep`는 폴더 유지를 위해 남겨둡니다.
- `scripts/run_initial_load.sh`, `scripts/run_api_incremental.sh`는 현재 프로젝트 경로를 `/home/smt06/seoul-air-etl`로 고정해 사용합니다. 다른 위치에서 실행하려면 스크립트의 `PROJECT_DIR` 값을 수정하세요.
