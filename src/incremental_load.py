from pathlib import Path
import os

import pandas as pd
import pymysql
from dotenv import load_dotenv


load_dotenv()

RAW_DIR = Path("data/raw")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "air_user"),
    "password": os.getenv("DB_PASSWORD", "air1234!"),
    "database": os.getenv("DB_NAME", "air_db"),
    "charset": "utf8mb4",
}


COLUMN_MAP = {
    "측정일시": "msrmt_dt",
    "권역코드": "sarea_cd",
    "권역명": "sarea_nm",
    "측정소코드": "msrstn_cd",
    "측정소명": "msrstn_nm",
    "미세먼지 1시간(㎍/㎥)": "pm_hour",
    "미세먼지 24시간(㎍/㎥)": "pm_aldy",
    "초미세먼지(㎍/㎥)": "fpm",
    "오존(ppm)": "ozon",
    "이산화질소농도(ppm)": "ntdx",
    "일산화탄소농도(ppm)": "cbmx",
    "아황산가스농도(ppm)": "spdx",
}


INSERT_COLUMNS = [
    "msrmt_dt", "sarea_cd", "sarea_nm", "msrstn_cd", "msrstn_nm",
    "pm_hour", "pm_aldy", "fpm", "ozon", "ntdx", "cbmx", "spdx"
]


def get_connection():
    return pymysql.connect(**DB_CONFIG)


def get_last_msrmt_dt():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT MAX(msrmt_dt) FROM air_quality_hourly")
    result = cursor.fetchone()[0]

    cursor.close()
    conn.close()

    return result


def read_csv_safely(file_path: Path):
    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:
        try:
            return pd.read_csv(file_path, encoding=encoding), encoding
        except UnicodeDecodeError:
            continue

    raise ValueError(f"CSV 인코딩 실패: {file_path}")


def to_text(value):
    if pd.isna(value):
        return None

    if isinstance(value, float) and value.is_integer():
        return str(int(value))

    return str(value).strip()


def to_number(value):
    if pd.isna(value):
        return None

    value = str(value).strip()

    if value == "" or value == "-":
        return None

    return float(value)


def normalize_dataframe(df):
    df = df.rename(columns=COLUMN_MAP)
    df = df[INSERT_COLUMNS].copy()

    df["msrmt_dt"] = pd.to_datetime(
        df["msrmt_dt"].astype(str),
        format="%Y%m%d%H%M",
        errors="coerce",
    )

    df = df.dropna(subset=["msrmt_dt"])

    return df


def make_records(df):
    records = []

    for _, row in df.iterrows():
        records.append((
            row["msrmt_dt"].to_pydatetime(),
            to_text(row["sarea_cd"]),
            to_text(row["sarea_nm"]),
            to_text(row["msrstn_cd"]),
            to_text(row["msrstn_nm"]),
            to_number(row["pm_hour"]),
            to_number(row["pm_aldy"]),
            to_number(row["fpm"]),
            to_number(row["ozon"]),
            to_number(row["ntdx"]),
            to_number(row["cbmx"]),
            to_number(row["spdx"]),
        ))

    return records


def insert_records(records):
    if not records:
        return 0

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
    INSERT IGNORE INTO air_quality_hourly (
        msrmt_dt, sarea_cd, sarea_nm, msrstn_cd, msrstn_nm,
        pm_hour, pm_aldy, fpm, ozon, ntdx, cbmx, spdx
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """

    cursor.executemany(sql, records)
    inserted_count = cursor.rowcount

    conn.commit()
    cursor.close()
    conn.close()

    return inserted_count


def main():
    last_dt = get_last_msrmt_dt()
    print("DB 마지막 측정일시:", last_dt)

    total_inserted = 0

    csv_files = sorted(RAW_DIR.glob("*.csv"))

    for file_path in csv_files:
        print(f"\n파일 확인: {file_path}")

        df, encoding = read_csv_safely(file_path)
        print("인코딩:", encoding)
        print("원본 행 수:", len(df))

        df = normalize_dataframe(df)

        if last_dt is not None:
            df = df[df["msrmt_dt"] > last_dt]

        print("신규 후보 행 수:", len(df))

        records = make_records(df)
        inserted_count = insert_records(records)

        print("신규 저장 건수:", inserted_count)

        total_inserted += inserted_count

    print("\n증분 적재 완료")
    print("총 신규 저장 건수:", total_inserted)


if __name__ == "__main__":
    main()
