USE air_db;

CREATE TABLE IF NOT EXISTS telegram_alerts (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,

    msrmt_dt DATETIME NOT NULL COMMENT '측정일시',
    previous_status VARCHAR(10) NULL COMMENT '변경 전 등급',
    current_status VARCHAR(10) NOT NULL COMMENT '변경 후 등급',
    avg_fpm DECIMAL(10, 4) NOT NULL COMMENT '평균 초미세먼지',
    message VARCHAR(255) NOT NULL COMMENT '발송된 메시지',

    sent_at DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '알림 발송 시각'
);
