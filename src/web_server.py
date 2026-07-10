import os
from datetime import timedelta
from pathlib import Path

import pymysql
import pymysql.cursors
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "air_user"),
    "password": os.getenv("DB_PASSWORD", "air1234!"),
    "database": os.getenv("DB_NAME", "air_db"),
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
}

WEB_DIR = Path(__file__).parent.parent / "web"

# PM2.5(㎍/㎥) 기준 대기질 등급, 참고 이미지 범례와 동일한 구간을 사용한다.
STATUS_BANDS = [
    (15, "좋음", "#22c55e"),
    (35, "보통", "#facc15"),
    (75, "나쁨", "#f97316"),
    (float("inf"), "매우 나쁨", "#ef4444"),
]

# 에어코리아 행동요령 기준: 마스크 착용은 '나쁨'부터 권장, '보통'은 민감군만 유의.
GUIDE_BY_STATUS = {
    "좋음": "실외 활동하기 좋은 날이에요.",
    "보통": "대부분 활동은 괜찮아요. 민감군(어린이·노약자·호흡기질환자)은 장시간 실외활동을 주의하세요.",
    "나쁨": "장시간 실외활동을 자제하고, 외출 시 마스크 착용을 권장해요.",
    "매우 나쁨": "실외활동을 자제하고, 외출 시 마스크를 꼭 착용하세요.",
    "정보 없음": "데이터를 불러오는 중입니다.",
}


def status_for(pm25):
    if pm25 is None:
        return {"label": "정보 없음", "color": "#bdbdbd", "guide": GUIDE_BY_STATUS["정보 없음"]}
    for threshold, label, color in STATUS_BANDS:
        if pm25 <= threshold:
            return {"label": label, "color": color, "guide": GUIDE_BY_STATUS[label]}
    return {"label": "매우 나쁨", "color": "#e74c3c", "guide": GUIDE_BY_STATUS["매우 나쁨"]}


def get_connection():
    return pymysql.connect(**DB_CONFIG)


def get_latest_msrmt_dt(cursor):
    cursor.execute("SELECT MAX(msrmt_dt) AS latest FROM air_quality_hourly")
    row = cursor.fetchone()
    latest = row["latest"] if row else None
    if latest is None:
        raise HTTPException(status_code=503, detail="적재된 데이터가 없습니다.")
    return latest


# 최신 배치에서 특정 구의 측정값이 비어 있으면(측정소 점검 등) 이 시간 안에서
# 그 구의 가장 최근 유효 측정값으로 대체한다.
# 측정값 0은 측정소 점검 중에 기록되는 값이라 결측으로 취급한다.
FALLBACK_HOURS = 24


def fetch_latest_readings(cursor, latest, name=None):
    """자치구별로 가장 최근의 유효(fpm > 0) 측정값 한 건씩 가져온다."""
    start = latest - timedelta(hours=FALLBACK_HOURS)
    sql = """
        SELECT a.msrstn_nm, NULLIF(a.pm_hour, 0) AS pm_hour,
               a.fpm, a.ozon, a.msrmt_dt
        FROM air_quality_hourly a
        JOIN (
            SELECT msrstn_nm, MAX(msrmt_dt) AS max_dt
            FROM air_quality_hourly
            WHERE fpm IS NOT NULL AND fpm > 0 AND msrmt_dt BETWEEN %s AND %s
            GROUP BY msrstn_nm
        ) b ON a.msrstn_nm = b.msrstn_nm AND a.msrmt_dt = b.max_dt
    """
    params = [start, latest]
    if name is not None:
        sql += " WHERE a.msrstn_nm = %s"
        params.append(name)
    cursor.execute(sql, params)
    return cursor.fetchall()


app = FastAPI(title="서울 공기질 모니터링 API")


