-- DDL only. Destructive table drops and demo seed data intentionally excluded.
-- =============================================================================
-- ระบบจัดการวัสดุสำนักงานออนไลน์ มหาวิทยาลัยสวนดุสิต
-- PostgreSQL 17 Database Schema & Initial Seed Data
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 1. ตาราง departments (กลุ่มงาน/หน่วยงานภายใน สวท.)
-- -----------------------------------------------------------------------------
CREATE TABLE departments (
  id SERIAL PRIMARY KEY,
  category VARCHAR(150) NOT NULL,
  name VARCHAR(255) NOT NULL,
  parent_name VARCHAR(255) NOT NULL,
  full_label VARCHAR(255) NOT NULL,
  is_active SMALLINT NOT NULL DEFAULT 1
);

CREATE INDEX idx_dept_category ON departments (category);
CREATE INDEX idx_dept_full_label ON departments (full_label);

-- -----------------------------------------------------------------------------
-- 2. ตาราง users (รายชื่อบุคลากร สวท.)
-- -----------------------------------------------------------------------------
CREATE TABLE users (
  id SERIAL PRIMARY KEY,
  name VARCHAR(150) NOT NULL,
  username VARCHAR(100) UNIQUE,
  password VARCHAR(255) DEFAULT '',
  role VARCHAR(50) NOT NULL DEFAULT 'REQUESTER',
  position VARCHAR(255) DEFAULT '',
  dept VARCHAR(255) NOT NULL,
  phone VARCHAR(50) DEFAULT '',
  is_active SMALLINT NOT NULL DEFAULT 1,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_users_name ON users (name);
CREATE INDEX idx_users_username ON users (username);
CREATE INDEX idx_users_dept ON users (dept);

-- -----------------------------------------------------------------------------
-- 3. ตาราง inventory_items (คลังพัสดุกลาง 34 รายการ พร้อมระบบแปลง 2 หน่วยนับ)
-- -----------------------------------------------------------------------------
CREATE TABLE inventory_items (
  id SERIAL PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  category VARCHAR(100) NOT NULL,
  is_multi_unit SMALLINT NOT NULL DEFAULT 1,
  unit_box_name VARCHAR(50) DEFAULT NULL,
  unit_piece_name VARCHAR(50) NOT NULL DEFAULT 'ชิ้น',
  pieces_per_box INT NOT NULL DEFAULT 1 CHECK (pieces_per_box >= 1),
  on_hand_pieces INT NOT NULL DEFAULT 0 CHECK (on_hand_pieces >= 0),
  reserved_pieces INT NOT NULL DEFAULT 0 CHECK (reserved_pieces >= 0),
  min_alert INT NOT NULL DEFAULT 500 CHECK (min_alert >= 0),
  monthly_limit INT NOT NULL DEFAULT 0 CHECK (monthly_limit >= 0),
  last_unit_price DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
  last_restocked_at TIMESTAMP DEFAULT NULL,
  image_piece TEXT DEFAULT NULL,
  image_box TEXT DEFAULT NULL,
  is_active SMALLINT NOT NULL DEFAULT 1,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_items_name ON inventory_items (name);
CREATE INDEX idx_items_category ON inventory_items (category);

-- -----------------------------------------------------------------------------
-- 4. ตาราง requisitions (เอกสารใบคำขอเบิกพัสดุ)
-- -----------------------------------------------------------------------------
CREATE TABLE requisitions (
  id VARCHAR(50) PRIMARY KEY,
  date VARCHAR(100) NOT NULL,
  requester VARCHAR(150) NOT NULL,
  dept VARCHAR(255) NOT NULL,
  phone VARCHAR(50) DEFAULT '',
  purpose TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'VERIFIED', 'APPROVED', 'COMPLETED', 'REJECTED')),
  signature TEXT DEFAULT NULL,
  reject_reason TEXT DEFAULT NULL,
  verified_by VARCHAR(150) DEFAULT NULL,
  verified_at TIMESTAMP DEFAULT NULL,
  verified_date VARCHAR(100) DEFAULT NULL,
  approved_by VARCHAR(150) DEFAULT NULL,
  approved_at TIMESTAMP DEFAULT NULL,
  approved_date VARCHAR(100) DEFAULT NULL,
  completed_at TIMESTAMP DEFAULT NULL,
  completed_date VARCHAR(100) DEFAULT NULL,
  rejected_at TIMESTAMP DEFAULT NULL,
  rejected_date VARCHAR(100) DEFAULT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_req_status ON requisitions (status);
CREATE INDEX idx_req_requester ON requisitions (requester);
CREATE INDEX idx_req_dept ON requisitions (dept);
CREATE INDEX idx_req_created_at ON requisitions (created_at);

-- -----------------------------------------------------------------------------
-- 5. ตาราง requisition_items (รายการพัสดุย่อยในแต่ละใบคำขอ)
-- -----------------------------------------------------------------------------
CREATE TABLE requisition_items (
  id SERIAL PRIMARY KEY,
  requisition_id VARCHAR(50) NOT NULL REFERENCES requisitions(id) ON DELETE CASCADE,
  item_id INT NOT NULL REFERENCES inventory_items(id) ON DELETE RESTRICT,
  name VARCHAR(255) NOT NULL,
  qty_boxes INT NOT NULL DEFAULT 0 CHECK (qty_boxes >= 0),
  qty_pieces INT NOT NULL DEFAULT 0 CHECK (qty_pieces >= 0),
  total_pieces INT NOT NULL DEFAULT 0 CHECK (total_pieces > 0),
  unit_box VARCHAR(50) DEFAULT NULL,
  unit_piece VARCHAR(50) NOT NULL DEFAULT 'ชิ้น',
  approved_pieces INT NOT NULL DEFAULT 0 CHECK (approved_pieces >= 0),
  pieces_per_box_snapshot INT NOT NULL DEFAULT 1 CHECK (pieces_per_box_snapshot >= 1)
);

CREATE INDEX idx_req_items_req_id ON requisition_items (requisition_id);
CREATE INDEX idx_req_items_item_id ON requisition_items (item_id);

-- -----------------------------------------------------------------------------
-- 6. ตาราง stock_transactions (บันทึกประวัติความเคลื่อนไหวสต๊อก Audit Trail)
-- -----------------------------------------------------------------------------
CREATE TABLE stock_transactions (
  id SERIAL PRIMARY KEY,
  item_id INT NOT NULL REFERENCES inventory_items(id) ON DELETE RESTRICT,
  transaction_type VARCHAR(10) NOT NULL CHECK (transaction_type IN ('IN', 'OUT', 'ADJUST')),
  change_pieces INT NOT NULL,
  balance_after INT NOT NULL DEFAULT 0 CHECK (balance_after >= 0),
  unit_price DECIMAL(12, 2) NOT NULL DEFAULT 0.00 CHECK (unit_price >= 0),
  total_cost DECIMAL(12, 2) NOT NULL DEFAULT 0.00 CHECK (total_cost >= 0),
  reference_type VARCHAR(50) NOT NULL,
  reference_id VARCHAR(50) DEFAULT NULL,
  reason VARCHAR(255) DEFAULT NULL,
  recorded_by VARCHAR(150) DEFAULT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_tx_item_id ON stock_transactions (item_id);
CREATE INDEX idx_tx_created_at ON stock_transactions (created_at);
CREATE INDEX idx_tx_type_created_at ON stock_transactions (transaction_type, created_at);

-- -----------------------------------------------------------------------------
-- 7. ตาราง quota_rules (กำหนดโควตารายเดือนแยกตามบุคลากรและกลุ่มงาน/หน่วยงาน)
-- -----------------------------------------------------------------------------
CREATE TABLE quota_rules (
  id SERIAL PRIMARY KEY,
  target_type VARCHAR(20) NOT NULL CHECK (target_type IN ('USER', 'DEPT')),
  target_key VARCHAR(255) NOT NULL,
  item_id INT NOT NULL DEFAULT 0,
  monthly_limit INT NOT NULL DEFAULT 0,
  note VARCHAR(255) DEFAULT '',
  updated_by VARCHAR(150) DEFAULT '',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (target_type, target_key, item_id)
);

CREATE INDEX idx_quota_target ON quota_rules (target_type, target_key);

-- -----------------------------------------------------------------------------
-- ฟังก์ชันและ Trigger สำหรับอัปเดต updated_at อัตโนมัติ
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_users_updated_at ON users;
CREATE TRIGGER trg_users_updated_at BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_inventory_items_updated_at ON inventory_items;
CREATE TRIGGER trg_inventory_items_updated_at BEFORE UPDATE ON inventory_items FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_requisitions_updated_at ON requisitions;
CREATE TRIGGER trg_requisitions_updated_at BEFORE UPDATE ON requisitions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_quota_rules_updated_at ON quota_rules;
CREATE TRIGGER trg_quota_rules_updated_at BEFORE UPDATE ON quota_rules FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- =============================================================================
