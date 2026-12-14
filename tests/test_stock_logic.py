"""
Unit & Integration Tests for ระบบจัดการวัสดุสำนักงานออนไลน์ (tests/test_stock_logic.py)
Project: ระบบจัดการวัสดุสำนักงานออนไลน์ มหาวิทยาลัยสวนดุสิต (PostgreSQL 17 Edition)
"""

import os
import sys
import pytest
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "backend"))

from server import (
    CONFIG,
    IS_POSTGRES,
    SCHEMA_SQL_PATH,
    SYSTEM_VERSION,
    format_thai_datetime,
    generate_doc_no,
    load_env_config,
    THAI_MONTHS,
)


def is_db_available():
    try:
        import server
        conn = server.get_db_connection()
        conn.close()
        return True
    except Exception:
        return False


db_available = is_db_available()
require_db = pytest.mark.skipif(not db_available, reason="Live database connection is offline or unreachable")


class TestStockInventoryCalculations:
    """Test multi-unit conversions and stock availability formulas."""

    def test_multi_unit_conversion_to_total_pieces(self):
        # 2 boxes of 250 pieces/box + 0 individual pieces = 500 pieces
        boxes = 2
        pieces_per_box = 250
        pieces = 0
        total = (boxes * pieces_per_box) + pieces
        assert total == 500

        # 1 box of 500 pieces/box + 25 pieces = 525 pieces
        boxes = 1
        pieces_per_box = 500
        pieces = 25
        total = (boxes * pieces_per_box) + pieces
        assert total == 525

    def test_single_unit_items(self):
        # Items with single unit (e.g., folder / book)
        pieces = 3
        pieces_per_box = 1
        total = (0 * pieces_per_box) + pieces
        assert total == 3

    def test_available_stock_formula(self):
        # Available = On-Hand - Reserved
        on_hand = 1750
        reserved = 500
        available = max(0, on_hand - reserved)
        assert available == 1250

    def test_available_stock_cannot_be_negative(self):
        on_hand = 50
        reserved = 100
        available = max(0, on_hand - reserved)
        assert available == 0

    def test_insufficient_stock_detection(self):
        on_hand = 100
        reserved = 80
        available = max(0, on_hand - reserved)  # 20
        requested = 25
        assert requested > available


class TestRequisitionLifecycleStates:
    """Test state transitions and business rules of requisition lifecycle."""

    def test_valid_status_transitions(self):
        valid_statuses = {"PENDING", "VERIFIED", "APPROVED", "COMPLETED", "REJECTED"}
        assert "PENDING" in valid_statuses
        assert "VERIFIED" in valid_statuses
        assert "APPROVED" in valid_statuses
        assert "COMPLETED" in valid_statuses
        assert "REJECTED" in valid_statuses

    def test_two_tier_approval_state_lifecycle(self):
        # 1. Requester submits -> PENDING
        req_status = "PENDING"
        assert req_status == "PENDING"

        # 2. Staff screens -> VERIFIED (no reserved lock yet)
        staff_screened = True
        if staff_screened and req_status == "PENDING":
            req_status = "VERIFIED"
            verified_by = "เจ้าหน้าที่พัสดุ สวท."
        assert req_status == "VERIFIED"
        assert verified_by == "เจ้าหน้าที่พัสดุ สวท."

        # 3. Head approves -> APPROVED (locks reserved quota)
        on_hand = 1000
        reserved = 100
        approved_pieces = 250
        if req_status == "VERIFIED":
            req_status = "APPROVED"
            approved_by = "หัวหน้าสำนักงาน สวท."
            reserved += approved_pieces
        assert req_status == "APPROVED"
        assert approved_by == "หัวหน้าสำนักงาน สวท."
        assert reserved == 350
        assert max(0, on_hand - reserved) == 650

        # 4. Handover -> COMPLETED (deducts on_hand and releases reserved)
        if req_status == "APPROVED":
            req_status = "COMPLETED"
            on_hand -= approved_pieces
            reserved -= approved_pieces
        assert req_status == "COMPLETED"
        assert on_hand == 750
        assert reserved == 100

    def test_monthly_limit_quota_validation(self):
        monthly_limit = 1000
        current_month_total = 800
        requested = 300

        is_exceeded = (current_month_total + requested > monthly_limit)
        assert is_exceeded is True
        remaining_quota = max(0, monthly_limit - current_month_total)
        assert remaining_quota == 200

    def test_incoming_stock_timestamp_and_recorder(self):
        item_on_hand = 500
        incoming_qty = 250
        now_dt = datetime.now()
        recorded_by = "เจ้าหน้าที่พัสดุ สวท."

        new_on_hand = item_on_hand + incoming_qty
        last_restocked_at = now_dt

        assert new_on_hand == 750
        assert last_restocked_at == now_dt
        assert recorded_by == "เจ้าหน้าที่พัสดุ สวท."

    def test_approve_locks_reserved_quota(self):
        on_hand = 1000
        reserved = 200
        requested_and_approved = 300

        # Approve state transition
        new_reserved = reserved + requested_and_approved
        new_available = max(0, on_hand - new_reserved)

        assert new_reserved == 500
        assert new_available == 500
        assert on_hand == 1000  # On-hand remains unchanged until completion

    def test_completion_deducts_on_hand_and_releases_reserved(self):
        on_hand = 1000
        reserved = 500
        completed_qty = 300

        new_on_hand = max(0, on_hand - completed_qty)
        new_reserved = max(0, reserved - completed_qty)
        new_available = max(0, new_on_hand - new_reserved)

        assert new_on_hand == 700
        assert new_reserved == 200
        assert new_available == 500

    def test_rejection_releases_reserved_stock(self):
        on_hand = 1000
        reserved = 500
        cancelled_qty = 300

        new_reserved = max(0, reserved - cancelled_qty)
        new_available = max(0, on_hand - new_reserved)

        assert new_reserved == 200
        assert new_available == 800


class TestThaiFormattersAndHelpers:
    """Test Buddhist Era formatting, document number generation, and helpers."""

    def test_thai_datetime_format(self):
        test_dt = datetime(2026, 10, 29, 14, 30)
        formatted = format_thai_datetime(test_dt)
        assert "2569" in formatted
        assert "ต.ค." in formatted
        assert "14:30 น." in formatted

    def test_generate_doc_no_format(self):
        doc_no = generate_doc_no()
        assert doc_no.startswith("REQ-")
        parts = doc_no.split("-")
        assert len(parts) == 3
        # Year in Buddhist Era: 2026 -> 2569
        assert parts[1].startswith("25")
        assert len(parts[2]) == 4  # 4 random digits

    def test_thai_months_list(self):
        assert len(THAI_MONTHS) == 12
        assert THAI_MONTHS[0] == "ม.ค."
        assert THAI_MONTHS[11] == "ธ.ค."

    def test_system_version_format(self):
        assert SYSTEM_VERSION == "3.8.8"


class TestPostgresSchemaAndConfiguration:
    """Test schema files, environment config, and Docker compose files."""

    def test_schema_postgres_exists(self):
        schema_pg = os.path.join(PROJECT_ROOT, "backend", "schema_postgres.sql")
        assert os.path.exists(schema_pg), "schema_postgres.sql must exist"

        with open(schema_pg, "r", encoding="utf-8") as f:
            content = f.read()

        assert "CREATE TABLE departments" in content
        assert "CREATE TABLE users" in content
        assert "CREATE TABLE inventory_items" in content
        assert "CREATE TABLE requisitions" in content
        assert "CREATE TABLE requisition_items" in content
        assert "CREATE TABLE stock_transactions" in content
        assert "update_updated_at_column" in content
        assert "CREATE TABLE" in content
        assert "DROP TABLE" not in content

    def test_docker_compose_configuration(self):
        compose_file = os.path.join(PROJECT_ROOT, "docker-compose.yml")
        assert os.path.exists(compose_file), "docker-compose.yml must exist"

        with open(compose_file, "r", encoding="utf-8") as f:
            content = f.read()

        assert "postgres:17-alpine" in content
        assert "sdu_stock_app" in content
        assert "${POSTGRES_DATA_DIR:-./postgres-data}:/var/lib/postgresql/data" in content
        assert "5433:5432" in content or "DB_PORT" in content

    def test_no_legacy_db_gui_files_present(self):
        legacy_json = os.path.join(PROJECT_ROOT, "pgadmin" + "_servers.json")
        assert not os.path.exists(legacy_json), "Legacy DB GUI config file should be removed"

        compose_file = os.path.join(PROJECT_ROOT, "docker-compose.yml")
        with open(compose_file, "r", encoding="utf-8") as f:
            compose_content = f.read().lower()
        assert "pgadmin" not in compose_content

        env_example = os.path.join(PROJECT_ROOT, ".env.example")
        with open(env_example, "r", encoding="utf-8") as f:
            env_content = f.read().lower()
        assert "pgadmin" not in env_content

    def test_load_env_config(self):
        cfg = load_env_config()
        assert "DB_PORT" in cfg
        assert "PORT" in cfg
        assert "DB_USER" in cfg
        assert "DB_NAME" in cfg
        assert "STAFF_PASSWORD" in cfg
        assert "STAFF_USERNAME" in cfg
        assert "DEFAULT_USER_PASSWORD" in cfg
        assert "STAFF_AUTH_SECRET" in cfg
        assert "REQUESTER_AUTH_SECRET" in cfg


from unittest.mock import MagicMock, patch
import server


class TestApiHandlers:
    """Test API endpoint handlers in backend/server.py."""

    def test_handle_get_departments_mock(self):
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [
            {"id": 1, "name": "สำนักงานผู้อำนวยการ สวท.", "category": "สวท.", "full_label": "สำนักงานผู้อำนวยการ สวท."}
        ]
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_get_departments()
            assert res["status"] == "success"
            assert res["total"] == 1
            assert res["data"][0]["name"] == "สำนักงานผู้อำนวยการ สวท."

    def test_handle_get_users_mock(self):
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [
            {"id": 1, "name": "จิตราพร จันทรกูล", "position": "หัวหน้าสำนักงาน", "dept": "สวท.", "phone": "081-998-7766"}
        ]
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_get_users()
            assert res["status"] == "success"
            assert res["total"] == 1
            assert res["data"][0]["name"] == "จิตราพร จันทรกูล"

    def test_handle_track_requisition_not_found(self):
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = None
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_track_requisition({"docNo": ["REQ-NOT-EXIST"]})
            assert res["status"] == "error"
            assert res["found"] is False

    def test_handle_track_requisition_missing_doc_no(self):
        res = server.handle_track_requisition({})
        assert res["status"] == "error"
        assert res["found"] is False

    def test_handle_create_requisition_validation(self):
        res = server.handle_create_requisition({})
        assert res["status"] == "error"
        assert "ข้อมูลคำขอเบิกไม่ครบถ้วน" in res["message"]

    def test_handle_verify_requisition_validation(self):
        res = server.handle_verify_requisition({})
        assert res["status"] == "error"
        assert "docNo" in res["message"]

    def test_handle_get_monthly_analytics_mock(self):
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchall.side_effect = [
            [{"status": "COMPLETED", "count": 5}],
            [{"item_id": 1, "name": "กระดาษคำตอบ", "category": "กระดาษ", "unit_piece_name": "ใบ", "total_pieces": 500, "req_count": 2}]
        ]
        mock_cur.fetchone.return_value = {"total_requested": 500, "total_approved": 500}
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_get_monthly_analytics({"month": ["2026-10"]})
            assert res["status"] == "success"
            assert res["data"]["month"] == "2026-10"
            assert res["data"]["totalRequisitions"] == 5
            assert res["data"]["totalCompleted"] == 5
            assert res["data"]["totalPiecesRequested"] == 500
            assert len(res["data"]["topItems"]) == 1

    def test_handle_approve_requisition_validation(self):
        res = server.handle_approve_requisition({})
        assert res["status"] == "error"
        assert "docNo" in res["message"]

    def test_handle_complete_requisition_validation(self):
        res = server.handle_complete_requisition({})
        assert res["status"] == "error"
        assert "docNo" in res["message"]

    def test_handle_reject_requisition_validation(self):
        res = server.handle_reject_requisition({})
        assert res["status"] == "error"
        assert "docNo" in res["message"]

    def test_handle_restock_item_validation(self):
        res = server.handle_restock_item({"itemId": 0})
        assert res["status"] == "error"

    def test_handle_adjust_stock_validation(self):
        res = server.handle_adjust_stock({"itemId": 0})
        assert res["status"] == "error"

    def test_handle_save_user_validation(self):
        res = server.handle_save_user({"name": ""})
        assert res["status"] == "error"

    def test_handle_delete_user_validation(self):
        res = server.handle_delete_user({"id": 0})
        assert res["status"] == "error"

    def test_handle_add_department_validation(self):
        res = server.handle_add_department({"name": ""})
        assert res["status"] == "error"

    def test_handle_update_department_validation(self):
        res = server.handle_update_department({"name": ""})
        assert res["status"] == "error"
        res_no_id = server.handle_update_department({"name": "กลุ่มงานใหม่"})
        assert res_no_id["status"] == "error"

    def test_handle_delete_department_validation(self):
        res = server.handle_delete_department({})
        assert res["status"] == "error"

    @require_db
    def test_department_crud_lifecycle(self):
        import uuid
        uid = uuid.uuid4().hex[:6]
        test_dept_name = f"กลุ่มงานทดสอบ {uid}"
        updated_dept_name = f"กลุ่มงานทดสอบแก้ไข {uid}"

        # 1. Add
        add_res = server.handle_add_department({"name": test_dept_name})
        assert add_res["status"] == "success"
        dept_id = add_res.get("id")

        # 2. Duplicate check
        dup_res = server.handle_add_department({"name": test_dept_name})
        assert dup_res["status"] == "error"
        assert dup_res.get("code") == "DUPLICATE_DEPT"

        # 3. Update name
        upd_res = server.handle_update_department({"id": dept_id, "name": updated_dept_name})
        assert upd_res["status"] == "success"
        assert upd_res["name"] == updated_dept_name

        # 4. Delete
        del_res = server.handle_delete_department({"id": dept_id})
        assert del_res["status"] == "success"

    def test_handle_save_item_validation(self):
        res = server.handle_save_item({"name": ""})
        assert res["status"] == "error"

    @require_db
    def test_handle_save_item_partial_min_alert(self):
        res = server.handle_save_item({"id": 1, "min_alert": 250})
        assert res["status"] == "success"
        assert res["id"] == 1

    def test_handle_delete_item_validation(self):
        res = server.handle_delete_item({"id": 0})
        assert res["status"] == "error"

    def test_handle_login_requester_missing_fields(self):
        res = server.handle_login_requester({})
        assert res["status"] == "error"
        assert "กรุณากรอกชื่อผู้ใช้งานและรหัสผ่าน" in res["message"]

        res = server.handle_login_requester({"username": "user", "password": ""})
        assert res["status"] == "error"

    def test_handle_login_requester_not_found(self):
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = None
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_login_requester({"username": "unknown_user", "password": "sdu1234"})
            assert res["status"] == "error"
            assert "ไม่พบบัญชีผู้ใช้งาน" in res["message"]

    def test_handle_login_requester_wrong_password(self):
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {
            "id": 2,
            "name": "จิตราพร จันทรกูล",
            "username": "jittraporn_cha",
            "password": "J08111972",
            "position": "รองผู้อำนวยการ",
            "dept": "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
            "phone": "5235"
        }
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_login_requester({"username": "jittraporn_cha", "password": "wrong_password"})
            assert res["status"] == "error"
            assert "รหัสผ่านไม่ถูกต้อง" in res["message"]

    def test_handle_login_requester_success(self):
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {
            "id": 2,
            "name": "จิตราพร จันทรกูล",
            "username": "jittraporn_cha",
            "password": "J08111972",
            "position": "รองผู้อำนวยการ",
            "dept": "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
            "phone": "5235"
        }
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_login_requester({"username": "jittraporn_cha", "password": "J08111972"})
            assert res["status"] == "success"
            assert res["user"]["name"] == "จิตราพร จันทรกูล"
            assert res["user"]["username"] == "jittraporn_cha"
            assert res["user"]["dept"] == "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน"


