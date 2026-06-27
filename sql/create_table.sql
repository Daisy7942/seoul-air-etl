USE air_db;

DROP TABLE IF EXISTS air_quality_hourly;

CREATE TABLE air_quality_hourly (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,

    msrmt_dt DATETIME NOT NULL COMMENT '측정일시',

    sarea_cd VARCHAR(20) NULL COMMENT '권역코드',
    sarea_nm VARCHAR(100) NULL COMMENT '권역명',

    msrstn_cd VARCHAR(20) NULL COMMENT '측정소코드',
    msrstn_nm VARCHAR(100) NOT NULL COMMENT '측정소명',

    pm_hour DECIMAL(10, 4) NULL COMMENT '미세먼지 1시간',
    pm_aldy DECIMAL(10, 4) NULL COMMENT '미세먼지 24시간',
    fpm DECIMAL(10, 4) NULL COMMENT '초미세먼지',
    ozon DECIMAL(10, 4) NULL COMMENT '오존',
    ntdx DECIMAL(10, 4) NULL COMMENT '이산화질소',
    cbmx DECIMAL(10, 4) NULL COMMENT '일산화탄소',
    spdx DECIMAL(10, 4) NULL COMMENT '아황산가스',

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    UNIQUE KEY uk_air_quality_time_station (msrmt_dt, msrstn_cd)
);
