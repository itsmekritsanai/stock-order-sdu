# บันทึกการเปลี่ยนแปลง (Changelog)

รูปแบบไฟล์นี้ยึดตามมาตรฐาน [Keep a Changelog](https://keepachangelog.com/th/1.1.0/) และใช้ระบบระบุเลขเวอร์ชันตาม [Semantic Versioning (SemVer 2.0.0)](https://semver.org/lang/th/).

---

## นโยบายการกำหนดเลขเวอร์ชัน (Versioning Policy)

เลขเวอร์ชันของโครงการมีรูปแบบ **`MAJOR.MINOR.PATCH`** (เช่น `2.0.0`):

1. **`MAJOR` (หลัก):** เมื่อมีการปรับโครงสร้างระบบขนาดใหญ่ที่อาจมี Breaking Changes หรือกระทบความเข้ากันได้ย้อนหลัง
2. **`MINOR` (รอง):** เมื่อมีการเพิ่มคุณสมบัติ/ฟังก์ชันใหม่ (New Features) ตาม Roadmap หรือ Phase งาน โดยยังคงรักษาความเข้ากันได้ย้อนหลัง
3. **`PATCH` (ย่อย):** เมื่อมีการแก้ไขข้อผิดพลาด (Bug Fixes), ปรับแต่งหน้าตา (UI/UX tweaks), ปรับปรุงความปลอดภัยย่อย หรืออัปเดตเอกสาร

---

## [Unreleased]

---

## [3.8.8] - 2026-12-14
### Added
- ติดตั้งชุด AI Agent Skills ของ **Ponytail v5.4.0** (`DietrichGebert/ponytail`) ทั้ง 7 สกิลลงใน `.agents/skills/` พร้อมผสานกฎการทำงานเข้ากับ `AGENTS.md`, `.cursorrules`, และ `.github/copilot-instructions.md`

### Fixed
- แก้บั๊ก `backend/init_db.py` ที่แกะแถวจาก `RealDictCursor` แบบ tuple ทำให้รันตั้งฐานข้อมูล PostgreSQL ล้มเหลว
- แก้บั๊ก `handle_complete_requisition` และ `handle_reject_requisition` ใน `backend/server.py` ที่ตีความ `approved_pieces = 0` เป็น falsy แล้วไปตัดสต๊อก/คืนยอดจองเต็ม `total_pieces`
- แก้บั๊กคิวรี `items_query` ใน `handle_get_monthly_analytics` ให้รวมยอด `ri.total_pieces` เฉพาะคำขอที่ตรงงวดและไม่ถูกปฏิเสธ (`CASE WHEN r.id IS NOT NULL`)
- ปรับเวลาฝั่ง Backend ให้ใช้เขตเวลา `Asia/Bangkok` (UTC+7) ผ่าน `bangkok_now()`, ส่ง `created_at` โดยตรงใน `INSERT INTO requisitions`/`stock_transactions`, และตั้ง `TZ=Asia/Bangkok` + `postgres -c timezone=Asia/Bangkok` ใน `Dockerfile`/`docker-compose.yml`
- อัปเดต `requisitions.requester` และ `requisitions.dept` อัตโนมัติเมื่อเปลี่ยนชื่อบุคลากรหรือเปลี่ยนชื่อกลุ่มงาน เพื่อไม่ให้ยอดใช้โควตาประจำเดือนรีเซ็ตเป็น 0
- แยกดักจับ `(ValueError, TypeError)` ใน `do_POST` ให้ส่งกลับ HTTP `400` (`INVALID_INPUT`) แทน HTTP `503` (`DB_ERROR`) เมื่ออินพุตตัวเลขผิดรูปแบบ
- รองรับบัญชี built-in (`admin_staff`, `staff`, `head`, ฯลฯ) เมื่อส่งคำขอเบิกพัสดุผ่าน Cross-Portal SSO บน `index.html` และรองรับการอ่าน `HEAD_PASSWORD` จาก environment variable

### Changed
- ปรับ `handle_export_monthly_analytics_excel` ให้ใช้ `monthRequisitions` (`include_all_requisitions=True`) จากการคิวรีครั้งเดียวแทนการเรียก `handle_get_requisitions` ซ้ำรอบสอง
- แยกแพ็กเกจทดสอบและไดรเวอร์เสริม (`PyMySQL`, `pytest`, `pytest-cov`) ออกจาก `requirements.txt` ไปไว้ `requirements-dev.txt` (และอัปเดต `.github/workflows/ci.yml`)
- รวมฟังก์ชัน JS ที่ใช้ร่วมกัน (`escapeHtml`, `getThaiDatetime`, `formatThaiDatetime`, `isSafeSignatureDataUrl`, `renderPdfItemsRows`) ไว้จุดเดียวใน `SHARED_PORTAL_JS_HELPERS` ของ `scripts/generate_separated_portals.py`

### Security
- ป้องกันสิทธิ์ `STAFF` ยกระดับสิทธิ์เป็น `ADMIN`/`HEAD` หรือแก้ไขบัญชีผู้มีสิทธิ์สูงผ่าน `handle_save_user` พร้อมเขียนทับ `caller_role` จาก token เสมอ
- ลบเงื่อนไขรหัสผ่านหลังบ้าน `"sdu1234"` แบบ hardcode ใน `handle_login_staff` และ `handle_login_requester` โดยใช้ `hmac.compare_digest` เทียบกับรหัสผ่านที่ตั้งค่าจริงเท่านั้น
- ผูกชื่อผู้ขอเบิกและหน่วยงานใน `createRequisition` เข้ากับเจ้าของ Requester Token จริง ป้องกันการสวมชื่อและตัดโควตาผู้อื่น
- บล็อก `postgres-data/`, `Dockerfile`, และ `requirements-dev.txt` ใน `is_safe_static_path` (ใช้ `os.path.commonpath`) และเพิ่ม `postgres-data/`, `reports/`, `.agents/` ลง `.dockerignore`
- บังคับตรวจสอบ Token สำหรับ `GET /api?action=trackRequisition`
- ปิดช่องโหว่ Stored XSS ใน `index.html` / `staff.html` ด้วย `escapeHtml()` และลบการเก็บรหัสผ่านผู้ใช้แบบ plaintext ลง `localStorage`

### Removed
- ลบสคริปต์เก่าที่พังและซ้ำซ้อน (`scripts/verify_live_security_fixes.py`, `scripts/migrate_user_passwords.py`), ตัวแปร `.env` ที่ไม่ใช้ใน `scripts/generate_separated_portals.py` และ `ADMIN_PASSWORD_HASH`

---

## [3.8.6] - 2026-11-29
### Fixed
- ปรับหน้าต่าง **"แก้ไขรายการพัสดุ"** (`openItemModal` ใน `staff.html` / `scripts/generate_separated_portals.py`) ไม่ให้นำข้อความรูปภาพ `data:image/jpeg;base64,...` ยาวหลายหมื่นตัวอักษรไปแสดงในช่อง input path รูปภาพ โดยเปลี่ยนเป็นข้อความแจ้ง `"มีรูปอัปโหลดไว้แล้ว (เลือกไฟล์ใหม่หากต้องการเปลี่ยน)"` และคงรูปภาพ Base64 เดิมไว้อัตโนมัติหากไม่ได้อัปโหลดหรือระบุไฟล์ใหม่
- เพิ่มตัวป้องกันใน `handle_save_item` (`backend/server.py`) เวลาแก้ไขรายการพัสดุเดิมที่มีรูปอัปโหลด `data:image/...` ในฐานข้อมูล ไม่ให้ถูกเขียนทับด้วยรูป fallback เริ่มต้น (`assets/images/แฟ้มเสนอ เล่ม.jpeg`) ในกรณีที่หน้าเว็บเปิดแก้ไขจากข้อมูลแคชย่อใน `localStorage` ขณะออฟไลน์

---

## [3.8.5] - 2026-11-29
### Security
- Remove destructive table drops and plaintext demo account/data seeds from setup schemas.

### Fixed
- แก้ไขปัญหาเพิ่มรายการพัสดุในหน้าเจ้าหน้าที่ (`staff.html`) ได้ประมาณ 21 รายการแล้วรายการที่ 22 ไม่ขึ้นในตาราง เนื่องจาก `localStorage` เต็มลิมิต 5 MB (`QuotaExceededError`) จากการเก็บรูปภาพ Base64 ขนาดเต็มและคัดลอกซ้ำลงทั้ง `image_piece` และ `image_box`:
  - เพิ่มชั้นแคชในหน่วยความจำ (In-Memory Cache) และตัวจัดการ `safeSetLocalStorage` + `compactItemsForStorage` / `compactReqsForStorage` ในทั้ง `staff.html` และ `index.html` เพื่อป้องกัน `QuotaExceededError` ไม่ให้ขัดขวาง `renderInventoryTable()` และ `syncFromMySQLAPI()` ขณะที่ยังคงแสดงข้อมูลและรูปภาพครบถ้วนจากฐานข้อมูล PostgreSQL
  - เพิ่มการย่อขนาดและบีบอัดรูปภาพอัตโนมัติด้วย HTML5 `<canvas>` (สูงสุด 640px, JPEG 0.78) ใน `readFileAsDataURL()` เพื่อลดขนาดไฟล์ก่อนบันทึก
  - ยกเลิกการคัดลอกข้อมูลรูป Base64 ซ้ำจาก `image_piece` ไปเก็บใน `image_box` ทั้งในฝั่งหน้าบ้าน (`openItemModal`) และหลังบ้าน (`handle_save_item` ใน `backend/server.py`) พร้อม fallback อัตโนมัติใน `renderCatalog()`
  - เพิ่มการจัดการข้อความแจ้งเตือนเมื่อเกิด HTTP 413 หรือข้อผิดพลาดใน `postToMySQLAPI()` และ `openItemModal()` ไม่ให้ข้อผิดพลาดหายไปเงียบ ๆ

### Changed
- Gate sample department and requisition inserts behind opt-in SEED_DEMO_DATA; production default is off.
- ปรับ `docker-compose.yml` และ `.env.example` ให้รองรับตัวแปร `POSTGRES_DATA_DIR` (`${POSTGRES_DATA_DIR:-./postgres-data}:/var/lib/postgresql/data`) เพื่อให้เซิร์ฟเวอร์ production แยกโฟลเดอร์ข้อมูล PostgreSQL ไว้นอกโฟลเดอร์ Git ได้อย่างปลอดภัยขณะยังคงค่าเริ่มต้นเดิม `./postgres-data` โดยไม่กระทบข้อมูลปัจจุบัน

---

## [3.8.4] - 2026-11-27
### Changed
- เปลี่ยนชื่อระบบทั้งหมดของโครงการเป็น **"ระบบจัดการวัสดุสำนักงานออนไลน์"** ครอบคลุมทั้งตัวสร้างพอร์ทัล SSOT (`scripts/generate_separated_portals.py`), หน้าเว็บพอร์ทัลทั้งหมด (`portal.html`, `index.html`, `staff.html`, `404.html`), PWA Manifest (`manifest.json`), เซิร์ฟเวอร์และสคริปต์ฐานข้อมูล (`backend/server.py`, `backend/init_db.py`, `backend/schema_postgres.sql`, `backend/schema.sql`, `scripts/launch.py`, `scripts/seed_from_excel.py`, `start.bat`), เอกสารโครงการและคู่มือเทคนิคทั้งหมด (`README.md`, `PROJECT_CONTEXT.md`, `INSTALLATION.md`, `TASKS.md`, `AGENTS.md`, `.cursorrules`, `.env.example`, `backend/README.md`, `docs/*`, `.agents/skills/stock-order-rules/*`), และชุดทดสอบอัตโนมัติ (`tests/test_stock_logic.py`) โดยไม่มีชื่อระบบเก่าตกค้าง

---

## [3.8.3] - 2026-11-25
### Removed
- ลบไฟล์ `pgadmin_servers.json` และการตั้งค่า `PGADMIN_PORT` / `PGADMIN_DEFAULT_EMAIL` / `PGADMIN_DEFAULT_PASSWORD` ออกจาก `.env.example`, `backend/server.py`, และเอกสารทั้งหมดของโครงการ (`README.md`, `INSTALLATION.md`, `PROJECT_CONTEXT.md`, `TASKS.md`, `backend/README.md`, `.github/copilot-instructions.md`)

### Changed
- อัปเดตเอกสารทางเทคนิคใน `docs/` ทั้ง 6 ไฟล์ (`API_SPEC.md`, `SCHEMA.md`, `DATA_DICTIONARY.md`, `CODE_EXPLANATION.md`, `USER_GUIDE.md`, `system_requirements_specification.md`) ให้ตรงกับโครงสร้างระบบปัจจุบัน (PostgreSQL 17 ครบ 7 ตาราง, RBAC 4 บทบาท, โควตา `USER`/`DEPT`, ต้นทุนรับเข้าพัสดุ, Native Excel 6 ชีต, ตัวเลือกเดือนอัตโนมัติ, และบัญชี สวท. 15 ท่าน)

---

## [3.8.2] - 2026-11-25
### Changed
- อัปเดตข้อมูลบัญชีผู้ใช้งานตั้งต้น (Seed Data) ทั้งหมดใน `backend/schema_postgres.sql`, `backend/schema.sql`, `scripts/generate_separated_portals.py` (`index.html`, `staff.html`) และฐานข้อมูล PostgreSQL ให้ตรงกับรายชื่อบุคลากร สวท. 15 ท่านจากไฟล์ `Book1.xlsx` (คุณจิตราพร จันทรกูล `jittraporn_cha` รองผู้อำนวยการ สิทธิ์ `HEAD`, คุณจุฑาธิป ปั้นทอง `chuthathip_pan` สิทธิ์ `STAFF`, และอีก 13 ท่าน สิทธิ์ `REQUESTER` พร้อมเพิ่ม `กลุ่มงานเคาน์เตอร์บริการ` รวมเป็น 6 กลุ่มงาน สวท.)
- ปรับระบบตรวจสอบรหัสผ่านใน `backend/server.py` (`handle_login_requester` และ `handle_login_staff`) ให้รองรับ Username แบบไม่คำนึงตัวพิมพ์เล็ก-ใหญ่ (`LOWER(username) = LOWER(%s)`), บังคับตรวจสอบรหัสผ่านเฉพาะบุคคลอย่างเคร่งครัดไม่ให้รหัสเริ่มต้น `sdu1234` ผ่านแทนรหัสผ่านจริง และเข้ารหัสรหัสผ่านทั้งหมดในตาราง `users` ด้วย PBKDF2-HMAC-SHA256 อัตโนมัติทั้งใน `backend/init_db.py` และ `ensure_database_schema()`

---

## [3.8.1] - 2026-11-25
### Changed
- เปลี่ยนตัวเลือกเดือนทั้งหมดทั้ง 3 จุด (`analyticsMonthSelect` และ `staffReqMonthFilter` ใน `staff.html` รวมถึง `myReqsMonthSelect` ใน `index.html`) จากค่าคงที่ (Hardcode) เป็นการสร้างรายการเดือนอัตโนมัติตามปฏิทินจริง (`getCurrentMonthKey`, `collectAvailableMonthKeys`, `populateDynamicMonthSelect`, `refreshAllMonthDropdowns`) โดยเลือกเดือนปัจจุบันเป็นค่าเริ่มต้นและรวมเดือนย้อนหลัง 12 เดือนกับเดือนที่มีข้อมูลจริงในฐานข้อมูล

---

## [3.8.0] - 2026-11-25
### Added
- เพิ่มความสามารถดู **"รายการคำขอเบิกทั้งหมดในเดือน"** ในหน้าสรุปยอดและสถิติรายเดือน (`staff.html`):
  - กดที่การ์ด **"คำขอเบิกทั้งหมดในเดือน"** เพื่อเปิดหน้าต่างรายการคำขอทั้งหมดของงวดที่เลือก พร้อมปุ่มคัดกรองตามสถานะและช่องค้นหาแบบเรียลไทม์
  - เพิ่มตาราง **"รายการคำขอเบิกทั้งหมดในเดือน"** (`#analyticsRequisitionsCard`) พร้อมตัวกรองสถานะแบบค้นหาได้, ช่องค้นหาเอกสาร/ผู้ขอเบิก/พัสดุ, ปุ่มดูรายละเอียดคำขอ (`openMonthlyRequisitionDetailModal`) และปุ่มเปิดใบเบิกทางการ PDF (`previewDocInPdf`)
  - อัปเดต Endpoint `getMonthlyAnalytics` ใน `backend/server.py` ให้ส่งฟิลด์ `monthRequisitions` พร้อมรายการพัสดุในแต่ละคำขอครบถ้วน (รองรับทั้งโหมดฐานข้อมูล PostgreSQL และโหมดออฟไลน์ `localStorage`)

---

## [3.7.8] - 2026-11-25
### Fixed
- แก้ไขคีย์ `localStorage` ใน `index.html` (`AUTH_SESSION_KEY`) ให้ตรงกับ `staff.html` และ `syncFromMySQLAPI()` (`sdu_requester_auth_v1`) เพื่อให้ปุ่ม **"ขอเบิกพัสดุ"** (Cross-Portal SSO จากหน้า `staff.html`) และการสลับพอร์ทัลอัตโนมัติทำงานได้ทันทีโดยไม่ต้องล็อกอินซ้ำ
- แก้ไข `handleRequesterLogin` ใน `index.html` เมื่อบัญชีหัวหน้าหน่วยงาน/เจ้าหน้าที่/ผู้ดูแลระบบ (`head`, `staff`, `admin_staff` ฯลฯ) ล็อกอินผ่านหน้าขอเบิกพัสดุ ให้เข้าสู่หน้าแคตตาล็อกเบิกพัสดุ (`index.html`) พร้อมเปิดปุ่มสลับกลับหน้าอนุมัติ/จัดการคลังแบบ 1 คลิก แทนการถูกเด้งกลับไปหน้า `staff.html`

---

## [3.7.7] - 2026-11-25
### Fixed
- แก้ไขคำเตือน Static Analyzer / Pylance ใน `backend/server.py` (`Optional[str]` สำหรับ `generate_staff_token` และ `# type: ignore[import-not-found]` สำหรับ fallback import `mysql.connector` / `excel_export`) พร้อมตั้งค่า workspace `.vscode/settings.json` ให้ชี้ไปที่ `.venv\Scripts\python.exe` และ `backend` path

---

## [3.7.6] - 2026-11-24
### Added
- เพิ่มปุ่มสลับพอร์ทัลแบบ 1 คลิก (**Cross-Portal SSO**) โดยไม่ต้องกรอกรหัสผ่านซ้ำ: ปุ่ม **"ขอเบิกพัสดุ"** บน Header ของ `staff.html` สำหรับหัวหน้าหน่วยงาน/เจ้าหน้าที่/ผู้ดูแลระบบ และปุ่ม **"หน้าอนุมัติคำขอ (หัวหน้า)" / "หน้าจัดการคลังพัสดุ" / "หน้าผู้ดูแลระบบคลัง"** บน Header ของ `index.html` (แสดงเฉพาะผู้ที่มีสิทธิ์ `HEAD`/`STAFF`/`ADMIN`)
- อัปเดต `handle_login_staff` และ `handle_login_requester` ใน `backend/server.py` ให้ส่ง Token คู่ขนานสำหรับบัญชีที่มีสิทธิ์เข้าได้ทั้ง 2 พอร์ทัล พร้อมเปิดแท็บ **"รอหัวหน้าอนุมัติ (`VERIFIED`)"** อัตโนมัติทันทีที่หัวหน้าเข้าสู่หน้า `staff.html`

---

## [3.7.5] - 2026-11-24
### Changed
- ปรับหน้าจอเข้าสู่ระบบ (Login) ของทั้ง `index.html` และ `staff.html` ให้เหลือเฉพาะช่องกรอก **ชื่อผู้ใช้งาน + รหัสผ่าน** (นำแผงปุ่มเลือก 4 บทบาทออก) โดยระบบจะตรวจสอบ Role จริงจากบัญชีและนำเข้าสู่พอร์ทัล/สิทธิ์ที่ตรงกับผู้ใช้งานโดยอัตโนมัติ (`STAFF`, `HEAD`, `ADMIN`, `REQUESTER`)

---

## [3.7.4] - 2026-11-24
### Changed
- จัดเรียงและปรับโฉม UI หน้า `portal.html` ใหม่ทั้งหมดให้สมดุลภายใต้กริดความกว้างเดียวกัน (`1060px`), เพิ่มแถบ Hero สถิติภาพรวมของระบบ, จัดหัวการ์ดพอร์ทัลแบบกะทัดรัดพร้อมอัปเดตข้อความคุณสมบัติให้ตรงกับระบบปัจจุบัน, ปรับโซนทางลัด 4 บทบาทเป็นกริด 4 คอลัมน์สมมาตร, เพิ่มแถบลำดับขั้นตอนการเบิกจ่าย 4 ขั้นตอน, และเพิ่มการตรวจสอบสถานะเซิร์ฟเวอร์แบบเรียลไทม์ผ่าน `/api?action=health`

---

## [3.7.3] - 2026-11-24
### Fixed
- แก้ไขฟังก์ชันบันทึกข้อมูลทั้งหมดใน `staff.html` (`rejectRequisition`, `confirmCompleteRequisition`, `openStockInModal`, `openStockAdjustModal`, `openItemModal`, `promptSetMinAlert`, `ensureDeptExists`) ให้ `await postToMySQLAPI(...)` และตรวจสอบข้อผิดพลาดจาก Database ก่อนบันทึก `localStorage` พร้อมปิดช่องโหว่ข้าม `DB_ERROR` ใน `verifyRequisition`/`approveRequisition` และซิงค์ `apiRes.docNo` ใน `submitRequisition`
- แก้ไขการสร้างพัสดุและบุคลากรใหม่ (`openItemModal` / `openUserModal`) ให้ส่ง `id: null` เพื่อใช้ `SERIAL RETURNING id` จากฐานข้อมูล ป้องกันปัญหา ID ชนแถวที่ลบแล้ว (`is_active = 0`) และซิงค์ PostgreSQL sequence (`setval`) รวมถึงเพิ่ม `SAVEPOINT` retry กรณีสุ่มเลขที่เอกสาร `docNo` ซ้ำใน `handle_create_requisition`

### Added
- บันทึก Audit Trail (`INITIAL_STOCK`) ลงตาราง `stock_transactions` อัตโนมัติเมื่อเพิ่มรายการพัสดุใหม่พร้อมสต๊อกตั้งต้น (`on_hand_pieces > 0`) ใน `handle_save_item`
- เพิ่ม `CHECK` constraints (`on_hand_pieces >= 0`, `reserved_pieces >= 0`, `pieces_per_box >= 1`, `total_pieces > 0`), เปลี่ยน `stock_transactions.item_id` เป็น `ON DELETE RESTRICT`, เพิ่มดัชนี (`idx_req_dept`, `idx_tx_created_at`, `idx_tx_type_created_at`) และ Trigger `trg_quota_rules_updated_at` ใน `backend/schema_postgres.sql`, `backend/schema.sql`, และ `ensure_database_schema` พร้อมเพิ่มชุดทดสอบ `test_db_persistence_and_schema_hardening_v373`

---

## [3.7.2] - 2026-11-24
### Security
- เปิดใช้งานระบบเข้าสู่ระบบ (Login) เต็มรูปแบบ (`AUTH_BYPASS="false"`) และบังคับตรวจสอบ Token สำหรับ Endpoint ข้อมูลภายในฝั่ง Backend (`getMonthlyAnalytics`, `exportMonthlyAnalyticsExcel`, `getItemTransactions` สำหรับเจ้าหน้าที่ และ `getRequisitions`, `getUsers`, `getQuotas`, `createRequisition` สำหรับผู้ที่เข้าสู่ระบบแล้ว) พร้อมจำกัด `trackRequisition` ให้ค้นหาเฉพาะเลขที่เอกสารที่ตรงตัว
- แก้ไขระบบ Login Fallback ใน `index.html` และ `staff.html` ให้ใช้โหมดออฟไลน์ (`localStorage`) เฉพาะเมื่อเชื่อมต่อ API ไม่ได้เท่านั้น ไม่ให้ทับผลปฏิเสธรหัสผ่านจาก Backend, บันทึกและส่ง `requester_token` / `staff_token` ทุกคำขอ, และไม่เรียก `syncFromMySQLAPI()` ก่อนเข้าสู่ระบบ
- นำฟิลด์ `"password"` ออกจาก `defaultUsers` ที่ฝังลงไฟล์ HTML สาธารณะ, เข้ารหัสรหัสผ่านตั้งต้นใน PostgreSQL migration ด้วย PBKDF2-SHA256 และใช้ `ON CONFLICT (id) DO NOTHING` ไม่ให้เขียนทับบัญชี Demo User ทุกครั้งที่รีสตาร์ท
- ปิดจุดเสี่ยง XSS ใน `innerHTML` (`escapeHtml(filterText)`, `isSafeSignatureDataUrl`, และหน่วยนับพัสดุ), เพิ่ม HTTP Security Headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`), และไม่ส่ง raw database exception กลับให้ Client
- ยกระดับความปลอดภัย Docker (`USER appuser` ใน `Dockerfile`, ผูกพอร์ต PostgreSQL/pgAdmin ไว้ที่ `127.0.0.1`, เปิด `PGADMIN_CONFIG_SERVER_MODE: "True"` และแยก `pgadmin` ไว้ใต้ `profiles: ["tools"]`) และให้ `backend/server.py` bind ตาม `CONFIG["HOST"]`

### Fixed
- รวมยอดพัสดุกรณีส่ง `itemId` ซ้ำใน `handle_create_requisition` เพื่อป้องกันการหลบการตรวจสต๊อก/โควตา, บังคับค่า `approved_pieces = total_pieces` และตรวจสอบรูปแบบเลขที่เอกสารฝั่งเซิร์ฟเวอร์, รวมถึงเรียงลำดับ `item_id` ก่อน `SELECT ... FOR UPDATE` เพื่อลดความเสี่ยง Deadlock
- แก้ไขความเข้ากันได้กับ MySQL ใน `handle_get_departments` และ `handle_add_department` รวมถึงปรับข้อความตอบกลับฐานข้อมูลให้ตรงกับระบบ PostgreSQL 17

### Changed
- เพิ่ม `ThreadedConnectionPool` สำหรับ PostgreSQL, กรอง `requisition_items` เฉพาะใบเบิกที่ตรงเงื่อนไขใน `handle_get_requisitions`, และเปลี่ยนตัวกรองเดือนเป็นช่วงเวลา (`created_at >= ... AND created_at < ...`) เพื่อให้ใช้ดัชนีได้เต็มประสิทธิภาพ
- เพิ่มบริการ `postgres:17-alpine` ใน `.github/workflows/ci.yml` เพื่อให้ชุดทดสอบ Integration Tests ทำงานครบทุกข้อใน CI พร้อมเพิ่มชุดทดสอบ `test_security_and_correctness_hardening_v372`

---

## [3.7.1] - 2026-11-19
### Fixed
- ปรับปรุง Dropdown เลือกรายการพัสดุในหน้าต่าง **"ปรับยอดสต๊อกจริง" (`swalAdjItem`)** และ **"บันทึกรับเข้าพัสดุใหม่" (`swalStockItem`)** บน [staff.html](staff.html) / [scripts/generate_separated_portals.py](scripts/generate_separated_portals.py) ให้ใช้ `<select>` ร่วมกับ Universal Searchable Dropdown (`enhanceSearchableSelect` / `.sdu-ss-wrapper`) เหมือน Dropdown อื่นๆ ทั้งระบบ เพื่อแก้ปัญหารูปแบบไม่สอดคล้องกันและอาการแสดงตัวเลือกเหลือรายการเดียวเมื่อเปิดซ้ำ
- เพิ่มการตรวจสอบใน `test_universal_searchable_dropdowns_in_portals` ([tests/test_stock_logic.py](tests/test_stock_logic.py)) ให้ยืนยันว่า `swalStockItem` และ `swalAdjItem` ใช้ `<select>` มาตรฐานทั้งหมด

---

## [3.7.0] - 2026-11-17
### Added
- เพิ่มชุด **Containerized 1-Command Deploy (`Dockerfile`, `.dockerignore`, และ service `app` ใน `docker-compose.yml`)** เพื่อให้สามารถนำโปรเจกต์ไป Deploy พร้อมฐานข้อมูล PostgreSQL 17 และ pgAdmin 4 ได้ทันทีด้วยคำสั่งเดียว (`docker compose up -d --build`)
- ปรับปรุง `load_env_config()` ใน `backend/server.py` และ `scripts/generate_separated_portals.py` ให้ค่า Environment Variables ของคอนเทนเนอร์/ระบบมีลำดับความสำคัญเหนือไฟล์ `.env` พร้อมเพิ่ม `AUTH_BYPASS="false"` ใน `.env.example` และอัปเดตคู่มือ [INSTALLATION.md](INSTALLATION.md)

---

## [3.6.2] - 2026-11-17
### Fixed
- แก้ไข path ใน GitHub Actions CI ([ci.yml](.github/workflows/ci.yml)) จาก `"project stock/requirements.txt"` และ `"project stock/tests"` เป็น `requirements.txt` และ `tests` พร้อมเพิ่มขั้นตอนตรวจ `verify_rules.py` อัตโนมัติเพื่อให้ CI รันผ่านบน GitHub และเพิ่มการทดสอบ `test_github_ci_workflow_paths_valid`

---

## [3.6.1] - 2026-11-17
### Fixed
- เพิ่มไอคอน `clock` ในออบเจ็กต์ `vIcons` ของฝั่งเจ้าหน้าที่ ([staff.html](staff.html)) เพื่อแก้ปัญหาปุ่ม `ประวัติ` และข้อความสถานะคำขอบางจุดแสดงคำว่า `undefined` แทนไอคอนนาฬิกา SVG พร้อมเพิ่มการทดสอบ `test_all_vicons_keys_defined_in_portals`

---

## [3.6.0] - 2026-11-17
### Added
- เพิ่ม **ระบบบันทึกและคำนวณราคาสินค้าตอนเติมของเข้าคลัง** (`handle_restock_item`, `openStockInModal`, `stock_transactions.unit_price/total_cost`, `inventory_items.last_unit_price`) โดยสามารถระบุได้ทั้ง **ยอดเงินรวมทั้งครั้ง**, **ราคาต่อหน่วยใหญ่**, หรือ **ราคาต่อหน่วยย่อย** พร้อมคำนวณราคาเฉลี่ยต่อชิ้นและยอดรวมแบบเรียลไทม์
- เพิ่ม **การคำนวณยอดเงินซื้อพัสดุเข้าคลังรายเดือน** ใน API `getMonthlyAnalytics`, หน้าต่างประวัติความเคลื่อนไหวสต๊อก, การ์ดสรุปยอดเงินซื้อเข้า (`#analyticsPurchaseCard` ใน `staff.html`), รายงานสรุปผู้บริหาร PDF, และรายงาน Excel `.xlsx` ชีต 5–6 (`สรุปยอดซื้อเข้า` และ `ประวัติซื้อเข้า`)

---

## [3.5.0] - 2026-11-17
### Added
- อัปเกรดระบบส่งออกรายงานสถิติประจำเดือนเป็นไฟล์ **Excel แท้ (`.xlsx`) แบบแยก 4 ชีต** (`backend/excel_export.py` และ endpoint `exportMonthlyAnalyticsExcel` ใน `backend/server.py`) จัดความกว้างคอลัมน์ภาษาไทยอัตโนมัติ, หัวตารางสีน้ำเงิน มสด., เส้นขอบตาราง, สลับสีแถวอ่านง่าย, ตรึงแนวหัวตาราง, ปุ่มตัวกรอง AutoFilter, ตัวเลขคั่นหลักพัน และผลรวมท้ายตาราง (แยกชีต: ภาพรวมประจำเดือน, สรุปรายบุคคล, สรุปทุกพัสดุ และรายละเอียดคำขอเบิก) พร้อมคงการส่งออก CSV สำหรับโหมดออฟไลน์

---

## [3.4.0] - 2026-11-17
### Added
- เพิ่มส่วน **สรุปยอดการเบิกพัสดุจำแนกตามรายบุคคลประจำเดือน** ในหน้าสรุปยอดและสถิติรายเดือน (`staff.html` แท็บ `#view-analytics`) พร้อมระบบค้นหาชื่อ/พัสดุ ตัวกรองกลุ่มงาน แบบค้นหาได้ และหน้าต่างแสดงรายการพัสดุแยกรายคน
- เพิ่มข้อมูล `personUsage` ใน API `getMonthlyAnalytics` (`backend/server.py`) และการคำนวณแบบออฟไลน์ รวมถึงเพิ่มตารางสรุปรายบุคคลลงในรายงานส่งออก CSV และรายงานผู้บริหาร PDF

---

## [3.3.4] - 2026-11-17
### Fixed
- แก้ไขฟังก์ชัน `openUserModal` และ `deleteStaffUser` ให้รอผลตอบกลับ (`await postToMySQLAPI`) และตรวจสอบข้อผิดพลาดจาก API จริงก่อนบันทึกข้อมูลบุคลากรและสิทธิ์ `role`
- ปรับ `ensure_database_schema` ให้ไม่เขียนทับ `role` ของบุคลากรตั้งต้นเมื่อรีสตาร์ทเซิร์ฟเวอร์หลังจากที่ผู้ดูแลแก้ไขบทบาทแล้ว
- ปรับ `switchActiveRole` ให้ล้างพารามิเตอร์ `?role=` ใน URL เพื่อป้องกันการรีเซ็ตมุมมองสิทธิ์เมื่อกด Refresh และเพิ่ม `opt.selected = true` ในตัวเลือก Dropdown ค้นหาได้

---

## [3.3.3] - 2026-11-17
### Fixed
- แก้ไขปัญหาช่อง Dropdown "เลือกรายการ..." ไปแสดงในหน้าต่างแจ้งเตือนและยืนยัน SweetAlert2 ทุกอัน โดยยกเว้น `<select id="swal2-select">` ที่ถูกซ่อนไว้ภายในของ SweetAlert2

---

## [3.3.2] - 2026-11-17
### Changed
- นำข้อความภาษาอังกฤษในวงเล็บออกจากป้ายกำกับ หัวข้อ ปุ่ม และข้อความแจ้งเตือนทั้งหมดในหน้า UI ของทั้ง 3 พอร์ทัล (`index.html`, `staff.html`, `portal.html`) เพื่อความเป็นระเบียบและอ่านง่ายด้วยภาษาไทยล้วน

---

## [3.3.1] - 2026-11-17
### Added
- อัปเกรด Dropdown (`<select>`) ทั้งหมดในระบบ (ทั้งหน้าหลักและหน้าต่าง Modal/SweetAlert2 เช่น หน้าต่างกำหนดโควต้า, จัดการบุคลากร, จัดการพัสดุ, ตัวกรองเดือน และตัวสลับสิทธิ์) ให้สามารถพิมพ์ค้นหาตัวเลือกและเลือกผ่านคีย์บอร์ดได้ทั้งหมด

---

## [3.3.0] - 2026-11-17
### Added
- ระบบกำหนดโควต้าประจำเดือนแบบเฉพาะเจาะจงสำหรับ **แต่ละบุคลากร (`USER`)** และ **แต่ละกลุ่มงาน/หน่วยงาน (`DEPT`)** ทั้งรายพัสดุและทุกพัสดุในคลัง
- ตาราง `quota_rules` และ API `getQuotas` / `saveQuota` / `deleteQuota` พร้อมระบบคำนวณลำดับความสำคัญและปฏิเสธคำขอที่เกินโควต้ากลุ่มงาน (`DEPT_QUOTA_EXCEEDED`) หรือรายบุคคล (`QUOTA_EXCEEDED`)
- หน้าจอจัดการและตารางสรุปการใช้โควต้าในหน้าทำเนียบรายชื่อบุคลากรและกลุ่มงาน (`staff.html`) รวมถึงการแสดงผลและแจ้งเตือนบนหน้าผู้ขอเบิก (`index.html`)

---

## [3.2.5] - 2026-11-17
### Added
- เพิ่มโหมดทดสอบระบบ **`AUTH_BYPASS`** สำหรับพักหน้าเข้าสู่ระบบชั่วคราว (ตั้งค่าเปิดใช้งานไว้ใน `.env` เป็น `AUTH_BYPASS="true"` และสลับปิดกลับได้ทันที)
- เพิ่มปุ่ม **สลับผู้ขอเบิก (ทดสอบ)** ในหน้า `index.html` และข้ามหน้าล็อกอินอัตโนมัติใน `staff.html` พร้อมตัวสลับบทบาท (`STAFF` / `HEAD` / `ADMIN`) และสิทธิ์ผ่าน Backend `/api` ในโหมดทดสอบ

---

## [3.2.4] - 2026-11-16
### Fixed
- แก้ไขฟังก์ชัน `get_staff_role` ให้ตรวจสอบสิทธิ์ `role` จากตาราง `users` ในฐานข้อมูลสำหรับผู้ใช้งานที่เพิ่มใหม่ (`STAFF`/`HEAD`/`ADMIN`)
- แก้ไขระบบเข้าสู่ระบบแบบออฟไลน์ในหน้า `staff.html` และ `index.html` ให้ตรวจสอบรหัสผ่านและอ่านบทบาทของบุคลากรที่เพิ่มใหม่ได้อย่างถูกต้อง
- แก้ไขฟังก์ชัน `submitRequisition` ให้สร้างเลขที่เอกสารตามปี พ.ศ. และเดือนปัจจุบันแบบ Dynamic (`REQ-YYYYMM-XXXX`) พร้อมตรวจสอบผลตอบกลับข้อผิดพลาดจาก API (เช่น เกินโควตาหรือสต๊อกไม่พอ) ก่อนบันทึก
- ปรับปรุงฟังก์ชัน `ensure_database_schema` (PostgreSQL/MySQL), `backend/schema.sql`, `DATA_DICTIONARY.md` และ `system_requirements_specification.md` ให้รองรับคอลัมน์และสถานะล่าสุดครบถ้วน

---

## [3.2.3] - 2026-11-16
### Fixed
- แก้ไขปัญหาฟังก์ชัน `formatThaiDatetime` ไม่ถูกนิยามใน Frontend ทำให้ปุ่มคัดกรองและส่งต่อหัวหน้า (`verifyRequisition`), อนุมัติขั้นสุดท้าย, รับของเข้า, ปรับสต๊อก และส่งออกรายงานทำงานไม่สำเร็จ
- เพิ่มการตรวจสอบ Null-safe ให้กับฟังก์ชันตัวช่วยของ Combobox ในหน้าผู้ขอเบิก

---

## [3.2.2] - 2026-11-16
### Added
- หน้าเข้าสู่ระบบแบบเลือกบทบาทสำหรับทั้ง 4 Role (`REQUESTER`, `STAFF`, `HEAD`, `ADMIN`) ในทุกพอร์ทัล พร้อมระบบตรวจสอบความตรงกันของบทบาทและกำหนดสิทธิ์ผู้ใช้งาน

---

## [3.2.1] - 2026-11-16
### Changed
- ปรับระบบโควตาการเบิกรายเดือนให้จำกัดแยกตามรายบุคลากร (Per-Personnel Monthly Quota) โดยไม่กระทบสิทธิ์ของบุคลากรท่านอื่น

---

## [3.2.0] - 2026-11-16
### Added
- ระบบแบ่งสิทธิ์การใช้งานตามบทบาท (RBAC) แยกสิทธิ์ระหว่างเจ้าหน้าที่พัสดุ (`STAFF`), หัวหน้าผู้อนุมัติ (`HEAD`), และผู้ดูแลระบบ (`ADMIN`)
- ยกระดับแบบฟอร์มใบเบิกพัสดุทางการ (A4 PDF) แสดงช่องลงนามครบ 4 ฝ่าย (ผู้ขอเบิก, เจ้าหน้าที่ผู้คัดกรอง, หัวหน้าผู้อนุมัติ, ผู้รับมอบพัสดุ)
- ระบบส่งออกรายงานสรุปยอดรายเดือนเป็นไฟล์ CSV / Excel และพิมพ์รายงานสรุปผู้บริหาร (Executive Summary PDF)
- หน้าต่างตรวจสอบประวัติความเคลื่อนไหวสต๊อกย้อนหลังรายพัสดุ (Stock Audit Trail Modal)
- แสดงยอดโควตารายเดือนคงเหลือแบบเรียลไทม์บนการ์ดพัสดุในหน้าแคตตาล็อกผู้ขอเบิก
- แบนเนอร์และตัวกรองแจ้งเตือนพัสดุต่ำกว่าเกณฑ์ขั้นต่ำ (Low Stock Reorder Point Alert)

---

## [3.1.0] - 2026-11-16
### Added
- ระบบจำกัดจำนวนการเบิกพัสดุต่อเดือนสำหรับแต่ละรายการ (Monthly Quota Limit)
- กระบวนการอนุมัติ 2 ระดับ: เจ้าหน้าที่คัดกรองเบื้องต้น (Verified) และหัวหน้าเป็นผู้อนุมัติขั้นสุดท้าย (Approved)
- แท็บสรุปยอดและสถิติรายเดือน แสดงยอดเบิกภาพรวม และ 5 อันดับพัสดุที่เบิกมากที่สุด/น้อยที่สุด
- ระบบคัดกรองข้อมูลคำขอเบิกย้อนหลังตามรายเดือนในพอร์ทัลผู้เบิกและพอร์ทัลเจ้าหน้าที่
- บันทึกวันเวลาและผู้ดำเนินการเมื่อนำพัสดุเข้าคลัง (Incoming Stock Timestamp)

---

## [3.0.17] - 2026-11-10
### Changed
- ปรับข้อความแนะนำ (Placeholder) ในช่องชื่อผู้ใช้งานหน้าเข้าสู่ระบบเจ้าหน้าที่ให้กระชับ

---

## [3.0.16] - 2026-11-10
### Security
- นำค่าเริ่มต้นออกจากฟอร์มเข้าสู่ระบบเจ้าหน้าที่ และยกเลิกรหัสผ่านจำลองใน Backend

---

## [3.0.15] - 2026-11-10
### Fixed
- แก้ไขปัญหาข้อมูลรายการพัสดุในคำขอประวัติจริง (REQ-256910-0001) บันทึกซ้ำซ้อน

---

## [3.0.14] - 2026-11-10
### Security
- รวมศูนย์การจัดเก็บรหัสผ่านและคีย์ความปลอดภัยทั้งหมดไว้ในไฟล์ `.env` พร้อมสร้าง `.env.example`

---

## [3.0.13] - 2026-11-10
### Fixed
- เพิ่มระบบตรวจสอบและเพิ่มคอลัมน์ฐานข้อมูลอัตโนมัติ (Schema Auto-Migration) รองรับ PostgreSQL 17
- ปรับการแสดงผลชื่อฐานข้อมูลในข้อความแจ้งเตือนข้อผิดพลาดให้ตรงกับระบบจริง

---

## [3.0.12] - 2026-11-05
### Changed
- ปรับข้อมูลพัสดุคงคลังทั้ง 34 รายการและประวัติใบเบิกให้ตรงกับไฟล์ Excel ประจำเดือนตุลาคม 2569

---

## [3.0.11] - 2026-11-05
### Added
- เพิ่มการจัดเก็บและแสดงผลวันที่จ่ายของสำเร็จ (Completed Date) และวันที่ยกเลิกคำขอ (Rejected Date)

---

## [3.0.10] - 2026-11-05
### Fixed
- ปรับแต่งการจัดวางบล็อกลายเซ็นในใบขอเบิกพัสดุ (PDF) ให้ชิดขอบล่างหน้ากระดาษ A4 เสมอ

---

## [3.0.9] - 2026-11-05
### Changed
- เปลี่ยนโลโก้บนแท็บเบราว์เซอร์ (Favicon) ทุกพอร์ทัลเป็นตราสัญลักษณ์ทางการของมหาวิทยาลัยสวนดุสิต

---

## [3.0.8] - 2026-11-05
### Fixed
- แก้ไขไวยากรณ์ JavaScript ในเทมเพลตพอร์ทัลเจ้าหน้าที่ และปรับการรองรับรหัสผ่านผู้ขอเบิก

---

## [3.0.7] - 2026-11-05
### Security
- ปรับปรุงความปลอดภัยรอบด้าน: ป้องกัน Path Traversal, ตรวจสอบยอดพัสดุ, ป้องกัน XSS และเพิ่ม Token ผู้ขอเบิก

---

## [3.0.6] - 2026-11-05
### Added
- เพิ่มระบบจัดการกลุ่มงาน/หน่วยงาน (CRUD) และระบบปรับเกณฑ์แจ้งเตือนสต๊อกขั้นต่ำ

### Changed
- บังคับใช้นโยบายห้ามใช้ Emoji ทั่วทั้งระบบ โดยเปลี่ยนเป็นไอคอน Vector SVG ทั้งหมด

---

## [3.0.5] - 2026-11-04
### Added
- จัดทำพจนานุกรมข้อมูล (Data Dictionary) ครอบคลุม 6 ตารางบน PostgreSQL 17

### Security
- เสริมระบบความปลอดภัย: ปิดกั้นไฟล์ระบบ, เพิ่ม HMAC Token ฝั่งเจ้าหน้าที่ และแฮชรหัสผ่านด้วย PBKDF2

---

## [3.0.4] - 2026-11-04
### Added
- เพิ่ม Searchable Combobox สำหรับปรับยอดสต๊อก และเพิ่ม Endpoint ตรวจสอบสถานะระบบ (`/api?action=health`)

### Changed
- ปรับกระบวนการจ่ายพัสดุให้คล่องตัวผ่านปุ่มยืนยันจ่ายพัสดุแทนการวาดลายเซ็นบน Canvas

---

## [3.0.3] - 2026-11-03
### Added
- เพิ่มระบบยืนยันตัวตนสำหรับผู้ขอเบิกพัสดุ (Requester Login) และระบบแยกดูเฉพาะคำขอของตนเอง

---

## [3.0.2] - 2026-11-03
### Changed
- ปรับปรุงขั้นตอนการทำงาน: รวมศูนย์การดูสถานะคำขอไว้ที่รายการคำขอของฉันเพื่อลดความซ้ำซ้อน

---

## [3.0.1] - 2026-11-03
### Changed
- ล็อกช่องยอดคงคลังให้แก้ไขผ่านขั้นตอนปรับสต๊อกหรือรับเข้าเท่านั้น เพื่อรักษาประวัติการเคลื่อนไหว (Audit Trail)

---

## [3.0.0] - 2026-11-03
### Added
- ยกระดับสถาปัตยกรรมฐานข้อมูลสู่ PostgreSQL 17 ร่วมกับ Docker Compose และ pgAdmin 4
- เพิ่มชุดทดสอบอัตโนมัติ (Automated Test Suite) ด้วย pytest และ GitHub Actions CI

---

## [2.2.0] - 2026-10-30
### Added
- เพิ่มฟังก์ชันจัดการรายการพัสดุในคลัง (เพิ่ม/แก้ไข/ลบ) พร้อมระบบ 2 หน่วยนับและรูปภาพ

---

## [2.1.0] - 2026-10-30
### Added
- นำเข้ารายชื่อบุคลากร สวท. 29 ท่าน พร้อมระบบ Combobox ค้นหาชื่อและเติมข้อมูลอัตโนมัติ
- เพิ่มระบบบริหารจัดการบุคลากรและหน่วยงานในพอร์ทัลเจ้าหน้าที่

---

## [2.0.2] - 2026-10-30
### Changed
- อัปเดตรายชื่อ 5 กลุ่มงานหลักภายใต้สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)