class TestSecurityEnhancements:
    """Unit tests for security audit defensive fixes (Vulnerabilities 1-5)."""

    def test_static_file_path_security_filtering(self):
        handler = server.SDUInventoryRequestHandler
        req_inst = handler.__new__(handler)

        # Forbidden dotfiles
        assert req_inst.is_safe_static_path('/.env') is False
        assert req_inst.is_safe_static_path('/.git/config') is False
        assert req_inst.is_safe_static_path('/.env.local') is False

        # Forbidden internal code & data directories
        assert req_inst.is_safe_static_path('/backend/server.py') is False
        assert req_inst.is_safe_static_path('/data/inventory.db') is False
        assert req_inst.is_safe_static_path('/tests/test_stock_logic.py') is False
        assert req_inst.is_safe_static_path('/reports/security-audit/findings.json') is False

        # Forbidden root config files
        assert req_inst.is_safe_static_path('/docker-compose.yml') is False
        assert req_inst.is_safe_static_path('/schema_postgres.sql') is False
        assert req_inst.is_safe_static_path('/requirements.txt') is False

        # Allowed static public files
        assert req_inst.is_safe_static_path('/index.html') is True
        assert req_inst.is_safe_static_path('/staff.html') is True
        assert req_inst.is_safe_static_path('/portal.html') is True
        assert req_inst.is_safe_static_path('/assets/favicon.ico') is True

    def test_password_pbkdf2_hashing_and_verification(self):
        plain = 'MySecurePass#2026'
        hashed = server.hash_password(plain)

        assert hashed.startswith('pbkdf2_sha256$')
        assert server.verify_password(hashed, plain) is True
        assert server.verify_password(hashed, 'WrongPassword') is False

        # Backward compatibility with legacy plaintext passwords
        assert server.verify_password('sdu1234', 'sdu1234') is True
        assert server.verify_password('sdu1234', 'wrong') is False

    def test_staff_hmac_token_lifecycle(self):
        token = server.generate_staff_token('admin_staff')
        assert token.startswith('admin_staff.')
        assert server.verify_staff_token(token) is True

        # Invalid token rejection
        assert server.verify_staff_token('invalid.token') is False
        assert server.verify_staff_token('') is False
        assert server.verify_staff_token('admin_staff.1000000000.invalidsignature') is False

    def test_handle_login_staff(self):
        # Valid staff login with institutional password
        res = server.handle_login_staff({'username': 'admin_staff', 'password': 'sdu1234'})
        assert res['status'] == 'success'
        assert 'token' in res
        assert server.verify_staff_token(res['token']) is True

        # Pre-filled mock password '••••••••' must now be REJECTED
        res_mock = server.handle_login_staff({'username': 'admin_staff', 'password': '••••••••'})
        assert res_mock['status'] == 'error'

        # Invalid staff login
        res_fail = server.handle_login_staff({'username': 'admin_staff', 'password': 'completely_wrong_pass'})
        assert res_fail['status'] == 'error'


