-- 1. 전체 적재 건수 확인
SELECT COUNT(*)
FROM air_quality_hourly;

-- 2. 적재 기간 확인
SELECT 
    MIN(msrmt_dt) AS start_dt,
    MAX(msrmt_dt) AS end_dt,
    COUNT(*) AS total_count
FROM air_quality_hourly;

-- 3. 중복 데이터 확인
SELECT msrmt_dt, msrstn_cd, COUNT(*) AS cnt
FROM air_quality_hourly
GROUP BY msrmt_dt, msrstn_cd
HAVING COUNT(*) > 1;

-- 4. 연도별 적재 건수
SELECT YEAR(msrmt_dt) AS year, COUNT(*) AS row_count
FROM air_quality_hourly
GROUP BY YEAR(msrmt_dt)
ORDER BY year;

-- 5. 날짜별 최근 10일 건수
SELECT DATE(msrmt_dt) AS base_date, COUNT(*) AS row_count
FROM air_quality_hourly
GROUP BY DATE(msrmt_dt)
ORDER BY base_date DESC
LIMIT 10;

-- 6. 측정소 개수
SELECT COUNT(DISTINCT msrstn_cd) AS station_count
FROM air_quality_hourly;

-- 7. 3년 보존 기간을 지난 데이터 확인 (결과가 0이어야 함)
SELECT COUNT(*) AS expired_row_count
FROM air_quality_hourly
WHERE msrmt_dt < DATE_SUB(NOW(), INTERVAL 3 YEAR);
