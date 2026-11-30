-- DDL only. Destructive table drops and demo seed data intentionally excluded.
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
