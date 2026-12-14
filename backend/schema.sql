-- =============================================================================
-- ระบบจัดการวัสดุสำนักงานออนไลน์ มหาวิทยาลัยสวนดุสิต (v3.8.4)
-- MySQL 8.0+ / MariaDB 10.5+ Database Schema & Initial Seed Data
-- =============================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

CREATE DATABASE IF NOT EXISTS `sdu_inventory`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `sdu_inventory`;

-- -----------------------------------------------------------------------------
-- 1. ตาราง departments (กลุ่มงาน/หน่วยงานภายใน สำนักส่งเสริมวิชาการและงานทะเบียน สวท.)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `departments`;
CREATE TABLE `departments` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `category` VARCHAR(150) NOT NULL COMMENT 'สังกัดหลัก (สำนักส่งเสริมวิชาการและงานทะเบียน)',
  `name` VARCHAR(255) NOT NULL COMMENT 'ชื่อกลุ่มงาน/หน่วยงานภายใน สวท.',
  `parent_name` VARCHAR(255) NOT NULL COMMENT 'ชื่อสำนักต้นสังกัด',
  `full_label` VARCHAR(255) NOT NULL COMMENT 'ชื่อเต็มสำหรับค้นหาและอ้างอิง',
  `is_active` TINYINT(1) NOT NULL DEFAULT 1,
  INDEX `idx_dept_category` (`category`),
  INDEX `idx_dept_full_label` (`full_label`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 2. ตาราง users (รายชื่อบุคลากร สวท. จาก รายนามบุคลากร สวท.docx และที่เจ้าหน้าที่เพิ่ม)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `users`;
CREATE TABLE `users` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `name` VARCHAR(150) NOT NULL COMMENT 'ชื่อ-นามสกุล บุคลากร',
  `username` VARCHAR(100) UNIQUE COMMENT 'ชื่อผู้ใช้งานสำหรับเข้าสู่ระบบ',
  `password` VARCHAR(255) DEFAULT '' COMMENT 'รหัสผ่าน',
  `role` VARCHAR(50) NOT NULL DEFAULT 'REQUESTER' COMMENT 'บทบาทสิทธิ์ (REQUESTER, STAFF, HEAD, ADMIN)',
  `position` VARCHAR(255) DEFAULT '' COMMENT 'ตำแหน่ง',
  `dept` VARCHAR(255) NOT NULL COMMENT 'กลุ่มงาน/หน่วยงานที่สังกัด',
  `phone` VARCHAR(50) DEFAULT '' COMMENT 'เบอร์โทรศัพท์ติดต่อ',
  `is_active` TINYINT(1) NOT NULL DEFAULT 1,
  `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX `idx_users_name` (`name`),
  INDEX `idx_users_username` (`username`),
  INDEX `idx_users_dept` (`dept`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 3. ตาราง inventory_items (คลังพัสดุกลาง 34 รายการ พร้อมระบบแปลง 2 หน่วยนับ)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `inventory_items`;
CREATE TABLE `inventory_items` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `name` VARCHAR(255) NOT NULL COMMENT 'ชื่อรายการพัสดุ (ค้นหาแบบไม่ต้องใช้รหัส SKU)',
  `category` VARCHAR(100) NOT NULL COMMENT 'หมวดหมู่พัสดุ',
  `is_multi_unit` TINYINT(1) NOT NULL DEFAULT 1 COMMENT '1 = มีหลายหน่วยนับ, 0 = หน่วยเดี่ยว',
  `unit_box_name` VARCHAR(50) DEFAULT NULL COMMENT 'ชื่อหน่วยใหญ่ (กล่อง/ห่อ/มัด/แพ็ค/ลัง)',
  `unit_piece_name` VARCHAR(50) NOT NULL DEFAULT 'ชิ้น' COMMENT 'ชื่อหน่วยย่อย (ชิ้น/ซอง/ใบ/แผ่น)',
  `pieces_per_box` INT NOT NULL DEFAULT 1 CHECK (`pieces_per_box` >= 1) COMMENT 'อัตราส่วนหน่วยย่อยต่อ 1 หน่วยใหญ่',
  `on_hand_pieces` INT NOT NULL DEFAULT 0 CHECK (`on_hand_pieces` >= 0) COMMENT 'ยอดคงคลังจริง (หน่วยย่อย)',
  `reserved_pieces` INT NOT NULL DEFAULT 0 CHECK (`reserved_pieces` >= 0) COMMENT 'ยอดติดจองที่อนุมัติแล้วรอรับของ (หน่วยย่อย)',
  `min_alert` INT NOT NULL DEFAULT 500 CHECK (`min_alert` >= 0) COMMENT 'เกณฑ์แจ้งเตือนสต๊อกต่ำกว่าเกณฑ์',
  `monthly_limit` INT NOT NULL DEFAULT 0 CHECK (`monthly_limit` >= 0) COMMENT 'โควตาเบิกสูงสุดต่อเดือนต่อบุคลากร (0 = ไม่จำกัด)',
  `last_unit_price` DECIMAL(12, 2) NOT NULL DEFAULT 0.00 COMMENT 'ราคาต่อหน่วยย่อยที่รับเข้าล่าสุด (บาท)',
  `last_restocked_at` DATETIME DEFAULT NULL COMMENT 'วันเวลาที่รับเข้าพัสดุล่าสุด',
  `image_piece` LONGTEXT DEFAULT NULL COMMENT 'Path หรือ Base64 รูปภาพหน่วยย่อย',
  `image_box` LONGTEXT DEFAULT NULL COMMENT 'Path หรือ Base64 รูปภาพหน่วยบรรจุกล่อง',
  `is_active` TINYINT(1) NOT NULL DEFAULT 1,
  `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX `idx_items_name` (`name`),
  INDEX `idx_items_category` (`category`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 4. ตาราง requisitions (เอกสารใบคำขอเบิกพัสดุ)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `requisitions`;
CREATE TABLE `requisitions` (
  `id` VARCHAR(50) PRIMARY KEY COMMENT 'เลขที่เอกสาร เช่น REQ-256910-0042',
  `date` VARCHAR(100) NOT NULL COMMENT 'วันที่และเวลาที่ขอเบิก (รูปแบบแสดงผลภาษาไทย)',
  `requester` VARCHAR(150) NOT NULL COMMENT 'ชื่อ-นามสกุล ผู้ขอเบิก',
  `dept` VARCHAR(255) NOT NULL COMMENT 'กลุ่มงาน/หน่วยงานที่สังกัด',
  `phone` VARCHAR(50) DEFAULT '' COMMENT 'เบอร์โทรศัพท์ติดต่อ',
  `purpose` TEXT NOT NULL COMMENT 'วัตถุประสงค์ในการขอเบิกพัสดุ',
  `status` ENUM('PENDING', 'VERIFIED', 'APPROVED', 'COMPLETED', 'REJECTED') NOT NULL DEFAULT 'PENDING',
  `signature` LONGTEXT DEFAULT NULL COMMENT 'ข้อมูลลายเซ็นดิจิทัล Base64 PNG (E-Signature)',
  `reject_reason` TEXT DEFAULT NULL COMMENT 'เหตุผลกรณีไม่อนุมัติหรือยกเลิกคำขอ',
  `verified_by` VARCHAR(150) DEFAULT NULL COMMENT 'ชื่อเจ้าหน้าที่ผู้คัดกรอง',
  `verified_at` DATETIME DEFAULT NULL COMMENT 'วันเวลาคัดกรองเบื้องต้น',
  `verified_date` VARCHAR(100) DEFAULT NULL COMMENT 'วันที่คัดกรองรูปแบบไทย',
  `approved_by` VARCHAR(150) DEFAULT NULL COMMENT 'ชื่อหัวหน้าผู้อนุมัติขั้นสุดท้าย',
  `approved_at` DATETIME DEFAULT NULL COMMENT 'วันเวลาอนุมัติขั้นสุดท้าย',
  `approved_date` VARCHAR(100) DEFAULT NULL COMMENT 'วันที่อนุมัติรูปแบบไทย',
  `completed_at` DATETIME DEFAULT NULL COMMENT 'วันเวลาจ่ายพัสดุเสร็จสิ้น',
  `completed_date` VARCHAR(100) DEFAULT NULL COMMENT 'วันที่จ่ายพัสดุรูปแบบไทย',
  `rejected_at` DATETIME DEFAULT NULL COMMENT 'วันเวลาที่ปฏิเสธ/ยกเลิกคำขอ',
  `rejected_date` VARCHAR(100) DEFAULT NULL COMMENT 'วันที่ปฏิเสธรูปแบบไทย',
  `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX `idx_req_status` (`status`),
  INDEX `idx_req_requester` (`requester`),
  INDEX `idx_req_dept` (`dept`),
  INDEX `idx_req_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 5. ตาราง requisition_items (รายการพัสดุย่อยในแต่ละใบคำขอ)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `requisition_items`;
CREATE TABLE `requisition_items` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `requisition_id` VARCHAR(50) NOT NULL COMMENT 'อ้างอิง requisitions.id',
  `item_id` INT NOT NULL COMMENT 'อ้างอิง inventory_items.id',
  `name` VARCHAR(255) NOT NULL COMMENT 'ชื่อพัสดุ ณ เวลาที่ขอเบิก',
  `qty_boxes` INT NOT NULL DEFAULT 0 CHECK (`qty_boxes` >= 0) COMMENT 'จำนวนหน่วยใหญ่ที่ขอเบิก',
  `qty_pieces` INT NOT NULL DEFAULT 0 CHECK (`qty_pieces` >= 0) COMMENT 'จำนวนหน่วยย่อยที่ขอเบิก',
  `total_pieces` INT NOT NULL DEFAULT 0 CHECK (`total_pieces` > 0) COMMENT 'จำนวนรวมคิดเป็นหน่วยย่อย',
  `unit_box` VARCHAR(50) DEFAULT NULL COMMENT 'ชื่อหน่วยใหญ่',
  `unit_piece` VARCHAR(50) NOT NULL DEFAULT 'ชิ้น' COMMENT 'ชื่อหน่วยย่อย',
  `approved_pieces` INT NOT NULL DEFAULT 0 CHECK (`approved_pieces` >= 0) COMMENT 'จำนวนหน่วยย่อยที่อนุมัติจัดจ่ายจริง',
  `pieces_per_box_snapshot` INT NOT NULL DEFAULT 1 CHECK (`pieces_per_box_snapshot` >= 1) COMMENT 'อัตราส่วนแปลงหน่วย ณ วันที่ขอเบิก',
  INDEX `idx_req_items_req_id` (`requisition_id`),
  INDEX `idx_req_items_item_id` (`item_id`),
  CONSTRAINT `fk_req_items_requisition` FOREIGN KEY (`requisition_id`) REFERENCES `requisitions` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_req_items_inventory` FOREIGN KEY (`item_id`) REFERENCES `inventory_items` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 6. ตาราง stock_transactions (บันทึกประวัติความเคลื่อนไหวสต๊อก Audit Trail)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `stock_transactions`;
CREATE TABLE `stock_transactions` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `item_id` INT NOT NULL COMMENT 'อ้างอิง inventory_items.id',
  `transaction_type` ENUM('IN', 'OUT', 'ADJUST') NOT NULL COMMENT 'ประเภทรายการ (รับเข้า, จ่ายออก, ปรับยอด)',
  `change_pieces` INT NOT NULL COMMENT 'จำนวนหน่วยย่อยที่เปลี่ยนแปลง (+/-)',
  `balance_after` INT NOT NULL DEFAULT 0 CHECK (`balance_after` >= 0) COMMENT 'ยอดคงคลังจริงหลังทำรายการ',
  `unit_price` DECIMAL(12, 2) NOT NULL DEFAULT 0.00 CHECK (`unit_price` >= 0) COMMENT 'ราคาต่อหน่วยย่อย ณ ครั้งที่รับเข้า (บาท)',
  `total_cost` DECIMAL(12, 2) NOT NULL DEFAULT 0.00 CHECK (`total_cost` >= 0) COMMENT 'ยอดเงินซื้อเข้าทั้งหมดในรายการ (บาท)',
  `reference_type` VARCHAR(50) NOT NULL COMMENT 'REQUISITION, STOCK_IN, ADJUSTMENT, INITIAL_SEED, INITIAL_STOCK',
  `reference_id` VARCHAR(50) DEFAULT NULL COMMENT 'เลขที่เอกสารอ้างอิง',
  `reason` VARCHAR(255) DEFAULT NULL COMMENT 'หมายเหตุหรือเหตุผลในการทำรายการ',
  `recorded_by` VARCHAR(150) DEFAULT NULL COMMENT 'ผู้บันทึกรายการเคลื่อนไหวสต๊อก',
  `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX `idx_tx_item_id` (`item_id`),
  INDEX `idx_tx_created_at` (`created_at`),
  INDEX `idx_tx_type_created_at` (`transaction_type`, `created_at`),
  CONSTRAINT `fk_tx_inventory` FOREIGN KEY (`item_id`) REFERENCES `inventory_items` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 7. ตาราง quota_rules (กำหนดโควตารายเดือนแยกตามบุคลากรและกลุ่มงาน/หน่วยงาน)
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS `quota_rules`;
CREATE TABLE `quota_rules` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `target_type` ENUM('USER', 'DEPT') NOT NULL COMMENT 'ประเภทเป้าหมาย (USER=บุคลากร, DEPT=กลุ่มงาน)',
  `target_key` VARCHAR(255) NOT NULL COMMENT 'ชื่อบุคลากร/Username หรือชื่อกลุ่มงาน',
  `item_id` INT NOT NULL DEFAULT 0 COMMENT 'รหัสพัสดุ (0 = ทุกพัสดุในคลัง)',
  `monthly_limit` INT NOT NULL DEFAULT 0 COMMENT 'โควตาสูงสุดต่อเดือน (0 = ยกเว้นไม่จำกัด)',
  `note` VARCHAR(255) DEFAULT '' COMMENT 'หมายเหตุ',
  `updated_by` VARCHAR(150) DEFAULT '' COMMENT 'ผู้ตั้งค่าล่าสุด',
  `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY `uq_quota_target_item` (`target_type`, `target_key`, `item_id`),
  INDEX `idx_quota_target` (`target_type`, `target_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =============================================================================
-- SEED DATA: 1. ข้อมูลกลุ่มงาน/หน่วยงาน สวท. (จาก data/รายนามบุคลากร สวท.docx)
-- =============================================================================
INSERT INTO `departments` (`category`, `name`, `parent_name`, `full_label`) VALUES
  ('สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน', 'สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน'),
  ('สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานส่งเสริมวิชาการ', 'สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานส่งเสริมวิชาการ'),
  ('สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานบริการวิชาการ', 'สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานบริการวิชาการ'),
  ('สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', 'สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ'),
  ('สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'หน่วยงานศึกษาทั่วไปและการเรียนรู้ตลอดชีวิต', 'สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'หน่วยงานศึกษาทั่วไปและการเรียนรู้ตลอดชีวิต'),
  ('สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานเคาน์เตอร์บริการ', 'สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานเคาน์เตอร์บริการ');

-- =============================================================================
-- SEED DATA: 2. ข้อมูลรายชื่อผู้ใช้งาน สวท. จาก Book1.xlsx (15 บัญชี)
-- =============================================================================
INSERT INTO `users` (`id`, `name`, `username`, `password`, `role`, `position`, `dept`, `phone`, `is_active`) VALUES
  (1, 'สมชัย จารุธนกิจพานิช', 'somchai_jar', 'pbkdf2_sha256$55f3f11a28f82449d8593e53a0656571$164b68694e7b261387958ffd996fc88b1305fa9cebb19a983679f7a16e5efe47', 'REQUESTER', 'กลุ่มงานเคาน์เตอร์บริการ', 'กลุ่มงานเคาน์เตอร์บริการ', '5174', 1),
  (2, 'จิตราพร จันทรกูล', 'jittraporn_cha', 'pbkdf2_sha256$dd3988c31449eb3d490fdb341c1cd00c$8b97ca26901c987e21dbc3a720aa44480f60af81955d56deaf546b7c4a43ea89', 'HEAD', 'รองผู้อำนวยการ', 'สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน', '5235', 1),
  (3, 'ทรรศนีย์ สุทธิภาพย์', 'tatsanee_soo', 'pbkdf2_sha256$657df13f70c1a182138ad5473491753c$963b77c7e2db97e10589937b5a3cd3915244799fe0e68ff684f2a385793c88b4', 'REQUESTER', 'กลุ่มงานบริการวิชาการ', 'กลุ่มงานบริการวิชาการ', '5171', 1),
  (4, 'สุธางค์ หงษ์กลาง', 'sutang_hon', 'pbkdf2_sha256$d0c8a9ebdacfb82dcf993cf2edc5e162$ec1078e805517446b5f7a7366b77cc2573f19da9958e41897dded94351977907', 'REQUESTER', 'กลุ่มงานบริการวิชาการ', 'กลุ่มงานบริการวิชาการ', '5173', 1),
  (5, 'ธนธรณ์ ยิ้มแย้ม', 'thanathorn_yim', 'pbkdf2_sha256$9e43e8c8ac06cbeb622a386f134adfc5$f74099d86f7e27fb18656fdac7de5db152044ce9d1b569948332caae962bd8a5', 'REQUESTER', 'งานเคาน์เตอร์บริการ', 'กลุ่มงานเคาน์เตอร์บริการ', '5173', 1),
  (6, 'สรัลพรรษ ชมศรี', 'saranphat_cho', 'pbkdf2_sha256$5eaad972ef69e3025f1f14f59d8f154e$5fa8394312c936b248bce3bdb9d8150b6ffb55a522433df4ca3d16c9c4e86303', 'REQUESTER', 'กลุ่มงานบริการวิชาการ', 'กลุ่มงานบริการวิชาการ', '5173', 1),
  (7, 'สาริกา เสือบำรุง', 'sarika_sua', 'pbkdf2_sha256$8651843779ba1c985299eb91dd966ce4$51ad3849deb053607548218a33c927904b8675528e99e8ea0f606969f59f4b39', 'REQUESTER', 'กลุ่มงานบริการวิชาการ', 'กลุ่มงานบริการวิชาการ', '5173', 1),
  (8, 'ณัฐชา แก้ววิมล', 'natcha_kae', 'pbkdf2_sha256$faec04844af3d8ddb355c3240c03359f$3f83ff9ccb38636981c5c7cbef899c24858b266d88b6e807e6e559f746f1878f', 'REQUESTER', 'กลุ่มงานส่งเสริมวิชาการ', 'กลุ่มงานส่งเสริมวิชาการ', '5173', 1),
  (9, 'ธนพรรธน์ เอี่ยมสะอาด', 'thanaphat_aie', 'pbkdf2_sha256$c1599ee9767379ef1e113c80eb835f6a$6d87687b3546a0767f4c57f7c305fa2bddc320f037ea86adc30c8f77549ed6fa', 'REQUESTER', 'กลุ่มงานส่งเสริมวิชาการ', 'กลุ่มงานส่งเสริมวิชาการ', '5173', 1),
  (10, 'รัตติการณ์ คำแก้ววันดี', 'ratthikarn_kha', 'pbkdf2_sha256$6cefaecd5a6ef2efbb07b71567ade252$c73a6a7e28b4810e475c022decc2eead8d4a3b0ab5b604b74f7ead4318329d85', 'REQUESTER', 'หน่วยงานศึกษาทั่วไปและการเรียนรู้ตลอดชีวิต', 'หน่วยงานศึกษาทั่วไปและการเรียนรู้ตลอดชีวิต', '5171', 1),
  (11, 'นายอภิชาติ กรมนา', 'apichart_kro', 'pbkdf2_sha256$ffb8298654e3dfe56adb06fff36db475$39419daecb0c81508aee5b7b90b49e7a8ee82849ccf04bec1a7f76550e5d3895', 'REQUESTER', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', '5234', 1),
  (12, 'อธิพงศ์ อินโท', 'atipong_int', 'pbkdf2_sha256$f78f0d48428ebbfeff70098c8b034ed5$1723557f238ecbeb753758ce2e2a7987290de8e8ffe48efc1ee92e214b1da8c2', 'REQUESTER', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', '5234', 1),
  (13, 'นายบุญธรรม สังขะเสน', 'boonthum_sun', 'pbkdf2_sha256$2047fed35223efeb684023348a91e78f$96eb277f1cfd3f65a9a12253714f117614878c4e676008881a8df8357f7586f8', 'REQUESTER', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', '5235', 1),
  (14, 'จุริรัตน์ สิงอ่อน', 'Jabie_Sin', 'pbkdf2_sha256$1cd677530d7cbd87dcc91e712daa48c5$a3e535248e8fd2d8714e93e7839c2ba74e49054360c30e614c948e154b9ee483', 'REQUESTER', 'กลุ่มงานบริการวิชาการ', 'กลุ่มงานบริการวิชาการ', '5173', 1),
  (15, 'จุฑาธิป ปั้นทอง', 'chuthathip_pan', 'pbkdf2_sha256$dc50cc74d242f089fcbfc43c8cfd9139$392f3dcd7f9e2fc7b053ca82bea4f01584d18377cd8381bd8376236a3d5db0d7', 'STAFF', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', '5175', 1);

-- =============================================================================
-- SEED DATA: 3. ข้อมูลพัสดุคงคลังตั้งต้น 34 รายการ (66 รูปภาพตรงตามชื่อพัสดุจาก ยอดสต๊อก ตค.xlsx)
-- =============================================================================
INSERT INTO `inventory_items` (`id`, `name`, `category`, `is_multi_unit`, `unit_box_name`, `unit_piece_name`, `pieces_per_box`, `on_hand_pieces`, `reserved_pieces`, `min_alert`, `image_piece`, `image_box`) VALUES
  (1, 'ซองขยายข้างมีครุฑ 279´432 (กล่องละ 250 ซอง)', 'ซองเอกสาร', 1, 'กล่อง', 'ซอง', 250, 1750, 500, 500, 'assets/images/ซองขยายข้างมีครุฑ 279´432 (กล่องละ 250 ซอง) ซอง.jpeg', 'assets/images/ซองขยายข้างมีครุฑ 279´432 (กล่องละ 250 ซอง) กล่อง.jpeg'),
  (2, 'กระดาษคำตอบ (กล่องละ 2000 ใบ 1 กล่องมี 4 ห่อ ห่อละ 500 ใบ)', 'กระดาษและแบบฟอร์ม', 1, 'กล่อง', 'ใบ', 2000, 34500, 2000, 5000, 'assets/images/กระดาษคำตอบ (กล่องละ 2000 ใบ 1 กล่องมี 4 ห่อ ห่อละ 500 ใบ) ใบ.jpeg', 'assets/images/กระดาษคำตอบ (กล่องละ 2000 ใบ 1 กล่องมี 4 ห่อ ห่อละ 500 ใบ) กล่อง.jpeg'),
  (3, 'ซองเอกสารสีขาว 7´10 (500 ซองต่อกล่อง)', 'ซองเอกสาร', 1, 'กล่อง', 'ซอง', 500, 1000, 0, 250, 'assets/images/ซองเอกสารสีขาว 7´10 (500 ซองต่อกล่อง) ซอง.jpeg', 'assets/images/ซองเอกสารสีขาว 7´10 (500 ซองต่อกล่อง) กล่อง.jpeg'),
  (4, 'กระดาษลายเส้น (ห่อละ 500 แผ่น)', 'กระดาษและแบบฟอร์ม', 1, 'ห่อ', 'แผ่น', 500, 23500, 0, 1000, 'assets/images/กระดาษลายเส้น (ห่อละ 500 แผ่น) แผ่น.jpeg', 'assets/images/กระดาษลายเส้น (ห่อละ 500 แผ่น) กล่อง.jpeg'),
  (5, 'แฟ้มเสนอ', 'เครื่องเขียนและแฟ้ม', 0, 'เล่ม', 'เล่ม', 1, 15, 3, 5, 'assets/images/แฟ้มเสนอ เล่ม.jpeg', 'assets/images/แฟ้มเสนอ เล่ม.jpeg'),
  (6, 'ซองเอกสารน้ำตาล (มสด) 9´12.3', 'ซองเอกสาร', 1, 'กล่อง', 'ซอง', 500, 1500, 0, 500, 'assets/images/ซองเอกสารน้ำตาล (มสด) 9´12.3 ซอง.jpeg', 'assets/images/ซองเอกสารน้ำตาล (มสด) 9´12.3 กล่อง.jpeg'),
  (7, 'กระดาษสติ๊กเกอร์แนวนอน ตัดหน้าซองจดหมาย', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'แผ่น', 500, 4500, 0, 500, 'assets/images/กระดาษสติ๊กเกอร์แนวนอน ตัดหน้าซองจดหมาย แผ่น.jpeg', 'assets/images/กระดาษสติ๊กเกอร์แนวนอน ตัดหน้าซองจดหมาย กล่อง.jpeg'),
  (8, 'กระดาษสติ๊กเกอร์แนวตั้ง ติดหน้าซองข้อสอบ', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'แผ่น', 500, 1000, 0, 250, 'assets/images/กระดาษสติ๊กเกอร์แนวตั้ง ติดหน้าซองข้อสอบ แผ่น.png', 'assets/images/กระดาษสติ๊กเกอร์แนวตั้ง ติดหน้าซองข้อสอบ กล่อง.jpeg'),
  (9, 'กระดาษสติ๊กเกอร์ เต็มแผ่น', 'กระดาษและแบบฟอร์ม', 1, 'ห่อ', 'แผ่น', 500, 500, 0, 100, 'assets/images/กระดาษสติ๊กเกอร์ เต็มแผ่น แผ่น.png', 'assets/images/กระดาษสติ๊กเกอร์ เต็มแผ่น กล่อง.jpeg'),
  (10, 'แบบฟอร์มแก้ I', 'กระดาษและแบบฟอร์ม', 1, 'กล่อง', 'ชิ้น', 500, 2500, 0, 500, 'assets/images/แบบฟอร์มแก้ I ชิ้น.jpeg', 'assets/images/แบบฟอร์มแก้ I กล่อง.jpeg'),
  (11, 'ซองข้อสอบน้ำตาลไม่ขยายข้างพิมพ์ข้อความ (มสด)', 'ซองเอกสาร', 1, 'กล่อง', 'ซอง', 250, 4000, 0, 1000, 'assets/images/ซองข้อสอบน้ำตาลไม่ขยายข้างพิมพ์ข้อความ (มสด) ซอง.jpeg', 'assets/images/ซองข้อสอบน้ำตาลไม่ขยายข้างพิมพ์ข้อความ (มสด) กล่อง.jpeg'),
  (12, 'ซองเอกสารไม่ขยายข้าง สีน้ำตาล 10´15 นิ้ว (มสด) (กล่องละ 250 ซอง)', 'ซองเอกสาร', 1, 'กล่อง', 'ซอง', 250, 1500, 0, 500, 'assets/images/ซองเอกสารไม่ขยายข้าง สีน้ำตาล 10´15 นิ้ว (มสด) (กล่องละ 250 ซอง) ซอง.jpeg', 'assets/images/ซองเอกสารไม่ขยายข้าง สีน้ำตาล 10´15 นิ้ว (มสด) (กล่องละ 250 ซอง) กล่อง.jpeg'),
  (13, 'แบบฟอร์มทรานสคริป(ไทย)ป.ตรี ซองละ 500 ใบ', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'ใบ', 500, 1500, 0, 300, 'assets/images/แบบฟอร์มทรานสคริป(ไทย)ป.ตรี ซองละ 500 ใบ ใบ.png', 'assets/images/แบบฟอร์มทรานสคริป(ไทย)ป.ตรี ซองละ 500 ใบ กล่อง.jpeg'),
  (14, 'แบบฟอร์มทรานสคริป(อังกฤษ)ป.ตรี ซองละ 500 ใบ', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'ใบ', 500, 3500, 0, 500, 'assets/images/แบบฟอร์มทรานสคริป(อังกฤษ)ป.ตรี ซองละ 500 ใบ ใบ.jpeg', 'assets/images/แบบฟอร์มทรานสคริป(อังกฤษ)ป.ตรี ซองละ 500 ใบ กล่อง.jpeg'),
  (15, 'ทรานสคริป ป.โท(ไทย) ซองละ 500 ใบ', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'ใบ', 500, 1000, 0, 200, 'assets/images/ทรานสคริป ป.โท(ไทย) ซองละ 500 ใบ ใบ.png', 'assets/images/ทรานสคริป ป.โท(ไทย) ซองละ 500 ใบ กล่อง.png'),
  (16, 'ทรานสคริป ป.โท(อังกฤษ) ซองละ 500 ใบ', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'ใบ', 500, 1500, 0, 300, 'assets/images/ทรานสคริป ป.โท(อังกฤษ) ซองละ 500 ใบ ใบ.png', 'assets/images/ทรานสคริป ป.โท(อังกฤษ) ซองละ 500 ใบ กล่อง.jpeg'),
  (17, 'ใบรับรอง(ไทย)ซองละ 500 ใบ', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'ใบ', 500, 2000, 0, 400, 'assets/images/ใบรับรอง(ไทย)ซองละ 500 ใบ ใบ.jpeg', 'assets/images/ใบรับรอง(ไทย)ซองละ 500 ใบ กล่อง.jpeg'),
  (18, 'ใบรับรอง(อังกฤษ)ซองละ 500 ใบ', 'กระดาษและแบบฟอร์ม', 1, 'ซอง', 'ใบ', 500, 3500, 0, 500, 'assets/images/ใบรับรอง(อังกฤษ)ซองละ 500 ใบ ใบ.png', 'assets/images/ใบรับรอง(อังกฤษ)ซองละ 500 ใบ กล่อง.png'),
  (19, 'คลิปดำNO.108', 'เครื่องเขียนและแฟ้ม', 1, 'ลัง', 'กล่อง', 12, 72, 0, 24, 'assets/images/คลิปดำNO.108 กล่อง.jpeg', 'assets/images/คลิปดำNO.108 ลัง.jpeg'),
  (20, 'คลิปดำNO.110', 'เครื่องเขียนและแฟ้ม', 1, 'ลัง', 'กล่อง', 12, 60, 0, 24, 'assets/images/คลิปดำNO.110 กล่อง.jpeg', 'assets/images/คลิปดำNO.110 ลัง.jpeg'),
  (21, 'ไส้MAX 10 MM', 'เครื่องเขียนและแฟ้ม', 1, 'ลัง', 'กล่อง', 20, 20, 0, 5, 'assets/images/ไส้MAX 10 MM กล่อง.jpeg', 'assets/images/ไส้MAX 10 MM ลัง.jpeg'),
  (22, 'ไส้MAX 12', 'เครื่องเขียนและแฟ้ม', 1, 'ลัง', 'กล่อง', 20, 20, 0, 5, 'assets/images/ไส้MAX 12 กล่อง.jpeg', 'assets/images/ไส้MAX 12 ลัง.jpeg'),
  (23, 'ซองกันกระแทก 270´327', 'ซองเอกสาร', 1, 'กล่อง', 'ซอง', 80, 2400, 0, 500, 'assets/images/ซองกันกระแทก 270´327 ซอง.jpeg', 'assets/images/ซองกันกระแทก 270´327 ซอง.jpeg'),
  (24, 'แม็กเล็ก', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'อัน', 1, 7, 0, 2, 'assets/images/แม็กเล็ก อัน.jpeg', 'assets/images/แม็กเล็ก กล่อง.jpeg'),
  (25, 'แม็กใหญ่', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'อัน', 1, 5, 0, 2, 'assets/images/แม็กใหญ่ อัน.jpeg', 'assets/images/แม็กใหญ่ กล่อง.png'),
  (26, 'สก็อตเทปใส', 'เครื่องเขียนและแฟ้ม', 1, 'แพ็ค', 'ม้วน', 6, 24, 0, 6, 'assets/images/สก็อตเทปใส ม้วน.jpeg', 'assets/images/สก็อตเทปใส กล่อง.jpeg'),
  (27, 'สก็อตเทปขุ่น', 'เครื่องเขียนและแฟ้ม', 1, 'แพ็ค', 'ม้วน', 6, 27, 0, 6, 'assets/images/สก็อตเทปขุ่น ม้วน.jpeg', 'assets/images/สก็อตเทปขุ่น กล่อง.png'),
  (28, 'สก็อตเทปย่น', 'เครื่องเขียนและแฟ้ม', 1, 'แพ็ค', 'ม้วน', 6, 10, 0, 6, 'assets/images/สก็อตเทปย่น ม้วน.jpeg', 'assets/images/สก็อตเทปย่น กล่อง.jpeg'),
  (29, 'กาวแท่ง', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'แท่ง', 1, 22, 0, 5, 'assets/images/กาวแท่ง แท่ง.jpeg', 'assets/images/กาวแท่ง กล่อง.png'),
  (30, 'กาวขวด', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'ขวด', 1, 6, 0, 2, 'assets/images/กาวขวด ขวด.jpeg', 'assets/images/กาวขวด กล่อง.png'),
  (31, 'กรรไกร', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'อัน', 1, 20, 0, 5, 'assets/images/กรรไกร อัน.jpeg', 'assets/images/กรรไกร กล่อง.png'),
  (32, 'คัตเตอร์', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'อัน', 1, 12, 0, 3, 'assets/images/คัตเตอร์ อัน.jpeg', 'assets/images/คัตเตอร์ กล่อง.png'),
  (33, 'เครื่องเจาะกระดาษ', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'เครื่อง', 1, 2, 0, 1, 'assets/images/เครื่องเจาะกระดาษ เครื่อง.jpeg', 'assets/images/เครื่องเจาะกระดาษ กล่อง.png'),
  (34, 'ไม้บรรทัด', 'เครื่องเขียนและแฟ้ม', 0, 'กล่อง', 'อัน', 1, 7, 0, 2, 'assets/images/ไม้บรรทัด อัน.jpeg', 'assets/images/ไม้บรรทัด กล่อง.png');

-- =============================================================================
-- SEED DATA: 4. ข้อมูลตัวอย่างใบคำขอเบิกพัสดุตั้งต้น
-- =============================================================================
INSERT INTO `requisitions` (`id`, `date`, `requester`, `dept`, `phone`, `purpose`, `status`, `signature`, `reject_reason`, `created_at`, `updated_at`) VALUES
  ('REQ-256910-0042', '21 ต.ค. 2569 10:15 น.', 'จิตราพร จันทรกูล', 'สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน', '5235', 'ใช้สำหรับการจัดการเรียนการสอนและสอบปฏิบัติการ ภาคเรียน 1/2569', 'APPROVED', NULL, '', '2026-10-21 03:15:00', '2026-10-21 03:30:00'),
  ('REQ-256910-0043', '21 ต.ค. 2569 10:45 น.', 'นายอภิชาติ กรมนา', 'กลุ่มงานทะเบียนนักศึกษา ฐานข้อมูลฯ', '5234', 'เตรียมเอกสารรับรองและบริการการศึกษา ภาคเรียน 1/2569', 'PENDING', NULL, '', '2026-10-21 03:45:00', '2026-10-21 03:45:00');

INSERT INTO `requisition_items` (`requisition_id`, `item_id`, `name`, `qty_boxes`, `qty_pieces`, `total_pieces`, `unit_box`, `unit_piece`, `approved_pieces`, `pieces_per_box_snapshot`) VALUES
  ('REQ-256910-0042', 1, 'ซองขยายข้างมีครุฑ 279´432', 2, 0, 500, 'กล่อง', 'ซอง', 500, 250),
  ('REQ-256910-0042', 2, 'กระดาษคำตอบ', 1, 0, 2000, 'กล่อง', 'ใบ', 2000, 2000),
  ('REQ-256910-0042', 5, 'แฟ้มเสนอ', 0, 3, 3, 'เล่ม', 'เล่ม', 3, 1),
  ('REQ-256910-0043', 3, 'ซองเอกสารสีขาว 7´10', 1, 0, 500, 'กล่อง', 'ซอง', 500, 500),
  ('REQ-256910-0043', 4, 'กระดาษลายเส้น', 2, 0, 1000, 'ห่อ', 'แผ่น', 1000, 500);

SET FOREIGN_KEY_CHECKS = 1;
