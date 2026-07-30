import csv
import io
import os
from datetime import date, datetime, timedelta
from pathlib import Path

import pymysql
import pymysql.cursors
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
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


# 과거 조회는 최대 3개월(약 92일)까지만 허용한다.
MAX_RANGE_DAYS = 92

# 대기질 항목 키 -> (CSV 헤더 이름, DB 컬럼명)
POLLUTANT_COLUMNS = {
    "pm10": ("PM10(㎍/㎥)", "pm_hour"),
    "pm25": ("PM2.5(㎍/㎥)", "fpm"),
    "ozone": ("오존(O3)(ppm)", "ozon"),
    "no2": ("이산화질소(NO2)(ppm)", "ntdx"),
    "co": ("일산화탄소(CO)(ppm)", "cbmx"),
    "so2": ("아황산가스(SO2)(ppm)", "spdx"),
}


def parse_date_range(start: str, end: str):
    try:
        start_date = datetime.strptime(start, "%Y-%m-%d").date()
        end_date = datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="날짜 형식은 YYYY-MM-DD 이어야 합니다.")

    if start_date > end_date:
        raise HTTPException(status_code=400, detail="시작일이 종료일보다 늦을 수 없습니다.")
    if (end_date - start_date).days > MAX_RANGE_DAYS:
        raise HTTPException(status_code=400, detail=f"조회 기간은 최대 {MAX_RANGE_DAYS}일까지 가능합니다.")

    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time().replace(microsecond=0))
    return start_dt, end_dt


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


@app.get("/api/telegram-alerts")
def get_telegram_alerts(limit: int = 10):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT msrmt_dt, previous_status, current_status, avg_fpm, message, sent_at
                FROM telegram_alerts
                ORDER BY sent_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cursor.fetchall()

        return {
            "alerts": [
                {
                    "msrmt_dt": row["msrmt_dt"].strftime("%Y-%m-%d %H:%M"),
                    "previous_status": row["previous_status"],
                    "current_status": row["current_status"],
                    "avg_fpm": float(row["avg_fpm"]),
                    "message": row["message"],
                    "sent_at": row["sent_at"].strftime("%Y-%m-%d %H:%M"),
                }
                for row in rows
            ]
        }
    finally:
        conn.close()


POLLUTANT_SELECT = ", ".join(f"NULLIF({col}, 0) AS {key}" for key, (_, col) in POLLUTANT_COLUMNS.items())
POLLUTANT_SELECT_AVG = ", ".join(f"AVG(NULLIF({col}, 0)) AS {key}" for key, (_, col) in POLLUTANT_COLUMNS.items())

LIST_PAGE_SIZE = 10


