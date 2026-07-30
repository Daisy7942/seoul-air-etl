import os
from datetime import datetime, timedelta

import pymysql
import requests
from dotenv import load_dotenv

# .env 파일에서 환경 변수 로드 (DB 정보, API 키 등)
load_dotenv()

# 서울 데이터 광장 API 설정 값
API_KEY = os.getenv("SEOUL_API_KEY")
TYPE = "json"                               # 요청 데이터 형식 (json/xml)
SERVICE = "TimeAverageCityAir"             # 호출할 서비스명 (서울시 시간별 대기환경 현황)
START_INDEX = 1                            # 페이징 시작 인덱스
END_INDEX = 100                            # 페이징 종료 인덱스 (서울시 자치구/측정소는 100개 미만)

# MySQL 데이터베이스 연결 설정
DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "database": os.getenv("DB_NAME"),
    "charset": "utf8mb4",                  # 이모지 및 다국어 지원을 위한 인코딩
}

RETENTION_YEARS = 3

# 텔레그램 알림 설정
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# web_server.py의 대기질 등급 기준과 동일 (PM2.5 기준)
STATUS_BANDS = [
    (15, "좋음"),
    (35, "보통"),
    (75, "나쁨"),
    (float("inf"), "매우 나쁨"),
]

# web_server.py의 GUIDE_BY_STATUS와 동일한 행동요령 문구
GUIDE_BY_STATUS = {
    "좋음": "실외 활동하기 좋은 날이에요.",
    "보통": "대부분 활동은 괜찮아요. 민감군(어린이·노약자·호흡기질환자)은 장시간 실외활동을 주의하세요.",
    "나쁨": "장시간 실외활동을 자제하고, 외출 시 마스크 착용을 권장해요.",
    "매우 나쁨": "실외활동을 자제하고, 외출 시 마스크를 꼭 착용하세요.",
}


def get_connection():
    """MySQL 데이터베이스 커넥션 객체를 생성하여 반환합니다."""
    return pymysql.connect(**DB_CONFIG)


def get_last_msrmt_dt():
    """
    DB에서 가장 최근에 저장된 측정일시(MAX msrmt_dt)를 조회합니다.
    데이터가 전혀 없을 경우 None을 반환합니다.
    """
    conn = get_connection()
    cursor = conn.cursor()

    # air_quality_hourly 테이블에서 가장 최신 측정 시간 가져오기
    cursor.execute("SELECT MAX(msrmt_dt) FROM air_quality_hourly")
    last_dt = cursor.fetchone()[0]

    cursor.close()
    conn.close()

    return last_dt


def delete_expired_rows():
    """보존 기간이 지난 시간별 원본 데이터를 삭제합니다."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            DELETE FROM air_quality_hourly
            WHERE msrmt_dt < DATE_SUB(NOW(), INTERVAL %s YEAR)
            """,
            (RETENTION_YEARS,),
        )
        deleted_count = cursor.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    print(f"{RETENTION_YEARS}년 보존 기간 경과 삭제 건수:", deleted_count)
    return deleted_count


def to_number(value):
    """
    API로부터 받은 문자열 값을 실수(float)로 변환합니다.
    결측치(빈 값, 점검 중 표시 '-' 등)인 경우 None을 반환하여 DB에 NULL로 입력되게 합니다.
    """
    if value is None:
        return None

    value = str(value).strip()

    # 빈 문자열이거나 데이터 미제공 표시(-)인 경우 NULL 처리
    if value == "" or value == "-":
        return None

    return float(value)


def status_for(pm25):
    """PM2.5 평균값으로 대기질 등급을 판정합니다 (web_server.py와 동일 기준)."""
    for threshold, label in STATUS_BANDS:
        if pm25 <= threshold:
            return label
    return "매우 나쁨"


def send_telegram_alert(text):
    """텔레그램 봇으로 알림 메시지를 전송합니다. 설정이 없으면 건너뜁니다."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("텔레그램 설정이 없어 알림을 건너뜁니다.")
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    response = requests.post(
        url, data={"chat_id": TELEGRAM_CHAT_ID, "text": text}, timeout=10
    )
    print("텔레그램 알림 전송 상태:", response.status_code)


def get_avg_fpm(dt):
    """특정 시간(dt)의 평균 초미세먼지(PM2.5) 값을 DB에서 조회합니다. 데이터가 없으면 None."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT AVG(fpm) FROM air_quality_hourly WHERE msrmt_dt = %s", (dt,))
    avg_fpm = cursor.fetchone()[0]

    cursor.close()
    conn.close()

    return float(avg_fpm) if avg_fpm is not None else None


