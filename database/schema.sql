-- ============================================================
-- 剧场订票管理系统 - 数据库建表脚本
-- 适用于 MySQL 5.7+ / MariaDB 10.3+
-- 在 HeidiSQL 中运行此脚本即可完成数据库初始化
-- ============================================================

-- 创建数据库
DROP DATABASE IF EXISTS theater_booking;
CREATE DATABASE theater_booking
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE theater_booking;

-- ============================================================
-- 1. 观众信息表 (audiences)
-- ============================================================
DROP TABLE IF EXISTS bookings;
DROP TABLE IF EXISTS seats;
DROP TABLE IF EXISTS performances;
DROP TABLE IF EXISTS audiences;

CREATE TABLE audiences (
    audience_id     INT AUTO_INCREMENT PRIMARY KEY,
    name            VARCHAR(50)  NOT NULL COMMENT '观众姓名',
    phone           VARCHAR(20)  NOT NULL COMMENT '联系电话',
    id_number       VARCHAR(18)  DEFAULT NULL COMMENT '身份证号',
    email           VARCHAR(100) DEFAULT NULL COMMENT '电子邮箱',
    address         VARCHAR(200) DEFAULT NULL COMMENT '地址',
    notes           TEXT         DEFAULT NULL COMMENT '备注',
    created_at      DATETIME     DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at      DATETIME     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    INDEX idx_phone (phone),
    INDEX idx_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='观众信息表';

-- ============================================================
-- 2. 演出场次表 (performances)
-- ============================================================
CREATE TABLE performances (
    performance_id  INT AUTO_INCREMENT PRIMARY KEY,
    performance_date DATE        NOT NULL COMMENT '演出日期',
    show_name       VARCHAR(100) NOT NULL DEFAULT '《经典话剧》' COMMENT '剧目名称',
    show_time       TIME         NOT NULL DEFAULT '19:30:00' COMMENT '开演时间',
    is_active       TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '是否有效 1=有效 0=无效',
    UNIQUE KEY uk_date (performance_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='演出场次表';

-- ============================================================
-- 3. 座位表 (seats)
-- ============================================================
CREATE TABLE seats (
    seat_id         INT AUTO_INCREMENT PRIMARY KEY,
    performance_id  INT          NOT NULL COMMENT '所属场次',
    row_label       CHAR(1)      NOT NULL COMMENT '排号 (A-Z)',
    seat_number     INT          NOT NULL COMMENT '座位号 (1-20)',
    seat_type       ENUM('普通','贵宾') NOT NULL DEFAULT '普通' COMMENT '座位类型',
    price           DECIMAL(10,2) NOT NULL DEFAULT 180.00 COMMENT '票价',
    status          ENUM('空闲','已订') NOT NULL DEFAULT '空闲' COMMENT '座位状态',
    UNIQUE KEY uk_seat (performance_id, row_label, seat_number),
    INDEX idx_status (status),
    FOREIGN KEY (performance_id) REFERENCES performances(performance_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='座位表';

-- ============================================================
-- 4. 订票记录表 (bookings)
-- ============================================================
CREATE TABLE bookings (
    booking_id      INT AUTO_INCREMENT PRIMARY KEY,
    audience_id     INT          NOT NULL COMMENT '观众ID',
    performance_id  INT          NOT NULL COMMENT '场次ID',
    seat_id         INT          NOT NULL COMMENT '座位ID',
    status          ENUM('有效','已取消','已改签') NOT NULL DEFAULT '有效' COMMENT '订票状态',
    booking_time    DATETIME     DEFAULT CURRENT_TIMESTAMP COMMENT '订票时间',
    cancel_time     DATETIME     DEFAULT NULL COMMENT '取消时间',
    notes           VARCHAR(500) DEFAULT NULL COMMENT '备注',
    INDEX idx_audience (audience_id),
    INDEX idx_performance (performance_id),
    INDEX idx_status (status),
    FOREIGN KEY (audience_id)    REFERENCES audiences(audience_id)    ON DELETE RESTRICT,
    FOREIGN KEY (performance_id) REFERENCES performances(performance_id) ON DELETE RESTRICT,
    FOREIGN KEY (seat_id)        REFERENCES seats(seat_id)            ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='订票记录表';

-- ============================================================
-- 5. 存储过程：初始化某天演出的座位 (150个座位：A-J排, 每排1-15号)
-- ============================================================
DROP PROCEDURE IF EXISTS sp_init_seats;

DELIMITER $$

CREATE PROCEDURE sp_init_seats(IN p_performance_id INT)
BEGIN
    DECLARE row_char CHAR(1);
    DECLARE row_ascii INT DEFAULT 65;  -- 'A'
    DECLARE seat_num INT;
    DECLARE seat_price DECIMAL(10,2);
    DECLARE seat_type_val ENUM('普通','贵宾');

    WHILE row_ascii <= 74 DO  -- 'A'(65) to 'J'(74)
        SET row_char = CHAR(row_ascii);
        SET seat_num = 1;
        WHILE seat_num <= 15 DO
            -- 前排(A-C)中间座位(5-11)为贵宾座，价格280元
            IF row_ascii <= 67 AND seat_num >= 5 AND seat_num <= 11 THEN
                SET seat_type_val = '贵宾';
                SET seat_price = 280.00;
            -- 后排(H-J)为普通座，价格120元
            ELSEIF row_ascii >= 72 THEN
                SET seat_type_val = '普通';
                SET seat_price = 120.00;
            ELSE
                SET seat_type_val = '普通';
                SET seat_price = 180.00;
            END IF;

            INSERT INTO seats (performance_id, row_label, seat_number, seat_type, price, status)
            VALUES (p_performance_id, row_char, seat_num, seat_type_val, seat_price, '空闲');

            SET seat_num = seat_num + 1;
        END WHILE;
        SET row_ascii = row_ascii + 1;
    END WHILE;
END$$

DELIMITER ;

-- ============================================================
-- 6. 存储过程：预订座位
-- ============================================================
DROP PROCEDURE IF EXISTS sp_book_seat;

DELIMITER $$

CREATE PROCEDURE sp_book_seat(
    IN  p_name         VARCHAR(50),
    IN  p_phone        VARCHAR(20),
    IN  p_id_number    VARCHAR(18),
    IN  p_email        VARCHAR(100),
    IN  p_performance_id INT,
    IN  p_row_label    CHAR(1),
    IN  p_seat_number  INT,
    OUT p_result       INT,        -- 0=成功, 1=座位已订, 2=座位不存在, 3=其他错误
    OUT p_message      VARCHAR(200)
)
BEGIN
    DECLARE v_audience_id INT;
    DECLARE v_seat_id INT;
    DECLARE v_seat_status ENUM('空闲','已订');

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        SET p_result = 3;
        SET p_message = '数据库操作异常，订票失败';
    END;

    START TRANSACTION;

    -- 1. 查找或创建观众
    SELECT audience_id INTO v_audience_id
    FROM audiences
    WHERE phone = p_phone AND name = p_name
    LIMIT 1;

    IF v_audience_id IS NULL THEN
        INSERT INTO audiences (name, phone, id_number, email)
        VALUES (p_name, p_phone, p_id_number, p_email);
        SET v_audience_id = LAST_INSERT_ID();
    ELSE
        -- 更新观众信息
        UPDATE audiences
        SET id_number = IFNULL(p_id_number, id_number),
            email     = IFNULL(p_email, email),
            updated_at = NOW()
        WHERE audience_id = v_audience_id;
    END IF;

    -- 2. 查找座位
    SELECT seat_id, status INTO v_seat_id, v_seat_status
    FROM seats
    WHERE performance_id = p_performance_id
      AND row_label = p_row_label
      AND seat_number = p_seat_number;

    IF v_seat_id IS NULL THEN
        ROLLBACK;
        SET p_result = 2;
        SET p_message = CONCAT('座位 ', p_row_label, p_seat_number, ' 不存在');
    ELSEIF v_seat_status = '已订' THEN
        ROLLBACK;
        SET p_result = 1;
        SET p_message = CONCAT('座位 ', p_row_label, p_seat_number, ' 已被预订');
    ELSE
        -- 3. 更新座位状态
        UPDATE seats SET status = '已订' WHERE seat_id = v_seat_id;

        -- 4. 创建订票记录
        INSERT INTO bookings (audience_id, performance_id, seat_id, status, booking_time)
        VALUES (v_audience_id, p_performance_id, v_seat_id, '有效', NOW());

        COMMIT;
        SET p_result = 0;
        SET p_message = CONCAT('订票成功！观众：', p_name, '，座位：', p_row_label, p_seat_number,
                               '，票价：', (SELECT price FROM seats WHERE seat_id = v_seat_id), '元');
    END IF;
END$$

DELIMITER ;

-- ============================================================
-- 7. 存储过程：取消预订
-- ============================================================
DROP PROCEDURE IF EXISTS sp_cancel_booking;

DELIMITER $$

CREATE PROCEDURE sp_cancel_booking(
    IN  p_booking_id INT,
    OUT p_result     INT,
    OUT p_message    VARCHAR(200)
)
BEGIN
    DECLARE v_seat_id INT;
    DECLARE v_status  ENUM('有效','已取消','已改签');

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        SET p_result = 3;
        SET p_message = '数据库操作异常，取消失败';
    END;

    START TRANSACTION;

    SELECT seat_id, status INTO v_seat_id, v_status
    FROM bookings WHERE booking_id = p_booking_id;

    IF v_seat_id IS NULL THEN
        ROLLBACK;
        SET p_result = 2;
        SET p_message = '订票记录不存在';
    ELSEIF v_status != '有效' THEN
        ROLLBACK;
        SET p_result = 1;
        SET p_message = CONCAT('该订票记录状态为"', v_status, '"，无法取消');
    ELSE
        UPDATE bookings SET status = '已取消', cancel_time = NOW() WHERE booking_id = p_booking_id;
        UPDATE seats SET status = '空闲' WHERE seat_id = v_seat_id;
        COMMIT;
        SET p_result = 0;
        SET p_message = '取消成功';
    END IF;
END$$

DELIMITER ;

-- ============================================================
-- 8. 存储过程：改签座位（取消原座位 + 预订新座位）
-- ============================================================
DROP PROCEDURE IF EXISTS sp_change_seat;

DELIMITER $$

CREATE PROCEDURE sp_change_seat(
    IN  p_booking_id      INT,
    IN  p_new_row_label   CHAR(1),
    IN  p_new_seat_number INT,
    OUT p_result          INT,
    OUT p_message         VARCHAR(200)
)
BEGIN
    DECLARE v_old_seat_id INT;
    DECLARE v_new_seat_id INT;
    DECLARE v_performance_id INT;
    DECLARE v_audience_id INT;
    DECLARE v_status ENUM('有效','已取消','已改签');
    DECLARE v_new_status ENUM('空闲','已订');

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        SET p_result = 4;
        SET p_message = '数据库操作异常，改签失败';
    END;

    START TRANSACTION;

    -- 获取原订票信息
    SELECT seat_id, performance_id, audience_id, status
    INTO v_old_seat_id, v_performance_id, v_audience_id, v_status
    FROM bookings WHERE booking_id = p_booking_id;

    IF v_old_seat_id IS NULL THEN
        ROLLBACK;
        SET p_result = 2;
        SET p_message = '订票记录不存在';
    ELSEIF v_status != '有效' THEN
        ROLLBACK;
        SET p_result = 1;
        SET p_message = '只能改签有效状态的订票';
    ELSE
        -- 查找新座位
        SELECT seat_id, status INTO v_new_seat_id, v_new_status
        FROM seats
        WHERE performance_id = v_performance_id
          AND row_label = p_new_row_label
          AND seat_number = p_new_seat_number;

        IF v_new_seat_id IS NULL THEN
            ROLLBACK;
            SET p_result = 3;
            SET p_message = '目标座位不存在';
        ELSEIF v_new_status = '已订' THEN
            ROLLBACK;
            SET p_result = 5;
            SET p_message = '目标座位已被预订';
        ELSEIF v_new_seat_id = v_old_seat_id THEN
            ROLLBACK;
            SET p_result = 6;
            SET p_message = '新座位与当前座位相同，无需改签';
        ELSE
            -- 原订票标记为"已改签"
            UPDATE bookings SET status = '已改签', cancel_time = NOW() WHERE booking_id = p_booking_id;
            -- 释放原座位
            UPDATE seats SET status = '空闲' WHERE seat_id = v_old_seat_id;
            -- 预订新座位
            UPDATE seats SET status = '已订' WHERE seat_id = v_new_seat_id;
            -- 创建新订票记录
            INSERT INTO bookings (audience_id, performance_id, seat_id, status, booking_time, notes)
            VALUES (v_audience_id, v_performance_id, v_new_seat_id, '有效', NOW(),
                    CONCAT('改签自订票ID：', p_booking_id));

            COMMIT;
            SET p_result = 0;
            SET p_message = CONCAT('改签成功！新座位：', p_new_row_label, p_new_seat_number);
        END IF;
    END IF;
END$$

DELIMITER ;

-- ============================================================
-- 9. 存储过程：初始化3天演出数据
-- ============================================================
DROP PROCEDURE IF EXISTS sp_init_three_days;

DELIMITER $$

CREATE PROCEDURE sp_init_three_days()
BEGIN
    DECLARE v_today DATE;
    DECLARE v_perf_id INT;
    DECLARE i INT DEFAULT 0;
    DECLARE v_date DATE;

    SET v_today = CURDATE();

    -- 清理旧数据（按日期范围）
    DELETE FROM bookings WHERE performance_id IN
        (SELECT performance_id FROM performances WHERE performance_date < v_today);
    DELETE FROM seats WHERE performance_id IN
        (SELECT performance_id FROM performances WHERE performance_date < v_today);
    DELETE FROM performances WHERE performance_date < v_today;

    -- 为今、明、后三天创建场次（如果不存在）
    WHILE i < 3 DO
        SET v_date = DATE_ADD(v_today, INTERVAL i DAY);

        IF NOT EXISTS (SELECT 1 FROM performances WHERE performance_date = v_date) THEN
            INSERT INTO performances (performance_date, show_name, show_time)
            VALUES (v_date, '《经典话剧 — 雷雨》', '19:30:00');
            SET v_perf_id = LAST_INSERT_ID();
            CALL sp_init_seats(v_perf_id);
        END IF;

        SET i = i + 1;
    END WHILE;

    SELECT CONCAT('已初始化 ', CURDATE(), ' 至 ', DATE_ADD(CURDATE(), INTERVAL 2 DAY), ' 共3天演出场次及座位') AS result;
END$$

DELIMITER ;

-- ============================================================
-- 10. 视图：订票明细视图
-- ============================================================
CREATE OR REPLACE VIEW v_booking_detail AS
SELECT
    b.booking_id,
    b.status          AS booking_status,
    b.booking_time,
    b.cancel_time,
    b.notes           AS booking_notes,
    a.audience_id,
    a.name            AS audience_name,
    a.phone           AS audience_phone,
    a.id_number       AS audience_id_number,
    a.email           AS audience_email,
    p.performance_id,
    p.performance_date,
    p.show_name,
    p.show_time,
    s.seat_id,
    s.row_label,
    s.seat_number,
    CONCAT(s.row_label, s.seat_number) AS seat_label,
    s.seat_type,
    s.price
FROM bookings b
JOIN audiences    a ON b.audience_id    = a.audience_id
JOIN performances p ON b.performance_id = p.performance_id
JOIN seats        s ON b.seat_id        = s.seat_id
ORDER BY b.booking_time DESC;

-- ============================================================
-- 11. 视图：座位状态视图（含预订人信息）
-- ============================================================
CREATE OR REPLACE VIEW v_seat_status AS
SELECT
    s.seat_id,
    s.performance_id,
    p.performance_date,
    p.show_name,
    s.row_label,
    s.seat_number,
    CONCAT(s.row_label, LPAD(s.seat_number, 2, '0')) AS seat_label,
    s.seat_type,
    s.price,
    s.status,
    b.booking_id,
    b.status     AS booking_status,
    a.name       AS booked_by,
    a.phone      AS booked_phone
FROM seats s
JOIN performances p ON s.performance_id = p.performance_id
LEFT JOIN bookings b ON s.seat_id = b.seat_id AND b.status = '有效'
LEFT JOIN audiences a ON b.audience_id = a.audience_id
ORDER BY s.row_label, s.seat_number;

-- ============================================================
-- 12. 初始化数据
-- ============================================================
CALL sp_init_three_days();

-- 插入示例观众数据
INSERT INTO audiences (name, phone, id_number, email, address) VALUES
('张三', '13800001001', '110101199001011234', 'zhangsan@email.com', '北京市东城区'),
('李四', '13800001002', '110101199102022345', 'lisi@email.com', '北京市西城区'),
('王五', '13800001003', '110101199203033456', 'wangwu@email.com', '北京市朝阳区');

SELECT '===== 剧场订票管理系统数据库初始化完成 =====' AS message;