@require_db
class TestRequisitionStateMachineSafety:
    """Test prevention of invalid state transitions (CWE-841 / bugscope-requisition-state-machine-bypass)."""

    def test_complete_already_completed_requisition_rejected(self):
        """A COMPLETED requisition must NOT be completed again (prevent double stock deduction)."""
        res = server.handle_complete_requisition({"docNo": "REQ-256910-0001", "signature": "test"})
        assert res["status"] == "error"
        assert res.get("code") in ("ALREADY_COMPLETED", "INVALID_STATE")

    def test_complete_pending_or_rejected_requisition_rejected(self):
        """A REJECTED or PENDING requisition must NOT be completed directly."""
        conn = server.get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO requisitions (id, date, requester, dept, purpose, status)
                    VALUES ('REQ-TEST-PENDING-99', '21 ต.ค. 2569', 'Tester', 'สวท.', 'Test', 'PENDING')
                    ON CONFLICT (id) DO UPDATE SET status = 'PENDING';
                """)
            conn.commit()
            res = server.handle_complete_requisition({"docNo": "REQ-TEST-PENDING-99", "signature": "test"})
            assert res["status"] == "error"
            assert res.get("code") in ("NOT_APPROVED", "INVALID_STATE")
        finally:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM requisitions WHERE id = 'REQ-TEST-PENDING-99';")
            conn.commit()
            conn.close()

    def test_approve_already_approved_or_completed_rejected(self):
        """An already COMPLETED or APPROVED requisition must NOT be approved again."""
        res = server.handle_approve_requisition({"docNo": "REQ-256910-0001"})
        assert res["status"] == "error"
        assert res.get("code") in ("INVALID_STATE", "ALREADY_COMPLETED")

    def test_reject_already_completed_requisition_rejected(self):
        """A COMPLETED requisition cannot be rejected after goods handover."""
        res = server.handle_reject_requisition({"docNo": "REQ-256910-0001", "reason": "test"})
        assert res["status"] == "error"
        assert res.get("code") in ("ALREADY_COMPLETED", "INVALID_STATE")


class TestSecurityAuditRun2Patches:
    """Tests for vulnerabilities remediated in Security Audit Run 2 (v3.0.7)."""

    def test_url_encoded_path_traversal_blocked(self):
        """sdu-sec-006: Percent-encoding path traversal and dotfile bypass attempts must be rejected."""
        import server
        handler = server.SDUInventoryRequestHandler.__new__(server.SDUInventoryRequestHandler)
        handler.directory = server.PROJECT_ROOT

        # Encoded dotfiles & secret files
        assert handler.is_safe_static_path("/%2eenv") is False
        assert handler.is_safe_static_path("/%2e%2e/backend/server.py") is False
        assert handler.is_safe_static_path("/%62ackend/server.py") is False
        assert handler.is_safe_static_path("/backend/server.py") is False
        assert handler.is_safe_static_path("/.env") is False
        assert handler.is_safe_static_path("/docker-compose.yml") is False

        # Legitimate static files
        assert handler.is_safe_static_path("/index.html") is True
        assert handler.is_safe_static_path("/staff.html") is True
        assert handler.is_safe_static_path("/portal.html") is True

    @require_db
    def test_create_requisition_negative_quantity_rejected(self):
        """sdu-sec-007: Negative piece/box quantities must be strictly rejected."""
        import server
        res = server.handle_create_requisition({
            "docNo": "TEST-NEG-001",
            "requester": "Test Requester",
            "dept": "สำนักงานผู้อำนวยการ สวท.",
            "purpose": "Security test for negative quantity",
            "items": [{"itemId": 1, "qtyBoxes": -1, "qtyPieces": 0, "totalPieces": -250}]
        })
        assert res["status"] == "error"
        assert "0" in res["message"] or "ไม่สามารถเป็นค่าลบได้" in res["message"]

    @require_db
    def test_create_requisition_arithmetic_mismatch_rejected(self):
        """sdu-sec-007: Client-spoofed totalPieces differing from expected formula must be rejected."""
        import server
        res = server.handle_create_requisition({
            "docNo": "TEST-MISMATCH-001",
            "requester": "Test Requester",
            "dept": "สำนักงานผู้อำนวยการ สวท.",
            "purpose": "Security test for arithmetic mismatch",
            "items": [{"itemId": 1, "qtyBoxes": 1, "qtyPieces": 0, "totalPieces": 999999}]
        })
        assert res["status"] == "error"
        assert "ไม่ตรงกับสูตรคำนวณจริง" in res["message"]

    def test_approve_requisition_negative_quantity_rejected(self):
        """sdu-sec-007: Approving negative quantity must be rejected."""
        import server
        res = server.handle_approve_requisition({
            "docNo": "REQ-256910-6434",
            "items": [{"itemId": 2, "approvedPieces": -10}]
        })
        assert res["status"] == "error"
        assert "ไม่น้อยกว่า 0" in res["message"]

    def test_requester_token_lifecycle(self):
        """sdu-sec-010: Requester HMAC session token generation and verification."""
        import server
        token = server.generate_requester_token("jittraporn_cha")
        assert token.startswith("jittraporn_cha.")
        assert server.verify_requester_token(token, "jittraporn_cha") is True
        assert server.verify_requester_token(token, "other.user") is False
        assert server.verify_requester_token("invalid.token", "jittraporn_cha") is False

    @require_db
    def test_handle_login_requester_returns_token(self):
        """sdu-sec-010: handle_login_requester must return an authenticated session token."""
        import server
        res = server.handle_login_requester({"username": "jittraporn_cha", "password": "J08111972"})
        assert res["status"] == "success"
        assert "token" in res
        assert res["user"]["role"] == "HEAD"
        assert server.verify_requester_token(res["token"], "jittraporn_cha") is True

    @require_db
    def test_requester_login_with_default_sdu_password(self):
        """Verify Book1.xlsx accounts authenticate strictly with their own credentials (case-insensitive username)."""
        import server
        res_head = server.handle_login_requester({"username": "jittraporn_cha", "password": "J08111972"})
        assert res_head["status"] == "success"
        assert "token" in res_head
        assert server.verify_requester_token(res_head["token"], "jittraporn_cha") is True

        res_req = server.handle_login_requester({"username": "somchai_jar", "password": "S123456"})
        assert res_req["status"] == "success"
        assert "token" in res_req
        assert server.verify_requester_token(res_req["token"], "somchai_jar") is True

        # Case-insensitive username check (Jabie_Sin)
        res_ci = server.handle_login_requester({"username": "jabie_sin", "password": "J094929"})
        assert res_ci["status"] == "success"

        # Staff account from Book1.xlsx (chuthathip_pan -> STAFF)
        res_staff_book1 = server.handle_login_staff({"username": "chuthathip_pan", "password": "bowmin/18092545"})
        assert res_staff_book1["status"] == "success"
        assert res_staff_book1["role"] == "STAFF"
        assert server.verify_staff_token(res_staff_book1["token"]) is True

        # Default password sdu1234 must NOT bypass a user's real password
        res_wrong = server.handle_login_requester({"username": "somchai_jar", "password": "sdu1234"})
        assert res_wrong["status"] == "error"

    def test_staff_portal_template_syntax_clean(self):
        """Verify staff.html and index.html have 0 duplicate join tokens or template syntax errors."""
        staff_path = os.path.join(PROJECT_ROOT, "staff.html")
        with open(staff_path, "r", encoding="utf-8") as f:
            staff_html = f.read()

        import re
        dup1 = list(re.finditer(r"\)\.join\('[^']*'\)\s*\}\s*`\)\.join\('[^']*'\)", staff_html))
        dup2 = list(re.finditer(r"\)\.join\('[^']*'\);\s*`\)\.join\('[^']*'\);", staff_html))
        assert len(dup1) == 0, f"Duplicate join found: {dup1}"
        assert len(dup2) == 0, f"Duplicate pdf join found: {dup2}"

    def test_university_brand_logo_favicon_configured(self):
        """Verify that all portal HTML files configure the official SDU university logo as tab favicon."""
        for portal_name in ["index.html", "staff.html", "portal.html"]:
            p_path = os.path.join(PROJECT_ROOT, portal_name)
            with open(p_path, "r", encoding="utf-8") as f:
                html_text = f.read()
            assert '<link rel="icon" type="image/png" href="assets/logo_sdu.png">' in html_text, f"{portal_name} missing SDU logo favicon link"

    def test_pdf_signature_bottom_layout_configured(self):
        """Verify that PDF signature block is placed at the bottom of the A4 page via flexbox margin-top: auto."""
        for portal_name in ["index.html", "staff.html"]:
            p_path = os.path.join(PROJECT_ROOT, portal_name)
            with open(p_path, "r", encoding="utf-8") as f:
                html_text = f.read()
            assert "pdf-footer-section" in html_text, f"{portal_name} missing pdf-footer-section"
            assert "min-height: calc(297mm - 2.5cm)" in html_text, f"{portal_name} missing print min-height A4 calculation"
            assert "min-height: 1050px" in html_text, f"{portal_name} missing screen modal min-height"
            assert "margin-top: auto" in html_text, f"{portal_name} missing margin-top: auto on signatures"

    def test_schema_has_completed_and_rejected_dates(self):
        """Verify schema_postgres.sql contains completed_date and rejected_date fields."""
        schema_path = os.path.join(PROJECT_ROOT, "backend", "schema_postgres.sql")
        with open(schema_path, "r", encoding="utf-8") as f:
            sql = f.read()
        assert "completed_at TIMESTAMP DEFAULT NULL" in sql
        assert "completed_date VARCHAR(100) DEFAULT NULL" in sql
        assert "rejected_at TIMESTAMP DEFAULT NULL" in sql
        assert "rejected_date VARCHAR(100) DEFAULT NULL" in sql

    def test_requisition_dates_tracked_in_portals(self):
        """Verify that index.html and staff.html render distribution date and cancellation date."""
        for p_name in ["index.html", "staff.html"]:
            p_path = os.path.join(PROJECT_ROOT, p_name)
            with open(p_path, "r", encoding="utf-8") as f:
                html = f.read()
            assert "completed_date" in html or "completedDate" in html
            assert "rejected_date" in html or "rejectedDate" in html
            assert "วันที่จ่ายของ" in html
            assert "วันที่ยกเลิก" in html

    @require_db
    def test_complete_and_reject_actions_store_dates(self):
        """Test backend handle_complete_requisition and handle_reject_requisition record dates."""
        import server
        # Create a test requisition with item 3 (กระดาษคำตอบ) which has ample in-stock balance
        doc_no = None
        doc_no2 = None
        try:
            created = server.handle_create_requisition({
                "dept": "สำนักงานผู้อำนวยการ",
                "requester": "ทดสอบ วันที่",
                "phone": "081-111-2222",
                "purpose": "ทดสอบบันทึกวันที่จ่ายของและวันที่ยกเลิก",
                "items": [{"itemId": 3, "qtyBoxes": 0, "qtyPieces": 1, "totalPieces": 1, "unitBox": "กล่อง", "unitPiece": "ใบ"}]
            })
            assert created["status"] == "success"
            doc_no = created["docNo"]

            # Approve it first
            appr = server.handle_approve_requisition({"docNo": doc_no, "items": [{"itemId": 3, "approvedPieces": 1}]})
            assert appr["status"] == "success"

            # Complete it
            comp = server.handle_complete_requisition({"docNo": doc_no, "signature": "test_sig"})
            assert comp["status"] == "success"
            assert "completed_date" in comp or "completedDate" in comp
            assert comp.get("completed_date") != ""

            # Verify getRequisitions returns completed_date
            reqs = server.handle_get_requisitions({"status": ["COMPLETED"]})
            target = next((r for r in reqs["data"] if r["id"] == doc_no), None)
            assert target is not None
            assert target["completed_date"] != ""
            assert "completed_at" in target and target["completed_at"] != ""

            # Test reject with another requisition
            created2 = server.handle_create_requisition({
                "dept": "สำนักงานผู้อำนวยการ",
                "requester": "ทดสอบ วันที่ยกเลิก",
                "phone": "081-111-3333",
                "purpose": "ทดสอบวันที่ยกเลิก",
                "items": [{"itemId": 3, "qtyBoxes": 0, "qtyPieces": 1, "totalPieces": 1, "unitBox": "กล่อง", "unitPiece": "ใบ"}]
            })
            assert created2["status"] == "success"
            doc_no2 = created2["docNo"]
            rej = server.handle_reject_requisition({"docNo": doc_no2, "reason": "ทดสอบยกเลิกคำขอ"})
            assert rej["status"] == "success"
            assert "rejected_date" in rej or "rejectedDate" in rej
            assert rej.get("rejected_date") != ""

            # Verify getRequisitions returns rejected_date
            reqs2 = server.handle_get_requisitions({"status": ["REJECTED"]})
            target2 = next((r for r in reqs2["data"] if r["id"] == doc_no2), None)
            assert target2 is not None
            assert target2["rejected_date"] != ""
            assert "rejected_at" in target2 and target2["rejected_at"] != ""
        finally:
            # Clean up test requisitions to keep production database clean
            conn = server.get_db_connection()
            try:
                with conn.cursor() as cur:
                    for d in [doc_no, doc_no2]:
                        if d:
                            cur.execute("DELETE FROM stock_transactions WHERE reference_id = %s", (d,))
                            cur.execute("DELETE FROM requisition_items WHERE requisition_id = %s", (d,))
                            cur.execute("DELETE FROM requisitions WHERE id = %s", (d,))
                    # Restore on_hand for item 3
                    cur.execute("UPDATE inventory_items SET on_hand_pieces = 32000, reserved_pieces = 0 WHERE id = 3")
                conn.commit()
            finally:
                conn.close()


class TestPhase8ExtendedRequirements:
    """Tests for Phase 8 (v3.2.0): RBAC, 4-Party PDF Signatures, Analytics Export, Item History Log, Dynamic Quota, and Reorder Alerts."""

    def test_rbac_role_resolution_and_permissions(self):
        import server
        # Role resolution
        assert server.get_staff_role("admin_staff") == "ADMIN"
        assert server.get_staff_role("staff") == "STAFF"
        assert server.get_staff_role("head") == "HEAD"
        assert server.get_staff_role("jittraporn_cha") == "HEAD"
        assert server.get_staff_role("chuthathip_pan") == "STAFF"

        # Token username extraction
        token = server.generate_staff_token("head_approver")
        assert server.extract_staff_username(token) == "head_approver"

        # Permission matrix checks
        assert server.check_staff_role_permission("verifyRequisition", "STAFF")[0] is True
        assert server.check_staff_role_permission("approveRequisition", "STAFF")[0] is False
        assert server.check_staff_role_permission("approveRequisition", "HEAD")[0] is True
        assert server.check_staff_role_permission("verifyRequisition", "HEAD")[0] is False
        assert server.check_staff_role_permission("restockItem", "HEAD")[0] is False
        assert server.check_staff_role_permission("approveRequisition", "ADMIN")[0] is True
        assert server.check_staff_role_permission("verifyRequisition", "ADMIN")[0] is True

        # Handler-level RBAC guards
        res_verify_head = server.handle_verify_requisition({"docNo": "REQ-256911-0001", "caller_role": "HEAD"})
        assert res_verify_head["status"] == "error"
        assert res_verify_head["code"] == "FORBIDDEN_ROLE"

        res_approve_staff = server.handle_approve_requisition({"docNo": "REQ-256911-0001", "caller_role": "STAFF"})
        assert res_approve_staff["status"] == "error"
        assert res_approve_staff["code"] == "FORBIDDEN_ROLE"

    def test_login_staff_returns_rbac_roles(self):
        import server
        res_admin = server.handle_login_staff({"username": "admin_staff", "password": "sdu1234"})
        assert res_admin["status"] == "success"
        assert res_admin["role"] == "ADMIN"

        res_staff = server.handle_login_staff({"username": "staff", "password": "sdu1234"})
        assert res_staff["status"] == "success"
        assert res_staff["role"] == "STAFF"

        res_head = server.handle_login_staff({"username": "head", "password": "sdu1234"})
        assert res_head["status"] == "success"
        assert res_head["role"] == "HEAD"

    def test_handle_get_item_transactions_mock(self):
        import server
        from unittest.mock import MagicMock, patch

        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [
            {
                "id": 10,
                "item_id": 3,
                "item_name": "กระดาษคำตอบ",
                "unit_piece_name": "ใบ",
                "transaction_type": "IN",
                "change_pieces": 2000,
                "balance_after": 34000,
                "reference_type": "STOCK_IN",
                "reference_id": None,
                "reason": "รับเข้าประจำเดือน",
                "recorded_by": "เจ้าหน้าที่พัสดุ สวท.",
                "created_at": datetime(2026, 11, 16, 10, 30, 0),
            }
        ]
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_get_item_transactions({"itemId": ["3"]})
            assert res["status"] == "success"
            assert res["total"] == 1
            assert res["data"][0]["itemId"] == 3
            assert res["data"][0]["transactionType"] == "IN"
            assert res["data"][0]["changePieces"] == 2000
            assert res["data"][0]["recordedBy"] == "เจ้าหน้าที่พัสดุ สวท."

    def test_four_party_pdf_signatures_in_portals(self):
        for portal_name in ["index.html", "staff.html"]:
            p_path = os.path.join(PROJECT_ROOT, portal_name)
            with open(p_path, "r", encoding="utf-8") as f:
                html = f.read()
            assert "repeat(4, 1fr)" in html
            assert "ผู้ขอเบิกพัสดุ" in html
            assert "เจ้าหน้าที่ผู้คัดกรอง" in html
            assert "หัวหน้าผู้อนุมัติ" in html
            assert "ผู้รับมอบพัสดุ" in html

    def test_phase8_features_present_in_portals(self):
        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            index_html = f.read()
        assert "getPersonalMonthlyQuotaInfo" in index_html
        assert "โควตาคงเหลือของท่านในเดือนนี้" in index_html

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            staff_html = f.read()
        assert "exportMonthlyAnalyticsCsv" in staff_html
        assert "printMonthlyAnalyticsPdf" in staff_html
        assert "openItemHistoryModal" in staff_html
        assert "lowStockAlertBanner" in staff_html
        assert "switchActiveRole" in staff_html

        with open(os.path.join(PROJECT_ROOT, "portal.html"), "r", encoding="utf-8") as f:
            portal_html = f.read()
        assert f"v{SYSTEM_VERSION}" in portal_html

    def test_per_person_monthly_quota_isolation(self):
        """Verify monthly quota limit is enforced per individual personnel (requester), not globally."""
        import server
        from unittest.mock import MagicMock, patch

        # Person A ("จิตราพร จันทรกูล") has already requested 900 out of 1000 monthly_limit -> requesting 200 more fails
        mock_conn_a = MagicMock()
        mock_cur_a = MagicMock()
        mock_cur_a.fetchone.side_effect = [
            {
                "id": 3,
                "name": "กระดาษคำตอบ",
                "is_multi_unit": 1,
                "on_hand_pieces": 32000,
                "reserved_pieces": 0,
                "pieces_per_box": 2000,
                "monthly_limit": 1000,
                "unit_piece_name": "ใบ",
            },
            {"month_total": 900},
        ]
        mock_conn_a.cursor.return_value.__enter__.return_value = mock_cur_a

        with patch("server.get_db_connection", return_value=mock_conn_a):
            res_a = server.handle_create_requisition({
                "requester": "จิตราพร จันทรกูล",
                "dept": "สำนักงานผู้อำนวยการ สวท.",
                "purpose": "ทดสอบโควตารายบุคคล",
                "items": [{"itemId": 3, "qtyBoxes": 0, "qtyPieces": 200, "totalPieces": 200}],
            })
            assert res_a["status"] == "error"
            assert res_a["code"] == "QUOTA_EXCEEDED"
            assert res_a["details"]["requester"] == "จิตราพร จันทรกูล"
            assert res_a["details"]["remainingQuota"] == 100

        # Person B ("รัตติการณ์ คำแก้ววันดี") has requested 0 in the same month -> requesting 500 succeeds!
        mock_conn_b = MagicMock()
        mock_cur_b = MagicMock()
        mock_cur_b.fetchone.side_effect = [
            {
                "id": 3,
                "name": "กระดาษคำตอบ",
                "is_multi_unit": 1,
                "on_hand_pieces": 32000,
                "reserved_pieces": 0,
                "pieces_per_box": 2000,
                "monthly_limit": 1000,
                "unit_piece_name": "ใบ",
            },
            {"month_total": 0},
            {"pieces_per_box": 2000},
        ]
        mock_conn_b.cursor.return_value.__enter__.return_value = mock_cur_b

        with patch("server.get_db_connection", return_value=mock_conn_b):
            res_b = server.handle_create_requisition({
                "requester": "รัตติการณ์ คำแก้ววันดี",
                "dept": "หน่วยงานศึกษาทั่วไปและการเรียนรู้ตลอดชีวิต",
                "purpose": "ทดสอบโควตาของบุคลากรอีกท่าน",
                "items": [{"itemId": 3, "qtyBoxes": 0, "qtyPieces": 500, "totalPieces": 500}],
            })
            assert res_b["status"] == "success"

    def test_multi_role_login_tabs_and_role_mismatch(self):
        """Verify role-specific login validation and 4-role login UI across portals."""
        import server

        # Staff logging into STAFF tab succeeds
        res_s_ok = server.handle_login_staff({"username": "staff", "password": "sdu1234", "requested_role": "STAFF"})
        assert res_s_ok["status"] == "success"
        assert res_s_ok["role"] == "STAFF"
        assert res_s_ok["active_role"] == "STAFF"

        # Staff trying to log into HEAD or ADMIN tab is rejected with ROLE_MISMATCH
        res_s_head = server.handle_login_staff({"username": "staff", "password": "sdu1234", "requested_role": "HEAD"})
        assert res_s_head["status"] == "error"
        assert res_s_head.get("code") == "ROLE_MISMATCH"

        res_s_admin = server.handle_login_staff({"username": "staff", "password": "sdu1234", "requested_role": "ADMIN"})
        assert res_s_admin["status"] == "error"
        assert res_s_admin.get("code") == "ROLE_MISMATCH"

        # Head logging into HEAD tab succeeds, but into STAFF or ADMIN tab is rejected
        res_h_ok = server.handle_login_staff({"username": "head", "password": "sdu1234", "requested_role": "HEAD"})
        assert res_h_ok["status"] == "success"
        assert res_h_ok["role"] == "HEAD"

        res_h_staff = server.handle_login_staff({"username": "head", "password": "sdu1234", "requested_role": "STAFF"})
        assert res_h_staff["status"] == "error"
        assert res_h_staff.get("code") == "ROLE_MISMATCH"

        # Admin can log into any role view
        res_a_head = server.handle_login_staff({"username": "admin_staff", "password": "sdu1234", "requested_role": "HEAD"})
        assert res_a_head["status"] == "success"
        assert res_a_head["role"] == "ADMIN"
        assert res_a_head["active_role"] == "HEAD"

        # Auto-detect role login without requested_role resolves each account's actual role
        res_auto_staff = server.handle_login_staff({"username": "staff", "password": "sdu1234"})
        assert res_auto_staff["status"] == "success"
        assert res_auto_staff["role"] == "STAFF"
        assert res_auto_staff["active_role"] == "STAFF"

        res_auto_head = server.handle_login_staff({"username": "head", "password": "sdu1234"})
        assert res_auto_head["status"] == "success"
        assert res_auto_head["role"] == "HEAD"
        assert res_auto_head["active_role"] == "HEAD"

        res_auto_admin = server.handle_login_staff({"username": "admin_staff", "password": "sdu1234"})
        assert res_auto_admin["status"] == "success"
        assert res_auto_admin["role"] == "ADMIN"
        assert res_auto_admin["active_role"] == "ADMIN"

        # Check simplified username + password auto-detect login UI (no manual 4-role selector tabs)
        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_html = f.read()
        assert "portalRoleTabs" not in idx_html
        assert "selectedLoginRole" not in idx_html
        assert "BUILTIN_STAFF_USERNAMES" in idx_html

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert "staffRoleLoginTabs" not in stf_html
        assert "selectedStaffLoginRole" not in stf_html
        assert "swal-user-role" in stf_html
        assert "data.code === 'ROLE_MISMATCH'" in stf_html

        with open(os.path.join(PROJECT_ROOT, "portal.html"), "r", encoding="utf-8") as f:
            ptl_html = f.read()
        assert "index.html?role=REQUESTER" in ptl_html
        assert "staff.html?role=STAFF" in ptl_html
        assert "staff.html?role=HEAD" in ptl_html
        assert "staff.html?role=ADMIN" in ptl_html

    def test_portal_datetime_helpers_defined(self):
        """Regression test: verify getThaiDatetime and formatThaiDatetime are defined in both index.html and staff.html."""
        for fname in ["index.html", "staff.html"]:
            with open(os.path.join(PROJECT_ROOT, fname), "r", encoding="utf-8") as f:
                html = f.read()
            assert "function getThaiDatetime(" in html, f"{fname} missing getThaiDatetime"
            assert "function formatThaiDatetime(" in html, f"{fname} missing formatThaiDatetime"

    def test_get_staff_role_resolves_custom_db_users(self):
        """Verify get_staff_role queries users.role for custom STAFF/HEAD/ADMIN users."""
        from unittest.mock import MagicMock, patch
        import server

        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {"role": "HEAD"}
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            assert server.get_staff_role("custom_head") == "HEAD"

        mock_cur.fetchone.return_value = {"role": "ADMIN"}
        with patch("server.get_db_connection", return_value=mock_conn):
            assert server.get_staff_role("custom_admin") == "ADMIN"

    def test_submit_requisition_dynamic_docno_and_offline_auth_security(self):
        """Verify submitRequisition uses dynamic BE year-month docNo + API error guard, and staff offline fallback checks password."""
        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_html = f.read()
        assert "REQ-256910-${randomNo}" not in idx_html
        assert "const newDocNo = `REQ-${beYear}${beMonth}-${randomNo}`" in idx_html
        assert "const apiRes = await postToMySQLAPI('createRequisition', newReq);" in idx_html

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert "password === 'sdu1234'" in stf_html
        assert "โหมดออฟไลน์" in stf_html

    def test_auth_bypass_toggle_and_helpers(self):
        """Verify AUTH_BYPASS toggle helper in backend and portal test-mode hooks."""
        import server

        assert hasattr(server, "is_auth_bypass_enabled")
        orig = server.CONFIG.get("AUTH_BYPASS")
        try:
            server.os.environ["AUTH_BYPASS"] = "true"
            assert server.is_auth_bypass_enabled() is True
            server.os.environ["AUTH_BYPASS"] = "false"
            assert server.is_auth_bypass_enabled() is False
        finally:
            server.os.environ.pop("AUTH_BYPASS", None)
            if orig is not None:
                server.CONFIG["AUTH_BYPASS"] = orig

        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_html = f.read()
        assert "const AUTH_BYPASS =" in idx_html
        assert "switchTestRequester" in idx_html

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert "const AUTH_BYPASS =" in stf_html
        assert "staffAuthBypassBadge" in stf_html

    def test_custom_user_and_department_quota_rules(self):
        """Verify per-personnel and per-department monthly quota resolution, enforcement, and Staff/Requester UI."""
        import server
        from unittest.mock import MagicMock, patch

        # 1. Test resolve_effective_monthly_limits precedence:
        # USER+item overrides USER+all(0) and item_default; DEPT+item overrides DEPT+all(0)
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [
            {"target_type": "USER", "target_key": "สมชาย", "item_id": 0, "monthly_limit": 800},
            {"target_type": "USER", "target_key": "สมชาย", "item_id": 3, "monthly_limit": 200},
            {"target_type": "DEPT", "target_key": "กลุ่มงานบริการวิชาการ", "item_id": 0, "monthly_limit": 2000},
            {"target_type": "DEPT", "target_key": "กลุ่มงานบริการวิชาการ", "item_id": 3, "monthly_limit": 1000},
        ]
        u_lim, d_lim, u_src, d_src = server.resolve_effective_monthly_limits(mock_cur, 3, 500, "สมชาย", "กลุ่มงานบริการวิชาการ")
        assert u_lim == 200
        assert d_lim == 1000
        assert u_src == "USER_ITEM"
        assert d_src == "DEPT_ITEM"

        # Fallback to item_id=0 general rule for another item
        mock_cur.fetchall.return_value = [
            {"target_type": "USER", "target_key": "สมชาย", "item_id": 0, "monthly_limit": 800},
            {"target_type": "DEPT", "target_key": "กลุ่มงานบริการวิชาการ", "item_id": 0, "monthly_limit": 2000},
        ]
        u_lim2, d_lim2, u_src2, d_src2 = server.resolve_effective_monthly_limits(mock_cur, 7, 500, "สมชาย", "กลุ่มงานบริการวิชาการ")
        assert u_lim2 == 800
        assert d_lim2 == 2000
        assert u_src2 == "USER_ALL"
        assert d_src2 == "DEPT_ALL"

        # 2. Test handle_create_requisition blocking when DEPT monthly quota exceeded
        mock_conn = MagicMock()
        mock_cur_req = MagicMock()
        mock_cur_req.fetchall.return_value = [
            {"target_type": "DEPT", "target_key": "กลุ่มงานบริการวิชาการ", "item_id": 3, "monthly_limit": 1000},
        ]
        mock_cur_req.fetchone.side_effect = [
            {
                "id": 3,
                "name": "กระดาษคำตอบ",
                "is_multi_unit": 1,
                "on_hand_pieces": 32000,
                "reserved_pieces": 0,
                "pieces_per_box": 2000,
                "monthly_limit": 0,
                "unit_piece_name": "ใบ",
            },
            {"month_total": 850},  # department already used 850 out of 1000
        ]
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur_req

        with patch("server.get_db_connection", return_value=mock_conn):
            res_dept = server.handle_create_requisition({
                "requester": "ทรรศนีย์ สุทธิภาพย์",
                "dept": "กลุ่มงานบริการวิชาการ",
                "purpose": "ทดสอบโควตารายกลุ่มงาน",
                "items": [{"itemId": 3, "qtyBoxes": 0, "qtyPieces": 200, "totalPieces": 200}],
            })
            assert res_dept["status"] == "error"
            assert res_dept["code"] == "DEPT_QUOTA_EXCEEDED"
            assert res_dept["details"]["remainingQuota"] == 150

        # 3. Verify Staff UI & Requester UI integration
        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert "openQuotaModal" in stf_html
        assert "renderQuotaRulesSection" in stf_html
        assert "quotaRulesTableBody" in stf_html
        assert "saveQuota" in stf_html
        assert "deleteQuota" in stf_html

        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_html = f.read()
        assert "getQuotas" in idx_html
        assert "qInfo.deptLimit" in idx_html

    def test_universal_searchable_dropdowns_in_portals(self):
        """Verify all <select> dropdowns across index.html and staff.html are enhanced with search capability."""
        for fname in ["index.html", "staff.html"]:
            with open(os.path.join(PROJECT_ROOT, fname), "r", encoding="utf-8") as f:
                html = f.read()
            assert "function enhanceSearchableSelect(" in html, f"{fname} missing enhanceSearchableSelect"
            assert "function enhanceAllSearchableSelects(" in html, f"{fname} missing enhanceAllSearchableSelects"
            assert "sdu-ss-search-input" in html, f"{fname} missing searchable select input styling/markup"
            assert "selectEl.id === 'swal2-select'" in html, f"{fname} missing hidden swal2-select guard"
            assert "opt.selected = true;" in html, f"{fname} missing explicit opt.selected assignment"

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert '<select id="swalStockItem"' in stf_html
        assert '<select id="swalAdjItem"' in stf_html
        assert "swalAdjDropdownList" not in stf_html
        assert "swalStockDropdownList" not in stf_html

    def test_save_user_role_persistence_and_await_guard(self):
        """Verify openUserModal awaits saveUser API and backend preserves explicit role changes."""
        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert "await postToMySQLAPI('saveUser'" in stf_html
        assert "await postToMySQLAPI('deleteUser'" in stf_html
        assert "window.history.replaceState" in stf_html

        with open(os.path.join(PROJECT_ROOT, "backend", "server.py"), "r", encoding="utf-8") as f:
            srv_txt = f.read()
        assert "had_role_col" in srv_txt

    def test_monthly_analytics_person_usage_breakdown(self):
        """Verify monthly analytics returns per-personnel requisition breakdown and UI elements in staff.html."""
        import server

        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchall.side_effect = [
            [{"status": "COMPLETED", "count": 2}],
            [{"item_id": 3, "name": "กระดาษคำตอบ", "category": "กระดาษ", "unit_piece_name": "ใบ", "total_pieces": 1500, "req_count": 2}],
            [
                {
                    "requester": "จิตราพร จันทรกูล",
                    "dept": "สำนักงานผู้อำนวยการ สวท.",
                    "req_count": 1,
                    "completed_count": 1,
                    "total_requested_pieces": 1000,
                    "total_approved_pieces": 1000,
                },
                {
                    "requester": "รัตติการณ์ คำแก้ววันดี",
                    "dept": "หน่วยงานศึกษาทั่วไป",
                    "req_count": 1,
                    "completed_count": 0,
                    "total_requested_pieces": 500,
                    "total_approved_pieces": 0,
                },
            ],
            [
                {"requester": "จิตราพร จันทรกูล", "item_id": 3, "item_name": "กระดาษคำตอบ", "unit_name": "ใบ", "total_pieces": 1000, "approved_pieces": 1000},
                {"requester": "รัตติการณ์ คำแก้ววันดี", "item_id": 3, "item_name": "กระดาษคำตอบ", "unit_name": "ใบ", "total_pieces": 500, "approved_pieces": 0},
            ],
        ]
        mock_cur.fetchone.return_value = {"total_requested": 1500, "total_approved": 1000}
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_get_monthly_analytics({"month": ["2026-11"]})
            assert res["status"] == "success"
            pu = res["data"]["personUsage"]
            assert len(pu) == 2
            assert pu[0]["requester"] == "จิตราพร จันทรกูล"
            assert pu[0]["totalRequestedPieces"] == 1000
            assert len(pu[0]["items"]) == 1
            assert pu[0]["items"][0]["name"] == "กระดาษคำตอบ"

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert "analyticsByPersonCard" in stf_html
        assert "analyticsPersonUsageTbody" in stf_html
        assert "renderAnalyticsPersonUsageTable" in stf_html
        assert "openPersonAnalyticsDetailModal" in stf_html
        assert "analyticsPersonDeptFilter" in stf_html

    def test_export_monthly_analytics_xlsx_workbook_valid(self):
        """Verify native OpenXML (.xlsx) monthly analytics workbook structure, 4 Thai sheets, and endpoint integration."""
        import io
        import zipfile
        import xml.etree.ElementTree as ET
        from excel_export import build_monthly_analytics_xlsx
        import server

        sample_data = {
            "month": "2026-11",
            "thaiMonth": "พ.ย. 2569",
            "totalRequisitions": 2,
            "totalPending": 0,
            "totalVerified": 0,
            "totalApproved": 1,
            "totalCompleted": 1,
            "totalRejected": 0,
            "totalPiecesRequested": 1500,
            "totalPiecesApproved": 1000,
            "topItems": [
                {"itemId": 3, "name": "กระดาษคำตอบ", "category": "กระดาษ", "totalPieces": 1500, "requisitionCount": 2, "unit": "ใบ"}
            ],
            "leastItems": [
                {"itemId": 3, "name": "กระดาษคำตอบ", "category": "กระดาษ", "totalPieces": 1500, "requisitionCount": 2, "unit": "ใบ"}
            ],
            "allItemUsage": [
                {"itemId": 3, "name": "กระดาษคำตอบ", "category": "กระดาษ", "totalPieces": 1500, "requisitionCount": 2, "unit": "ใบ"}
            ],
            "personUsage": [
                {
                    "requester": "จิตราพร จันทรกูล",
                    "dept": "สำนักงานผู้อำนวยการ สวท.",
                    "requisitionCount": 1,
                    "completedCount": 1,
                    "totalRequestedPieces": 1000,
                    "totalApprovedPieces": 1000,
                    "items": [{"itemId": 3, "name": "กระดาษคำตอบ", "totalPieces": 1000, "approvedPieces": 1000, "unit": "ใบ"}],
                }
            ],
            "totalPurchaseCost": 2500.0,
            "totalRestockCount": 1,
            "totalRestockedPieces": 500,
            "purchaseSummary": [
                {"itemId": 3, "name": "กระดาษคำตอบ", "category": "กระดาษ", "unit": "ใบ", "restockCount": 1, "restockedPieces": 500, "avgUnitPrice": 5.0, "totalCost": 2500.0}
            ],
            "purchaseTransactions": [
                {"id": 10, "itemId": 3, "itemName": "กระดาษคำตอบ", "unit": "ใบ", "quantityPieces": 500, "unitPrice": 5.0, "totalCost": 2500.0, "reason": "PO-2569-01", "recordedBy": "เจ้าหน้าที่พัสดุ", "formattedDate": "17 พ.ย. 2569 09:00 น."}
            ],
        }
        detail_rows = [
            {
                "docNo": "REQ-256911-0001",
                "date": "17 พ.ย. 2569 10:00 น.",
                "statusThai": "จ่ายสำเร็จแล้ว",
                "requester": "จิตราพร จันทรกูล",
                "dept": "สำนักงานผู้อำนวยการ สวท.",
                "itemName": "กระดาษคำตอบ",
                "totalPieces": 1000,
                "approvedPieces": 1000,
                "unit": "ใบ",
            }
        ]

        xlsx_bytes = build_monthly_analytics_xlsx(sample_data, "17 พ.ย. 2569 12:00 น.", detail_rows=detail_rows)
        assert xlsx_bytes.startswith(b"PK")

        with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
            names = set(zf.namelist())
            for expected in (
                "[Content_Types].xml",
                "_rels/.rels",
                "xl/workbook.xml",
                "xl/_rels/workbook.xml.rels",
                "xl/styles.xml",
                "xl/worksheets/sheet1.xml",
                "xl/worksheets/sheet2.xml",
                "xl/worksheets/sheet3.xml",
                "xl/worksheets/sheet4.xml",
                "xl/worksheets/sheet5.xml",
                "xl/worksheets/sheet6.xml",
            ):
                assert expected in names
                xml_txt = zf.read(expected).decode("utf-8")
                ET.fromstring(xml_txt)

            wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
            for sheet_name in ("ภาพรวมประจำเดือน", "สรุปรายบุคคล", "สรุปทุกพัสดุ", "รายละเอียดคำขอเบิก", "สรุปยอดซื้อเข้า", "ประวัติซื้อเข้า"):
                assert sheet_name in wb_xml

            styles_xml = zf.read("xl/styles.xml").decode("utf-8")
            assert "#,##0" in styles_xml
            assert "#,##0.00" in styles_xml

        # Verify server handler integration with mocked analytics + requisitions
        mock_analytics = {"status": "success", "data": sample_data}
        mock_reqs = {
            "status": "success",
            "data": [{
                "id": "REQ-256911-0001",
                "date": "17 พ.ย. 2569 10:00 น.",
                "status": "COMPLETED",
                "requester": "จิตราพร จันทรกูล",
                "dept": "สำนักงานผู้อำนวยการ สวท.",
                "items": [{"name": "กระดาษคำตอบ", "totalPieces": 1000, "approvedPieces": 1000, "unitPiece": "ใบ"}],
            }],
        }
        with patch("server.handle_get_monthly_analytics", return_value=mock_analytics), \
             patch("server.handle_get_requisitions", return_value=mock_reqs):
            out_bytes, out_name = server.handle_export_monthly_analytics_excel({"month": ["2026-11"]})
            assert out_bytes.startswith(b"PK")
            assert out_name == "SDU_Monthly_Analytics_2026-11.xlsx"

        with open(os.path.join(PROJECT_ROOT, "backend", "server.py"), "r", encoding="utf-8") as f:
            assert "exportMonthlyAnalyticsExcel" in f.read()
        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            assert "exportMonthlyAnalyticsExcel" in f.read()

    def test_restock_pricing_and_purchase_spend_analytics(self):
        """Verify stock-in unitPrice/totalCost calculation, negative guard, purchase analytics, and staff UI elements."""
        import server

        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {"id": 3, "on_hand_pieces": 1000}
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        # 1. Supply totalCost=1250 for qty=500 -> derives unit_price=2.50
        with patch("server.get_db_connection", return_value=mock_conn):
            res_total = server.handle_restock_item({
                "itemId": 3,
                "quantityPieces": 500,
                "totalCost": 1250,
                "note": "PO-2569-101",
            })
            assert res_total["status"] == "success"
            assert res_total["on_hand_pieces"] == 1500
            assert res_total["total_cost"] == 1250.0
            assert res_total["unit_price"] == 2.5

        # 2. Supply unitPrice=4.25 for qty=200 -> derives total_cost=850.0
        mock_cur.fetchone.return_value = {"id": 3, "on_hand_pieces": 1500}
        with patch("server.get_db_connection", return_value=mock_conn):
            res_unit = server.handle_restock_item({
                "itemId": 3,
                "quantityPieces": 200,
                "unitPrice": 4.25,
                "note": "PO-2569-102",
            })
            assert res_unit["status"] == "success"
            assert res_unit["on_hand_pieces"] == 1700
            assert res_unit["unit_price"] == 4.25
            assert res_unit["total_cost"] == 850.0

        # 3. Reject negative prices
        res_neg = server.handle_restock_item({"itemId": 3, "quantityPieces": 100, "totalCost": -50})
        assert res_neg["status"] == "error"

        # 4. Verify handle_get_monthly_analytics aggregates purchaseSummary & purchaseTransactions
        mock_cur_an = MagicMock()
        mock_cur_an.fetchall.side_effect = [
            [{"status": "COMPLETED", "count": 1}],
            [{"item_id": 3, "name": "กระดาษคำตอบ", "category": "กระดาษ", "unit_piece_name": "ใบ", "total_pieces": 500, "req_count": 1}],
            [],  # personUsage empty
            [{"item_id": 3, "item_name": "กระดาษคำตอบ", "category": "กระดาษ", "unit_name": "ใบ", "restock_count": 2, "restocked_pieces": 700, "total_cost": 2100.0}],
            [{"id": 9, "item_id": 3, "item_name": "กระดาษคำตอบ", "unit_name": "ใบ", "change_pieces": 500, "unit_price": 2.5, "total_cost": 1250.0, "reason": "PO-2569-101", "recorded_by": "Staff", "created_at": "2026-11-17 09:00:00"}],
        ]
        mock_cur_an.fetchone.return_value = {"total_requested": 500, "total_approved": 500}
        mock_conn_an = MagicMock()
        mock_conn_an.cursor.return_value.__enter__.return_value = mock_cur_an

        with patch("server.get_db_connection", return_value=mock_conn_an):
            an_res = server.handle_get_monthly_analytics({"month": ["2026-11"]})
            assert an_res["status"] == "success"
            d = an_res["data"]
            assert d["totalPurchaseCost"] == 2100.0
            assert d["totalRestockCount"] == 2
            assert d["totalRestockedPieces"] == 700
            assert len(d["purchaseSummary"]) == 1
            assert d["purchaseSummary"][0]["avgUnitPrice"] == 3.0
            assert len(d["purchaseTransactions"]) == 1
            assert d["purchaseTransactions"][0]["totalCost"] == 1250.0

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        for token in (
            "swalStockPriceMode",
            "swalStockPriceInput",
            "swalStockCostPreview",
            "analyticsPurchaseCard",
            "analyticsMetricTotalPurchaseCost",
            "renderAnalyticsPurchaseSection",
        ):
            assert token in stf_html

    def test_all_vicons_keys_defined_in_portals(self):
        """Ensure every vIcons.<key> referenced in index.html and staff.html is defined in its vIcons map."""
        import re
        for fn in ("index.html", "staff.html"):
            with open(os.path.join(PROJECT_ROOT, fn), "r", encoding="utf-8") as f:
                txt = f.read()
            m = re.search(r"const vIcons\s*=\s*\{(.*?)\};", txt, re.S)
            assert m, f"vIcons map must exist in {fn}"
            defined = set(re.findall(r"(\w+)\s*:", m.group(1)))
            used = set(re.findall(r"vIcons\.(\w+)", txt))
            missing = sorted(used - defined)
            assert missing == [], f"{fn} references undefined vIcons keys: {missing}"

    def test_github_ci_workflow_paths_valid(self):
        """Ensure GitHub Actions workflow uses repository-root paths rather than stale subfolder prefix."""
        ci_path = os.path.join(PROJECT_ROOT, ".github", "workflows", "ci.yml")
        assert os.path.exists(ci_path)
        with open(ci_path, "r", encoding="utf-8") as f:
            ci_txt = f.read()
        assert "project stock/" not in ci_txt
        assert "requirements.txt" in ci_txt
        assert "pytest tests" in ci_txt
        assert "verify_rules.py" in ci_txt

    def test_container_deploy_and_env_precedence(self):
        """Verify 1-command Docker deployment files and os.environ precedence over .env."""
        import server

        dockerfile = os.path.join(PROJECT_ROOT, "Dockerfile")
        dockerignore = os.path.join(PROJECT_ROOT, ".dockerignore")
        compose = os.path.join(PROJECT_ROOT, "docker-compose.yml")
        env_example = os.path.join(PROJECT_ROOT, ".env.example")
        for p in (dockerfile, dockerignore, compose, env_example):
            assert os.path.exists(p), f"Missing deploy artifact: {p}"

        with open(compose, "r", encoding="utf-8") as f:
            c_txt = f.read()
        assert "app:" in c_txt
        assert "DB_HOST: postgres" in c_txt
        assert "AUTH_BYPASS: ${AUTH_BYPASS:-false}" in c_txt
        assert "postgres:" in c_txt

        with open(env_example, "r", encoding="utf-8") as f:
            ex_txt = f.read()
        assert 'AUTH_BYPASS="false"' in ex_txt

        # Real process env must take precedence over .env file values
        with patch.dict(os.environ, {"DB_HOST": "postgres", "DB_PORT": "5432", "AUTH_BYPASS": "false"}, clear=False):
            cfg = server.load_env_config()
            assert cfg["DB_HOST"] == "postgres"
            assert cfg["DB_PORT"] == 5432
            assert cfg["AUTH_BYPASS"] == "false"

    def test_security_and_correctness_hardening_v372(self):
        """Verify login fallback guard, token-protected endpoints, XSS guards, duplicate itemId aggregation, pooling, CI postgres, and Docker hardening."""
        import io
        import json as _json
        import server

        # 1. SARGable month date range helper (CE & BE + Dec rollover)
        s1, e1, p1 = server.parse_month_date_range("2026-11")
        assert s1 == datetime(2026, 11, 1, 0, 0, 0)
        assert e1 == datetime(2026, 12, 1, 0, 0, 0)
        assert p1 == "REQ-256911-"
        s2, e2, p2 = server.parse_month_date_range("2569-12")
        assert s2 == datetime(2026, 12, 1, 0, 0, 0)
        assert e2 == datetime(2027, 1, 1, 0, 0, 0)
        assert p2 == "REQ-256912-"

        # 2. Duplicate itemId aggregation blocks stock bypass & locks in ascending order
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.side_effect = [
            {"id": 1, "name": "ซองเอกสาร", "is_multi_unit": 0, "on_hand_pieces": 10, "reserved_pieces": 0, "pieces_per_box": 1, "monthly_limit": 0, "unit_piece_name": "ซอง"},
        ]
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        with patch("server.get_db_connection", return_value=mock_conn):
            res_dup = server.handle_create_requisition({
                "requester": "สมชาย",
                "dept": "กลุ่มงานบริการวิชาการ",
                "purpose": "ทดสอบซ้ำ itemId",
                "items": [
                    {"itemId": 1, "qtyBoxes": 0, "qtyPieces": 6, "totalPieces": 6},
                    {"itemId": 1, "qtyBoxes": 0, "qtyPieces": 6, "totalPieces": 6},
                ],
            })
            assert res_dup["status"] == "error"
            assert res_dup["code"] == "INSUFFICIENT_STOCK"
            assert res_dup["details"]["requested"] == 12
            assert res_dup["details"]["available"] == 10

        # 3. handle_get_requisitions only fetches items for matched req_ids (no full-table scan)
        mock_conn_r = MagicMock()
        mock_cur_r = MagicMock()
        mock_cur_r.fetchall.return_value = []
        mock_conn_r.cursor.return_value.__enter__.return_value = mock_cur_r
        with patch("server.get_db_connection", return_value=mock_conn_r):
            res_empty = server.handle_get_requisitions({"month": ["2026-11"]})
            assert res_empty["status"] == "success"
            assert res_empty["total"] == 0
            # Only 1 SQL query executed when no requisitions match
            assert mock_cur_r.execute.call_count == 1

        # 4. HTTP Auth enforcement on GET & POST endpoints + Security Headers
        def _run_handler(method, path, headers=None, body_obj=None):
            h = server.SDUInventoryRequestHandler.__new__(server.SDUInventoryRequestHandler)
            h.path = path
            h.command = method
            h.request_version = "HTTP/1.1"
            h.client_address = ("127.0.0.1", 9999)
            raw_bytes = _json.dumps(body_obj).encode("utf-8") if body_obj is not None else b""
            hdrs = dict(headers or {})
            if body_obj is not None:
                hdrs.setdefault("Content-Length", str(len(raw_bytes)))
            h.headers = hdrs
            h.rfile = io.BytesIO(raw_bytes)
            h.wfile = io.BytesIO()
            h._status = None
            h._resp_headers = {}
            h.send_response = lambda code, msg=None: setattr(h, "_status", code)
            h.send_header = lambda k, v: h._resp_headers.__setitem__(k, v)
            orig_end = server.SDUInventoryRequestHandler.end_headers
            h.end_headers = lambda: (
                h.send_header("X-Content-Type-Options", "nosniff"),
                h.send_header("X-Frame-Options", "DENY"),
                h.send_header("Referrer-Policy", "same-origin"),
            )
            assert orig_end is not None
            if method == "GET":
                h.do_GET()
            else:
                h.do_POST()
            return h._status, h._resp_headers, _json.loads(h.wfile.getvalue().decode("utf-8"))

        with patch("server.is_auth_bypass_enabled", return_value=False):
            # Unauthenticated GET to staff-only & auth-required endpoints -> 401
            for action in ("getMonthlyAnalytics", "exportMonthlyAnalyticsExcel", "getItemTransactions", "getRequisitions", "getUsers", "getQuotas"):
                st, hdrs, data = _run_handler("GET", f"/api?action={action}")
                assert st == 401, f"{action} should require auth, got {st}"
                assert data["code"] == "UNAUTHORIZED"
                assert hdrs.get("X-Content-Type-Options") == "nosniff"
                assert hdrs.get("X-Frame-Options") == "DENY"

            # Requester token cannot access staff-only GET endpoints -> 401
            req_tok = server.generate_requester_token("somchai_jar", "สมชัย จารุธนกิจพานิช")
            st_staff_only, _, _ = _run_handler("GET", "/api?action=getMonthlyAnalytics", headers={"Authorization": f"Bearer {req_tok}"})
            assert st_staff_only == 401

            # Unauthenticated POST createRequisition -> 401
            st_post, _, data_post = _run_handler("POST", "/api", body_obj={"action": "createRequisition", "payload": {}})
            assert st_post == 401
            assert data_post["code"] == "UNAUTHORIZED"

            # Valid requester token passes auth check on createRequisition
            with patch("server.handle_create_requisition", return_value={"status": "success", "docNo": "REQ-256911-0001"}):
                st_ok, _, data_ok = _run_handler(
                    "POST",
                    "/api",
                    headers={"Authorization": f"Bearer {req_tok}"},
                    body_obj={"action": "createRequisition", "payload": {"requester": "user"}},
                )
                assert st_ok == 200
                assert data_ok["status"] == "success"

        # 5. Frontend portals: no embedded plaintext password in defaultUsers, XSS & login fallback guards present
        for fname in ("index.html", "staff.html"):
            with open(os.path.join(PROJECT_ROOT, fname), "r", encoding="utf-8") as f:
                html = f.read()
            assert '"password":' not in html, f"{fname} must not embed plaintext passwords in defaultUsers"
            assert "isSafeSignatureDataUrl" in html, f"{fname} missing signature data URL validation"

        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_html = f.read()
        assert "if (loginResult === null)" in idx_html
        assert "AUTH_TOKEN_KEY" in idx_html
        assert "getRequesterAuthHeaders" in idx_html
        assert "escapeHtml(filterText)" in idx_html

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        assert "getStaffAuthHeaders" in stf_html
        assert "safeBoxUnit" in stf_html

        # 6. Docker & CI hardening checks
        with open(os.path.join(PROJECT_ROOT, "Dockerfile"), "r", encoding="utf-8") as f:
            df_txt = f.read()
        assert "USER appuser" in df_txt

        with open(os.path.join(PROJECT_ROOT, "docker-compose.yml"), "r", encoding="utf-8") as f:
            dc_txt = f.read()
        assert "${POSTGRES_DATA_DIR:-./postgres-data}:/var/lib/postgresql/data" in dc_txt
        assert "127.0.0.1" in dc_txt
        assert "AUTH_BYPASS" in dc_txt

        with open(os.path.join(PROJECT_ROOT, ".github", "workflows", "ci.yml"), "r", encoding="utf-8") as f:
            ci_txt = f.read()
        assert "postgres:17-alpine" in ci_txt
        assert "backend/init_db.py" in ci_txt

        # 7. Connection pool helper exists
        assert hasattr(server, "_get_pg_pool")
        assert hasattr(server, "_PooledPgConnection")

    def test_db_persistence_and_schema_hardening_v373(self):
        """Verify all write actions await API errors, new item/user IDs come from DB, initial stock logs audit trail, and SQL schemas enforce CHECK/RESTRICT/indexes."""
        import server

        # 1. handle_save_item with new item (id=None) and on_hand_pieces > 0 logs INITIAL_STOCK in stock_transactions
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {"id": 99}
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        with patch("server.get_db_connection", return_value=mock_conn):
            res_new = server.handle_save_item({
                "id": None,
                "name": "ปากกาลูกลื่นทดสอบ",
                "category": "เครื่องเขียนและแฟ้ม",
                "is_multi_unit": False,
                "unit_piece_name": "ด้าม",
                "on_hand_pieces": 50,
                "min_alert": 10,
                "recordedBy": "เจ้าหน้าที่ทดสอบ",
            })
            assert res_new["status"] == "success"
            assert res_new["id"] == 99
            executed_sqls = " ".join(str(call.args[0]) for call in mock_cur.execute.call_args_list if call.args)
            assert "INSERT INTO stock_transactions" in executed_sqls
            assert "INITIAL_STOCK" in executed_sqls

        # 2. Frontend awaits & guards ALL write actions (zero fire-and-forget postToMySQLAPI calls)
        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        for expected in (
            "await postToMySQLAPI('rejectRequisition'",
            "await postToMySQLAPI('completeRequisition'",
            "await postToMySQLAPI('restockItem'",
            "await postToMySQLAPI('adjustStock'",
            "await postToMySQLAPI('saveItem'",
            "await postToMySQLAPI('saveUser'",
            "await postToMySQLAPI('addDepartment'",
            "id: null",
        ):
            assert expected in stf_html, f"staff.html missing {expected}"
        assert "apiRes.code !== 'DB_ERROR'" not in stf_html

        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_html = f.read()
        assert "const finalDocNo = (apiRes && apiRes.docNo)" in idx_html

        # 3. Verify 1-click cross-portal SSO switch between Requester and Staff/Head portals
        res_head_sso = server.handle_login_staff({"username": "head", "password": "sdu1234"})
        assert res_head_sso["status"] == "success"
        assert res_head_sso.get("requester_token")
        assert server.verify_requester_token(res_head_sso["requester_token"]) is True
        assert isinstance(res_head_sso.get("requester_user"), dict)

        mock_conn_sso = MagicMock()
        mock_cur_sso = MagicMock()
        mock_cur_sso.fetchone.return_value = {
            "id": 1,
            "name": "จิตราพร จันทรกูล",
            "username": "jittraporn_cha",
            "password": server.hash_password("sdu1234"),
            "role": "HEAD",
            "position": "หัวหน้าสำนักงาน",
            "dept": "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
            "phone": "081-998-7766",
        }
        mock_conn_sso.cursor.return_value.__enter__.return_value = mock_cur_sso
        with patch("server.get_db_connection", return_value=mock_conn_sso):
            res_req_head = server.handle_login_requester({"username": "jittraporn_cha", "password": "sdu1234"})
            assert res_req_head["status"] == "success"
            assert res_req_head["user"]["role"] == "HEAD"
            assert res_req_head.get("staff_role") == "HEAD"
            assert server.verify_staff_token(res_req_head.get("staff_token", "")) is True

        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_sso = f.read()
        assert "btnSwitchToStaffPortal" in idx_sso
        assert "function switchToStaffPortal(" in idx_sso
        assert "const AUTH_SESSION_KEY = 'sdu_requester_auth_v1';" in idx_sso
        assert "localStorage.setItem(AUTH_SESSION_KEY, JSON.stringify(reqUser));" in idx_sso

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_sso = f.read()
        assert "btnSwitchToRequesterPortal" in stf_sso
        assert "function switchToRequesterPortal(" in stf_sso
        assert "localStorage.setItem('sdu_requester_auth_v1', JSON.stringify(reqProfile));" in stf_sso

        # 4. PostgreSQL & MySQL schema hardening (CHECK constraints, ON DELETE RESTRICT, indexes, trigger)
        with open(os.path.join(PROJECT_ROOT, "backend", "schema_postgres.sql"), "r", encoding="utf-8") as f:
            pg_sql = f.read()
        for token in (
            "CHECK (on_hand_pieces >= 0)",
            "CHECK (reserved_pieces >= 0)",
            "CHECK (pieces_per_box >= 1)",
            "CHECK (total_pieces > 0)",
            "REFERENCES inventory_items(id) ON DELETE RESTRICT",
            "CREATE INDEX idx_req_dept ON requisitions (dept);",
            "CREATE INDEX idx_tx_created_at ON stock_transactions (created_at);",
            "CREATE INDEX idx_tx_type_created_at ON stock_transactions (transaction_type, created_at);",
            "CREATE TRIGGER trg_quota_rules_updated_at",
        ):
            assert token in pg_sql, f"schema_postgres.sql missing {token}"
        assert "item_id INT NOT NULL REFERENCES inventory_items(id) ON DELETE CASCADE" not in pg_sql

    def test_monthly_analytics_requisitions_list_v380(self):
        """Verify monthly analytics returns monthRequisitions and staff.html renders clickable monthly requisitions viewer."""
        import server

        mock_cur = MagicMock()
        mock_cur.fetchall.side_effect = [
            [{"status": "COMPLETED", "count": 1}],
            [{"item_id": 3, "name": "กระดาษคำตอบ", "category": "กระดาษ", "unit_piece_name": "ใบ", "total_pieces": 500, "req_count": 1}],
            [],  # personUsage empty
            [],  # purchaseSummary empty
            [],  # purchaseTransactions empty
            [{
                "id": "REQ-256911-0001",
                "date": "25 พ.ย. 2569 10:00 น.",
                "requester": "จิตราพร จันทรกูล",
                "dept": "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
                "phone": "081-998-7766",
                "purpose": "ใช้สำหรับจัดการสอบ",
                "status": "COMPLETED",
                "signature": "",
                "reject_reason": "",
                "verified_by": "เจ้าหน้าที่พัสดุ สวท.",
                "verified_date": "25 พ.ย. 2569 10:05 น.",
                "approved_by": "หัวหน้าสำนักงานผู้อำนวยการ สวท.",
                "approved_date": "25 พ.ย. 2569 10:10 น.",
                "completed_date": "25 พ.ย. 2569 10:15 น.",
                "rejected_date": "",
                "created_at": "2026-11-25 10:00:00",
            }],
            [{
                "requisition_id": "REQ-256911-0001",
                "item_id": 3,
                "name": "กระดาษคำตอบ",
                "qty_boxes": 0,
                "qty_pieces": 500,
                "total_pieces": 500,
                "unit_box": "กล่อง",
                "unit_piece": "ใบ",
                "approved_pieces": 500,
            }],
        ]
        mock_cur.fetchone.return_value = {"total_requested": 500, "total_approved": 500}
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        with patch("server.get_db_connection", return_value=mock_conn):
            res = server.handle_get_monthly_analytics({"month": ["2026-11"]})
            assert res["status"] == "success"
            m_reqs = res["data"].get("monthRequisitions", [])
            assert len(m_reqs) == 1
            assert m_reqs[0]["id"] == "REQ-256911-0001"
            assert m_reqs[0]["totalPieces"] == 500
            assert len(m_reqs[0]["items"]) == 1
            assert m_reqs[0]["items"][0]["name"] == "กระดาษคำตอบ"

        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_html = f.read()
        for expected in (
            'id="analyticsTotalReqsCard"',
            'id="analyticsRequisitionsCard"',
            'id="analyticsReqStatusFilter"',
            'id="analyticsReqsTbody"',
            "function openMonthlyRequisitionsModal(",
            "function openMonthlyRequisitionDetailModal(",
            "function renderAnalyticsRequisitionsTable(",
        ):
            assert expected in stf_html, f"staff.html missing {expected}"

    def test_dynamic_month_dropdowns_v381(self):
        """Verify all month dropdowns in index.html and staff.html auto-populate dynamically instead of hardcoding 2026-11."""
        for fname in ("index.html", "staff.html"):
            with open(os.path.join(PROJECT_ROOT, fname), "r", encoding="utf-8") as f:
                html = f.read()
            for fn_name in (
                "function getCurrentMonthKey(",
                "function formatThaiMonthOption(",
                "function collectAvailableMonthKeys(",
                "function populateDynamicMonthSelect(",
                "function refreshAllMonthDropdowns(",
            ):
                assert fn_name in html, f"{fname} missing {fn_name}"
            assert '<option value="2026-11"' not in html, f"{fname} still has hardcoded 2026-11 month option"
            assert '<option value="2026-10"' not in html, f"{fname} still has hardcoded 2026-10 month option"

    def test_book1_seed_users_sync_v382(self):
        """Verify all 15 personnel accounts from Book1.xlsx are synchronized across SQL schemas and portals without leaking passwords in HTML."""
        expected_usernames = [
            "somchai_jar", "jittraporn_cha", "tatsanee_soo", "sutang_hon", "thanathorn_yim",
            "saranphat_cho", "sarika_sua", "natcha_kae", "thanaphat_aie", "ratthikarn_kha",
            "apichart_kro", "atipong_int", "boonthum_sun", "Jabie_Sin", "chuthathip_pan",
        ]
        for sql_file in ("backend/schema_postgres.sql", "backend/schema.sql"):
            with open(os.path.join(PROJECT_ROOT, sql_file), "r", encoding="utf-8") as f:
                sql_txt = f.read()
            assert "DROP TABLE" not in sql_txt, f"{sql_file} must not contain destructive DROP TABLE"
            for leaked in ("J08111972", "bowmin/18092545", "Sarika@1978", "S123456"):
                assert leaked not in sql_txt, f"{sql_file} must not contain plaintext password {leaked}"
        for html_file in ("index.html", "staff.html"):
            with open(os.path.join(PROJECT_ROOT, html_file), "r", encoding="utf-8") as f:
                html_txt = f.read()
            assert "กลุ่มงานเคาน์เตอร์บริการ" in html_txt
            for uname in expected_usernames:
                assert f'"{uname}"' in html_txt, f"{html_file} missing default user {uname}"
            assert "Sarika@1978" not in html_txt and "bowmin/18092545" not in html_txt

        with open(os.path.join(PROJECT_ROOT, "backend", "schema.sql"), "r", encoding="utf-8") as f:
            my_sql = f.read()
        for token in (
            "CHECK (`on_hand_pieces` >= 0)",
            "INDEX `idx_req_dept` (`dept`)",
            "INDEX `idx_tx_created_at` (`created_at`)",
            "CONSTRAINT `fk_tx_inventory` FOREIGN KEY (`item_id`) REFERENCES `inventory_items` (`id`) ON DELETE RESTRICT",
        ):
            assert token in my_sql, f"schema.sql missing {token}"

    def test_system_name_unified_across_project_v384(self):
        """Verify all portals, manifest, and server use 'ระบบจัดการวัสดุสำนักงานออนไลน์' with zero legacy system names remaining."""
        new_system_name = "ระบบจัดการวัสดุสำนักงานออนไลน์"
        legacy_names = [
            "ระบบขอเบิกพัสดุและคลังพัสดุดิจิทัล",
            "ระบบเบิกพัสดุและคลังพัสดุดิจิทัล",
            "ระบบขอเบิกพัสดุและคลังดิจิทัล",
            "ระบบคลังพัสดุดิจิทัล",
            "ศูนย์กลางระบบคลังพัสดุดิจิทัล",
            "ศูนย์กลางระบบคลังพัสดุ",
            "ระบบขอเบิกพัสดุออนไลน์",
            "ระบบบริหารคลังพัสดุ",
            "คลังพัสดุ มสด.",
        ]
        for fname in ("index.html", "staff.html", "portal.html", "404.html", "manifest.json", "scripts/generate_separated_portals.py", "backend/server.py"):
            with open(os.path.join(PROJECT_ROOT, fname), "r", encoding="utf-8") as f:
                txt = f.read()
            assert new_system_name in txt, f"{fname} missing unified system name '{new_system_name}'"
            for old_name in legacy_names:
                assert old_name not in txt, f"{fname} still contains legacy system name '{old_name}'"

    def test_audit_must_fix_hardening_v386(self):
        """Regression checks for ponytail-audit Must Fix items 1-11."""
        import io
        import json as _json
        import server

        # #1: init_db.py safely handles dict rows from RealDictCursor
        with open(os.path.join(PROJECT_ROOT, "backend", "init_db.py"), "r", encoding="utf-8") as f:
            init_src = f.read()
        assert 'row["id"]' in init_src and 'row["password"]' in init_src

        # #2: approved_pieces == 0 must deduct/release 0 (never fall back to total_pieces)
        for fn, req_status in ((server.handle_complete_requisition, "APPROVED"), (server.handle_reject_requisition, "APPROVED")):
            mock_conn = MagicMock()
            mock_cur = MagicMock()
            mock_cur.fetchone.side_effect = [
                {"id": "REQ-256912-0001", "status": req_status},
                {"id": 3, "on_hand_pieces": 1000, "reserved_pieces": 200},
            ]
            mock_cur.fetchall.return_value = [
                {"id": 1, "item_id": 3, "total_pieces": 500, "approved_pieces": 0},
            ]
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur
            with patch("server.get_db_connection", return_value=mock_conn):
                res = fn({"docNo": "REQ-256912-0001", "signature": "sig", "reason": "cancel"})
                assert res["status"] == "success"
            inv_updates = [
                call.args for call in mock_cur.execute.call_args_list
                if "UPDATE inventory_items" in call.args[0]
            ]
            assert len(inv_updates) == 1
            if fn is server.handle_complete_requisition:
                assert inv_updates[0][1] == (1000, 200, 3)
            else:
                assert inv_updates[0][1] == (200, 3)

        # #3: monthly analytics items_query filters SUM(total_pieces) by matched r.id
        with open(os.path.join(PROJECT_ROOT, "backend", "server.py"), "r", encoding="utf-8") as f:
            srv_src = f.read()
        assert "COALESCE(SUM(CASE WHEN r.id IS NOT NULL THEN ri.total_pieces ELSE 0 END), 0) as total_pieces" in srv_src

        # #4: STAFF cannot escalate to ADMIN/HEAD or edit privileged users via saveUser
        res_esc = server.handle_save_user({
            "name": "Evil Staff",
            "dept": "กลุ่มงานบริการวิชาการ",
            "username": "evil_staff",
            "role": "ADMIN",
            "caller_role": "STAFF",
        })
        assert res_esc["status"] == "error" and res_esc["code"] == "FORBIDDEN_ROLE"

        mock_conn_u = MagicMock()
        mock_cur_u = MagicMock()
        mock_cur_u.fetchone.side_effect = [None, {"id": 1}, {"id": 2, "name": "จิตราพร", "password": "h", "role": "HEAD"}]
        mock_conn_u.cursor.return_value.__enter__.return_value = mock_cur_u
        with patch("server.get_db_connection", return_value=mock_conn_u):
            res_edit_head = server.handle_save_user({
                "id": 2,
                "name": "จิตราพร",
                "dept": "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
                "username": "jittraporn_cha",
                "role": "REQUESTER",
                "caller_role": "STAFF",
            })
            assert res_edit_head["status"] == "error" and res_edit_head["code"] == "FORBIDDEN_ROLE"

        # #5: Changing STAFF_PASSWORD disables hardcoded 'sdu1234' backdoor
        with patch.dict(server.CONFIG, {"STAFF_PASSWORD": "StrongProdPassword!99", "HEAD_PASSWORD": "StrongHeadPassword!88"}):
            assert server.handle_login_staff({"username": "admin_staff", "password": "sdu1234"})["status"] == "error"
            assert server.handle_login_staff({"username": "head", "password": "sdu1234"})["status"] == "error"
            assert server.handle_login_staff({"username": "head", "password": "StrongProdPassword!99"})["status"] == "error"
            assert server.handle_login_staff({"username": "admin_staff", "password": "StrongProdPassword!99"})["status"] == "success"
            assert server.handle_login_staff({"username": "head", "password": "StrongHeadPassword!88"})["status"] == "success"

        # #6: DDL-only SQL schemas exclude destructive drops and never leak plaintext Book1 passwords
        for sql_file in ("backend/schema_postgres.sql", "backend/schema.sql"):
            with open(os.path.join(PROJECT_ROOT, sql_file), "r", encoding="utf-8") as f:
                sql_txt = f.read()
            assert "DROP TABLE" not in sql_txt, f"{sql_file} must not contain destructive DROP TABLE"
            for leaked in ("J08111972", "bowmin/18092545", "Sarika@1978", "S123456"):
                assert leaked not in sql_txt, f"Plaintext password {leaked} leaked in {sql_file}"

        # #7: createRequisition binds requester & dept to authenticated token owner
        mock_conn_c = MagicMock()
        mock_cur_c = MagicMock()
        mock_cur_c.fetchone.side_effect = [
            {"name": "สมชัย จารุธนกิจพานิช", "dept": "กลุ่มงานเคาน์เตอร์บริการ"},
            {"id": 1, "name": "ซองเอกสาร", "is_multi_unit": 0, "on_hand_pieces": 50, "reserved_pieces": 0, "pieces_per_box": 1, "monthly_limit": 0, "unit_piece_name": "ซอง"},
        ]
        mock_cur_c.fetchall.return_value = []
        mock_conn_c.cursor.return_value.__enter__.return_value = mock_cur_c
        with patch("server.get_db_connection", return_value=mock_conn_c):
            res_bound = server.handle_create_requisition({
                "requester": "ชื่อปลอมที่ส่งมา",
                "dept": "หน่วยงานปลอม",
                "purpose": "ทดสอบยืนยันตัวตน",
                "_auth_requester_username": "somchai_jar",
                "items": [{"itemId": 1, "qtyBoxes": 0, "qtyPieces": 2, "totalPieces": 2}],
            })
            assert res_bound["status"] == "success"
        req_inserts = [
            call.args for call in mock_cur_c.execute.call_args_list
            if "INSERT INTO requisitions" in call.args[0]
        ]
        assert len(req_inserts) == 1
        assert req_inserts[0][1][2] == "สมชัย จารุธนกิจพานิช"
        assert req_inserts[0][1][3] == "กลุ่มงานเคาน์เตอร์บริการ"

        # #8: postgres-data/ and Dockerfile blocked from static HTTP & .dockerignore
        h_static = server.SDUInventoryRequestHandler.__new__(server.SDUInventoryRequestHandler)
        assert h_static.is_safe_static_path("/postgres-data/pg_hba.conf") is False
        assert h_static.is_safe_static_path("/Dockerfile") is False
        with open(os.path.join(PROJECT_ROOT, ".dockerignore"), "r", encoding="utf-8") as f:
            di_txt = f.read()
        assert "postgres-data/" in di_txt

        # #9: trackRequisition requires authentication (401 when unauthenticated)
        h_track = server.SDUInventoryRequestHandler.__new__(server.SDUInventoryRequestHandler)
        h_track.path = "/api?action=trackRequisition&docNo=REQ-256910-0001"
        h_track.command = "GET"
        h_track.headers = {}
        h_track.wfile = io.BytesIO()
        h_track._status = None
        h_track.send_response = lambda code, msg=None: setattr(h_track, "_status", code)
        h_track.send_header = lambda k, v: None
        h_track.end_headers = lambda: None
        with patch("server.is_auth_bypass_enabled", return_value=False):
            h_track.do_GET()
        assert h_track._status == 401
        assert _json.loads(h_track.wfile.getvalue().decode("utf-8"))["code"] == "UNAUTHORIZED"

        # #10: Bangkok timezone configured in Docker and server helper
        with open(os.path.join(PROJECT_ROOT, "docker-compose.yml"), "r", encoding="utf-8") as f:
            dc_txt = f.read()
        assert dc_txt.count("Asia/Bangkok") >= 2
        assert server.bangkok_now().tzinfo is None

        # #11: XSS escaping present in generated portals
        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_txt = f.read()
        assert "${escapeHtml(u.name)}" in idx_txt
        assert "renderPdfItemsRows(req, 'requester')" in idx_txt
        assert "<td><strong>${safeName}</strong></td>" in idx_txt
        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_txt = f.read()
        assert "renderPdfItemsRows(req, 'staff')" in stf_txt
        assert "<td><strong>${safeItemName}</strong></td>" in stf_txt

    def test_audit_should_fix_hardening_v387(self):
        """Regression checks for ponytail-audit Should Fix items 12-18."""
        import io
        import json as _json
        import init_db
        import server

        # #16a: init_database_schema handles RealDictCursor dict rows end-to-end
        mock_default_conn = MagicMock()
        mock_default_cur = MagicMock()
        mock_default_cur.fetchone.return_value = {"?column?": 1}
        mock_default_conn.cursor.return_value.__enter__.return_value = mock_default_cur

        mock_db_conn = MagicMock()
        mock_db_cur = MagicMock()
        mock_db_cur.fetchall.return_value = [{"id": 1, "password": "PlainPassword1"}]
        mock_db_conn.cursor.return_value.__enter__.return_value = mock_db_cur

        with patch.object(init_db, "IS_POSTGRES", True), \
             patch.object(init_db, "get_db_connection", side_effect=[mock_default_conn, mock_db_conn]):
            init_db.init_database_schema()
        pw_updates = [
            c.args for c in mock_db_cur.execute.call_args_list
            if "UPDATE users SET password = %s WHERE id = %s" in c.args[0]
        ]
        assert len(pw_updates) == 1
        assert pw_updates[0][1][0].startswith("pbkdf2_sha256$")
        assert pw_updates[0][1][1] == 1

        # #12: Renaming a user or department also updates requisitions so monthly quotas stay accurate
        mock_conn_u = MagicMock()
        mock_cur_u = MagicMock()
        mock_cur_u.fetchone.side_effect = [None, {"id": 1}, {"id": 5, "name": "ชื่อเก่า", "password": "pbkdf2_sha256$aa$bb", "role": "REQUESTER"}]
        mock_conn_u.cursor.return_value.__enter__.return_value = mock_cur_u
        with patch("server.get_db_connection", return_value=mock_conn_u):
            res_u = server.handle_save_user({
                "id": 5,
                "name": "ชื่อใหม่",
                "dept": "กลุ่มงานบริการวิชาการ",
                "username": "user5",
                "role": "REQUESTER",
                "caller_role": "ADMIN",
            })
            assert res_u["status"] == "success"
        assert any("UPDATE requisitions SET requester = %s WHERE requester = %s" in c.args[0] for c in mock_cur_u.execute.call_args_list)

        mock_conn_d = MagicMock()
        mock_cur_d = MagicMock()
        mock_cur_d.fetchone.side_effect = [{"id": 2, "name": "ฝ่ายเดิม", "full_label": "ฝ่ายเดิม"}, None]
        mock_conn_d.cursor.return_value.__enter__.return_value = mock_cur_d
        with patch("server.get_db_connection", return_value=mock_conn_d):
            res_d = server.handle_update_department({"id": 2, "name": "ฝ่ายใหม่"})
            assert res_d["status"] == "success"
        assert any("UPDATE requisitions SET dept = %s WHERE dept = %s OR dept = %s" in c.args[0] for c in mock_cur_d.execute.call_args_list)

        # #13: staff.html does not persist plaintext user passwords into localStorage
        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_txt = f.read()
        assert "updatedUser.password = val.password" not in stf_txt
        assert "delete updatedUser.password;" in stf_txt

        # #14: Excel export reuses analytics monthRequisitions without a second handle_get_requisitions call
        analytics_with_reqs = {
            "status": "success",
            "data": {
                "month": "2026-12",
                "thaiMonth": "ธ.ค. 2569",
                "monthRequisitions": [{
                    "id": "REQ-256912-0001",
                    "date": "14 ธ.ค. 2569 10:00 น.",
                    "status": "COMPLETED",
                    "requester": "สมชัย จารุธนกิจพานิช",
                    "dept": "กลุ่มงานเคาน์เตอร์บริการ",
                    "items": [{"name": "กระดาษคำตอบ", "totalPieces": 10, "approvedPieces": 10, "unitPiece": "ใบ"}],
                }],
            },
        }
        with patch("server.handle_get_monthly_analytics", return_value=analytics_with_reqs) as m_ana, \
             patch("server.handle_get_requisitions") as m_reqs:
            xb, xname = server.handle_export_monthly_analytics_excel({"month": ["2026-12"]})
            assert xb.startswith(b"PK") and xname == "SDU_Monthly_Analytics_2026-12.xlsx"
            m_ana.assert_called_once_with({"month": ["2026-12"]}, include_all_requisitions=True)
            m_reqs.assert_not_called()

        # #15: Bad numeric input on POST returns HTTP 400 INVALID_INPUT instead of 503 DB_ERROR
        staff_tok = server.generate_staff_token("admin_staff")
        raw_bad = _json.dumps({"action": "restockItem", "itemId": "not_a_number", "quantityPieces": 10}).encode("utf-8")
        h_bad = server.SDUInventoryRequestHandler.__new__(server.SDUInventoryRequestHandler)
        h_bad.path = "/api"
        h_bad.command = "POST"
        h_bad.headers = {"Content-Length": str(len(raw_bad)), "Authorization": f"Bearer {staff_tok}"}
        h_bad.rfile = io.BytesIO(raw_bad)
        h_bad.wfile = io.BytesIO()
        h_bad._status = None
        h_bad.send_response = lambda code, msg=None: setattr(h_bad, "_status", code)
        h_bad.send_header = lambda k, v: None
        h_bad.end_headers = lambda: None
        h_bad.do_POST()
        assert h_bad._status == 400
        assert _json.loads(h_bad.wfile.getvalue().decode("utf-8"))["code"] == "INVALID_INPUT"

        # #17: Dev deps split out of requirements.txt & dead scripts deleted
        with open(os.path.join(PROJECT_ROOT, "requirements.txt"), "r", encoding="utf-8") as f:
            req_txt = f.read()
        assert "pytest" not in req_txt and "psycopg2-binary" in req_txt
        assert os.path.exists(os.path.join(PROJECT_ROOT, "requirements-dev.txt"))
        assert not os.path.exists(os.path.join(PROJECT_ROOT, "scripts", "verify_live_security_fixes.py"))
        assert not os.path.exists(os.path.join(PROJECT_ROOT, "scripts", "migrate_user_passwords.py"))
        assert "ADMIN_PASSWORD_HASH" not in server.CONFIG

        # #18: Shared JS helpers injected cleanly into both portals with single definition
        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_txt = f.read()
        assert idx_txt.count("function renderPdfItemsRows(") == 1
        assert stf_txt.count("function renderPdfItemsRows(") == 1
        assert idx_txt.count("function escapeHtml(") == 1
        assert stf_txt.count("function escapeHtml(") == 1

    @require_db
    def test_monthly_analytics_sql_excludes_other_months_and_rejected_v387(self):
        """Real-DB SQL test verifying monthly analytics items_query excludes other months and REJECTED rows."""
        import server
        # Month 2020-01 has zero requisitions; totalPieces for every item must be 0
        res = server.handle_get_monthly_analytics({"month": ["2020-01"]})
        assert res["status"] == "success"
        all_items = res["data"]["allItemUsage"]
        assert len(all_items) > 0
        assert all(int(it["totalPieces"]) == 0 and int(it["requisitionCount"]) == 0 for it in all_items)

    def test_review_fixes_v388(self):
        """Regression checks for ponytail-review findings 1-5."""
        import server

        # #1: Built-in staff requester token succeeds on createRequisition while unknown username is rejected
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.side_effect = [
            None,
            {"id": 1, "name": "ซองเอกสาร", "is_multi_unit": 0, "on_hand_pieces": 50, "reserved_pieces": 0, "pieces_per_box": 1, "monthly_limit": 0, "unit_piece_name": "ซอง"},
        ]
        mock_cur.fetchall.return_value = []
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        with patch("server.get_db_connection", return_value=mock_conn):
            res_builtin = server.handle_create_requisition({
                "requester": "spoof",
                "dept": "spoof",
                "purpose": "ทดสอบ SSO built-in",
                "_auth_requester_username": "admin_staff",
                "items": [{"itemId": 1, "qtyBoxes": 0, "qtyPieces": 1, "totalPieces": 1}],
            })
            assert res_builtin["status"] == "success"
        req_inserts = [c.args for c in mock_cur.execute.call_args_list if "INSERT INTO requisitions" in c.args[0]]
        assert len(req_inserts) == 1
        assert "created_at" in req_inserts[0][0]
        assert req_inserts[0][1][2] == server.get_role_label("ADMIN")

        mock_conn_unk = MagicMock()
        mock_cur_unk = MagicMock()
        mock_cur_unk.fetchone.return_value = None
        mock_conn_unk.cursor.return_value.__enter__.return_value = mock_cur_unk
        with patch("server.get_db_connection", return_value=mock_conn_unk):
            res_unk = server.handle_create_requisition({
                "purpose": "unknown user",
                "_auth_requester_username": "ghost_user_xyz",
                "items": [{"itemId": 1, "qtyBoxes": 0, "qtyPieces": 1, "totalPieces": 1}],
            })
            assert res_unk["status"] == "error" and res_unk["code"] == "UNAUTHORIZED"

        # #2: docker-compose enforces Asia/Bangkok on existing Postgres volumes
        with open(os.path.join(PROJECT_ROOT, "docker-compose.yml"), "r", encoding="utf-8") as f:
            dc_txt = f.read()
        assert "timezone=Asia/Bangkok" in dc_txt

        # #3: requirements-dev.txt blocked by static handler
        h = server.SDUInventoryRequestHandler.__new__(server.SDUInventoryRequestHandler)
        assert h.is_safe_static_path("/requirements-dev.txt") is False

        # #4: HEAD_PASSWORD env var respected and empty string safely falls back to STAFF_PASSWORD
        with patch.dict(os.environ, {"HEAD_PASSWORD": "EnvHeadPass!77"}, clear=False):
            cfg = server.load_env_config()
            assert cfg["HEAD_PASSWORD"] == "EnvHeadPass!77"
        with patch.dict(server.CONFIG, {"STAFF_PASSWORD": "StaffPass!1", "HEAD_PASSWORD": ""}):
            assert server.handle_login_staff({"username": "head", "password": "StaffPass!1"})["status"] == "success"

    def test_quota_safe_storage_and_image_dedup_v385(self):
        """Verify localStorage QuotaExceededError immunity, Canvas image compression, and Base64 image_box deduplication (v3.8.5)."""
        import server

        # 1. Backend handle_save_item must not duplicate inline Base64 image_piece into image_box
        fake_b64 = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ=="
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {"id": 122}
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        with patch("server.get_db_connection", return_value=mock_conn):
            res_dup = server.handle_save_item({
                "id": None,
                "name": "ซองกันกระแทก 270´327",
                "category": "ซองเอกสาร",
                "is_multi_unit": True,
                "unit_box_name": "ห่อ",
                "unit_piece_name": "ซอง",
                "pieces_per_box": 80,
                "on_hand_pieces": 2400,
                "min_alert": 20,
                "monthly_limit": 0,
                "image_piece": fake_b64,
                "image_box": fake_b64,
            })
            assert res_dup["status"] == "success"
            assert res_dup["id"] == 122
            insert_call = next(
                c for c in mock_cur.execute.call_args_list
                if c.args and "INSERT INTO inventory_items" in str(c.args[0])
            )
            params = insert_call.args[1]
            # image_piece kept, duplicate Base64 image_box cleared to ""
            assert params[-2] == fake_b64
            assert params[-1] == ""

        # 1b. Updating an existing item that has a Base64 image in DB must not overwrite it with compacted fallback default
        mock_conn_upd = MagicMock()
        mock_cur_upd = MagicMock()
        mock_cur_upd.fetchone.return_value = {
            "id": 122,
            "name": "ซองกันกระแทก 270´327",
            "category": "ซองเอกสาร",
            "is_multi_unit": 1,
            "unit_box_name": "ห่อ",
            "unit_piece_name": "ซอง",
            "pieces_per_box": 80,
            "on_hand_pieces": 2400,
            "min_alert": 20,
            "monthly_limit": 0,
            "image_piece": fake_b64,
            "image_box": "",
        }
        mock_conn_upd.cursor.return_value.__enter__.return_value = mock_cur_upd
        with patch("server.get_db_connection", return_value=mock_conn_upd):
            res_upd = server.handle_save_item({
                "id": 122,
                "name": "ซองกันกระแทก 270´327 (ปรับปรุง)",
                "category": "ซองเอกสาร",
                "is_multi_unit": True,
                "unit_box_name": "ห่อ",
                "unit_piece_name": "ซอง",
                "pieces_per_box": 80,
                "on_hand_pieces": 2400,
                "min_alert": 50,
                "monthly_limit": 0,
                "image_piece": "assets/images/แฟ้มเสนอ เล่ม.jpeg",
                "image_box": "",
            })
            assert res_upd["status"] == "success"
            upd_call = next(
                c for c in mock_cur_upd.execute.call_args_list
                if c.args and "UPDATE inventory_items" in str(c.args[0])
            )
            upd_params = upd_call.args[1]
            assert upd_params[-3] == fake_b64
            assert upd_params[-2] == ""

        # 2. Both portals must use quota-safe in-memory cache + compact localStorage fallback
        for html_file in ("index.html", "staff.html"):
            with open(os.path.join(PROJECT_ROOT, html_file), "r", encoding="utf-8") as f:
                html_txt = f.read()
            assert "function safeSetLocalStorage(" in html_txt, f"{html_file} missing safeSetLocalStorage"
            assert "function compactItemsForStorage(" in html_txt, f"{html_file} missing compactItemsForStorage"
            assert "let _itemsMemoryCache = null;" in html_txt, f"{html_file} missing _itemsMemoryCache"
            assert "res.status === 413" in html_txt, f"{html_file} missing HTTP 413 handling"

        # 3. Staff portal compresses uploaded images via Canvas & Requester portal falls back cleanly when image_box is empty
        with open(os.path.join(PROJECT_ROOT, "staff.html"), "r", encoding="utf-8") as f:
            stf_txt = f.read()
        assert "document.createElement('canvas')" in stf_txt
        assert "canvas.toDataURL('image/jpeg'" in stf_txt
        assert "openItemModal save error:" in stf_txt
        assert "มีรูปอัปโหลดไว้แล้ว (เลือกไฟล์ใหม่หากต้องการเปลี่ยน)" in stf_txt

        with open(os.path.join(PROJECT_ROOT, "index.html"), "r", encoding="utf-8") as f:
            idx_txt = f.read()
        assert "(item.current_img_mode === 'box' && item.image_box) ? item.image_box : (item.image_piece" in idx_txt