@app.get("/api/history/list")
def get_history_list(
    district: str = "all", start: str = "", end: str = "", granularity: str = "hourly", page: int = 1
):
    if granularity not in ("hourly", "daily"):
        raise HTTPException(status_code=400, detail="granularity는 hourly 또는 daily 여야 합니다.")
    page = max(1, page)
    start_dt, end_dt = parse_date_range(start, end)

    params = [start_dt, end_dt]
    where_district = ""
    if district != "all":
        where_district = " AND msrstn_nm = %s"
        params.append(district)

    if granularity == "hourly":
        base_sql = f"""
            SELECT msrstn_nm, msrmt_dt, {POLLUTANT_SELECT}
            FROM air_quality_hourly
            WHERE msrmt_dt BETWEEN %s AND %s{where_district}
        """
        dt_fmt = "%Y-%m-%d %H:%M"
    else:
        base_sql = f"""
            SELECT msrstn_nm, DATE(msrmt_dt) AS msrmt_dt, {POLLUTANT_SELECT_AVG}
            FROM air_quality_hourly
            WHERE msrmt_dt BETWEEN %s AND %s{where_district}
            GROUP BY msrstn_nm, DATE(msrmt_dt)
        """
        dt_fmt = "%Y-%m-%d"

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) AS cnt FROM ({base_sql}) t", params)
            total = cursor.fetchone()["cnt"]

            offset = (page - 1) * LIST_PAGE_SIZE
            cursor.execute(
                f"{base_sql} ORDER BY msrmt_dt DESC, msrstn_nm ASC LIMIT %s OFFSET %s",
                params + [LIST_PAGE_SIZE, offset],
            )
            rows = cursor.fetchall()

        items = []
        for row in rows:
            pm25 = float(row["pm25"]) if row["pm25"] is not None else None
            st = status_for(pm25)
            items.append({
                "msrmt_dt": row["msrmt_dt"].strftime(dt_fmt),
                "district": row["msrstn_nm"],
                **{key: (round(float(row[key]), 3) if row[key] is not None else None) for key in POLLUTANT_COLUMNS},
                "status": st["label"],
                "status_color": st["color"],
            })

        total_pages = max(1, (total + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)

        return {
            "district": district,
            "start": start,
            "end": end,
            "granularity": granularity,
            "page": page,
            "page_size": LIST_PAGE_SIZE,
            "total": total,
            "total_pages": total_pages,
            "items": items,
        }
    finally:
        conn.close()


@app.get("/api/history/summary")
def get_history_summary(district: str = "all", start: str = "", end: str = ""):
    start_dt, end_dt = parse_date_range(start, end)

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            params = [start_dt, end_dt]
            where_district = ""
            if district != "all":
                where_district = " AND msrstn_nm = %s"
                params.append(district)

            cursor.execute(
                f"""
                SELECT AVG(NULLIF(fpm, 0)) AS avg_pm25, COUNT(NULLIF(fpm, 0)) AS cnt
                FROM air_quality_hourly
                WHERE msrmt_dt BETWEEN %s AND %s{where_district}
                """,
                params,
            )
            agg = cursor.fetchone()

            base_where = f"WHERE fpm IS NOT NULL AND fpm > 0 AND msrmt_dt BETWEEN %s AND %s{where_district}"

            cursor.execute(
                f"""
                SELECT msrstn_nm, fpm, msrmt_dt FROM air_quality_hourly
                {base_where}
                ORDER BY fpm DESC LIMIT 1
                """,
                params,
            )
            max_row = cursor.fetchone()

            cursor.execute(
                f"""
                SELECT msrstn_nm, fpm, msrmt_dt FROM air_quality_hourly
                {base_where}
                ORDER BY fpm ASC LIMIT 1
                """,
                params,
            )
            min_row = cursor.fetchone()

        def fmt_extreme(row):
            if row is None:
                return None
            return {
                "district": row["msrstn_nm"],
                "pm25": float(row["fpm"]),
                "msrmt_dt": row["msrmt_dt"].strftime("%Y-%m-%d %H:%M"),
            }

        avg_pm25 = float(agg["avg_pm25"]) if agg and agg["avg_pm25"] is not None else None

        return {
            "district": district,
            "start": start,
            "end": end,
            "avg_pm25": round(avg_pm25, 1) if avg_pm25 is not None else None,
            "avg_status": status_for(avg_pm25)["label"],
            "max": fmt_extreme(max_row),
            "min": fmt_extreme(min_row),
            "count": agg["cnt"] if agg else 0,
        }
    finally:
        conn.close()


@app.get("/api/history/export")
def get_history_export(
    district: str = "all",
    start: str = "",
    end: str = "",
    granularity: str = "hourly",
    columns: str = "pm10,pm25,ozone,no2,co,so2",
    include_status: bool = True,
):
    if granularity not in ("hourly", "daily"):
        raise HTTPException(status_code=400, detail="granularity는 hourly 또는 daily 여야 합니다.")

    value_keys = [c.strip() for c in columns.split(",") if c.strip()]
    if not value_keys or any(k not in POLLUTANT_COLUMNS for k in value_keys):
        raise HTTPException(
            status_code=400,
            detail=f"columns는 {', '.join(POLLUTANT_COLUMNS)} 중 최소 1개 이상 이어야 합니다.",
        )

    start_dt, end_dt = parse_date_range(start, end)

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            params = [start_dt, end_dt]
            where_district = ""
            if district != "all":
                where_district = " AND msrstn_nm = %s"
                params.append(district)

            if granularity == "hourly":
                cursor.execute(
                    f"""
                    SELECT msrstn_nm, msrmt_dt, {POLLUTANT_SELECT}
                    FROM air_quality_hourly
                    WHERE msrmt_dt BETWEEN %s AND %s{where_district}
                    ORDER BY msrmt_dt, msrstn_nm
                    """,
                    params,
                )
                dt_fmt = "%Y-%m-%d %H:%M"
            else:
                cursor.execute(
                    f"""
                    SELECT msrstn_nm, DATE(msrmt_dt) AS msrmt_dt, {POLLUTANT_SELECT_AVG}
                    FROM air_quality_hourly
                    WHERE msrmt_dt BETWEEN %s AND %s{where_district}
                    GROUP BY msrstn_nm, DATE(msrmt_dt)
                    ORDER BY msrmt_dt, msrstn_nm
                    """,
                    params,
                )
                dt_fmt = "%Y-%m-%d"
            rows = cursor.fetchall()

        buf = io.StringIO()
        writer = csv.writer(buf)
        header = ["측정시간", "자치구"] + [POLLUTANT_COLUMNS[k][0] for k in value_keys]
        if include_status:
            header.append("상태")
        writer.writerow(header)

        for row in rows:
            dt_val = row["msrmt_dt"]
            dt_str = dt_val.strftime(dt_fmt) if isinstance(dt_val, (date, datetime)) else str(dt_val)
            values = [row[k] if row[k] is None else round(float(row[k]), 3) for k in value_keys]
            line = [dt_str, row["msrstn_nm"]] + values
            if include_status:
                pm25 = float(row["pm25"]) if row["pm25"] is not None else None
                line.append(status_for(pm25)["label"])
            writer.writerow(line)

        csv_bytes = ("﻿" + buf.getvalue()).encode("utf-8")
        filename = f"air_quality_{start}_{end}.csv"
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    finally:
        conn.close()


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