---

## [2.0.1] - 2026-10-29
### Changed
- ปรับปรุงรายชื่อ 28 หน่วยงานหลัก และปรับปรุงการจับคู่รูปภาพพัสดุให้ถูกต้องตรงกับ Excel

---

## [2.0.0] - 2026-10-29
### Added
- ปรับเปลี่ยนสถาปัตยกรรมสู่ MySQL Relational Database ร่วมกับ Python REST API Server

---

## [1.4.0] - 2026-10-29
### Added
- อัปเดตแคตตาล็อกพัสดุ 34 รายการ พร้อมไทม์ไลน์ติดตามสถานะคำขอ และระบบอนุมัติบางส่วน

---

## [1.3.1] - 2026-10-29
### Changed
- ปรับโครงสร้างโฟลเดอร์โปรเจกต์ให้เป็นระเบียบตามมาตรฐานวิศวกรรมซอฟต์แวร์

---

## [1.3.0] - 2026-10-24
### Added
- พัฒนา Cloud API Prototype รองรับ Concurrency Locking และจัดการสคีมาตารางหลัก

---

## [1.2.0] - 2026-10-23
### Added
- ติดตั้งตราสัญลักษณ์มหาวิทยาลัยสวนดุสิต, Favicon Suite, PWA Manifest และ Unified Portal Gateway

---

## [1.1.0] - 2026-10-22
### Added
- ผสานรวม SweetAlert2 ธีมสีน้ำเงิน มสด., หน้าต่างประวัติคำขอส่วนตัว และไอคอน Vector SVG

---

## [1.0.0] - 2026-10-21
### Added
- เปิดตัวระบบจัดการวัสดุสำนักงานออนไลน์ มสด. สถาปัตยกรรมแยก 2 พอร์ทัล (ผู้ขอเบิก และ เจ้าหน้าที่)
- ระบบแปลง 2 หน่วยนับ, สูตรคำนวณสต๊อกคงเหลือจริง และแบบฟอร์มพิมพ์ใบเบิกพัสดุทางการ (PDF)