@app.get("/api/summary")
def get_summary():
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            latest = get_latest_msrmt_dt(cursor)
            rows = fetch_latest_readings(cursor, latest)

        values = [float(row["fpm"]) for row in rows]
        avg_pm25 = sum(values) / len(values) if values else None
        avg_status = status_for(avg_pm25)

        worst = max(rows, key=lambda row: float(row["fpm"])) if rows else None

        return {
            "msrmt_dt": latest.strftime("%Y-%m-%d %H:%M"),
            "status": avg_status["label"],
            "status_color": avg_status["color"],
            "avg_pm25": round(avg_pm25, 1) if avg_pm25 is not None else None,
            "worst_district": worst["msrstn_nm"] if worst else None,
            "worst_pm25": float(worst["fpm"]) if worst else None,
        }
    finally:
        conn.close()


@app.get("/api/districts")
def get_districts():
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            latest = get_latest_msrmt_dt(cursor)
            rows = fetch_latest_readings(cursor, latest)

        districts = []
        for row in rows:
            pm25 = float(row["fpm"])
            st = status_for(pm25)
            districts.append({
                "name": row["msrstn_nm"],
                "pm10": float(row["pm_hour"]) if row["pm_hour"] is not None else None,
                "pm25": pm25,
                "ozone": float(row["ozon"]) if row["ozon"] is not None else None,
                "status": st["label"],
                "status_color": st["color"],
                "msrmt_dt": row["msrmt_dt"].strftime("%Y-%m-%d %H:%M"),
            })

        return {"msrmt_dt": latest.strftime("%Y-%m-%d %H:%M"), "districts": districts}
    finally:
        conn.close()


@app.get("/api/district/{name}")
def get_district_detail(name: str):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            latest = get_latest_msrmt_dt(cursor)
            rows = fetch_latest_readings(cursor, latest, name=name)

        if not rows:
            raise HTTPException(status_code=404, detail=f"'{name}' 자치구 데이터를 찾을 수 없습니다.")

        row = rows[0]
        pm25 = float(row["fpm"])
        st = status_for(pm25)

        return {
            "name": row["msrstn_nm"],
            "msrmt_dt": row["msrmt_dt"].strftime("%Y-%m-%d %H:%M"),
            "pm10": float(row["pm_hour"]) if row["pm_hour"] is not None else None,
            "pm25": pm25,
            "ozone": float(row["ozon"]) if row["ozon"] is not None else None,
            "status": st["label"],
            "status_color": st["color"],
            "guide": st["guide"],
        }
    finally:
        conn.close()


@app.get("/api/trend")
def get_trend(district: str = "all", hours: int = 24):
    hours = max(1, min(hours, 72))

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            latest = get_latest_msrmt_dt(cursor)
            start = latest - timedelta(hours=hours - 1)

            if district == "all":
                cursor.execute(
                    """
                    SELECT msrmt_dt,
                           AVG(NULLIF(pm_hour, 0)) AS pm10,
                           AVG(NULLIF(fpm, 0)) AS pm25
                    FROM air_quality_hourly
                    WHERE msrmt_dt BETWEEN %s AND %s
                    GROUP BY msrmt_dt
                    ORDER BY msrmt_dt
                    """,
                    (start, latest),
                )
            else:
                cursor.execute(
                    """
                    SELECT msrmt_dt,
                           NULLIF(pm_hour, 0) AS pm10,
                           NULLIF(fpm, 0) AS pm25
                    FROM air_quality_hourly
                    WHERE msrmt_dt BETWEEN %s AND %s AND msrstn_nm = %s
                    ORDER BY msrmt_dt
                    """,
                    (start, latest, district),
                )
            rows = cursor.fetchall()

        return {
            "district": district,
            "labels": [row["msrmt_dt"].strftime("%H:%M") for row in rows],
            "pm10": [float(row["pm10"]) if row["pm10"] is not None else None for row in rows],
            "pm25": [float(row["pm25"]) if row["pm25"] is not None else None for row in rows],
        }
    finally:
        conn.close()


@app.get("/api/top5")
def get_top5():
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            latest = get_latest_msrmt_dt(cursor)
            rows = fetch_latest_readings(cursor, latest)

        rows.sort(key=lambda row: float(row["fpm"]), reverse=True)

        return {
            "msrmt_dt": latest.strftime("%Y-%m-%d %H:%M"),
            "top5": [
                {"name": row["msrstn_nm"], "pm25": float(row["fpm"])}
                for row in rows[:5]
            ],
        }
    finally:
        conn.close()


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