def check_and_alert(rows, request_dt):
    """직전 시간 대비 대기질 등급이 바뀌었을 때만 텔레그램 알림을 보냅니다."""
    values = [to_number(row.get("FPM")) for row in rows]
    values = [v for v in values if v is not None]

    if not values:
        return

    current_avg = sum(values) / len(values)
    current_status = status_for(current_avg)

    previous_avg = get_avg_fpm(request_dt - timedelta(hours=1))
    if previous_avg is None:
        return  # 비교할 직전 시간 데이터가 없으면 알림 판단 불가

    previous_status = status_for(previous_avg)

    if current_status == previous_status:
        return

    guide = GUIDE_BY_STATUS[current_status]
    message = f"[공기질 알림] 미세먼지가 {current_status} 수준입니다. {guide}"

    send_telegram_alert(message)
    log_telegram_alert(request_dt, previous_status, current_status, current_avg, message)


def log_telegram_alert(request_dt, previous_status, current_status, avg_fpm, message):
    """발송된 알림 이력을 DB에 기록합니다 (대시보드 표시용)."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO telegram_alerts
            (msrmt_dt, previous_status, current_status, avg_fpm, message)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (request_dt, previous_status, current_status, avg_fpm, message),
    )

    conn.commit()
    cursor.close()
    conn.close()


def fetch_api_rows(msrmt_dt_text):
    """
    특정 측정일시(YYYYMMDDHH00)를 기준으로 서울시 오픈 API를 호출하여 
    대기질 데이터(row) 리스트를 수신합니다.
    """
    if not API_KEY:
        raise ValueError("SEOUL_API_KEY를 읽지 못했습니다. .env 파일을 확인하세요.")

    # API 요청 URL 생성
    url = (
        f"http://openapi.seoul.go.kr:8088/"
        f"{API_KEY}/{TYPE}/{SERVICE}/{START_INDEX}/{END_INDEX}/{msrmt_dt_text}/"
    )

    print("API 요청 측정일시:", msrmt_dt_text)
    # 보안을 위해 API 키는 마스킹(****) 처리하여 로그 출력
    print("요청 URL:", url.replace(API_KEY, "****"))

    # API 호출 (타임아웃 20초 설정)
    response = requests.get(url, timeout=20)
    response.raise_for_status()  # HTTP 상태 코드가 200이 아닐 경우 예외 발생

    data = response.json()

    # API 응답 결과 코드 및 메시지 확인
    result = data.get(SERVICE, {}).get("RESULT", {})
    print("API 응답 코드:", result.get("CODE"))
    print("API 응답 메시지:", result.get("MESSAGE"))

    # 실질적인 대기질 데이터 배열 추출
    rows = data.get(SERVICE, {}).get("row", [])

    return rows


def insert_rows(rows, last_dt):
    """
    API로 수신한 대기질 데이터를 DB에 저장합니다.
    기존 DB의 최신 시점(last_dt)보다 과거이거나 중복된 데이터는 필터링합니다.
    """
    conn = get_connection()
    cursor = conn.cursor()

    # 중복 저장 방지를 위해 INSERT IGNORE 구문 사용
    sql = """
    INSERT IGNORE INTO air_quality_hourly (
        msrmt_dt, sarea_cd, sarea_nm, msrstn_cd, msrstn_nm,
        pm_hour, pm_aldy, fpm, ozon, ntdx, cbmx, spdx
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """

    inserted_count = 0  # 실제 DB에 반영된 행 수
    candidate_count = 0 # DB 적재 대상이 된 후보 행 수

    for row in rows:
        msrmt_dt_text = str(row.get("MSRMT_DT"))

        # API 문자열 형식(예: 202606221900)을 DB DATETIME 형식(YYYY-MM-DD HH:MM:SS)으로 변환
        msrmt_dt = (
            f"{msrmt_dt_text[0:4]}-"
            f"{msrmt_dt_text[4:6]}-"
            f"{msrmt_dt_text[6:8]} "
            f"{msrmt_dt_text[8:10]}:"
            f"{msrmt_dt_text[10:12]}:00"
        )

        # 성능 및 데이터 정합성을 위해 DB에 이미 존재하는 최신 시간과 같거나 이전이면 스킵
        if last_dt is not None and msrmt_dt <= str(last_dt):
            continue

        candidate_count += 1

        # 데이터 변환 후 쿼리 실행 (수치형 데이터는 to_number 함수로 정제)
        cursor.execute(
            sql,
            (
                msrmt_dt,
                row.get("SAREA_CD"),
                row.get("SAREA_NM"),
                row.get("MSRSTN_CD"),
                row.get("MSRSTN_NM"),
                to_number(row.get("PM_HOUR")),  # 미세먼지(1시간)
                to_number(row.get("PM_ALDY")),  # 미세먼지(24시간)
                to_number(row.get("FPM")),      # 초미세먼지
                to_number(row.get("OZON")),     # 오존
                to_number(row.get("NTDX")),     # 이산화질소
                to_number(row.get("CBMX")),     # 일산화탄소
                to_number(row.get("SPDX")),     # 아황산가스
            ),
        )

        # 실제 INSERT가 성공했으면 1 증가 (IGNORE로 인해 스킵되면 0 반환)
        inserted_count += cursor.rowcount

    # 트랜잭션 커밋 및 자원 해제
    conn.commit()
    cursor.close()
    conn.close()

    print("신규 후보 행 수:", candidate_count)
    print("신규 저장 건수:", inserted_count)

    return inserted_count


def main():
    """
    스케줄러에 의해 주기적으로 실행될 메인 로직입니다.
    DB의 최신 데이터 시점을 확인하고, 현재 시간까지 누락된 시간대 데이터를 루프를 돌며 수집합니다.
    """
    # 1. 신규 데이터 유무와 관계없이 보존 기간이 지난 데이터를 먼저 정리
    delete_expired_rows()

    # 2. DB에 저장된 가장 마지막 측정 시간 확인
    last_dt = get_last_msrmt_dt()
    print("DB 마지막 측정일시:", last_dt)

    if last_dt is None:
        print("DB에 기존 데이터가 없습니다. 초기 적재를 먼저 진행하세요.")
        return

    # 3. 수집을 시작할 시간 설정 (DB 최신 시간 + 1시간)
    request_dt = last_dt + timedelta(hours=1)

    # 4. 수집을 종료할 시간 설정 (현재 시간에서 분/초를 버린 정각 기준)
    end_dt = datetime.now().replace(minute=0, second=0, microsecond=0)

    # 수집 시작 시간이 종료 시간보다 크면, 이미 최신 데이터까지 채워진 상태
    if request_dt > end_dt:
        print("현재 요청할 신규 시간 데이터가 없습니다.")
        print("다음 요청 예정 시간:", request_dt)
        return
        
    # 5. 누락된 시점부터 현재 시간까지 1시간씩 증가시키며 API 호출 및 저장 수행
    while request_dt <= end_dt:
        # API 형식에 맞게 날짜 포맷 변환 (예: 202606221900)
        api_msrmt_dt = request_dt.strftime("%Y%m%d%H%M")

        rows = fetch_api_rows(api_msrmt_dt)
        print("API 수신 행 수:", len(rows))

        # 서울시 API 특성상 해당 정시 데이터가 아직 업데이트되지 않아 빈 배열([])이 올 경우,
        # 다음 스케줄 주기에 수집하도록 루프를 탈출(break)합니다.
        if not rows:
            print("API에 아직 데이터가 없어 중단:", api_msrmt_dt)
            break

        # 수집된 데이터를 DB에 저장
        insert_rows(rows, last_dt)

        # 직전 시간 대비 대기질 등급이 바뀌었으면 텔레그램 알림 전송
        check_and_alert(rows, request_dt)

        # 성공 시 다음 1시간 후 데이터 처리를 위해 시간 증가
        request_dt = request_dt + timedelta(hours=1)


if __name__ == "__main__":
    main()
